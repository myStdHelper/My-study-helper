from __future__ import annotations

import os
import time
from dataclasses import asdict, dataclass
from io import BytesIO
from pathlib import Path
from typing import Iterable

from google import genai
from google.genai import types
from PIL import Image
from pydantic import BaseModel, Field


TIMETABLE_PROMPT = """You are a precise university timetable extraction assistant.
Analyze this timetable image (including tilted/angled photos, floating rounded course cards, column day headers like Lundi/Mardi/Mercredi/Jeudi/Vendredi/Samedi or English days, left-axis hours, or top-right time badges).

Extract every scheduled class slot into structured entries:
- day: Normalize French/English day names to English: "Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", or "Sunday". If a card is under a column header like "Lundi", set day to "Monday".
- start_time: 24-hour "HH:MM" format (e.g., "08:15", "10:00", "12:30", "14:15", "16:00"). If only a single start time badge is shown inside a card, put it in start_time and leave end_time as "" unless an end time is clearly shown.
- end_time: 24-hour "HH:MM" format or "" if not shown.
- subject: The course/module title (e.g., "Anglais 3", "Programmation python", "Proba et statistique", "Réseaux loc. et Indu"). Do NOT put professor names or room numbers in subject.
- branch: Normalize session type if present: "Cours" (including standalone "C" or "Cours"), "TD", "TP", "Lab", "Lecture", or "Tutorial"; otherwise "". Do NOT confuse duration numbers like "90" with branch.
- room: Room or lab code if visible (e.g., "603", "413", "602", "401", "LI-212", "LI-712", "Salle de Lecture"); otherwise "".
- raw_text: Concise verbatim summary of the text inside that slot/card.

Ignore top/bottom institutional banners ("Université de Carthage", "ISSAT Mateur", "Administration", semester dates, page footers). Only return actual class entries."""


class _ExtractedSlot(BaseModel):
    day: str = Field(default="", description="Normalized day name: Monday..Sunday")
    start_time: str = Field(default="", description="Start time in HH:MM 24h format")
    end_time: str = Field(default="", description="End time in HH:MM 24h format or empty string")
    subject: str = Field(default="", description="Course or module name")
    branch: str = Field(default="", description="Session type: Cours, TD, TP, Lab, Lecture, Tutorial, or empty")
    room: str = Field(default="", description="Room or lab identifier or empty string")
    raw_text: str = Field(default="", description="Raw text from the slot")


class _ExtractedTimetable(BaseModel):
    entries: list[_ExtractedSlot] = Field(default_factory=list)


@dataclass
class ScheduleEntry:
    day: str = ""
    start_time: str = ""
    end_time: str = ""
    subject: str = ""
    branch: str = ""
    room: str = ""
    raw_text: str = ""
    confidence: float = 1.0

    def to_dict(self) -> dict[str, str | float]:
        return asdict(self)


class TimetableVisionParser:
    """Extracts timetable slots from an image using the Gemini API."""

    def __init__(
        self,
        api_key: str | None = None,
        model: str | None = None,
        max_retries: int = 3,
        languages: list[str] | None = None,
        gpu: bool = False,
    ) -> None:
        resolved_key = (api_key or os.environ.get("GEMINI_API_KEY") or "").strip()
        if not resolved_key:
            raise ValueError(
                "Gemini API key missing. Set GEMINI_API_KEY in your environment or pass api_key."
            )
        self.api_key = resolved_key
        self.preferred_model = (model or "").strip() or None
        self.model: str = self.preferred_model or ""
        self.max_retries = max(1, int(max_retries))
        self.client = genai.Client(api_key=self.api_key)

    def _resolve_model_candidates(self) -> list[str]:
        candidates: list[str] = []
        if self.preferred_model:
            candidates.append(self.preferred_model)

        try:
            available_names: list[str] = []
            for m in self.client.models.list():
                name = (getattr(m, "name", "") or "").strip()
                if not name:
                    continue
                short_name = name.removeprefix("models/")
                supported = getattr(m, "supported_actions", None) or []
                if supported and "generateContent" not in supported:
                    continue
                if "gemini" in short_name.lower() and short_name not in available_names:
                    available_names.append(short_name)

            # Prioritize flash models first, then pro/other gemini models
            flash_models = [n for n in available_names if "flash" in n.lower()]
            other_models = [n for n in available_names if "flash" not in n.lower()]
            for n in flash_models + other_models:
                if n not in candidates:
                    candidates.append(n)
        except Exception:
            pass

        return candidates

    @staticmethod
    def _encode_image_bytes(image_path: Path) -> tuple[bytes, str]:
        with Image.open(image_path) as im:
            rgb = im.convert("RGB")
            max_side = max(rgb.size)
            if max_side > 2048:
                scale = 2048.0 / max_side
                rgb = rgb.resize(
                    (int(rgb.width * scale), int(rgb.height * scale)),
                    Image.Resampling.LANCZOS,
                )
            buf = BytesIO()
            rgb.save(buf, format="JPEG", quality=92)
            return buf.getvalue(), "image/jpeg"

    @staticmethod
    def _is_transient_error(exc: Exception) -> bool:
        msg = str(exc).upper()
        return any(
            token in msg
            for token in (
                "503",
                "UNAVAILABLE",
                "429",
                "RESOURCE_EXHAUSTED",
                "HIGH DEMAND",
                "DEADLINE_EXCEEDED",
                "500",
                "INTERNAL",
            )
        )

    @staticmethod
    def _is_not_found_error(exc: Exception) -> bool:
        msg = str(exc).upper()
        return "404" in msg or "NOT_FOUND" in msg

    def _generate_with_retry(self, img_bytes: bytes, mime_type: str) -> str:
        candidates = self._resolve_model_candidates()
        if not candidates:
            raise RuntimeError(
                "No Gemini models were returned for your API key. Check your API key and billing/quota in Google AI Studio."
            )

        last_exc: Exception | None = None
        for model_name in candidates:
            for attempt in range(self.max_retries):
                try:
                    response = self.client.models.generate_content(
                        model=model_name,
                        contents=[
                            types.Part.from_bytes(data=img_bytes, mime_type=mime_type),
                            TIMETABLE_PROMPT,
                        ],
                        config=types.GenerateContentConfig(
                            response_mime_type="application/json",
                            response_json_schema=_ExtractedTimetable.model_json_schema(),
                        ),
                    )
                    self.model = model_name
                    return (response.text or "").strip()
                except Exception as exc:
                    last_exc = exc
                    if self._is_not_found_error(exc):
                        break
                    if not self._is_transient_error(exc):
                        raise
                    if attempt < self.max_retries - 1:
                        time.sleep(2 ** (attempt + 1))

        if last_exc is not None:
            raise last_exc
        return ""

    def parse_image(self, image_path: str | Path) -> list[ScheduleEntry]:
        path = Path(image_path)
        if not path.exists():
            raise FileNotFoundError(f"Timetable image not found: {path}")

        img_bytes, mime_type = self._encode_image_bytes(path)
        raw_json = self._generate_with_retry(img_bytes, mime_type)
        if not raw_json:
            return []

        parsed = _ExtractedTimetable.model_validate_json(raw_json)
        results: list[ScheduleEntry] = []

        for item in parsed.entries:
            subj = item.subject.strip()
            raw = item.raw_text.strip() or subj
            if not subj and not raw:
                continue
            results.append(
                ScheduleEntry(
                    day=item.day.strip(),
                    start_time=item.start_time.strip(),
                    end_time=item.end_time.strip(),
                    subject=subj or raw,
                    branch=item.branch.strip(),
                    room=item.room.strip(),
                    raw_text=raw,
                    confidence=1.0,
                )
            )

        return results


def entries_to_dicts(entries: Iterable[ScheduleEntry]) -> list[dict[str, str | float]]:
    return [entry.to_dict() for entry in entries]