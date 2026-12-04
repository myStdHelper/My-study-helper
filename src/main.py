from __future__ import annotations

import json
import os
from pathlib import Path

from database import init_db
from modern_ui import ModernStudyApp
from vision_parser import TimetableVisionParser


def _resolve_base_dir() -> Path:
    return Path(__file__).resolve().parent.parent


def _load_persisted_api_key(data_dir: Path) -> str:
    env_key = os.environ.get("GEMINI_API_KEY", "").strip()
    if env_key:
        return env_key

    cfg_path = data_dir / "gemini_config.json"
    if cfg_path.exists():
        try:
            payload = json.loads(cfg_path.read_text(encoding="utf-8"))
            saved_key = str(payload.get("gemini_api_key") or "").strip()
            if saved_key:
                os.environ["GEMINI_API_KEY"] = saved_key
                return saved_key
        except Exception:
            pass
    return ""


def main() -> None:
    base_dir = _resolve_base_dir()
    data_dir = base_dir / "data"
    exports_dir = base_dir / "exports"
    data_dir.mkdir(parents=True, exist_ok=True)
    exports_dir.mkdir(parents=True, exist_ok=True)

    db_path = data_dir / "study_manager.db"
    init_db(db_path)

    api_key = _load_persisted_api_key(data_dir)
    parser: TimetableVisionParser | None = None
    if api_key:
        try:
            parser = TimetableVisionParser(api_key=api_key)
        except Exception:
            parser = None

    app = ModernStudyApp(
        base_dir=base_dir,
        db_path=db_path,
        initial_entries=[],
        parser=parser,
    )
    app.mainloop()


if __name__ == "__main__":
    main()