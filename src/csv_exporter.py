from __future__ import annotations

import csv
from pathlib import Path
from typing import Iterable, Mapping


DEFAULT_COLUMNS = [
    "day",
    "start_time",
    "end_time",
    "subject",
    "branch",
    "room",
    "raw_text",
    "confidence",
]


def export_schedule_to_csv(
    rows: Iterable[Mapping[str, object]],
    output_path: str | Path,
    columns: list[str] | None = None,
) -> Path:
    """Exports schedule rows (such as parsed or manually edited entries) to a CSV file."""
    target = Path(output_path)
    target.parent.mkdir(parents=True, exist_ok=True)

    fieldnames = columns or DEFAULT_COLUMNS
    row_list = list(rows)

    # utf-8-sig ensures accented characters (e.g., French/Tunisian text) open cleanly in Excel
    with target.open(mode="w", newline="", encoding="utf-8-sig") as csv_file:
        writer = csv.DictWriter(
            csv_file, fieldnames=fieldnames, extrasaction="ignore"
        )
        writer.writeheader()
        for row in row_list:
            writer.writerow({col: row.get(col, "") for col in fieldnames})

    return target