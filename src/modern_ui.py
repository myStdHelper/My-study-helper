from __future__ import annotations

import csv
import json
import os
import shutil
from dataclasses import asdict
from datetime import datetime, timedelta
from pathlib import Path
from tkinter import filedialog, messagebox, simpledialog
import customtkinter as ctk
from PIL import Image

try:
    import winsound
except ImportError:
    winsound = None  # type: ignore[assignment]

from csv_exporter import DEFAULT_COLUMNS, export_schedule_to_csv
from database import (
    add_assignment,
    add_attachment,
    add_chapter,
    delete_chapter,
    delete_subject,
    ensure_branch_id,
    ensure_subject_and_branches,
    get_assignments,
    get_attachments_for_chapter,
    get_branches_for_subject,
    get_chapter,
    get_chapters_for_branch,
    get_schedule_for_day,
    get_study_sessions,
    get_subjects,
    log_study_session,
    mark_assignment_alert_sent,
    mark_assignment_done,
    save_chapter_notes,
    sync_schedule_to_db,
)
from media_manager import copy_image_to_chapter
from vision_parser import ScheduleEntry, TimetableVisionParser

DAYS = ["Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday"]
BRANCHES = ["Cours", "TD", "TP", "Lab", "Lecture", "Tutorial"]

# 2026 PC Palette (Light, Dark)
PALETTE = {
    "bg": ("#F4F6FA", "#0B0F17"),
    "sidebar": ("#FFFFFF", "#101622"),
    "card": ("#FFFFFF", "#131A26"),
    "card_alt": ("#F8FAFC", "#182130"),
    "row": ("#F1F5F9", "#1A2332"),
    "row_hover": ("#E2E8F0", "#222E42"),
    "border": ("#E2E8F0", "#243044"),
    "accent": ("#4F46E5", "#6366F1"),
    "accent_hover": ("#4338CA", "#4F46E5"),
    "accent_soft": ("#EEF2FF", "#1E2240"),
    "text": ("#0F172A", "#F1F5F9"),
    "muted": ("#64748B", "#94A3B8"),
    "success": ("#059669", "#10B981"),
    "success_hover": ("#047857", "#059669"),
    "danger": ("#DC2626", "#EF4444"),
    "danger_hover": ("#B91C1C", "#DC2626"),
    "warning": ("#D97706", "#F59E0B"),
}


class EntryModal(ctk.CTkToplevel):
    def __init__(self, master: ctk.CTk, title: str, initial: ScheduleEntry | None = None) -> None:
        super().__init__(master)
        self.configure(fg_color=PALETTE["card"])
        self.title(title)
        self.geometry("430x450")
        self.resizable(False, False)
        self.transient(master)
        self.grab_set()

        self.result: ScheduleEntry | None = None
        src = initial or ScheduleEntry()

        pad = {"padx": 18, "pady": 6}

        ctk.CTkLabel(
            self, text="Day", text_color=PALETTE["muted"], font=ctk.CTkFont(size=12, weight="bold")
        ).pack(anchor="w", padx=18, pady=(14, 2))
        self.day_box = ctk.CTkComboBox(
            self,
            values=[""] + DAYS,
            width=394,
            height=34,
            fg_color=PALETTE["row"],
            border_color=PALETTE["border"],
            text_color=PALETTE["text"],
        )
        self.day_box.set(src.day)
        self.day_box.pack(**pad)

        row_t = ctk.CTkFrame(self, fg_color="transparent")
        row_t.pack(fill="x", padx=18, pady=6)
        self.start_entry = ctk.CTkEntry(
            row_t,
            placeholder_text="Start (08:30)",
            width=191,
            height=34,
            fg_color=PALETTE["row"],
            border_color=PALETTE["border"],
        )
        self.start_entry.insert(0, src.start_time)
        self.start_entry.pack(side="left", padx=(0, 8))
        self.end_entry = ctk.CTkEntry(
            row_t,
            placeholder_text="End (10:00)",
            width=191,
            height=34,
            fg_color=PALETTE["row"],
            border_color=PALETTE["border"],
        )
        self.end_entry.insert(0, src.end_time)
        self.end_entry.pack(side="left")

        ctk.CTkLabel(
            self, text="Subject (Matière)", text_color=PALETTE["muted"], font=ctk.CTkFont(size=12, weight="bold")
        ).pack(anchor="w", padx=18, pady=(6, 2))
        self.subj_entry = ctk.CTkEntry(
            self,
            width=394,
            height=34,
            placeholder_text="e.g. Algorithmique",
            fg_color=PALETTE["row"],
            border_color=PALETTE["border"],
        )
        self.subj_entry.insert(0, src.subject)
        self.subj_entry.pack(**pad)

        row_b = ctk.CTkFrame(self, fg_color="transparent")
        row_b.pack(fill="x", padx=18, pady=6)
        self.branch_box = ctk.CTkComboBox(
            row_b,
            values=[""] + BRANCHES,
            width=191,
            height=34,
            fg_color=PALETTE["row"],
            border_color=PALETTE["border"],
            text_color=PALETTE["text"],
        )
        self.branch_box.set(src.branch)
        self.branch_box.pack(side="left", padx=(0, 8))
        self.room_entry = ctk.CTkEntry(
            row_b,
            placeholder_text="Room (Salle B12)",
            width=191,
            height=34,
            fg_color=PALETTE["row"],
            border_color=PALETTE["border"],
        )
        self.room_entry.insert(0, src.room)
        self.room_entry.pack(side="left")

        ctk.CTkLabel(
            self, text="Raw OCR Text", text_color=PALETTE["muted"], font=ctk.CTkFont(size=12, weight="bold")
        ).pack(anchor="w", padx=18, pady=(6, 2))
        self.raw_entry = ctk.CTkEntry(
            self,
            width=394,
            height=34,
            fg_color=PALETTE["row"],
            border_color=PALETTE["border"],
        )
        self.raw_entry.insert(0, src.raw_text)
        self.raw_entry.pack(**pad)

        btns = ctk.CTkFrame(self, fg_color="transparent")
        btns.pack(fill="x", padx=18, pady=(16, 10))
        ctk.CTkButton(
            btns,
            text="Cancel",
            fg_color=PALETTE["row"],
            hover_color=PALETTE["row_hover"],
            text_color=PALETTE["text"],
            command=self.destroy,
            width=110,
            height=36,
            corner_radius=8,
        ).pack(side="right", padx=(8, 0))
        ctk.CTkButton(
            btns,
            text="Save Slot",
            fg_color=PALETTE["accent"],
            hover_color=PALETTE["accent_hover"],
            command=self._save,
            width=130,
            height=36,
            corner_radius=8,
        ).pack(side="right")

        self.wait_window(self)

    def _save(self) -> None:
        subj = self.subj_entry.get().strip()
        raw = self.raw_entry.get().strip()
        if not subj and not raw:
            messagebox.showwarning("Missing Info", "Enter at least a Subject or Raw Text.", parent=self)
            return
        self.result = ScheduleEntry(
            day=self.day_box.get().strip(),
            start_time=self.start_entry.get().strip(),
            end_time=self.end_entry.get().strip(),
            subject=subj or raw,
            branch=self.branch_box.get().strip(),
            room=self.room_entry.get().strip(),
            raw_text=raw or subj,
            confidence=1.0,
        )
        self.destroy()


class ModernStudyApp(ctk.CTk):
    def __init__(
        self,
        base_dir: Path,
        db_path: Path,
        initial_entries: list[ScheduleEntry] | None = None,
        parser: TimetableVisionParser | None = None,
    ) -> None:
        super().__init__()
        ctk.set_appearance_mode("dark")
        ctk.set_default_color_theme("blue")
        self.configure(fg_color=PALETTE["bg"])

        self.title("Study Manager")
        self.geometry("1280x780")
        self.minsize(1020, 640)

        self.base_dir = base_dir
        self.db_path = db_path
        self.api_config_path = self.base_dir / "data" / "gemini_config.json"
        self._load_saved_api_key()
        self.parser = parser
        self.entries: list[ScheduleEntry] = list(initial_entries or [])
        self.selected_row_idx: int | None = None
        self.day_filter: str = "All"
        self.row_widgets: list[ctk.CTkFrame] = []
        self.filter_buttons: dict[str, ctk.CTkButton] = {}

        # Timer & reminder state
        self.focus_min = 25
        self.break_min = 5
        self.remaining_sec = 25 * 60
        self.timer_running = False
        self.timer_mode = "Focus"
        self.timer_sound_choice = "Asterisk"
        self.custom_sound_path: str = ""
        self._last_archive_date = ""
        self._after_id: str | None = None

        # Vault state
        self.current_chapter_id: int | None = None
        self._attachments: list[dict] = []
        self._preview_img: ctk.CTkImage | None = None

        self._build_shell()
        self._show_page("schedule")
        self._render_schedule_rows()
        self._refresh_vault_subjects()
        self._refresh_reminders_and_sessions()
        self.protocol("WM_DELETE_WINDOW", self._on_close)
        self._tick()

    def _load_saved_api_key(self) -> str:
        env_key = os.environ.get("GEMINI_API_KEY", "").strip()
        if env_key:
            return env_key
        if self.api_config_path.exists():
            try:
                data = json.loads(self.api_config_path.read_text(encoding="utf-8"))
                saved = str(data.get("gemini_api_key") or "").strip()
                if saved:
                    os.environ["GEMINI_API_KEY"] = saved
                    return saved
            except Exception:
                pass
        return ""

    def _save_api_key(self, key: str) -> None:
        cleaned = key.strip()
        os.environ["GEMINI_API_KEY"] = cleaned
        try:
            self.api_config_path.parent.mkdir(parents=True, exist_ok=True)
            self.api_config_path.write_text(
                json.dumps({"gemini_api_key": cleaned}, indent=2),
                encoding="utf-8",
            )
        except Exception:
            pass

    def _prompt_and_save_api_key(self) -> str:
        current = self._load_saved_api_key()
        entered = simpledialog.askstring(
            "Gemini API Key",
            "Enter your Gemini API key (saved locally so you won't be asked again):",
            initialvalue=current,
            show="*",
            parent=self,
        )
        if not entered or not entered.strip():
            return ""
        cleaned = entered.strip()
        self._save_api_key(cleaned)
        self.parser = TimetableVisionParser(api_key=cleaned)
        return cleaned

    def _on_close(self) -> None:
        if self._after_id is not None:
            try:
                self.after_cancel(self._after_id)
            except Exception:
                pass
        self.destroy()

    def _build_shell(self) -> None:
        self.grid_columnconfigure(1, weight=1)
        self.grid_rowconfigure(0, weight=1)

        sidebar = ctk.CTkFrame(
            self,
            width=236,
            corner_radius=0,
            fg_color=PALETTE["sidebar"],
            border_width=1,
            border_color=PALETTE["border"],
        )
        sidebar.grid(row=0, column=0, sticky="nsew")
        sidebar.grid_rowconfigure(5, weight=1)

        brand = ctk.CTkFrame(sidebar, fg_color="transparent")
        brand.grid(row=0, column=0, padx=18, pady=(24, 16), sticky="w")
        ctk.CTkLabel(
            brand,
            text="Study Manager",
            font=ctk.CTkFont(size=20, weight="bold"),
            text_color=PALETTE["text"],
        ).pack(anchor="w")
        ctk.CTkLabel(
            brand,
            text="Workspace • Cours/TD/TP",
            font=ctk.CTkFont(size=12),
            text_color=PALETTE["muted"],
        ).pack(anchor="w", pady=(2, 0))

        self.nav_buttons: dict[str, ctk.CTkButton] = {}
        for idx, (key, label) in enumerate(
            [
                ("schedule", "Timetable & OCR"),
                ("vault", "Subjects & Notes"),
                ("tools", "Reminders & Timer"),
            ],
            start=2,
        ):
            btn = ctk.CTkButton(
                sidebar,
                text=f"  {label}",
                anchor="w",
                height=42,
                corner_radius=10,
                font=ctk.CTkFont(size=13, weight="bold"),
                text_color=PALETTE["text"],
                command=lambda k=key: self._show_page(k),
            )
            btn.grid(row=idx, column=0, padx=14, pady=4, sticky="ew")
            self.nav_buttons[key] = btn

        bottom_rail = ctk.CTkFrame(
            sidebar,
            fg_color=PALETTE["card_alt"],
            corner_radius=12,
            border_width=1,
            border_color=PALETTE["border"],
        )
        bottom_rail.grid(row=6, column=0, padx=14, pady=16, sticky="ew")

        self.rail_timer_lbl = ctk.CTkLabel(
            bottom_rail,
            text="Focus  25:00",
            font=ctk.CTkFont(size=14, weight="bold"),
            text_color=PALETTE["accent"],
        )
        self.rail_timer_lbl.pack(anchor="w", padx=12, pady=(10, 6))

        self.theme_switch = ctk.CTkSwitch(
            bottom_rail,
            text="Dark Mode",
            text_color=PALETTE["muted"],
            progress_color=PALETTE["accent"],
            command=self._toggle_theme,
        )
        self.theme_switch.select()
        self.theme_switch.pack(anchor="w", padx=12, pady=(0, 8))

        ctk.CTkButton(
            bottom_rail,
            text="API Key",
            height=28,
            corner_radius=8,
            fg_color=PALETTE["row"],
            hover_color=PALETTE["row_hover"],
            text_color=PALETTE["text"],
            command=self._prompt_and_save_api_key,
        ).pack(fill="x", padx=12, pady=(0, 12))

        self.content_area = ctk.CTkFrame(self, fg_color="transparent")
        self.content_area.grid(row=0, column=1, sticky="nsew", padx=20, pady=20)
        self.content_area.grid_rowconfigure(0, weight=1)
        self.content_area.grid_columnconfigure(0, weight=1)

        self.pages: dict[str, ctk.CTkFrame] = {
            "schedule": self._build_schedule_page(self.content_area),
            "vault": self._build_vault_page(self.content_area),
            "tools": self._build_tools_page(self.content_area),
        }
        for page in self.pages.values():
            page.grid(row=0, column=0, sticky="nsew")

    def _toggle_theme(self) -> None:
        ctk.set_appearance_mode("dark" if self.theme_switch.get() else "light")

    def _show_page(self, key: str) -> None:
        for k, page in self.pages.items():
            if k == key:
                page.tkraise()
        for k, btn in self.nav_buttons.items():
            active = k == key
            btn.configure(
                fg_color=PALETTE["accent_soft"] if active else "transparent",
                hover_color=PALETTE["row_hover"],
                text_color=PALETTE["accent"] if active else PALETTE["text"],
            )
        if key == "vault":
            self._refresh_vault_subjects()
        elif key == "tools":
            self._refresh_reminders_and_sessions()

    # ---------------- SCHEDULE & OCR PAGE ----------------

    def _build_schedule_page(self, parent: ctk.CTkFrame) -> ctk.CTkFrame:
        page = ctk.CTkFrame(parent, fg_color="transparent")
        page.grid_rowconfigure(2, weight=1)
        page.grid_columnconfigure(0, weight=1)

        top_card = ctk.CTkFrame(
            page,
            corner_radius=14,
            fg_color=PALETTE["card"],
            border_width=1,
            border_color=PALETTE["border"],
        )
        top_card.grid(row=0, column=0, sticky="ew", pady=(0, 12))

        title_box = ctk.CTkFrame(top_card, fg_color="transparent")
        title_box.pack(side="left", padx=18, pady=14)
        ctk.CTkLabel(
            title_box,
            text="Timetable Extractor & Editor",
            font=ctk.CTkFont(size=18, weight="bold"),
            text_color=PALETTE["text"],
        ).pack(anchor="w")
        ctk.CTkLabel(
            title_box,
            text="Scan a photo with Gemini, refine slots manually, sync to vault, or export CSV",
            font=ctk.CTkFont(size=12),
            text_color=PALETTE["muted"],
        ).pack(anchor="w")

        ctk.CTkButton(
            top_card,
            text="Export CSV",
            fg_color=PALETTE["row"],
            hover_color=PALETTE["row_hover"],
            text_color=PALETTE["text"],
            command=self._export_csv,
            width=105,
            height=36,
            corner_radius=9,
        ).pack(side="right", padx=(6, 18), pady=14)
        ctk.CTkButton(
            top_card,
            text="Sync to DB",
            fg_color=PALETTE["success"],
            hover_color=PALETTE["success_hover"],
            command=self._sync_schedule_db,
            width=105,
            height=36,
            corner_radius=9,
        ).pack(side="right", padx=6, pady=14)
        ctk.CTkButton(
            top_card,
            text="Import CSV",
            fg_color=PALETTE["row"],
            hover_color=PALETTE["row_hover"],
            text_color=PALETTE["text"],
            command=self._import_csv,
            width=105,
            height=36,
            corner_radius=9,
        ).pack(side="right", padx=6, pady=14)
        ctk.CTkButton(
            top_card,
            text="Scan Photo",
            fg_color=PALETTE["accent"],
            hover_color=PALETTE["accent_hover"],
            command=self._scan_image,
            width=110,
            height=36,
            corner_radius=9,
        ).pack(side="right", padx=6, pady=14)

        ctrl_bar = ctk.CTkFrame(page, fg_color="transparent")
        ctrl_bar.grid(row=1, column=0, sticky="ew", pady=(0, 10))

        ctk.CTkButton(
            ctrl_bar,
            text="+ Add Class",
            fg_color=PALETTE["accent"],
            hover_color=PALETTE["accent_hover"],
            command=self._add_entry,
            width=110,
            height=32,
            corner_radius=8,
        ).pack(side="left", padx=(0, 8))
        ctk.CTkButton(
            ctrl_bar,
            text="Edit",
            fg_color=PALETTE["row"],
            hover_color=PALETTE["row_hover"],
            text_color=PALETTE["text"],
            command=self._edit_entry,
            width=80,
            height=32,
            corner_radius=8,
        ).pack(side="left", padx=(0, 8))
        ctk.CTkButton(
            ctrl_bar,
            text="Delete",
            fg_color=PALETTE["danger"],
            hover_color=PALETTE["danger_hover"],
            command=self._delete_entry,
            width=85,
            height=32,
            corner_radius=8,
        ).pack(side="left", padx=(0, 14))

        for f_name in ["All"] + DAYS:
            b = ctk.CTkButton(
                ctrl_bar,
                text=f_name[:3] if f_name != "All" else "All",
                width=46,
                height=28,
                corner_radius=14,
                font=ctk.CTkFont(size=11, weight="bold"),
                command=lambda d=f_name: self._set_day_filter(d),
            )
            b.pack(side="left", padx=2)
            self.filter_buttons[f_name] = b
        self._update_filter_pills()

        self.sched_status_lbl = ctk.CTkLabel(ctrl_bar, text="0 slots", text_color=PALETTE["muted"])
        self.sched_status_lbl.pack(side="right", padx=6)

        table_card = ctk.CTkFrame(
            page,
            corner_radius=14,
            fg_color=PALETTE["card"],
            border_width=1,
            border_color=PALETTE["border"],
        )
        table_card.grid(row=2, column=0, sticky="nsew")
        table_card.grid_rowconfigure(1, weight=1)
        table_card.grid_columnconfigure(0, weight=1)

        header_row = ctk.CTkFrame(table_card, fg_color=PALETTE["row"], corner_radius=10)
        header_row.grid(row=0, column=0, sticky="ew", padx=12, pady=(12, 6))
        for title, w in [
            ("Day", 115),
            ("Time", 140),
            ("Subject", 290),
            ("Branch", 95),
            ("Room", 185),
        ]:
            ctk.CTkLabel(
                header_row,
                text=title,
                width=w,
                anchor="w",
                text_color=PALETTE["muted"],
                font=ctk.CTkFont(size=12, weight="bold"),
            ).pack(side="left", padx=8, pady=7)

        self.rows_scroll = ctk.CTkScrollableFrame(table_card, fg_color="transparent")
        self.rows_scroll.grid(row=1, column=0, sticky="nsew", padx=12, pady=(0, 12))
        self.rows_scroll.grid_columnconfigure(0, weight=1)

        return page

    def _set_day_filter(self, day_name: str) -> None:
        self.day_filter = day_name
        self._update_filter_pills()
        self._render_schedule_rows()

    def _update_filter_pills(self) -> None:
        for name, btn in self.filter_buttons.items():
            active = name == self.day_filter
            btn.configure(
                fg_color=PALETTE["accent"] if active else PALETTE["row"],
                hover_color=PALETTE["accent_hover"] if active else PALETTE["row_hover"],
                text_color="#FFFFFF" if active else PALETTE["text"],
            )

    @staticmethod
    def _norm_time(raw: str) -> str:
        val = (raw or "").strip().lower().replace("h", ":")
        parts = val.split(":")
        if len(parts) == 2 and parts[0].isdigit() and parts[1].isdigit():
            return f"{int(parts[0]):02d}:{int(parts[1]):02d}"
        return val or "99:99"

    def _get_sorted_visible_entries(self) -> list[tuple[int, ScheduleEntry]]:
        visible = [
            (i, item)
            for i, item in enumerate(self.entries)
            if self.day_filter == "All" or item.day.lower() == self.day_filter.lower()
        ]
        visible.sort(
            key=lambda pair: (
                DAYS.index(pair[1].day) if pair[1].day in DAYS else 99,
                self._norm_time(pair[1].start_time),
                self._norm_time(pair[1].end_time),
                pair[0],
            )
        )
        return visible

    def _render_schedule_rows(self) -> None:
        for w in self.row_widgets:
            w.destroy()
        self.row_widgets.clear()
        self.selected_row_idx = None

        visible = self._get_sorted_visible_entries()

        for visible_count, (real_idx, item) in enumerate(visible):
            card = ctk.CTkFrame(
                self.rows_scroll,
                corner_radius=10,
                fg_color=PALETTE["row"],
                border_width=1,
                border_color=PALETTE["border"],
            )
            card.grid(row=visible_count, column=0, sticky="ew", pady=3)

            time_str = f"{item.start_time} - {item.end_time}".strip(" -")
            vals = [
                (item.day or "-", 115, PALETTE["text"]),
                (time_str or "-", 140, PALETTE["accent"]),
                (item.subject or "-", 290, PALETTE["text"]),
                (item.branch or "-", 95, PALETTE["success"] if item.branch else PALETTE["muted"]),
                (item.room or "-", 185, PALETTE["muted"]),
            ]
            for text, w, color in vals:
                lbl = ctk.CTkLabel(
                    card,
                    text=text,
                    width=w,
                    anchor="w",
                    text_color=color,
                    font=ctk.CTkFont(weight="bold" if w in (140, 95) else "normal"),
                )
                lbl.pack(side="left", padx=8, pady=9)
                lbl.bind("<Button-1>", lambda _e, i=real_idx: self._select_row(i))
                lbl.bind("<Double-Button-1>", lambda _e, i=real_idx: self._edit_row_at(i))

            card.bind("<Button-1>", lambda _e, i=real_idx: self._select_row(i))
            card.bind("<Double-Button-1>", lambda _e, i=real_idx: self._edit_row_at(i))
            self.row_widgets.append(card)

        suffix = f" ({self.day_filter})" if self.day_filter != "All" else ""
        self.sched_status_lbl.configure(text=f"{len(visible)} of {len(self.entries)} slots{suffix}")

    def _select_row(self, idx: int) -> None:
        self.selected_row_idx = idx
        visible = self._get_sorted_visible_entries()
        for v_pos, w in enumerate(self.row_widgets):
            matched = v_pos < len(visible) and visible[v_pos][0] == idx
            w.configure(border_color=PALETTE["accent"] if matched else PALETTE["border"])

    def _add_entry(self) -> None:
        dlg = EntryModal(self, "Add Class")
        if dlg.result:
            self.entries.append(dlg.result)
            self._render_schedule_rows()

    def _edit_row_at(self, idx: int) -> None:
        if 0 <= idx < len(self.entries):
            dlg = EntryModal(self, "Edit Class", initial=self.entries[idx])
            if dlg.result:
                self.entries[idx] = dlg.result
                self._render_schedule_rows()

    def _edit_entry(self) -> None:
        if self.selected_row_idx is None:
            messagebox.showinfo("Select Row", "Click a row first.")
            return
        self._edit_row_at(self.selected_row_idx)

    def _delete_entry(self) -> None:
        if self.selected_row_idx is None:
            messagebox.showinfo("Select Row", "Click a row first.")
            return
        del self.entries[self.selected_row_idx]
        self._render_schedule_rows()

    def _scan_image(self) -> None:
        path = filedialog.askopenfilename(
            parent=self,
            initialdir=str(self.base_dir / "data"),
            filetypes=[("Images", "*.png *.jpg *.jpeg *.webp *.bmp"), ("All files", "*.*")],
        )
        if not path:
            return
        if self.parser is None:
            api_key = self._load_saved_api_key()
            if not api_key:
                api_key = self._prompt_and_save_api_key()
                if not api_key:
                    return
            self.parser = TimetableVisionParser(api_key=api_key)

        self.sched_status_lbl.configure(text="Analyzing with Gemini...")
        self.update_idletasks()
        try:
            self.entries = self.parser.parse_image(path)
            self._render_schedule_rows()
        except Exception as exc:
            self._render_schedule_rows()
            messagebox.showerror("Gemini Error", f"Failed to parse image:\n{exc}")

    def _import_csv(self) -> None:
        path = filedialog.askopenfilename(
            parent=self,
            initialdir=str(self.base_dir / "exports"),
            filetypes=[("CSV files", "*.csv"), ("All files", "*.*")],
        )
        if not path:
            return
        try:
            loaded: list[ScheduleEntry] = []
            with open(path, mode="r", newline="", encoding="utf-8-sig") as f:
                for row in csv.DictReader(f):
                    try:
                        conf = float(row.get("confidence") or 1.0)
                    except ValueError:
                        conf = 1.0
                    subj = (row.get("subject") or "").strip()
                    raw = (row.get("raw_text") or subj).strip()
                    loaded.append(
                        ScheduleEntry(
                            day=(row.get("day") or "").strip(),
                            start_time=(row.get("start_time") or "").strip(),
                            end_time=(row.get("end_time") or "").strip(),
                            subject=subj or raw,
                            branch=(row.get("branch") or "").strip(),
                            room=(row.get("room") or "").strip(),
                            raw_text=raw,
                            confidence=conf,
                        )
                    )
            self.entries = loaded
            self._render_schedule_rows()
        except Exception as exc:
            messagebox.showerror("Import Error", f"Failed to import CSV:\n{exc}")

    def _sync_schedule_db(self) -> None:
        sync_schedule_to_db(self.db_path, [asdict(e) for e in self.entries])
        self._refresh_vault_subjects()
        messagebox.showinfo("Synced", "Schedule, subjects, and Cours/TD/TP branches saved.")

    def _export_csv(self) -> None:
        if not self.entries:
            messagebox.showwarning("Empty", "No rows to export.")
            return
        out = filedialog.asksaveasfilename(
            parent=self,
            initialdir=str(self.base_dir / "exports"),
            initialfile="schedule.csv",
            defaultextension=".csv",
            filetypes=[("CSV files", "*.csv")],
        )
        if out:
            export_schedule_to_csv([asdict(e) for e in self.entries], out, columns=DEFAULT_COLUMNS)
            messagebox.showinfo("Exported", f"Saved CSV to {out}")

    # ---------------- SUBJECTS & NOTES VAULT PAGE ----------------

    def _build_vault_page(self, parent: ctk.CTkFrame) -> ctk.CTkFrame:
        page = ctk.CTkFrame(parent, fg_color="transparent")
        page.grid_columnconfigure(0, weight=1)
        page.grid_columnconfigure(1, weight=2)
        page.grid_rowconfigure(0, weight=1)

        nav_card = ctk.CTkFrame(
            page,
            corner_radius=14,
            fg_color=PALETTE["card"],
            border_width=1,
            border_color=PALETTE["border"],
        )
        nav_card.grid(row=0, column=0, sticky="nsew", padx=(0, 12))

        ctk.CTkLabel(
            nav_card,
            text="Coursework Tree",
            font=ctk.CTkFont(size=17, weight="bold"),
            text_color=PALETTE["text"],
        ).pack(anchor="w", padx=16, pady=(16, 8))

        subj_bar = ctk.CTkFrame(nav_card, fg_color="transparent")
        subj_bar.pack(fill="x", padx=16, pady=4)
        self.vault_subj_box = ctk.CTkComboBox(
            subj_bar,
            values=[],
            height=34,
            fg_color=PALETTE["row"],
            border_color=PALETTE["border"],
            text_color=PALETTE["text"],
            command=lambda _v: self._refresh_vault_chapters(),
        )
        self.vault_subj_box.set("")
        self.vault_subj_box.pack(side="left", fill="x", expand=True, padx=(0, 6))
        ctk.CTkButton(
            subj_bar,
            text="+ Subject",
            width=88,
            height=34,
            corner_radius=8,
            fg_color=PALETTE["accent"],
            hover_color=PALETTE["accent_hover"],
            command=self._add_vault_subject,
        ).pack(side="left")
        ctk.CTkButton(
            subj_bar,
            text="Delete",
            width=72,
            height=34,
            corner_radius=8,
            fg_color=PALETTE["danger"],
            hover_color=PALETTE["danger_hover"],
            command=self._delete_vault_subject,
        ).pack(side="left", padx=(6, 0))

        ctk.CTkLabel(
            nav_card,
            text="Branch (Cours / TD / TP)",
            text_color=PALETTE["muted"],
            font=ctk.CTkFont(size=12, weight="bold"),
        ).pack(anchor="w", padx=16, pady=(12, 6))
        self.vault_branch_seg = ctk.CTkSegmentedButton(
            nav_card,
            values=["Cours", "TD", "TP"],
            height=34,
            corner_radius=9,
            fg_color=PALETTE["row"],
            selected_color=PALETTE["accent"],
            selected_hover_color=PALETTE["accent_hover"],
            unselected_color=PALETTE["row"],
            unselected_hover_color=PALETTE["row_hover"],
            text_color=PALETTE["text"],
            command=lambda _v: self._refresh_vault_chapters(),
        )
        self.vault_branch_seg.set("Cours")
        self.vault_branch_seg.pack(fill="x", padx=16, pady=(0, 12))

        chap_hdr = ctk.CTkFrame(nav_card, fg_color="transparent")
        chap_hdr.pack(fill="x", padx=16, pady=(4, 4))
        ctk.CTkLabel(
            chap_hdr, text="Chapters", font=ctk.CTkFont(size=13, weight="bold"), text_color=PALETTE["text"]
        ).pack(side="left")
        ctk.CTkButton(
            chap_hdr,
            text="+ Chapter",
            width=88,
            height=30,
            corner_radius=8,
            fg_color=PALETTE["row"],
            hover_color=PALETTE["row_hover"],
            text_color=PALETTE["text"],
            command=self._add_vault_chapter,
        ).pack(side="right")

        self.chap_list_frame = ctk.CTkScrollableFrame(
            nav_card, height=260, fg_color=PALETTE["card_alt"], corner_radius=10
        )
        self.chap_list_frame.pack(fill="both", expand=True, padx=16, pady=(6, 12))

        ctk.CTkButton(
            nav_card,
            text="Delete Selected Chapter",
            fg_color=PALETTE["danger"],
            hover_color=PALETTE["danger_hover"],
            height=36,
            corner_radius=9,
            command=self._delete_vault_chapter,
        ).pack(fill="x", padx=16, pady=(0, 16))

        editor_card = ctk.CTkFrame(
            page,
            corner_radius=14,
            fg_color=PALETTE["card"],
            border_width=1,
            border_color=PALETTE["border"],
        )
        editor_card.grid(row=0, column=1, sticky="nsew")
        editor_card.grid_rowconfigure(1, weight=1)
        editor_card.grid_columnconfigure(0, weight=1)

        top_e = ctk.CTkFrame(editor_card, fg_color="transparent")
        top_e.grid(row=0, column=0, sticky="ew", padx=18, pady=(16, 8))
        self.vault_title_lbl = ctk.CTkLabel(
            top_e,
            text="Select a chapter",
            font=ctk.CTkFont(size=17, weight="bold"),
            text_color=PALETTE["text"],
        )
        self.vault_title_lbl.pack(side="left")
        ctk.CTkButton(
            top_e,
            text="Save Notes",
            width=110,
            height=34,
            corner_radius=8,
            fg_color=PALETTE["success"],
            hover_color=PALETTE["success_hover"],
            command=self._save_vault_notes,
        ).pack(side="right")

        self.notes_box = ctk.CTkTextbox(
            editor_card,
            corner_radius=10,
            fg_color=PALETTE["card_alt"],
            border_width=1,
            border_color=PALETTE["border"],
            text_color=PALETTE["text"],
            font=ctk.CTkFont(size=13),
        )
        self.notes_box.grid(row=1, column=0, sticky="nsew", padx=18, pady=(0, 12))

        media_card = ctk.CTkFrame(
            editor_card,
            corner_radius=12,
            fg_color=PALETTE["card_alt"],
            border_width=1,
            border_color=PALETTE["border"],
        )
        media_card.grid(row=2, column=0, sticky="ew", padx=18, pady=(0, 18))

        m_hdr = ctk.CTkFrame(media_card, fg_color="transparent")
        m_hdr.pack(fill="x", padx=12, pady=(10, 6))
        ctk.CTkLabel(
            m_hdr, text="Chapter Images", font=ctk.CTkFont(size=13, weight="bold"), text_color=PALETTE["text"]
        ).pack(side="left")
        ctk.CTkButton(
            m_hdr,
            text="+ Attach Image",
            width=120,
            height=30,
            corner_radius=8,
            fg_color=PALETTE["accent"],
            hover_color=PALETTE["accent_hover"],
            command=self._attach_chapter_image,
        ).pack(side="right")

        m_body = ctk.CTkFrame(media_card, fg_color="transparent")
        m_body.pack(fill="x", padx=12, pady=(0, 12))
        self.attach_list_box = ctk.CTkComboBox(
            m_body,
            values=[],
            width=260,
            height=32,
            fg_color=PALETTE["row"],
            border_color=PALETTE["border"],
            text_color=PALETTE["text"],
            command=lambda _v: self._preview_selected_attachment(),
        )
        self.attach_list_box.set("")
        self.attach_list_box.pack(side="left", padx=(0, 12))
        self.preview_lbl = ctk.CTkLabel(
            m_body, text="No image selected", width=180, height=110, text_color=PALETTE["muted"]
        )
        self.preview_lbl.pack(side="left")

        return page

    def _refresh_vault_subjects(self) -> None:
        subjects = get_subjects(self.db_path)
        names = [s["name"] for s in subjects]
        current = self.vault_subj_box.get()
        self.vault_subj_box.configure(values=names)
        if names:
            self.vault_subj_box.set(current if current in names else names[0])
        else:
            self.vault_subj_box.set("")
        self._refresh_vault_chapters()

    def _add_vault_subject(self) -> None:
        name = simpledialog.askstring("New Subject", "Subject name (e.g. Probabilités):", parent=self)
        if not name or not name.strip():
            return
        ensure_subject_and_branches(self.db_path, name.strip())
        self._refresh_vault_subjects()
        self.vault_subj_box.set(name.strip())
        self._refresh_vault_chapters()

    def _delete_vault_subject(self) -> None:
        subj = self.vault_subj_box.get().strip()
        if not subj:
            messagebox.showinfo("Select Subject", "Select a subject first.")
            return
        ok = messagebox.askyesno(
            "Delete Subject",
            f"Delete subject '{subj}' and all its Cours/TD/TP branches, chapters, and images?",
        )
        if not ok:
            return
        delete_subject(self.db_path, subj)
        self.current_chapter_id = None
        self.vault_title_lbl.configure(text="Select a chapter")
        self.notes_box.delete("1.0", "end")
        self._refresh_attachments()
        self._refresh_vault_subjects()

    def _refresh_vault_chapters(self) -> None:
        for child in self.chap_list_frame.winfo_children():
            child.destroy()

        subj = self.vault_subj_box.get().strip()
        branch = self.vault_branch_seg.get()
        if not subj:
            return

        ensure_subject_and_branches(self.db_path, subj)
        branches = get_branches_for_subject(self.db_path, subj)
        b_match = next((b for b in branches if b["name"].lower() == branch.lower()), None)
        if not b_match:
            return

        chapters = get_chapters_for_branch(self.db_path, b_match["id"])
        for ch in chapters:
            active = ch["id"] == self.current_chapter_id
            btn = ctk.CTkButton(
                self.chap_list_frame,
                text=ch["title"],
                anchor="w",
                height=32,
                corner_radius=8,
                fg_color=PALETTE["accent"] if active else PALETTE["row"],
                hover_color=PALETTE["accent_hover"] if active else PALETTE["row_hover"],
                text_color="#FFFFFF" if active else PALETTE["text"],
                command=lambda cid=ch["id"]: self._open_chapter(cid),
            )
            btn.pack(fill="x", pady=2)

    def _add_vault_chapter(self) -> None:
        subj = self.vault_subj_box.get().strip()
        branch = (self.vault_branch_seg.get() or "Cours").strip()
        if not subj:
            messagebox.showwarning("Subject Required", "Create or select a subject first.", parent=self)
            return
        title = simpledialog.askstring("New Chapter", f"Chapter title ({subj} - {branch}):", parent=self)
        if not title or not title.strip():
            return
        try:
            branch_id = ensure_branch_id(self.db_path, subj, branch)
            cid = add_chapter(self.db_path, branch_id, title.strip())
            self.current_chapter_id = cid
            self._refresh_vault_chapters()
            self._open_chapter(cid)
        except Exception as exc:
            messagebox.showerror("Error Adding Chapter", f"Could not add chapter:\n{exc}", parent=self)

    def _open_chapter(self, chapter_id: int) -> None:
        ch = get_chapter(self.db_path, chapter_id)
        if not ch:
            return
        self.current_chapter_id = chapter_id
        self.vault_title_lbl.configure(text=f"{ch['subject_name']} • {ch['branch_name']} • {ch['title']}")
        self.notes_box.delete("1.0", "end")
        self.notes_box.insert("1.0", ch["notes"] or "")
        self._refresh_attachments()
        self._refresh_vault_chapters()

    def _save_vault_notes(self) -> None:
        if self.current_chapter_id is None:
            messagebox.showinfo("Select Chapter", "Select or create a chapter first.")
            return
        content = self.notes_box.get("1.0", "end-1c")
        save_chapter_notes(self.db_path, self.current_chapter_id, content)
        messagebox.showinfo("Saved", "Chapter notes saved.")

    def _delete_vault_chapter(self) -> None:
        if self.current_chapter_id is None:
            messagebox.showinfo("Select Chapter", "Select a chapter first.")
            return
        if messagebox.askyesno("Confirm Delete", "Delete this chapter and its attached images?"):
            delete_chapter(self.db_path, self.current_chapter_id)
            self.current_chapter_id = None
            self.vault_title_lbl.configure(text="Select a chapter")
            self.notes_box.delete("1.0", "end")
            self._refresh_attachments()
            self._refresh_vault_chapters()

    def _copy_chapter_image_safe(self, chapter_id: int, src_path: str) -> str:
        try:
            rel = copy_image_to_chapter(self.base_dir, chapter_id, src_path)
            if rel:
                return str(rel)
        except Exception:
            pass

        src_file = Path(src_path)
        dest_dir = self.base_dir / "data" / "attachments" / f"chapter_{chapter_id}"
        dest_dir.mkdir(parents=True, exist_ok=True)
        stamp = datetime.now().strftime("%Y%m%d_%H%M%S_%f")
        dest_file = dest_dir / f"{stamp}_{src_file.name}"
        shutil.copy2(src_file, dest_file)
        return str(dest_file.relative_to(self.base_dir)).replace("\\", "/")

    def _attach_chapter_image(self) -> None:
        if self.current_chapter_id is None:
            messagebox.showinfo("Select Chapter", "Select a chapter first.", parent=self)
            return
        src = filedialog.askopenfilename(
            parent=self,
            filetypes=[("Images", "*.png *.jpg *.jpeg *.webp *.bmp"), ("All files", "*.*")],
        )
        if not src:
            return
        try:
            rel_path = self._copy_chapter_image_safe(self.current_chapter_id, src)
            add_attachment(self.db_path, self.current_chapter_id, str(rel_path), Path(src).name)
            self._refresh_attachments()
        except Exception as exc:
            messagebox.showerror("Image Error", f"Failed to attach image:\n{exc}", parent=self)

    def _refresh_attachments(self) -> None:
        if self.current_chapter_id is None:
            self._attachments = []
            self._preview_img = None
            self.attach_list_box.configure(values=[])
            self.attach_list_box.set("")
            self.preview_lbl.configure(image=None, text="No image selected")
            return
        self._attachments = get_attachments_for_chapter(self.db_path, self.current_chapter_id)
        labels = [f"{a['id']}: {a['caption'] or Path(a['file_path']).name}" for a in self._attachments]
        self.attach_list_box.configure(values=labels)
        if labels:
            self.attach_list_box.set(labels[0])
            self._preview_selected_attachment()
        else:
            self._preview_img = None
            self.attach_list_box.set("")
            self.preview_lbl.configure(image=None, text="No image selected")

    def _resolve_attachment_path(self, raw_rel_path: str) -> Path | None:
        cleaned = (raw_rel_path or "").strip()
        if not cleaned:
            return None
        p = Path(cleaned)
        candidates = [
            p,
            self.base_dir / p,
            self.base_dir / "data" / p,
        ]
        for cand in candidates:
            if cand.exists() and cand.is_file():
                return cand
        return None

    def _preview_selected_attachment(self) -> None:
        sel = self.attach_list_box.get().strip()
        if not sel or ":" not in sel:
            return
        try:
            att_id = int(sel.split(":", 1)[0])
        except ValueError:
            return
        att = next((a for a in self._attachments if a["id"] == att_id), None)
        if not att:
            return
        full_path = self._resolve_attachment_path(str(att.get("file_path") or ""))
        if full_path is None:
            self._preview_img = None
            self.preview_lbl.configure(image=None, text="File missing")
            return
        try:
            with Image.open(full_path) as im:
                pil_img = im.convert("RGBA")
                pil_img.thumbnail((180, 110))
                w, h = max(1, pil_img.width), max(1, pil_img.height)
                self._preview_img = ctk.CTkImage(light_image=pil_img, dark_image=pil_img, size=(w, h))
            self.preview_lbl.configure(image=self._preview_img, text="")
        except Exception:
            self._preview_img = None
            self.preview_lbl.configure(image=None, text="Preview unavailable")

    # ---------------- REMINDERS & FOCUS TIMER PAGE ----------------

    def _build_tools_page(self, parent: ctk.CTkFrame) -> ctk.CTkFrame:
        page = ctk.CTkFrame(parent, fg_color="transparent")
        page.grid_columnconfigure(0, weight=3)
        page.grid_columnconfigure(1, weight=2)
        page.grid_rowconfigure(0, weight=1)

        left = ctk.CTkFrame(
            page,
            corner_radius=14,
            fg_color=PALETTE["card"],
            border_width=1,
            border_color=PALETTE["border"],
        )
        left.grid(row=0, column=0, sticky="nsew", padx=(0, 12))
        left.grid_rowconfigure(2, weight=1)
        left.grid_columnconfigure(0, weight=1)

        ctk.CTkLabel(
            left,
            text="Daily Classes & Assignment Alerts",
            font=ctk.CTkFont(size=17, weight="bold"),
            text_color=PALETTE["text"],
        ).grid(row=0, column=0, sticky="w", padx=18, pady=(16, 8))

        add_box = ctk.CTkFrame(left, fg_color="transparent")
        add_box.grid(row=1, column=0, sticky="ew", padx=18, pady=(0, 8))
        self.rem_subj = ctk.CTkEntry(
            add_box,
            placeholder_text="Subject",
            width=125,
            height=32,
            fg_color=PALETTE["row"],
            border_color=PALETTE["border"],
        )
        self.rem_subj.pack(side="left", padx=(0, 6))
        self.rem_title = ctk.CTkEntry(
            add_box,
            placeholder_text="Assignment / Task",
            width=175,
            height=32,
            fg_color=PALETTE["row"],
            border_color=PALETTE["border"],
        )
        self.rem_title.pack(side="left", padx=(0, 6))
        self.rem_due = ctk.CTkEntry(
            add_box,
            placeholder_text="YYYY-MM-DD HH:MM",
            width=145,
            height=32,
            fg_color=PALETTE["row"],
            border_color=PALETTE["border"],
        )
        self.rem_due.insert(0, (datetime.now() + timedelta(hours=2)).strftime("%Y-%m-%d %H:%M"))
        self.rem_due.pack(side="left", padx=(0, 6))
        ctk.CTkButton(
            add_box,
            text="Add",
            width=64,
            height=32,
            corner_radius=8,
            fg_color=PALETTE["accent"],
            hover_color=PALETTE["accent_hover"],
            command=self._add_reminder,
        ).pack(side="left")

        self.reminders_box = ctk.CTkTextbox(
            left,
            corner_radius=10,
            fg_color=PALETTE["card_alt"],
            border_width=1,
            border_color=PALETTE["border"],
            text_color=PALETTE["text"],
            font=ctk.CTkFont(size=12),
        )
        self.reminders_box.grid(row=2, column=0, sticky="nsew", padx=18, pady=(0, 18))

        right = ctk.CTkFrame(
            page,
            corner_radius=14,
            fg_color=PALETTE["card"],
            border_width=1,
            border_color=PALETTE["border"],
        )
        right.grid(row=0, column=1, sticky="nsew")

        ctk.CTkLabel(
            right,
            text="Study Focus Timer",
            font=ctk.CTkFont(size=17, weight="bold"),
            text_color=PALETTE["text"],
        ).pack(anchor="w", padx=18, pady=(16, 4))

        self.timer_mode_lbl = ctk.CTkLabel(
            right, text="Mode: Focus", text_color=PALETTE["accent"], font=ctk.CTkFont(weight="bold")
        )
        self.timer_mode_lbl.pack()

        self.timer_clock_lbl = ctk.CTkLabel(
            right, text="25:00", font=ctk.CTkFont(size=42, weight="bold"), text_color=PALETTE["text"]
        )
        self.timer_clock_lbl.pack(pady=8)

        cfg_row = ctk.CTkFrame(right, fg_color="transparent")
        cfg_row.pack(pady=4)
        ctk.CTkLabel(cfg_row, text="Focus (m):", text_color=PALETTE["muted"]).pack(side="left")
        self.focus_min_entry = ctk.CTkEntry(
            cfg_row, width=48, height=28, fg_color=PALETTE["row"], border_color=PALETTE["border"]
        )
        self.focus_min_entry.insert(0, "25")
        self.focus_min_entry.pack(side="left", padx=(4, 10))
        ctk.CTkLabel(cfg_row, text="Break (m):", text_color=PALETTE["muted"]).pack(side="left")
        self.break_min_entry = ctk.CTkEntry(
            cfg_row, width=48, height=28, fg_color=PALETTE["row"], border_color=PALETTE["border"]
        )
        self.break_min_entry.insert(0, "5")
        self.break_min_entry.pack(side="left", padx=4)

        self.timer_subj = ctk.CTkEntry(
            right,
            placeholder_text="Subject (optional)",
            width=225,
            height=32,
            fg_color=PALETTE["row"],
            border_color=PALETTE["border"],
        )
        self.timer_subj.pack(pady=(12, 6))

        sound_row = ctk.CTkFrame(right, fg_color="transparent")
        sound_row.pack(pady=(2, 4))

        self.timer_sound_box = ctk.CTkComboBox(
            sound_row,
            values=["Asterisk", "Exclamation", "Hand", "Beep", "Custom (.wav)"],
            width=155,
            height=32,
            fg_color=PALETTE["row"],
            border_color=PALETTE["border"],
            text_color=PALETTE["text"],
            command=self._on_sound_choice_change,
        )
        self.timer_sound_box.set(self.timer_sound_choice)
        self.timer_sound_box.pack(side="left", padx=(0, 6))

        ctk.CTkButton(
            sound_row,
            text="Test",
            width=64,
            height=32,
            corner_radius=8,
            fg_color=PALETTE["row"],
            hover_color=PALETTE["row_hover"],
            text_color=PALETTE["text"],
            command=self._play_timer_sound,
        ).pack(side="left")

        self.sound_file_lbl = ctk.CTkLabel(
            right,
            text="System sound",
            font=ctk.CTkFont(size=11),
            text_color=PALETTE["muted"],
        )
        self.sound_file_lbl.pack(pady=(0, 4))

        t_btns = ctk.CTkFrame(right, fg_color="transparent")
        t_btns.pack(pady=8)
        ctk.CTkButton(
            t_btns,
            text="Start",
            width=72,
            height=34,
            corner_radius=8,
            fg_color=PALETTE["success"],
            hover_color=PALETTE["success_hover"],
            command=self._start_timer,
        ).pack(side="left", padx=4)
        ctk.CTkButton(
            t_btns,
            text="Pause",
            width=72,
            height=34,
            corner_radius=8,
            fg_color=PALETTE["warning"],
            command=self._pause_timer,
        ).pack(side="left", padx=4)
        ctk.CTkButton(
            t_btns,
            text="Reset",
            width=72,
            height=34,
            corner_radius=8,
            fg_color=PALETTE["row"],
            hover_color=PALETTE["row_hover"],
            text_color=PALETTE["text"],
            command=self._reset_timer,
        ).pack(side="left", padx=4)

        self.sessions_lbl = ctk.CTkLabel(
            right, text="Recent sessions: 0", text_color=PALETTE["muted"], font=ctk.CTkFont(size=12)
        )
        self.sessions_lbl.pack(pady=(8, 14))

        return page

    def _play_timer_sound(self) -> None:
        choice = self.timer_sound_box.get() if hasattr(self, "timer_sound_box") else self.timer_sound_choice
        self.timer_sound_choice = choice

        if choice == "Custom (.wav)":
            if self.custom_sound_path and Path(self.custom_sound_path).exists() and winsound is not None:
                try:
                    winsound.PlaySound(self.custom_sound_path, winsound.SND_FILENAME | winsound.SND_ASYNC)
                    return
                except Exception:
                    pass
            choice = "Asterisk"

        if winsound is not None:
            sound_map = {
                "Asterisk": winsound.MB_ICONASTERISK,
                "Exclamation": winsound.MB_ICONEXCLAMATION,
                "Hand": winsound.MB_ICONHAND,
                "Beep": -1,
            }
            flag = sound_map.get(choice, winsound.MB_ICONASTERISK)
            try:
                if flag == -1:
                    winsound.Beep(880, 350)
                else:
                    winsound.MessageBeep(flag)
            except Exception:
                pass
        else:
            self.bell()

    def _on_sound_choice_change(self, choice: str) -> None:
        self.timer_sound_choice = choice
        if choice == "Custom (.wav)":
            picked = filedialog.askopenfilename(
                parent=self,
                initialdir=str(self.base_dir),
                filetypes=[("WAV audio", "*.wav"), ("All files", "*.*")],
            )
            if picked:
                self.custom_sound_path = picked
                self.sound_file_lbl.configure(text=Path(picked).name)
            elif not self.custom_sound_path:
                self.timer_sound_box.set("Asterisk")
                self.timer_sound_choice = "Asterisk"
                self.sound_file_lbl.configure(text="System sound")
        else:
            self.sound_file_lbl.configure(text="System sound")

    def _add_reminder(self) -> None:
        subj = self.rem_subj.get().strip() or "General"
        title = self.rem_title.get().strip()
        due = self.rem_due.get().strip()
        if not title or not due:
            messagebox.showwarning("Missing Info", "Enter assignment title and due date/time.")
            return
        try:
            datetime.strptime(due, "%Y-%m-%d %H:%M")
        except ValueError:
            messagebox.showwarning("Format", "Use YYYY-MM-DD HH:MM for due time.")
            return
        add_assignment(self.db_path, subj, title, due)
        self.rem_title.delete(0, "end")
        self._refresh_reminders_and_sessions()

    def _start_timer(self) -> None:
        try:
            self.focus_min = max(1, int(self.focus_min_entry.get().strip()))
            self.break_min = max(1, int(self.break_min_entry.get().strip()))
        except ValueError:
            self.focus_min, self.break_min = 25, 5
        if not self.timer_running and self.remaining_sec <= 0:
            self.remaining_sec = (self.focus_min if self.timer_mode == "Focus" else self.break_min) * 60
        self.timer_running = True

    def _pause_timer(self) -> None:
        self.timer_running = False

    def _reset_timer(self) -> None:
        self.timer_running = False
        self.timer_mode = "Focus"
        try:
            self.focus_min = max(1, int(self.focus_min_entry.get().strip()))
        except ValueError:
            self.focus_min = 25
        self.remaining_sec = self.focus_min * 60
        self._update_timer_labels()

    def _update_timer_labels(self) -> None:
        mins, secs = divmod(max(0, self.remaining_sec), 60)
        clock = f"{mins:02d}:{secs:02d}"
        self.timer_clock_lbl.configure(text=clock)
        self.timer_mode_lbl.configure(text=f"Mode: {self.timer_mode}")
        self.rail_timer_lbl.configure(text=f"{self.timer_mode}  {clock}")

    def _pending_assignments(self) -> list[dict]:
        rows = get_assignments(self.db_path)
        pending: list[dict] = []
        for row in rows:
            is_completed = bool(
                row.get("done")
                or row.get("is_done")
                or row.get("completed")
            )
            if not is_completed:
                pending.append(row)
        return pending

    def _refresh_reminders_and_sessions(self) -> None:
        today_name = datetime.now().strftime("%A")
        today_classes = get_schedule_for_day(self.db_path, today_name)
        assignments = self._pending_assignments()

        lines = [f"Today ({today_name}) Schedule:"]
        if today_classes:
            for c in today_classes:
                lines.append(
                    f"  • {c['start_time']}-{c['end_time']} | {c['subject']} ({c['branch']}) @ {c['room']}"
                )
        else:
            lines.append("  • No classes synced for today.")

        lines.append("\nUpcoming Assignments:")
        if assignments:
            for a in assignments:
                lines.append(f"  • [{a['id']}] {a['due_at']} — {a['subject']}: {a['title']}")
        else:
            lines.append("  • No pending assignments.")

        self.reminders_box.delete("1.0", "end")
        self.reminders_box.insert("1.0", "\n".join(lines))

        all_sessions = get_study_sessions(self.db_path)
        sessions = all_sessions[-5:] if isinstance(all_sessions, list) else []
        total_min = sum(int(s.get("duration_min") or 0) for s in sessions)
        self.sessions_lbl.configure(text=f"Recent sessions: {len(sessions)} ({total_min} min logged)")

    def _tick(self) -> None:
        now = datetime.now()
        today_str = now.strftime("%Y-%m-%d")

        if self._last_archive_date != today_str:
            self._last_archive_date = today_str
            archive_dir = self.base_dir / "data" / "archives"
            archive_dir.mkdir(parents=True, exist_ok=True)
            archive_file = archive_dir / f"day_{today_str}.csv"
            if not archive_file.exists() and self.entries:
                export_schedule_to_csv([asdict(e) for e in self.entries], archive_file, columns=DEFAULT_COLUMNS)

        for a in self._pending_assignments():
            if a.get("alert_sent"):
                continue
            try:
                due_dt = datetime.strptime(a["due_at"], "%Y-%m-%d %H:%M")
            except ValueError:
                continue
            if now >= due_dt - timedelta(minutes=30):
                mark_assignment_alert_sent(self.db_path, a["id"])
                messagebox.showwarning(
                    "Assignment Reminder",
                    f"{a['subject']} — {a['title']}\nDue at: {a['due_at']}",
                )
                done = messagebox.askyesno("Mark Complete", "Mark this assignment as completed?")
                if done:
                    mark_assignment_done(self.db_path, a["id"])
                self._refresh_reminders_and_sessions()

        if self.timer_running:
            if self.remaining_sec > 0:
                self.remaining_sec -= 1
            else:
                self._play_timer_sound()
                self.timer_running = False
                if self.timer_mode == "Focus":
                    subj = self.timer_subj.get().strip() or "General Study"
                    log_study_session(self.db_path, subj, self.focus_min, "Focus completed")
                    self.timer_mode = "Break"
                    self.remaining_sec = self.break_min * 60
                    self._refresh_reminders_and_sessions()
                    messagebox.showinfo("Focus Complete", "Focus session logged! Break time ready.")
                else:
                    self.timer_mode = "Focus"
                    self.remaining_sec = self.focus_min * 60
                    messagebox.showinfo("Break Complete", "Break finished! Ready for next focus session.")

        self._update_timer_labels()
        self._after_id = self.after(1000, self._tick)