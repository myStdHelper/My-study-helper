from __future__ import annotations

import tkinter as tk
from pathlib import Path
from tkinter import filedialog, messagebox, simpledialog, ttk
from PIL import Image, ImageTk

from database import (
    add_attachment,
    add_chapter,
    delete_chapter,
    ensure_subject_and_branches,
    get_attachments_for_chapter,
    get_branches_for_subject,
    get_chapter,
    get_chapters_for_branch,
    get_subjects,
    save_chapter_notes,
)
from media_manager import copy_image_to_chapter


class CourseworkVaultFrame(ttk.Frame):
    """Matières -> Branches (Cours, TD, TP) -> Chapitres with notes and images."""

    def __init__(self, master: tk.Misc, base_dir: Path, db_path: Path) -> None:
        super().__init__(master, padding=10)
        self.master = master
        self.base_dir = base_dir
        self.db_path = db_path
        self.current_chapter_id: int | None = None
        self.preview_photo: ImageTk.PhotoImage | None = None

        self.pack(fill="both", expand=True)
        self._build_ui()
        self.refresh_tree()

    def _build_ui(self) -> None:
        paned = ttk.PanedWindow(self, orient="horizontal")
        paned.pack(fill="both", expand=True)

        # Left pane: Subject -> Branch -> Chapter tree
        left = ttk.Frame(paned, padding=(0, 0, 8, 0))
        paned.add(left, weight=1)

        btn_bar = ttk.Frame(left)
        btn_bar.pack(fill="x", pady=(0, 6))
        ttk.Button(btn_bar, text="+ Subject", command=self.on_add_subject).pack(side="left", padx=(0, 4))
        ttk.Button(btn_bar, text="+ Chapter", command=self.on_add_chapter).pack(side="left", padx=(0, 4))
        ttk.Button(btn_bar, text="Delete Chapter", command=self.on_delete_chapter).pack(side="left")

        self.tree = ttk.Treeview(left, show="tree", selectmode="browse")
        self.tree.pack(fill="both", expand=True)
        self.tree.bind("<<TreeviewSelect>>", self.on_tree_select)

        # Right pane: Chapter notes + attached images
        right = ttk.Frame(paned, padding=(8, 0, 0, 0))
        paned.add(right, weight=2)

        header_bar = ttk.Frame(right)
        header_bar.pack(fill="x", pady=(0, 6))
        self.chapter_label_var = tk.StringVar(value="Select a chapter")
        ttk.Label(header_bar, textvariable=self.chapter_label_var, font=("TkDefaultFont", 11, "bold")).pack(
            side="left"
        )
        ttk.Button(header_bar, text="Save Notes", command=self.on_save_notes).pack(side="right")

        ttk.Label(right, text="Notes:").pack(anchor="w")
        self.notes_text = tk.Text(right, height=10, wrap="word")
        self.notes_text.pack(fill="both", expand=True, pady=(2, 8))

        img_bar = ttk.Frame(right)
        img_bar.pack(fill="x", pady=(0, 4))
        ttk.Label(img_bar, text="Attached Images:").pack(side="left")
        ttk.Button(img_bar, text="+ Attach Image", command=self.on_attach_image).pack(side="right")

        img_body = ttk.Frame(right)
        img_body.pack(fill="both", expand=True)

        self.img_listbox = tk.Listbox(img_body, height=6)
        self.img_listbox.pack(side="left", fill="y", padx=(0, 8))
        self.img_listbox.bind("<<ListboxSelect>>", self.on_select_image)

        self.preview_label = ttk.Label(img_body, text="No image selected", anchor="center")
        self.preview_label.pack(side="left", fill="both", expand=True)

        self._attachments_cache: list[dict] = []

    def refresh_tree(self) -> None:
        self.tree.delete(*self.tree.get_children())
        for subj in get_subjects(self.db_path):
            subj_iid = f"subj_{subj['id']}"
            self.tree.insert("", "end", iid=subj_iid, text=subj["name"], open=True)
            for branch in get_branches_for_subject(self.db_path, subj["id"]):
                branch_iid = f"br_{branch['id']}"
                self.tree.insert(subj_iid, "end", iid=branch_iid, text=branch["branch_type"], open=True)
                for chap in get_chapters_for_branch(self.db_path, branch["id"]):
                    chap_iid = f"chap_{chap['id']}"
                    self.tree.insert(branch_iid, "end", iid=chap_iid, text=chap["title"])

    def on_add_subject(self) -> None:
        name = simpledialog.askstring("New Subject", "Subject name (Matière):", parent=self.master)
        if name and name.strip():
            ensure_subject_and_branches(self.db_path, name.strip())
            self.refresh_tree()

    def on_add_chapter(self) -> None:
        sel = self.tree.selection()
        if not sel or not sel[0].startswith("br_"):
            messagebox.showwarning("Select Branch", "Select a branch (Cours, TD, or TP) first.")
            return
        branch_id = int(sel[0].split("_")[1])
        title = simpledialog.askstring("New Chapter", "Chapter title:", parent=self.master)
        if title and title.strip():
            chap_id = add_chapter(self.db_path, branch_id, title.strip())
            self.refresh_tree()
            self.tree.selection_set(f"chap_{chap_id}")
            self.tree.see(f"chap_{chap_id}")

    def on_delete_chapter(self) -> None:
        sel = self.tree.selection()
        if not sel or not sel[0].startswith("chap_"):
            messagebox.showwarning("Select Chapter", "Select a chapter to delete.")
            return
        chap_id = int(sel[0].split("_")[1])
        if messagebox.askyesno("Confirm", "Delete this chapter and its notes/attachments?"):
            delete_chapter(self.db_path, chap_id)
            self.current_chapter_id = None
            self.chapter_label_var.set("Select a chapter")
            self.notes_text.delete("1.0", "end")
            self.img_listbox.delete(0, "end")
            self.preview_label.configure(image="", text="No image selected")
            self.refresh_tree()

    def _get_chapter_context(self, chapter_id: int) -> tuple[str, str, str]:
        chap_iid = f"chap_{chapter_id}"
        chap_title = self.tree.item(chap_iid, "text")
        branch_iid = self.tree.parent(chap_iid)
        branch_type = self.tree.item(branch_iid, "text")
        subj_iid = self.tree.parent(branch_iid)
        subject_name = self.tree.item(subj_iid, "text")
        return subject_name, branch_type, chap_title

    def on_tree_select(self, _event: object = None) -> None:
        sel = self.tree.selection()
        if not sel or not sel[0].startswith("chap_"):
            return
        chap_id = int(sel[0].split("_")[1])
        chap = get_chapter(self.db_path, chap_id)
        if not chap:
            return

        self.current_chapter_id = chap_id
        subj_name, branch_type, chap_title = self._get_chapter_context(chap_id)
        self.chapter_label_var.set(f"{subj_name} → {branch_type} → {chap_title}")

        self.notes_text.delete("1.0", "end")
        self.notes_text.insert("1.0", chap["notes_md"] or "")

        self._load_attachments(chap_id)

    def on_save_notes(self) -> None:
        if self.current_chapter_id is None:
            messagebox.showwarning("No Chapter", "Select a chapter first.")
            return
        content = self.notes_text.get("1.0", "end-1c")
        save_chapter_notes(self.db_path, self.current_chapter_id, content)
        messagebox.showinfo("Saved", "Chapter notes saved.")

    def _load_attachments(self, chapter_id: int) -> None:
        self.img_listbox.delete(0, "end")
        self.preview_label.configure(image="", text="No image selected")
        self.preview_photo = None
        self._attachments_cache = get_attachments_for_chapter(self.db_path, chapter_id)
        for att in self._attachments_cache:
            label = Path(att["file_path"]).name
            if att["caption"]:
                label = f"{label} ({att['caption']})"
            self.img_listbox.insert("end", label)

    def on_attach_image(self) -> None:
        if self.current_chapter_id is None:
            messagebox.showwarning("No Chapter", "Select a chapter first.")
            return

        src_file = filedialog.askopenfilename(
            parent=self.master,
            title="Attach Image",
            filetypes=[("Images", "*.png *.jpg *.jpeg *.webp *.bmp"), ("All files", "*.*")],
        )
        if not src_file:
            return

        caption = simpledialog.askstring("Caption (Optional)", "Image caption:", parent=self.master) or ""
        subj_name, branch_type, chap_title = self._get_chapter_context(self.current_chapter_id)
        rel_path = copy_image_to_chapter(
            self.base_dir, src_file, subj_name, branch_type, chap_title
        )
        add_attachment(self.db_path, self.current_chapter_id, rel_path, caption)
        self._load_attachments(self.current_chapter_id)

    def on_select_image(self, _event: object = None) -> None:
        sel = self.img_listbox.curselection()
        if not sel:
            return
        att = self._attachments_cache[sel[0]]
        full_path = self.base_dir / att["file_path"]
        if not full_path.exists():
            self.preview_label.configure(image="", text="Image file missing")
            return

        img = Image.open(full_path)
        img.thumbnail((320, 220))
        self.preview_photo = ImageTk.PhotoImage(img)
        self.preview_label.configure(image=self.preview_photo, text="")