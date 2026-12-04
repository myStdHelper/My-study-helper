from __future__ import annotations

import csv
import tkinter as tk
from dataclasses import asdict
from pathlib import Path
from tkinter import filedialog, messagebox, ttk

from csv_exporter import DEFAULT_COLUMNS, export_schedule_to_csv
from vision_parser import ScheduleEntry, TimetableVisionParser

DAYS_OF_WEEK = [
    "",
    "Monday",
    "Tuesday",
    "Wednesday",
    "Thursday",
    "Friday",
    "Saturday",
    "Sunday",
]
BRANCHES = ["", "Cours", "TD", "TP", "Lab", "Lecture", "Tutorial"]


class EntryEditorDialog(tk.Toplevel):
    """Modal dialog for adding or editing a single schedule entry."""

    def __init__(self, parent: tk.Misc, title: str, initial: ScheduleEntry | None = None) -> None:
        super().__init__(parent)
        self.title(title)
        self.resizable(False, False)
        self.transient(parent)
        self.grab_set()

        self.result: ScheduleEntry | None = None
        src = initial or ScheduleEntry()

        self.day_var = tk.StringVar(value=src.day)
        self.start_var = tk.StringVar(value=src.start_time)
        self.end_var = tk.StringVar(value=src.end_time)
        self.subject_var = tk.StringVar(value=src.subject)
        self.branch_var = tk.StringVar(value=src.branch)
        self.room_var = tk.StringVar(value=src.room)
        self.raw_var = tk.StringVar(value=src.raw_text)
        self.conf_var = tk.StringVar(value=str(src.confidence))

        self._build_form()
        self.wait_window(self)

    def _build_form(self) -> None:
        frame = ttk.Frame(self, padding=14)
        frame.grid(row=0, column=0, sticky="nsew")

        fields: list[tuple[str, tk.Widget]] = [
            ("Day:", ttk.Combobox(frame, textvariable=self.day_var, values=DAYS_OF_WEEK, width=26)),
            ("Start Time (HH:MM):", ttk.Entry(frame, textvariable=self.start_var, width=29)),
            ("End Time (HH:MM):", ttk.Entry(frame, textvariable=self.end_var, width=29)),
            ("Subject:", ttk.Entry(frame, textvariable=self.subject_var, width=29)),
            ("Branch:", ttk.Combobox(frame, textvariable=self.branch_var, values=BRANCHES, width=26)),
            ("Room:", ttk.Entry(frame, textvariable=self.room_var, width=29)),
            ("Raw OCR Text:", ttk.Entry(frame, textvariable=self.raw_var, width=29)),
        ]

        for idx, (label_text, widget) in enumerate(fields):
            ttk.Label(frame, text=label_text).grid(row=idx, column=0, sticky="w", pady=4, padx=(0, 10))
            widget.grid(row=idx, column=1, sticky="ew", pady=4)
            if idx == 3:
                widget.focus_set()

        btn_row = ttk.Frame(frame)
        btn_row.grid(row=len(fields), column=0, columnspan=2, sticky="e", pady=(12, 0))

        ttk.Button(btn_row, text="Cancel", command=self.destroy).pack(side="right", padx=(6, 0))
        ttk.Button(btn_row, text="Save", command=self._on_save).pack(side="right")

        self.bind("<Return>", lambda _e: self._on_save())
        self.bind("<Escape>", lambda _e: self.destroy())

    def _on_save(self) -> None:
        subject = self.subject_var.get().strip()
        raw = self.raw_var.get().strip()
        if not subject and not raw:
            messagebox.showwarning("Missing Info", "Please enter at least a Subject or Raw Text.", parent=self)
            return

        try:
            conf = float(self.conf_var.get().strip() or "1.0")
        except ValueError:
            conf = 1.0

        self.result = ScheduleEntry(
            day=self.day_var.get().strip(),
            start_time=self.start_var.get().strip(),
            end_time=self.end_var.get().strip(),
            subject=subject or raw,
            branch=self.branch_var.get().strip(),
            room=self.room_var.get().strip(),
            raw_text=raw or subject,
            confidence=conf,
        )
        self.destroy()


class ScheduleReviewApp(ttk.Frame):
    """Main Tkinter interface for reviewing OCR schedule rows, editing, and exporting CSV."""

    DISPLAY_COLS = ("day", "start_time", "end_time", "subject", "branch", "room", "confidence")
    HEADINGS = {
        "day": "Day",
        "start_time": "Start",
        "end_time": "End",
        "subject": "Subject",
        "branch": "Branch",
        "room": "Room",
        "confidence": "OCR Conf.",
    }

    def __init__(
        self,
        master: tk.Misc,
        base_dir: Path,
        initial_entries: list[ScheduleEntry] | None = None,
        parser: TimetableVisionParser | None = None,
        db_path: Path | None = None,
    ) -> None:
        super().__init__(master, padding=12)
        self.db_path = db_path
        self.master = master
        self.base_dir = base_dir
        self.parser = parser
        self.entries: list[ScheduleEntry] = list(initial_entries or [])

        self.pack(fill="both", expand=True)
        self._build_ui()
        self._refresh_table()

    def _build_ui(self) -> None:
        # Top action toolbar
        toolbar = ttk.Frame(self)
        toolbar.pack(fill="x", pady=(0, 8))

        ttk.Button(toolbar, text="Scan Image...", command=self.load_from_image).pack(side="left", padx=(0, 6))
        ttk.Button(toolbar, text="Import CSV...", command=self.load_from_csv).pack(side="left", padx=(0, 14))

        ttk.Button(toolbar, text="+ Add Class", command=self.add_entry).pack(side="left", padx=(0, 6))
        ttk.Button(toolbar, text="Edit Selected", command=self.edit_selected).pack(side="left", padx=(0, 6))
        ttk.Button(toolbar, text="Delete Selected", command=self.delete_selected).pack(side="left", padx=(0, 14))
        if self.db_path is not None:
            ttk.Button(toolbar, text="Save to Vault DB", command=self.save_to_db).pack(side="right", padx=(0, 6))

        ttk.Button(toolbar, text="Export CSV...", command=self.export_csv).pack(side="right")
        

        # Table + scrollbars
        table_frame = ttk.Frame(self)
        table_frame.pack(fill="both", expand=True)

        self.tree = ttk.Treeview(
            table_frame,
            columns=self.DISPLAY_COLS,
            show="headings",
            selectmode="extended",
            height=16,
        )

        col_widths = {
            "day": 110,
            "start_time": 80,
            "end_time": 80,
            "subject": 260,
            "branch": 95,
            "room": 110,
            "confidence": 90,
        }
        for col in self.DISPLAY_COLS:
            self.tree.heading(col, text=self.HEADINGS[col])
            anchor = "center" if col in {"start_time", "end_time", "branch", "confidence"} else "w"
            self.tree.column(col, width=col_widths[col], anchor=anchor)

        vsb = ttk.Scrollbar(table_frame, orient="vertical", command=self.tree.yview)
        hsb = ttk.Scrollbar(table_frame, orient="horizontal", command=self.tree.xview)
        self.tree.configure(yscrollcommand=vsb.set, xscrollcommand=hsb.set)

        self.tree.grid(row=0, column=0, sticky="nsew")
        vsb.grid(row=0, column=1, sticky="ns")
        hsb.grid(row=1, column=0, sticky="ew")
        table_frame.columnconfigure(0, weight=1)
        table_frame.rowconfigure(0, weight=1)

        self.tree.bind("<Double-1>", lambda _e: self.edit_selected())

        # Bottom status bar
        status_bar = ttk.Frame(self)
        status_bar.pack(fill="x", pady=(8, 0))
        self.status_var = tk.StringVar(value="Ready.")
        ttk.Label(status_bar, textvariable=self.status_var).pack(side="left")
        ttk.Label(status_bar, text="Double-click a row to edit").pack(side="right")

    def _refresh_table(self) -> None:
        for row_id in self.tree.get_children():
            self.tree.delete(row_id)

        for idx, item in enumerate(self.entries):
            values = (
                item.day,
                item.start_time,
                item.end_time,
                item.subject,
                item.branch,
                item.room,
                f"{item.confidence:.2f}",
            )
            self.tree.insert("", "end", iid=str(idx), values=values)

        self.status_var.set(f"Total schedule rows: {len(self.entries)}")

    def _get_selected_indices(self) -> list[int]:
        return sorted(int(iid) for iid in self.tree.selection())

    def add_entry(self) -> None:
        dialog = EntryEditorDialog(self.master, "Add Class")
        if dialog.result is not None:
            self.entries.append(dialog.result)
            self._refresh_table()
            self.status_var.set("Added new class row.")

    def edit_selected(self) -> None:
        indices = self._get_selected_indices()
        if not indices:
            messagebox.showinfo("No Selection", "Select a row to edit.")
            return

        idx = indices[0]
        dialog = EntryEditorDialog(self.master, "Edit Class", initial=self.entries[idx])
        if dialog.result is not None:
            self.entries[idx] = dialog.result
            self._refresh_table()
            self.status_var.set(f"Updated row {idx + 1}.")

    def delete_selected(self) -> None:
        indices = self._get_selected_indices()
        if not indices:
            messagebox.showinfo("No Selection", "Select one or more rows to delete.")
            return

        if not messagebox.askyesno("Confirm Delete", f"Delete {len(indices)} selected row(s)?"):
            return

        for idx in reversed(indices):
            del self.entries[idx]
        self._refresh_table()
        self.status_var.set(f"Deleted {len(indices)} row(s).")

    def load_from_image(self) -> None:
        file_path = filedialog.askopenfilename(
            parent=self.master,
            title="Select Timetable Image",
            initialdir=str(self.base_dir / "data"),
            filetypes=[("Image files", "*.png *.jpg *.jpeg *.webp *.bmp"), ("All files", "*.*")],
        )
        if not file_path:
            return

        if self.parser is None:
            self.status_var.set("Initializing EasyOCR model (first run may take a moment)...")
            self.master.update_idletasks()
            self.parser = TimetableVisionParser(languages=["en", "fr"], gpu=False)

        try:
            self.status_var.set(f"Scanning {Path(file_path).name}...")
            self.master.update_idletasks()
            parsed = self.parser.parse_image(file_path)
            self.entries = parsed
            self._refresh_table()
            self.status_var.set(f"Loaded {len(parsed)} extracted rows from {Path(file_path).name}.")
        except Exception as exc:
            messagebox.showerror("OCR Error", f"Failed to parse image:\n{exc}")
            self.status_var.set("Image scan failed.")

    def load_from_csv(self) -> None:
        file_path = filedialog.askopenfilename(
            parent=self.master,
            title="Import Schedule CSV",
            initialdir=str(self.base_dir / "exports"),
            filetypes=[("CSV files", "*.csv"), ("All files", "*.*")],
        )
        if not file_path:
            return

        try:
            loaded: list[ScheduleEntry] = []
            with open(file_path, mode="r", newline="", encoding="utf-8-sig") as f:
                reader = csv.DictReader(f)
                for row in reader:
                    try:
                        conf = float(row.get("confidence") or 1.0)
                    except ValueError:
                        conf = 1.0
                    loaded.append(
                        ScheduleEntry(
                            day=(row.get("day") or "").strip(),
                            start_time=(row.get("start_time") or "").strip(),
                            end_time=(row.get("end_time") or "").strip(),
                            subject=(row.get("subject") or "").strip(),
                            branch=(row.get("branch") or "").strip(),
                            room=(row.get("room") or "").strip(),
                            raw_text=(row.get("raw_text") or row.get("subject") or "").strip(),
                            confidence=conf,
                        )
                    )
            self.entries = loaded
            self._refresh_table()
            self.status_var.set(f"Imported {len(loaded)} rows from {Path(file_path).name}.")
        except Exception as exc:
            messagebox.showerror("Import Error", f"Could not import CSV:\n{exc}")

    def export_csv(self) -> None:
        if not self.entries:
            messagebox.showwarning("Empty Schedule", "There are no rows to export.")
            return

        default_file = self.base_dir / "exports" / "schedule_reviewed.csv"
        file_path = filedialog.asksaveasfilename(
            parent=self.master,
            title="Export Schedule to CSV",
            initialdir=str(default_file.parent),
            initialfile=default_file.name,
            defaultextension=".csv",
            filetypes=[("CSV files", "*.csv"), ("All files", "*.*")],
        )
        if not file_path:
            return

        rows = [asdict(entry) for entry in self.entries]
        saved = export_schedule_to_csv(rows, file_path, columns=DEFAULT_COLUMNS)
        self.status_var.set(f"Exported {len(rows)} rows -> {saved.name}")
        messagebox.showinfo("Export Complete", f"Schedule saved to:\n{saved}")
    def save_to_db(self) -> None:
        if self.db_path is None:
            return
        from database import sync_schedule_to_db
        rows = [asdict(entry) for entry in self.entries]
        sync_schedule_to_db(self.db_path, rows)
        self.status_var.set(f"Synced {len(rows)} schedule rows & subjects to database.")
        messagebox.showinfo("Saved", "Schedule, subjects, and branches saved to SQLite.")