from __future__ import annotations

from datetime import datetime, timedelta
import tkinter as tk
from pathlib import Path
from tkinter import messagebox, ttk

from database import (
    add_assignment,
    ensure_subject_and_branches,
    add_chapter,
    get_assignments,
    get_branches_for_subject,
    get_schedule_for_day,
    get_study_sessions,
    get_subjects,
    log_study_session,
    mark_assignment_alert_sent,
    mark_assignment_done,
)


class RemindersAndTimerFrame(ttk.Frame):
    """Daily class-archiving reminders, assignment alerts, and customizable study timer."""

    def __init__(self, master: tk.Misc, db_path: Path, on_data_changed: object = None) -> None:
        super().__init__(master, padding=10)
        self.master = master
        self.db_path = db_path
        self.on_data_changed = on_data_changed

        self.archive_time_var = tk.StringVar(value="18:00")
        self._last_archive_prompt_date: str = ""

        self.focus_min_var = tk.StringVar(value="25")
        self.break_min_var = tk.StringVar(value="5")
        self.timer_subject_var = tk.StringVar(value="")
        self.timer_chapter_var = tk.StringVar(value="")
        self.timer_display_var = tk.StringVar(value="25:00")
        self.timer_mode_var = tk.StringVar(value="Focus")

        self._remaining_seconds = 25 * 60
        self._timer_running = False
        self._timer_after_id: str | None = None

        self.pack(fill="both", expand=True)
        self._build_ui()
        self.refresh_all()
        self._schedule_tick()

    def _build_ui(self) -> None:
        top = ttk.Frame(self)
        top.pack(fill="both", expand=True)

        # Left column: Daily Archive Reminder + Assignments
        left = ttk.LabelFrame(top, text="Daily Class Archive & Assignment Alerts", padding=10)
        left.pack(side="left", fill="both", expand=True, padx=(0, 6))

        rem_bar = ttk.Frame(left)
        rem_bar.pack(fill="x", pady=(0, 8))
        ttk.Label(rem_bar, text="Daily Archive Time (HH:MM):").pack(side="left")
        ttk.Entry(rem_bar, textvariable=self.archive_time_var, width=7).pack(side="left", padx=(4, 8))
        ttk.Button(rem_bar, text="Archive Today's Classes Now", command=self.prompt_archive_today).pack(
            side="left"
        )

        # Add assignment form
        form = ttk.LabelFrame(left, text="New Assignment", padding=8)
        form.pack(fill="x", pady=(0, 8))

        self.assign_subj_var = tk.StringVar()
        self.assign_title_var = tk.StringVar()
        self.assign_due_var = tk.StringVar(value=(datetime.now() + timedelta(days=2)).strftime("%Y-%m-%d 18:00"))
        self.assign_alert_var = tk.StringVar(value="60")

        ttk.Label(form, text="Subject:").grid(row=0, column=0, sticky="w", pady=2)
        self.assign_subj_combo = ttk.Combobox(form, textvariable=self.assign_subj_var, width=22)
        self.assign_subj_combo.grid(row=0, column=1, sticky="ew", padx=4, pady=2)

        ttk.Label(form, text="Title:").grid(row=0, column=2, sticky="w", pady=2)
        ttk.Entry(form, textvariable=self.assign_title_var, width=24).grid(row=0, column=3, sticky="ew", padx=4, pady=2)

        ttk.Label(form, text="Due (YYYY-MM-DD HH:MM):").grid(row=1, column=0, sticky="w", pady=2)
        ttk.Entry(form, textvariable=self.assign_due_var, width=22).grid(row=1, column=1, sticky="ew", padx=4, pady=2)

        ttk.Label(form, text="Alert (min before):").grid(row=1, column=2, sticky="w", pady=2)
        ttk.Entry(form, textvariable=self.assign_alert_var, width=8).grid(row=1, column=3, sticky="w", padx=4, pady=2)

        ttk.Button(form, text="+ Add Assignment", command=self.on_add_assignment).grid(
            row=2, column=3, sticky="e", pady=(6, 0)
        )

        # Assignments list
        cols = ("subject", "title", "due", "alert", "status")
        self.assign_tree = ttk.Treeview(left, columns=cols, show="headings", height=9)
        headers = {
            "subject": "Subject",
            "title": "Assignment",
            "due": "Due Date",
            "alert": "Alert (m)",
            "status": "Status",
        }
        widths = {"subject": 130, "title": 180, "due": 125, "alert": 70, "status": 80}
        for c in cols:
            self.assign_tree.heading(c, text=headers[c])
            self.assign_tree.column(c, width=widths[c], anchor="w")
        self.assign_tree.pack(fill="both", expand=True)

        a_btns = ttk.Frame(left)
        a_btns.pack(fill="x", pady=(6, 0))
        ttk.Button(a_btns, text="Mark Done", command=self.on_mark_done).pack(side="left")

        # Right column: Customizable Study Timer + Session Log
        right = ttk.LabelFrame(top, text="Customizable Study Timer", padding=10)
        right.pack(side="left", fill="both", expand=True, padx=(6, 0))

        cfg = ttk.Frame(right)
        cfg.pack(fill="x")
        ttk.Label(cfg, text="Focus (min):").grid(row=0, column=0, sticky="w")
        ttk.Entry(cfg, textvariable=self.focus_min_var, width=6).grid(row=0, column=1, padx=(4, 12))
        ttk.Label(cfg, text="Break (min):").grid(row=0, column=2, sticky="w")
        ttk.Entry(cfg, textvariable=self.break_min_var, width=6).grid(row=0, column=3, padx=(4, 12))
        ttk.Button(cfg, text="Apply", command=self.apply_timer_settings).grid(row=0, column=4)

        tgt = ttk.Frame(right)
        tgt.pack(fill="x", pady=(8, 0))
        ttk.Label(tgt, text="Subject:").grid(row=0, column=0, sticky="w")
        self.timer_subj_combo = ttk.Combobox(tgt, textvariable=self.timer_subject_var, width=20)
        self.timer_subj_combo.grid(row=0, column=1, padx=(4, 8))
        ttk.Label(tgt, text="Chapter:").grid(row=0, column=2, sticky="w")
        ttk.Entry(tgt, textvariable=self.timer_chapter_var, width=20).grid(row=0, column=3, padx=4)

        ttk.Label(right, textvariable=self.timer_mode_var, font=("TkDefaultFont", 11, "bold")).pack(
            pady=(14, 0)
        )
        ttk.Label(right, textvariable=self.timer_display_var, font=("TkDefaultFont", 34, "bold")).pack(
            pady=(2, 10)
        )

        t_btns = ttk.Frame(right)
        t_btns.pack()
        ttk.Button(t_btns, text="Start", command=self.start_timer).pack(side="left", padx=4)
        ttk.Button(t_btns, text="Pause", command=self.pause_timer).pack(side="left", padx=4)
        ttk.Button(t_btns, text="Reset", command=self.reset_timer).pack(side="left", padx=4)

        ttk.Label(right, text="Recent Study Sessions:").pack(anchor="w", pady=(14, 4))
        self.sessions_listbox = tk.Listbox(right, height=7)
        self.sessions_listbox.pack(fill="both", expand=True)

    def refresh_all(self) -> None:
        subjects = [s["name"] for s in get_subjects(self.db_path)]
        self.assign_subj_combo["values"] = subjects
        self.timer_subj_combo["values"] = subjects
        if subjects and not self.assign_subj_var.get():
            self.assign_subj_var.set(subjects[0])
        if subjects and not self.timer_subject_var.get():
            self.timer_subject_var.set(subjects[0])

        self._refresh_assignments()
        self._refresh_sessions()

    def _refresh_assignments(self) -> None:
        self.assign_tree.delete(*self.assign_tree.get_children())
        for row in get_assignments(self.db_path):
            status = "Done" if row["is_done"] else "Pending"
            self.assign_tree.insert(
                "",
                "end",
                iid=str(row["id"]),
                values=(
                    row["subject_name"],
                    row["title"],
                    row["due_datetime"],
                    row["alert_minutes_before"],
                    status,
                ),
            )

    def _refresh_sessions(self) -> None:
        self.sessions_listbox.delete(0, "end")
        for s in get_study_sessions(self.db_path)[:15]:
            chap = f" - {s['chapter_title']}" if s["chapter_title"] else ""
            self.sessions_listbox.insert(
                "end", f"{s['completed_at'][:16]} | {s['subject_name']}{chap} ({s['minutes']}m)"
            )

    def on_add_assignment(self) -> None:
        subj = self.assign_subj_var.get().strip()
        title = self.assign_title_var.get().strip()
        due = self.assign_due_var.get().strip()
        if not subj or not title or not due:
            messagebox.showwarning("Missing Fields", "Enter Subject, Title, and Due Date.")
            return
        try:
            datetime.strptime(due, "%Y-%m-%d %H:%M")
            alert_m = int(self.assign_alert_var.get().strip() or "60")
        except ValueError:
            messagebox.showwarning("Invalid Format", "Use YYYY-MM-DD HH:MM for Due Date and numbers for Alert.")
            return

        add_assignment(self.db_path, subj, title, due, alert_m)
        self.assign_title_var.set("")
        self._refresh_assignments()

    def on_mark_done(self) -> None:
        sel = self.assign_tree.selection()
        if not sel:
            return
        mark_assignment_done(self.db_path, int(sel[0]), True)
        self._refresh_assignments()

    def prompt_archive_today(self) -> None:
        now = datetime.now()
        day_en = now.strftime("%A")
        slots = get_schedule_for_day(self.db_path, day_en)

        top_win = tk.Toplevel(self.master)
        top_win.title(f"Archive Today's Classes ({day_en})")
        top_win.transient(self.master)
        top_win.grab_set()

        frame = ttk.Frame(top_win, padding=12)
        frame.pack(fill="both", expand=True)

        ttk.Label(frame, text=f"Classes scheduled for {day_en}:", font=("TkDefaultFont", 10, "bold")).pack(
            anchor="w", pady=(0, 6)
        )

        entries_map: list[tuple[dict, ttk.Entry]] = []
        if not slots:
            ttk.Label(frame, text="No classes found for today in schedule.").pack(anchor="w", pady=4)
        else:
            for slot in slots:
                row_f = ttk.Frame(frame)
                row_f.pack(fill="x", pady=3)
                lbl = f"{slot['start_time']}-{slot['end_time']} | {slot['subject_name']} ({slot['branch_type']})"
                ttk.Label(row_f, text=lbl, width=38).pack(side="left")
                ent = ttk.Entry(row_f, width=28)
                ent.insert(0, f"Chapitre - {now.strftime('%Y-%m-%d')}")
                ent.pack(side="left", padx=(6, 0))
                entries_map.append((slot, ent))

        def save_archive() -> None:
            created = 0
            for slot, ent in entries_map:
                chap_title = ent.get().strip()
                if not chap_title:
                    continue
                subj_id = ensure_subject_and_branches(self.db_path, slot["subject_name"])
                branches = {b["branch_type"]: b["id"] for b in get_branches_for_subject(self.db_path, subj_id)}
                branch_id = branches.get(slot["branch_type"]) or next(iter(branches.values()))
                add_chapter(self.db_path, branch_id, chap_title)
                created += 1
            top_win.destroy()
            if callable(self.on_data_changed):
                self.on_data_changed()
            messagebox.showinfo("Archived", f"Created {created} chapter entry/entries.")

        btns = ttk.Frame(frame)
        btns.pack(fill="x", pady=(10, 0))
        ttk.Button(btns, text="Cancel", command=top_win.destroy).pack(side="right", padx=(6, 0))
        if entries_map:
            ttk.Button(btns, text="Archive Chapters", command=save_archive).pack(side="right")

    def apply_timer_settings(self) -> None:
        try:
            f_min = max(1, int(self.focus_min_var.get().strip()))
            b_min = max(1, int(self.break_min_var.get().strip()))
        except ValueError:
            messagebox.showwarning("Invalid Input", "Focus and Break must be positive integers.")
            return
        self.focus_min_var.set(str(f_min))
        self.break_min_var.set(str(b_min))
        self.reset_timer()

    def _format_seconds(self, secs: int) -> str:
        m, s = divmod(max(0, secs), 60)
        return f"{m:02d}:{s:02d}"

    def start_timer(self) -> None:
        self._timer_running = True

    def pause_timer(self) -> None:
        self._timer_running = False

    def reset_timer(self) -> None:
        self._timer_running = False
        mins = int(self.focus_min_var.get() or 25) if self.timer_mode_var.get() == "Focus" else int(
            self.break_min_var.get() or 5
        )
        self._remaining_seconds = mins * 60
        self.timer_display_var.set(self._format_seconds(self._remaining_seconds))

    def _check_alerts(self) -> None:
        now = datetime.now()
        today_str = now.strftime("%Y-%m-%d")
        hhmm = now.strftime("%H:%M")

        if hhmm == self.archive_time_var.get().strip() and self._last_archive_prompt_date != today_str:
            self._last_archive_prompt_date = today_str
            self.prompt_archive_today()

        for a in get_assignments(self.db_path):
            if a["is_done"] or a["alert_sent"]:
                continue
            try:
                due_dt = datetime.strptime(a["due_datetime"], "%Y-%m-%d %H:%M")
            except ValueError:
                continue
            alert_at = due_dt - timedelta(minutes=int(a["alert_minutes_before"]))
            if now >= alert_at:
                mark_assignment_alert_sent(self.db_path, int(a["id"]))
                self._refresh_assignments()
                messagebox.showwarning(
                    "Assignment Alert",
                    f"{a['subject_name']}: {a['title']}\nDue at {a['due_datetime']}",
                )

    def _schedule_tick(self) -> None:
        if self._timer_running:
            if self._remaining_seconds > 0:
                self._remaining_seconds -= 1
                self.timer_display_var.set(self._format_seconds(self._remaining_seconds))
            else:
                self._timer_running = False
                if self.timer_mode_var.get() == "Focus":
                    mins = int(self.focus_min_var.get() or 25)
                    log_study_session(
                        self.db_path,
                        self.timer_subject_var.get() or "General",
                        mins,
                        self.timer_chapter_var.get(),
                    )
                    self._refresh_sessions()
                    self.timer_mode_var.set("Break")
                    self._remaining_seconds = int(self.break_min_var.get() or 5) * 60
                    self.timer_display_var.set(self._format_seconds(self._remaining_seconds))
                    messagebox.showinfo("Focus Complete", "Focus session logged! Time for a break.")
                else:
                    self.timer_mode_var.set("Focus")
                    self._remaining_seconds = int(self.focus_min_var.get() or 25) * 60
                    self.timer_display_var.set(self._format_seconds(self._remaining_seconds))
                    messagebox.showinfo("Break Over", "Ready for another focus block.")

        if self._remaining_seconds % 15 == 0:
            self._check_alerts()

        self._timer_after_id = self.after(1000, self._schedule_tick)