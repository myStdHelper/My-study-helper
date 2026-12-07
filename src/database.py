from __future__ import annotations

import sqlite3
from pathlib import Path
from typing import Any

DEFAULT_BRANCHES = ["Cours", "TD", "TP"]
_MIGRATED_PATHS: set[str] = set()


def _connect(db_path: Path) -> sqlite3.Connection:
    db_path.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(str(db_path))
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON;")
    key = str(db_path.resolve())
    if key not in _MIGRATED_PATHS:
        _ensure_all_schemas(conn)
        _MIGRATED_PATHS.add(key)
    return conn


def _get_table_columns(conn: sqlite3.Connection, table: str) -> dict[str, sqlite3.Row]:
    rows = conn.execute(f"PRAGMA table_info({table});").fetchall()
    return {str(r["name"]): r for r in rows}


def _ensure_columns(
    conn: sqlite3.Connection,
    table: str,
    required_defs: dict[str, str],
    backfill_map: dict[str, tuple[str, ...]] | None = None,
) -> dict[str, sqlite3.Row]:
    cols = _get_table_columns(conn, table)
    if not cols:
        return cols

    for col_name, col_sql_def in required_defs.items():
        if col_name not in cols:
            conn.execute(f"ALTER TABLE {table} ADD COLUMN {col_name} {col_sql_def};")

    cols = _get_table_columns(conn, table)
    if backfill_map:
        for target_col, legacy_candidates in backfill_map.items():
            if target_col not in cols:
                continue
            for legacy_col in legacy_candidates:
                if legacy_col in cols and legacy_col != target_col:
                    conn.execute(
                        f"""
                        UPDATE {table}
                        SET {target_col} = COALESCE(NULLIF(TRIM(CAST({target_col} AS TEXT)), ''), TRIM(CAST({legacy_col} AS TEXT)))
                        WHERE {target_col} IS NULL OR TRIM(CAST({target_col} AS TEXT)) = '';
                        """
                    )
    return _get_table_columns(conn, table)


def _smart_insert(conn: sqlite3.Connection, table: str, values: dict[str, Any]) -> int:
    cols = _get_table_columns(conn, table)
    insert_cols: list[str] = []
    insert_vals: list[Any] = []

    for k, v in values.items():
        if k in cols and k != "id":
            insert_cols.append(k)
            insert_vals.append(v)

    for col_name, info in cols.items():
        if col_name in ("id", *insert_cols):
            continue
        is_not_null = bool(info["notnull"])
        has_default = info["dflt_value"] is not None
        if is_not_null and not has_default:
            col_type = str(info["type"] or "").upper()
            insert_cols.append(col_name)
            if any(t in col_type for t in ("INT", "REAL", "FLOA", "DOUB", "NUM")):
                insert_vals.append(0)
            else:
                fallback_str = str(
                    values.get("name")
                    or values.get("title")
                    or values.get("file_path")
                    or ""
                )
                insert_vals.append(fallback_str)

    placeholders = ", ".join("?" for _ in insert_cols)
    col_sql = ", ".join(insert_cols)
    cur = conn.execute(f"INSERT INTO {table} ({col_sql}) VALUES ({placeholders});", insert_vals)
    return int(cur.lastrowid or 0)


def _ensure_all_schemas(conn: sqlite3.Connection) -> None:
    conn.executescript(
        """
        CREATE TABLE IF NOT EXISTS schedule_slots (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            day TEXT NOT NULL DEFAULT '',
            start_time TEXT NOT NULL DEFAULT '',
            end_time TEXT NOT NULL DEFAULT '',
            subject TEXT NOT NULL DEFAULT '',
            branch TEXT NOT NULL DEFAULT '',
            room TEXT NOT NULL DEFAULT '',
            raw_text TEXT NOT NULL DEFAULT '',
            confidence REAL NOT NULL DEFAULT 1.0
        );

        CREATE TABLE IF NOT EXISTS subjects (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            name TEXT NOT NULL UNIQUE
        );

        CREATE TABLE IF NOT EXISTS branches (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            subject_id INTEGER NOT NULL REFERENCES subjects(id) ON DELETE CASCADE,
            name TEXT NOT NULL,
            branch_type TEXT NOT NULL DEFAULT '',
            UNIQUE(subject_id, name)
        );

        CREATE TABLE IF NOT EXISTS chapters (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            branch_id INTEGER NOT NULL REFERENCES branches(id) ON DELETE CASCADE,
            title TEXT NOT NULL,
            notes TEXT NOT NULL DEFAULT ''
        );

        CREATE TABLE IF NOT EXISTS attachments (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            chapter_id INTEGER NOT NULL REFERENCES chapters(id) ON DELETE CASCADE,
            file_path TEXT NOT NULL,
            caption TEXT NOT NULL DEFAULT ''
        );

        CREATE TABLE IF NOT EXISTS assignments (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            subject TEXT NOT NULL DEFAULT '',
            title TEXT NOT NULL,
            due_at TEXT NOT NULL,
            done INTEGER NOT NULL DEFAULT 0,
            alert_sent INTEGER NOT NULL DEFAULT 0
        );

        CREATE TABLE IF NOT EXISTS study_sessions (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            subject TEXT NOT NULL DEFAULT 'General Study',
            duration_min INTEGER NOT NULL DEFAULT 25,
            note TEXT NOT NULL DEFAULT '',
            created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
        );
        """
    )

    _ensure_columns(
        conn,
        "schedule_slots",
        {
            "day": "TEXT NOT NULL DEFAULT ''",
            "start_time": "TEXT NOT NULL DEFAULT ''",
            "end_time": "TEXT NOT NULL DEFAULT ''",
            "subject": "TEXT NOT NULL DEFAULT ''",
            "branch": "TEXT NOT NULL DEFAULT ''",
            "room": "TEXT NOT NULL DEFAULT ''",
            "raw_text": "TEXT NOT NULL DEFAULT ''",
            "confidence": "REAL NOT NULL DEFAULT 1.0",
        },
    )

    _ensure_columns(
        conn,
        "subjects",
        {"name": "TEXT NOT NULL DEFAULT ''"},
        backfill_map={"name": ("subject_name", "title")},
    )

    _ensure_columns(
        conn,
        "branches",
        {
            "name": "TEXT NOT NULL DEFAULT ''",
            "branch_type": "TEXT NOT NULL DEFAULT ''",
        },
        backfill_map={
            "name": ("branch_type", "branch_name", "title", "label", "type"),
            "branch_type": ("name", "branch_name", "title", "type"),
        },
    )

    _ensure_columns(
        conn,
        "chapters",
        {
            "title": "TEXT NOT NULL DEFAULT ''",
            "notes": "TEXT NOT NULL DEFAULT ''",
        },
        backfill_map={
            "title": ("chapter_title", "name", "subject"),
            "notes": ("content", "body", "note", "text", "description"),
        },
    )

    _ensure_columns(
        conn,
        "attachments",
        {
            "file_path": "TEXT NOT NULL DEFAULT ''",
            "caption": "TEXT NOT NULL DEFAULT ''",
        },
        backfill_map={
            "file_path": ("path", "image_path", "filepath", "url"),
            "caption": ("title", "name", "filename", "description"),
        },
    )

    _ensure_columns(
        conn,
        "assignments",
        {
            "subject": "TEXT NOT NULL DEFAULT ''",
            "title": "TEXT NOT NULL DEFAULT ''",
            "due_at": "TEXT NOT NULL DEFAULT ''",
            "done": "INTEGER NOT NULL DEFAULT 0",
            "alert_sent": "INTEGER NOT NULL DEFAULT 0",
        },
        backfill_map={
            "due_at": ("due_date", "deadline", "due"),
            "done": ("is_done", "completed"),
            "alert_sent": ("notified", "reminded"),
        },
    )

    _ensure_columns(
        conn,
        "study_sessions",
        {
            "subject": "TEXT NOT NULL DEFAULT 'General Study'",
            "duration_min": "INTEGER NOT NULL DEFAULT 25",
            "note": "TEXT NOT NULL DEFAULT ''",
        },
        backfill_map={
            "duration_min": ("minutes", "duration"),
            "note": ("notes", "description"),
        },
    )


def init_db(db_path: Path) -> None:
    _MIGRATED_PATHS.discard(str(db_path.resolve()))
    with _connect(db_path):
        pass


def ensure_subject_and_branches(
    db_path: Path, subject_name: str, branches: list[str] | None = None
) -> int:
    clean_subj = subject_name.strip()
    if not clean_subj:
        raise ValueError("Subject name cannot be empty.")

    branch_names = list(branches or DEFAULT_BRANCHES)
    with _connect(db_path) as conn:
        row = conn.execute(
            "SELECT id FROM subjects WHERE LOWER(TRIM(name)) = LOWER(?);",
            (clean_subj,),
        ).fetchone()
        if row is None:
            subject_id = _smart_insert(
                conn,
                "subjects",
                {"name": clean_subj, "subject_name": clean_subj, "title": clean_subj},
            )
        else:
            subject_id = int(row["id"])

        existing_rows = conn.execute(
            "SELECT id, name FROM branches WHERE subject_id = ?;",
            (subject_id,),
        ).fetchall()
        existing_lower = {str(r["name"] or "").strip().lower() for r in existing_rows}

        for b_name in branch_names:
            clean_b = b_name.strip()
            if clean_b and clean_b.lower() not in existing_lower:
                _smart_insert(
                    conn,
                    "branches",
                    {
                        "subject_id": subject_id,
                        "name": clean_b,
                        "branch_type": clean_b,
                        "branch_name": clean_b,
                    },
                )
                existing_lower.add(clean_b.lower())
    return subject_id


def get_subjects(db_path: Path) -> list[dict[str, Any]]:
    with _connect(db_path) as conn:
        rows = conn.execute("SELECT id, name FROM subjects ORDER BY name COLLATE NOCASE ASC;").fetchall()
        return [dict(r) for r in rows]


def delete_subject(db_path: Path, subject_name: str) -> None:
    with _connect(db_path) as conn:
        conn.execute("DELETE FROM subjects WHERE LOWER(TRIM(name)) = LOWER(?);", (subject_name.strip(),))


def get_branches_for_subject(db_path: Path, subject_name: str) -> list[dict[str, Any]]:
    clean_subj = subject_name.strip()
    if not clean_subj:
        return []
    with _connect(db_path) as conn:
        subj_row = conn.execute(
            "SELECT id FROM subjects WHERE LOWER(TRIM(name)) = LOWER(?);",
            (clean_subj,),
        ).fetchone()
        if subj_row is None:
            return []
        subject_id = int(subj_row["id"])
        rows = conn.execute(
            "SELECT id, subject_id, name FROM branches WHERE subject_id = ? ORDER BY id ASC;",
            (subject_id,),
        ).fetchall()
        return [dict(r) for r in rows]


def ensure_branch_id(db_path: Path, subject_name: str, branch_name: str) -> int:
    clean_subj = subject_name.strip()
    clean_branch = (branch_name or "Cours").strip()
    ensure_subject_and_branches(db_path, clean_subj)

    with _connect(db_path) as conn:
        subj_row = conn.execute(
            "SELECT id FROM subjects WHERE LOWER(TRIM(name)) = LOWER(?);",
            (clean_subj,),
        ).fetchone()
        if subj_row is None:
            raise RuntimeError(f"Subject '{clean_subj}' not found.")
        subject_id = int(subj_row["id"])

        b_row = conn.execute(
            "SELECT id FROM branches WHERE subject_id = ? AND LOWER(TRIM(name)) = LOWER(?);",
            (subject_id, clean_branch),
        ).fetchone()
        if b_row is not None:
            return int(b_row["id"])

        return _smart_insert(
            conn,
            "branches",
            {
                "subject_id": subject_id,
                "name": clean_branch,
                "branch_type": clean_branch,
                "branch_name": clean_branch,
            },
        )


def get_chapters_for_branch(db_path: Path, branch_id: int) -> list[dict[str, Any]]:
    with _connect(db_path) as conn:
        rows = conn.execute(
            "SELECT id, branch_id, title, notes FROM chapters WHERE branch_id = ? ORDER BY id ASC;",
            (int(branch_id),),
        ).fetchall()
        return [dict(r) for r in rows]


def add_chapter(db_path: Path, branch_id: int, title: str, notes: str = "") -> int:
    clean_title = title.strip()
    if not clean_title:
        raise ValueError("Chapter title cannot be empty.")
    with _connect(db_path) as conn:
        return _smart_insert(
            conn,
            "chapters",
            {
                "branch_id": int(branch_id),
                "title": clean_title,
                "chapter_title": clean_title,
                "name": clean_title,
                "notes": notes,
                "content": notes,
            },
        )


def get_chapter(db_path: Path, chapter_id: int) -> dict[str, Any] | None:
    with _connect(db_path) as conn:
        row = conn.execute(
            """
            SELECT
                c.id,
                c.branch_id,
                c.title,
                c.notes,
                b.name AS branch_name,
                s.name AS subject_name
            FROM chapters c
            JOIN branches b ON b.id = c.branch_id
            JOIN subjects s ON s.id = b.subject_id
            WHERE c.id = ?;
            """,
            (int(chapter_id),),
        ).fetchone()
        return dict(row) if row else None


def save_chapter_notes(db_path: Path, chapter_id: int, notes: str) -> None:
    with _connect(db_path) as conn:
        cols = _get_table_columns(conn, "chapters")
        set_clauses = ["notes = ?"]
        params: list[Any] = [notes]
        for legacy_col in ("content", "body"):
            if legacy_col in cols:
                set_clauses.append(f"{legacy_col} = ?")
                params.append(notes)
        params.append(int(chapter_id))
        conn.execute(
            f"UPDATE chapters SET {', '.join(set_clauses)} WHERE id = ?;",
            params,
        )


def delete_chapter(db_path: Path, chapter_id: int) -> None:
    with _connect(db_path) as conn:
        conn.execute("DELETE FROM chapters WHERE id = ?;", (int(chapter_id),))


def add_attachment(db_path: Path, chapter_id: int, file_path: str | Path, caption: str = "") -> int:
    clean_path = str(file_path).strip()
    clean_caption = str(caption or Path(clean_path).name).strip()
    with _connect(db_path) as conn:
        return _smart_insert(
            conn,
            "attachments",
            {
                "chapter_id": int(chapter_id),
                "file_path": clean_path,
                "path": clean_path,
                "image_path": clean_path,
                "filepath": clean_path,
                "caption": clean_caption,
                "title": clean_caption,
                "filename": clean_caption,
            },
        )


def get_attachments_for_chapter(db_path: Path, chapter_id: int) -> list[dict[str, Any]]:
    with _connect(db_path) as conn:
        rows = conn.execute(
            "SELECT id, chapter_id, file_path, caption FROM attachments WHERE chapter_id = ? ORDER BY id ASC;",
            (int(chapter_id),),
        ).fetchall()
        return [dict(r) for r in rows]


def sync_schedule_to_db(db_path: Path, entries: list[dict[str, Any]]) -> None:
    with _connect(db_path) as conn:
        conn.execute("DELETE FROM schedule_slots;")
        for item in entries:
            subj = str(item.get("subject") or "").strip()
            _smart_insert(
                conn,
                "schedule_slots",
                {
                    "day": str(item.get("day") or "").strip(),
                    "start_time": str(item.get("start_time") or "").strip(),
                    "end_time": str(item.get("end_time") or "").strip(),
                    "subject": subj,
                    "branch": str(item.get("branch") or "").strip(),
                    "room": str(item.get("room") or "").strip(),
                    "raw_text": str(item.get("raw_text") or "").strip(),
                    "confidence": float(item.get("confidence") or 1.0),
                },
            )
    for item in entries:
        subj = str(item.get("subject") or "").strip()
        if subj:
            ensure_subject_and_branches(db_path, subj)


def get_schedule_for_day(db_path: Path, day_name: str) -> list[dict[str, Any]]:
    with _connect(db_path) as conn:
        rows = conn.execute(
            "SELECT * FROM schedule_slots WHERE LOWER(TRIM(day)) = LOWER(?) ORDER BY start_time ASC, id ASC;",
            (day_name.strip(),),
        ).fetchall()
        return [dict(r) for r in rows]


def add_assignment(db_path: Path, subject: str, title: str, due_at: str) -> int:
    with _connect(db_path) as conn:
        return _smart_insert(
            conn,
            "assignments",
            {
                "subject": subject.strip(),
                "title": title.strip(),
                "due_at": due_at.strip(),
                "done": 0,
                "alert_sent": 0,
            },
        )


def get_assignments(db_path: Path) -> list[dict[str, Any]]:
    with _connect(db_path) as conn:
        rows = conn.execute("SELECT * FROM assignments ORDER BY due_at ASC, id ASC;").fetchall()
        return [dict(r) for r in rows]


def mark_assignment_alert_sent(db_path: Path, assignment_id: int) -> None:
    with _connect(db_path) as conn:
        conn.execute("UPDATE assignments SET alert_sent = 1 WHERE id = ?;", (int(assignment_id),))


def mark_assignment_done(db_path: Path, assignment_id: int) -> None:
    with _connect(db_path) as conn:
        conn.execute("UPDATE assignments SET done = 1 WHERE id = ?;", (int(assignment_id),))


def log_study_session(db_path: Path, subject: str, duration_min: int, note: str = "") -> int:
    with _connect(db_path) as conn:
        return _smart_insert(
            conn,
            "study_sessions",
            {
                "subject": subject.strip() or "General Study",
                "duration_min": int(duration_min),
                "note": note.strip(),
            },
        )


def get_study_sessions(db_path: Path) -> list[dict[str, Any]]:
    with _connect(db_path) as conn:
        rows = conn.execute("SELECT * FROM study_sessions ORDER BY id DESC;").fetchall()
        return [dict(r) for r in rows]