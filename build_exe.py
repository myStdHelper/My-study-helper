from __future__ import annotations

import shutil
import subprocess
import sys
from pathlib import Path


def main() -> None:
    project_root = Path(__file__).resolve().parent
    src_dir = project_root / "src"
    entry_script = src_dir / "main.py"

    if not entry_script.exists():
        raise FileNotFoundError(f"Entry script not found: {entry_script}")

    dist_dir = project_root / "dist"
    build_dir = project_root / "build"

    for folder in (dist_dir, build_dir):
        if folder.exists():
            shutil.rmtree(folder)

    add_data_sep = ";" if sys.platform.startswith("win") else ":"

    cmd: list[str] = [
        sys.executable,
        "-m",
        "PyInstaller",
        "--noconfirm",
        "--clean",
        "--windowed",
        "--name",
        "MyHelper",
        "--paths",
        str(src_dir),
        "--distpath",
        str(dist_dir),
        "--workpath",
        str(build_dir),
        "--specpath",
        str(project_root),
        "--collect-all",
        "customtkinter",
        "--hidden-import",
        "google.genai",
        "--hidden-import",
        "pydantic",
        "--hidden-import",
        "PIL",
        "--hidden-import",
        "PIL.Image",
        "--hidden-import",
        "PIL.ImageTk",
    ]

    data_dir = project_root / "data"
    if data_dir.exists():
        cmd.extend(["--add-data", f"{data_dir}{add_data_sep}data"])

    cmd.append(str(entry_script))

    print("Running PyInstaller build command:")
    print(" ".join(cmd))
    subprocess.run(cmd, check=True)

    exe_name = "MyHelper.exe" if sys.platform.startswith("win") else "MyHelper"
    print(f"\nBuild complete. Output expected at: {dist_dir / 'MyHelper' / exe_name}")


if __name__ == "__main__":
    main()