from __future__ import annotations

import sqlite3
from datetime import datetime
from pathlib import Path


def get_connection(db_path: str | Path) -> sqlite3.Connection:
    path = Path(db_path)
    path.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(path)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON;")
    return conn


def init_db(db_path: str | Path) -> None:
    schema = """
    CREATE TABLE IF NOT EXISTS subjects (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        name TEXT NOT NULL UNIQUE,
        created_at TEXT NOT NULL
    );

    CREATE TABLE IF NOT EXISTS assignments (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        subject_name TEXT NOT NULL,
        title TEXT NOT NULL,
        due_datetime TEXT NOT NULL,
        alert_minutes_before INTEGER NOT NULL DEFAULT 60,
        is_done INTEGER NOT NULL DEFAULT 0,
        alert_sent INTEGER NOT NULL DEFAULT 0
    );

    CREATE TABLE IF NOT EXISTS study_sessions (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        subject_name TEXT NOT NULL,
        chapter_title TEXT NOT NULL DEFAULT '',
        minutes INTEGER NOT NULL,
        completed_at TEXT NOT NULL
    );

    CREATE TABLE IF NOT EXISTS branches (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        subject_id INTEGER NOT NULL,
        branch_type TEXT NOT NULL,
        UNIQUE(subject_id, branch_type),
        FOREIGN KEY (subject_id) REFERENCES subjects(id) ON DELETE CASCADE
    );

    CREATE TABLE IF NOT EXISTS chapters (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        branch_id INTEGER NOT NULL,
        title TEXT NOT NULL,
        notes_md TEXT NOT NULL DEFAULT '',
        updated_at TEXT NOT NULL,
        FOREIGN KEY (branch_id) REFERENCES branches(id) ON DELETE CASCADE
    );

    CREATE TABLE IF NOT EXISTS attachments (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        chapter_id INTEGER NOT NULL,
        file_path TEXT NOT NULL,
        caption TEXT NOT NULL DEFAULT '',
        added_at TEXT NOT NULL,
        FOREIGN KEY (chapter_id) REFERENCES chapters(id) ON DELETE CASCADE
    );

    CREATE TABLE IF NOT EXISTS schedule_slots (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        day TEXT NOT NULL,
        start_time TEXT NOT NULL,
        end_time TEXT NOT NULL,
        subject_name TEXT NOT NULL,
        branch_type TEXT NOT NULL DEFAULT 'Cours',
        room TEXT NOT NULL DEFAULT ''
    );
    """
    with get_connection(db_path) as conn:
        conn.executescript(schema)


def ensure_subject_and_branches(
    db_path: str | Path, subject_name: str, branches: tuple[str, ...] = ("Cours", "TD", "TP")
) -> int:
    name = subject_name.strip()
    now = datetime.now().isoformat(timespec="seconds")
    with get_connection(db_path) as conn:
        conn.execute(
            "INSERT OR IGNORE INTO subjects (name, created_at) VALUES (?, ?)",
            (name, now),
        )
        subj_id = int(
            conn.execute("SELECT id FROM subjects WHERE name = ?", (name,)).fetchone()["id"]
        )
        for b in branches:
            conn.execute(
                "INSERT OR IGNORE INTO branches (subject_id, branch_type) VALUES (?, ?)",
                (subj_id, b),
            )
        if subject_name.strip() and branches:
            for b in branches:
                conn.execute(
                    "INSERT OR IGNORE INTO branches (subject_id, branch_type) VALUES (?, ?)",
                    (subj_id, b),
                )
        return subj_id


def sync_schedule_to_db(db_path: str | Path, entries: list[dict]) -> None:
    with get_connection(db_path) as conn:
        conn.execute("DELETE FROM schedule_slots")
        for item in entries:
            subj_name = (
                item.get("subject")
                or item.get("subject_name")
                or item.get("raw_text")
                or ""
            ).strip()
            if not subj_name:
                continue

            branch_type = (
                item.get("branch") or item.get("branch_type") or "Cours"
            ).strip() or "Cours"
            day = (item.get("day") or "").strip()
            start_time = (item.get("start_time") or "").strip()
            end_time = (item.get("end_time") or "").strip()
            room = (item.get("room") or "").strip()

            ensure_subject_and_branches(db_path, subj_name)
            conn.execute(
                """
                INSERT INTO schedule_slots (day, start_time, end_time, subject_name, branch_type, room)
                VALUES (?, ?, ?, ?, ?, ?)
                """,
                (day, start_time, end_time, subj_name, branch_type, room),
            )

def get_subjects(db_path: str | Path) -> list[dict]:
    with get_connection(db_path) as conn:
        rows = conn.execute("SELECT id, name FROM subjects ORDER BY name").fetchall()
        return [dict(r) for r in rows]


def get_branches_for_subject(db_path: str | Path, subject_id: int) -> list[dict]:
    with get_connection(db_path) as conn:
        rows = conn.execute(
            "SELECT id, branch_type FROM branches WHERE subject_id = ? ORDER BY branch_type",
            (subject_id,),
        ).fetchall()
        return [dict(r) for r in rows]


def add_chapter(db_path: str | Path, branch_id: int, title: str) -> int:
    now = datetime.now().isoformat(timespec="seconds")
    with get_connection(db_path) as conn:
        cur = conn.execute(
            "INSERT INTO chapters (branch_id, title, notes_md, updated_at) VALUES (?, ?, '', ?)",
            (branch_id, title.strip(), now),
        )
        return int(cur.lastrowid)


def delete_chapter(db_path: str | Path, chapter_id: int) -> None:
    with get_connection(db_path) as conn:
        conn.execute("DELETE FROM chapters WHERE id = ?", (chapter_id,))


def get_chapters_for_branch(db_path: str | Path, branch_id: int) -> list[dict]:
    with get_connection(db_path) as conn:
        rows = conn.execute(
            "SELECT id, title, notes_md, updated_at FROM chapters WHERE branch_id = ? ORDER BY id",
            (branch_id,),
        ).fetchall()
        return [dict(r) for r in rows]


def get_chapter(db_path: str | Path, chapter_id: int) -> dict | None:
    with get_connection(db_path) as conn:
        row = conn.execute(
            "SELECT id, branch_id, title, notes_md, updated_at FROM chapters WHERE id = ?",
            (chapter_id,),
        ).fetchone()
        return dict(row) if row else None


def save_chapter_notes(db_path: str | Path, chapter_id: int, notes_md: str) -> None:
    now = datetime.now().isoformat(timespec="seconds")
    with get_connection(db_path) as conn:
        conn.execute(
            "UPDATE chapters SET notes_md = ?, updated_at = ? WHERE id = ?",
            (notes_md, now, chapter_id),
        )


def add_attachment(db_path: str | Path, chapter_id: int, file_path: str, caption: str = "") -> int:
    now = datetime.now().isoformat(timespec="seconds")
    with get_connection(db_path) as conn:
        cur = conn.execute(
            "INSERT INTO attachments (chapter_id, file_path, caption, added_at) VALUES (?, ?, ?, ?)",
            (chapter_id, file_path, caption.strip(), now),
        )
        return int(cur.lastrowid)


def get_attachments_for_chapter(db_path: str | Path, chapter_id: int) -> list[dict]:
    with get_connection(db_path) as conn:
        rows = conn.execute(
            "SELECT id, chapter_id, file_path, caption, added_at FROM attachments WHERE chapter_id = ? ORDER BY id",
            (chapter_id,),
        ).fetchall()
        return [dict(r) for r in rows]
def get_schedule_for_day(db_path: str | Path, day_name: str) -> list[dict]:
    with get_connection(db_path) as conn:
        rows = conn.execute(
            """
            SELECT id, day, start_time, end_time, subject_name, branch_type, room
            FROM schedule_slots
            WHERE LOWER(day) = LOWER(?)
            ORDER BY start_time ASC, id ASC
            """,
            (day_name.strip(),),
        ).fetchall()
        return [dict(r) for r in rows]


def add_assignment(
    db_path: str | Path,
    subject_name: str,
    title: str,
    due_datetime: str,
    alert_minutes_before: int = 60,
) -> int:
    with get_connection(db_path) as conn:
        cur = conn.execute(
            """
            INSERT INTO assignments (subject_name, title, due_datetime, alert_minutes_before, is_done, alert_sent)
            VALUES (?, ?, ?, ?, 0, 0)
            """,
            (subject_name.strip(), title.strip(), due_datetime.strip(), int(alert_minutes_before)),
        )
        return int(cur.lastrowid)


def get_assignments(db_path: str | Path) -> list[dict]:
    with get_connection(db_path) as conn:
        rows = conn.execute(
            """
            SELECT id, subject_name, title, due_datetime, alert_minutes_before, is_done, alert_sent
            FROM assignments
            ORDER BY is_done ASC, due_datetime ASC
            """
        ).fetchall()
        return [dict(r) for r in rows]


def mark_assignment_done(db_path: str | Path, assignment_id: int, is_done: bool = True) -> None:
    with get_connection(db_path) as conn:
        conn.execute(
            "UPDATE assignments SET is_done = ? WHERE id = ?",
            (1 if is_done else 0, assignment_id),
        )


def mark_assignment_alert_sent(db_path: str | Path, assignment_id: int) -> None:
    with get_connection(db_path) as conn:
        conn.execute("UPDATE assignments SET alert_sent = 1 WHERE id = ?", (assignment_id,))


def log_study_session(
    db_path: str | Path, subject_name: str, minutes: int, chapter_title: str = ""
) -> int:
    now = datetime.now().isoformat(timespec="seconds")
    with get_connection(db_path) as conn:
        cur = conn.execute(
            """
            INSERT INTO study_sessions (subject_name, chapter_title, minutes, completed_at)
            VALUES (?, ?, ?, ?)
            """,
            (subject_name.strip(), chapter_title.strip(), int(minutes), now),
        )
        return int(cur.lastrowid)


def get_study_sessions(db_path: str | Path) -> list[dict]:
    with get_connection(db_path) as conn:
        rows = conn.execute(
            "SELECT id, subject_name, chapter_title, minutes, completed_at FROM study_sessions ORDER BY id DESC"
        ).fetchall()
        return [dict(r) for r in rows]


def delete_subject(db_path: str | Path, subject_id: int) -> None:
    with get_connection(db_path) as conn:
        subj_row = conn.execute(
            "SELECT name FROM subjects WHERE id = ?", (subject_id,)
        ).fetchone()
        if subj_row:
            conn.execute(
                "DELETE FROM schedule_slots WHERE LOWER(TRIM(subject_name)) = LOWER(TRIM(?))",
                (subj_row["name"],),
            )
            conn.execute(
                "DELETE FROM assignments WHERE LOWER(TRIM(subject_name)) = LOWER(TRIM(?))",
                (subj_row["name"],),
            )
        conn.execute("DELETE FROM subjects WHERE id = ?", (subject_id,))