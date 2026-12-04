from __future__ import annotations

import re
import shutil
import uuid
from pathlib import Path


def _slug(text: str) -> str:
    cleaned = re.sub(r"[^\w\-]+", "_", text.strip(), flags=re.UNICODE)
    return cleaned.strip("_") or "item"


def copy_image_to_chapter(
    base_dir: str | Path,
    source_image: str | Path,
    subject_name: str,
    branch_type: str,
    chapter_title: str,
) -> str:
    root = Path(base_dir)
    src = Path(source_image)
    if not src.exists():
        raise FileNotFoundError(f"Source image not found: {src}")

    dest_dir = (
        root
        / "data"
        / "attachments"
        / _slug(subject_name)
        / _slug(branch_type)
        / _slug(chapter_title)
    )
    dest_dir.mkdir(parents=True, exist_ok=True)

    ext = src.suffix.lower() or ".png"
    dest_file = dest_dir / f"{uuid.uuid4().hex[:10]}{ext}"
    shutil.copy2(src, dest_file)
    return str(dest_file.relative_to(root))