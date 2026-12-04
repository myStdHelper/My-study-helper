\# my study helper



A desktop study management application built with Python and `customtkinter` to extract class timetables using the Gemini Vision API, organize coursework notes and images by subject/branch, track assignment reminders, and run focus/break timer sessions with configurable alerts.



\## Features



\- \*\*Timetable Extraction \& Editor (Gemini Vision API)\*\*

&#x20; - Scans timetable photos (including angled/tilted sheets and card-based university schedules) via `google-genai` and structured JSON output (`pydantic`).

&#x20; - Supports adding, editing, deleting, filtering by day (`Monday`–`Sunday`), importing/exporting CSV schedules, and syncing slots into SQLite.

\- \*\*Subjects \& Notes Vault\*\*

&#x20; - Organize subjects across \*\*Cours\*\*, \*\*TD\*\*, and \*\*TP\*\* branches with chapters, editable notes, and attached chapter images with thumbnail preview.

\- \*\*Reminders \& Study Focus Timer\*\*

&#x20; - View today's synced classes and upcoming assignments with 30-minute due-time alerts and completion toggles.

&#x20; - Configurable Focus/Break timer with system sound options (`Asterisk`, `Exclamation`, `Hand`, `Beep`) or custom `.wav` playback (via `winsound` on Windows) and study session logging.

\- \*\*Windows Executable Packaging\*\*

&#x20; - Includes `build\_exe.py` to bundle the app with PyInstaller.



\## Project Structure



```text

├── build\_exe.py

├── data/               # SQLite database, archives, and sample timetable images

├── exports/            # Exported and imported schedule CSV files

└── src/

&#x20;   ├── main.py         # Application entry point

&#x20;   ├── modern\_ui.py    # customtkinter UI (Timetable, Vault, Reminders \& Timer)

&#x20;   ├── vision\_parser.py# Gemini Vision timetable parser \& ScheduleEntry model

&#x20;   ├── database.py     # SQLite persistence layer

&#x20;   ├── media\_manager.py# Chapter attachment storage helpers

&#x20;   └── csv\_exporter.py # CSV import/export utilities

