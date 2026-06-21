from __future__ import annotations

import os
import json
from pathlib import Path
from .config import load_calendar_settings
from datetime import datetime, timedelta
from typing import Optional, List, Dict, Any

from google.auth.transport.requests import Request
from google.oauth2.credentials import Credentials
from google_auth_oauthlib.flow import InstalledAppFlow
from googleapiclient.discovery import build


CALENDAR_SETTINGS = load_calendar_settings()
BASE_DIR = CALENDAR_SETTINGS.config_dir
CREDENTIALS_FILE = CALENDAR_SETTINGS.credentials_file
TOKEN_FILE = CALENDAR_SETTINGS.token_file
CALENDAR_CREATED_FILE = CALENDAR_SETTINGS.created_events_file
TIMEZONE = CALENDAR_SETTINGS.timezone

SCOPES = ["https://www.googleapis.com/auth/calendar.events"]


def load_created_events() -> dict:
    if not CALENDAR_CREATED_FILE.exists():
        return {}

    try:
        with open(CALENDAR_CREATED_FILE, "r", encoding="utf-8") as f:
            return json.load(f)
    except Exception:
        return {}


def save_created_events(data: dict) -> None:
    with open(CALENDAR_CREATED_FILE, "w", encoding="utf-8") as f:
        json.dump(data, f, indent=2, ensure_ascii=False)


def get_calendar_service():
    creds = None

    if TOKEN_FILE.exists():
        creds = Credentials.from_authorized_user_file(str(TOKEN_FILE), SCOPES)

    if not creds or not creds.valid:
        if creds and creds.expired and creds.refresh_token:
            creds.refresh(Request())
        else:
            if not CREDENTIALS_FILE.exists():
                raise FileNotFoundError(
                    "Missing Google OAuth credentials file: "
                    f"{CREDENTIALS_FILE}. Download OAuth Desktop "
                    "credentials from Google Cloud Console."
                )

            flow = InstalledAppFlow.from_client_secrets_file(
                str(CREDENTIALS_FILE),
                SCOPES,
            )

            # On a server, this prints a login URL.
            # Open it on your PC, log in, then paste the code back into SSH.
            creds = flow.run_console()

        with open(TOKEN_FILE, "w", encoding="utf-8") as token:
            token.write(creds.to_json())

    return build("calendar", "v3", credentials=creds)


def normalize_time(value: str) -> str:
    """
    Converts:
    10:30 -> 10:30:00
    10:30:00 -> 10:30:00
    """
    value = str(value).strip()

    if len(value) == 5:
        return value + ":00"

    return value


def create_calendar_event(
    title: str,
    date: str,
    start_time: str,
    end_time: Optional[str] = None,
    location: Optional[str] = None,
    description: Optional[str] = None,
    reminder_minutes: Optional[List[int]] = None,
    dedupe_key: Optional[str] = None,
    calendar_id: str = "primary",
) -> Optional[Dict[str, Any]]:
    """
    Creates a timed Google Calendar event.

    date example:
        2026-03-28

    start_time example:
        10:30

    end_time example:
        11:00

    reminder_minutes:
        4320 = 3 days before
        1440 = 1 day before
        30   = 30 minutes before
    """

    if not CALENDAR_SETTINGS.enabled:
        print("Google Calendar integration disabled.")
        return None

    if reminder_minutes is None:
        reminder_minutes = [4320, 1440, 30]

    # Google allows max 5 custom override reminders.
    reminder_minutes = reminder_minutes[:5]

    if not title or not date or not start_time:
        raise ValueError("title, date and start_time are required for calendar event")

    start_time = normalize_time(start_time)
    start_datetime = f"{date}T{start_time}"

    if end_time:
        end_time = normalize_time(end_time)
        end_datetime = f"{date}T{end_time}"
    else:
        start_dt = datetime.fromisoformat(start_datetime)
        end_dt = start_dt + timedelta(minutes=30)
        end_datetime = end_dt.isoformat(timespec="seconds")

    if dedupe_key:
        created = load_created_events()
        if dedupe_key in created:
            print(f"Calendar event already created before: {created[dedupe_key].get('htmlLink')}")
            return None

    event_body = {
        "summary": title,
        "start": {
            "dateTime": start_datetime,
            "timeZone": TIMEZONE,
        },
        "end": {
            "dateTime": end_datetime,
            "timeZone": TIMEZONE,
        },
        "reminders": {
            "useDefault": False,
            "overrides": [
                {
                    "method": "popup",
                    "minutes": int(minutes),
                }
                for minutes in reminder_minutes
            ],
        },
    }

    if location:
        event_body["location"] = location

    if description:
        event_body["description"] = description

    service = get_calendar_service()

    created_event = service.events().insert(
        calendarId=calendar_id,
        body=event_body,
    ).execute()

    if dedupe_key:
        created = load_created_events()
        created[dedupe_key] = {
            "event_id": created_event.get("id"),
            "htmlLink": created_event.get("htmlLink"),
            "title": title,
            "date": date,
            "start_time": start_time,
        }
        save_created_events(created)

    return created_event
