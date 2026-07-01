from __future__ import annotations

import os
import re
from dataclasses import dataclass
from datetime import datetime
from typing import Any


SCOPES = ["https://www.googleapis.com/auth/spreadsheets"]
DEFAULT_SHEET_NAME = "Sermon Library"


@dataclass(frozen=True)
class SermonLibraryUpdateResult:
    spreadsheet_id: str
    sheet_name: str
    row: int
    updated: dict[str, str]
    skipped: list[str]

    def message(self) -> str:
        updated_columns = ", ".join(self.updated.keys()) or "none"
        skipped_columns = ", ".join(self.skipped)
        suffix = f" Skipped missing columns: {skipped_columns}." if skipped_columns else ""
        return f"Updated Sermon Library row {self.row}: {updated_columns}.{suffix}"


def update_sermon_library_row(metadata: dict[str, Any]) -> SermonLibraryUpdateResult:
    spreadsheet_id = normalize_spreadsheet_id(os.getenv("SERMON_LIBRARY_SPREADSHEET_ID", ""))
    sheet_name = os.getenv("SERMON_LIBRARY_SHEET_NAME", DEFAULT_SHEET_NAME).strip() or DEFAULT_SHEET_NAME
    if not spreadsheet_id:
        raise RuntimeError("SERMON_LIBRARY_SPREADSHEET_ID is not configured.")

    row = parse_row(metadata.get("sermon_library_row"))
    service = build_sheets_service()
    headers = get_headers(service, spreadsheet_id, sheet_name)

    updates = build_updates(metadata)
    if not updates:
        raise ValueError("No Sermon Library fields were provided to update.")

    values = []
    updated: dict[str, str] = {}
    skipped: list[str] = []
    for column_name, value in updates.items():
        column_index = find_column(headers, column_name)
        if column_index is None:
            skipped.append(column_name)
            continue
        column_letter = column_to_letter(column_index)
        values.append(
            {
                "range": f"'{sheet_name}'!{column_letter}{row}",
                "values": [[value]],
            }
        )
        updated[column_name] = value

    if not values:
        raise ValueError(
            "None of the target columns exist in the Sermon Library sheet: "
            + ", ".join(updates.keys())
        )

    service.spreadsheets().values().batchUpdate(
        spreadsheetId=spreadsheet_id,
        body={"valueInputOption": "USER_ENTERED", "data": values},
    ).execute()

    return SermonLibraryUpdateResult(
        spreadsheet_id=spreadsheet_id,
        sheet_name=sheet_name,
        row=row,
        updated=updated,
        skipped=skipped,
    )


def build_sheets_service() -> Any:
    try:
        from google.oauth2 import service_account
        from googleapiclient.discovery import build
    except ImportError as exc:
        raise RuntimeError(
            "Google Sheets dependencies are missing. Install requirements.txt in the active virtualenv."
        ) from exc

    credentials_path = os.getenv("GOOGLE_APPLICATION_CREDENTIALS", "").strip()
    if not credentials_path:
        raise RuntimeError("GOOGLE_APPLICATION_CREDENTIALS is not configured.")

    credentials = service_account.Credentials.from_service_account_file(
        credentials_path,
        scopes=SCOPES,
    )
    return build("sheets", "v4", credentials=credentials, cache_discovery=False)


def normalize_spreadsheet_id(value: str) -> str:
    raw = str(value or "").strip().strip('"').strip("'")
    if not raw:
        return ""
    url_match = re.search(r"/spreadsheets/d/([a-zA-Z0-9_-]+)", raw)
    if url_match:
        return url_match.group(1)
    return raw.split("?", 1)[0].split("#", 1)[0].strip().rstrip("/")


def get_headers(service: Any, spreadsheet_id: str, sheet_name: str) -> list[str]:
    try:
        result = service.spreadsheets().values().get(
            spreadsheetId=spreadsheet_id,
            range=f"'{sheet_name}'!1:1",
        ).execute()
    except Exception as exc:
        if is_google_404(exc):
            raise RuntimeError(
                "Sermon Library spreadsheet was not found. Check SERMON_LIBRARY_SPREADSHEET_ID "
                "and make sure the Google service account has access to the spreadsheet."
            ) from exc
        raise
    values = result.get("values", [])
    if not values:
        raise ValueError(f"No header row found in sheet: {sheet_name}")
    return [str(value).strip() for value in values[0]]


def is_google_404(exc: Exception) -> bool:
    status = getattr(getattr(exc, "resp", None), "status", None)
    return status == 404


def build_updates(metadata: dict[str, Any]) -> dict[str, str]:
    updates: dict[str, str] = {}
    youtube_url = clean(metadata.get("youtube_url"))
    transcript_url = clean(metadata.get("transcript_url"))
    audio_url = clean(metadata.get("audio_url"))
    shorts_urls = normalize_short_urls(metadata.get("shorts_urls"))

    if youtube_url:
        updates["YouTube"] = hyperlink_formula(youtube_url, "Full Sermon")
        updates["Status"] = "Published"
    elif shorts_urls:
        updates["Status"] = "Published"
    else:
        updates["Status"] = "Processing"

    if transcript_url:
        updates["Transcript"] = hyperlink_formula(transcript_url, "Transcript")
    if audio_url:
        updates["Audio"] = hyperlink_formula(audio_url, "Audio")
    if shorts_urls:
        updates["Shorts"] = multiline_hyperlink_formula(
            [(url, f"Short {index}") for index, url in enumerate(shorts_urls, start=1)]
        )

    updates["Last Updated"] = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    return updates


def parse_row(value: Any) -> int:
    try:
        row = int(str(value).strip())
    except (TypeError, ValueError) as exc:
        raise ValueError("Sermon Library Row must be a number.") from exc
    if row < 2:
        raise ValueError("Sermon Library Row must be 2 or greater.")
    return row


def clean(value: Any) -> str:
    return str(value or "").strip()


def normalize_short_urls(value: Any) -> list[str]:
    if isinstance(value, list):
        raw_items = value
    else:
        raw_items = str(value or "").replace(",", "\n").splitlines()
    return [str(item).strip() for item in raw_items if str(item).strip()]


def hyperlink_formula(url: str, label: str) -> str:
    if not is_url(url):
        return url
    return f'=HYPERLINK("{sheets_string(url)}","{sheets_string(label)}")'


def multiline_hyperlink_formula(items: list[tuple[str, str]]) -> str:
    formulas = [hyperlink_formula(url, label) for url, label in items]
    if not formulas:
        return ""
    if any(not formula.startswith("=") for formula in formulas):
        return "\n".join(f"{label}: {url}" for url, label in items)
    return "=" + "&CHAR(10)&".join(formula.removeprefix("=") for formula in formulas)


def sheets_string(value: str) -> str:
    return str(value).replace('"', '""')


def is_url(value: str) -> bool:
    return bool(re.match(r"^https?://", value.strip(), flags=re.IGNORECASE))


def find_column(headers: list[str], column_name: str) -> int | None:
    normalized_target = normalize_header(column_name)
    for index, header in enumerate(headers, start=1):
        if normalize_header(header) == normalized_target:
            return index
    return None


def normalize_header(value: str) -> str:
    return "".join(ch.lower() for ch in value if ch.isalnum())


def column_to_letter(index: int) -> str:
    if index < 1:
        raise ValueError("Column index must be positive.")
    letters = ""
    while index:
        index, remainder = divmod(index - 1, 26)
        letters = chr(65 + remainder) + letters
    return letters
