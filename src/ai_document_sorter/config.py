from __future__ import annotations

import json
import os
from dataclasses import dataclass
from pathlib import Path
from typing import Any


class ConfigurationError(RuntimeError):
    """Raised when required configuration is missing or invalid."""


@dataclass(frozen=True)
class SorterSettings:
    remote_scan: str
    remote_sorted: str
    person_folders: dict[str, str]
    fallback_person: str
    temp_dir: Path


@dataclass(frozen=True)
class CalendarSettings:
    enabled: bool
    config_dir: Path
    credentials_file: Path
    token_file: Path
    created_events_file: Path
    timezone: str


def _expanded_path(value: str | Path) -> Path:
    return Path(value).expanduser().resolve()


def _is_complete_rclone_path(value: str) -> bool:
    value = value.strip()

    if not value:
        return False

    first_component = value.split("/", 1)[0]
    return ":" in first_component


def _join_rclone_path(root: str, child: str) -> str:
    root = root.strip().rstrip("/")
    child = child.strip().strip("/")

    if _is_complete_rclone_path(child):
        return child.rstrip("/")

    if not root:
        raise ConfigurationError(
            "A relative person destination requires "
            "storage.destination_root."
        )

    if not child:
        raise ConfigurationError(
            "A person destination cannot be empty."
        )

    return f"{root}/{child}"


def _read_json(path: Path) -> dict[str, Any]:
    if not path.is_file():
        raise ConfigurationError(
            f"Required configuration file is missing: {path}. "
            "Copy and edit the corresponding example file."
        )

    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except json.JSONDecodeError as exc:
        raise ConfigurationError(
            f"Invalid JSON in {path}: "
            f"line {exc.lineno}, column {exc.colno}."
        ) from exc

    if not isinstance(data, dict):
        raise ConfigurationError(
            f"Configuration root must be a JSON object: {path}"
        )

    return data


def load_settings() -> SorterSettings:
    config_dir = _expanded_path(
        os.getenv("SORTER_CONFIG_DIR", "config")
    )

    storage_file = _expanded_path(
        os.getenv(
            "SORTER_STORAGE_CONFIG",
            str(config_dir / "storage.json"),
        )
    )

    people_file = _expanded_path(
        os.getenv(
            "SORTER_PEOPLE_CONFIG",
            str(config_dir / "people.json"),
        )
    )

    storage = _read_json(storage_file)
    people_data = _read_json(people_file)

    try:
        source_section = storage["source"]
        sorted_section = storage["sorted_originals"]
        configured_people = people_data["people"]
        fallback_person = people_data["fallback_person"]
    except (KeyError, TypeError) as exc:
        raise ConfigurationError(
            "storage.json or people.json does not match "
            "the documented schema."
        ) from exc

    if not isinstance(source_section, dict):
        raise ConfigurationError(
            "storage.source must be a JSON object."
        )

    if not isinstance(sorted_section, dict):
        raise ConfigurationError(
            "storage.sorted_originals must be a JSON object."
        )

    source_path = source_section.get("path")
    sorted_path = sorted_section.get("path")
    destination_root = storage.get("destination_root", "")

    if not isinstance(source_path, str) or not source_path.strip():
        raise ConfigurationError(
            "storage.source.path must be a non-empty string."
        )

    if not isinstance(sorted_path, str) or not sorted_path.strip():
        raise ConfigurationError(
            "storage.sorted_originals.path must be a non-empty string."
        )

    if not isinstance(destination_root, str):
        raise ConfigurationError(
            "storage.destination_root must be a string."
        )

    source_override = os.getenv("SORTER_SOURCE_PATH")
    sorted_override = os.getenv("SORTER_SORTED_PATH")

    remote_scan = (
        source_override
        if source_override is not None
        else source_path
    ).strip()

    remote_sorted = (
        sorted_override
        if sorted_override is not None
        else sorted_path
    ).strip()

    if not remote_scan:
        raise ConfigurationError(
            "The source storage path cannot be empty."
        )

    if not remote_sorted:
        raise ConfigurationError(
            "The sorted-originals path cannot be empty."
        )

    if not isinstance(configured_people, dict) or not configured_people:
        raise ConfigurationError(
            "people.json must contain at least one person."
        )

    person_folders: dict[str, str] = {}

    for person, destination in configured_people.items():
        if not isinstance(person, str) or not person.strip():
            raise ConfigurationError(
                "Every person name must be a non-empty string."
            )

        if not isinstance(destination, str) or not destination.strip():
            raise ConfigurationError(
                f"The destination for {person!r} must be "
                "a non-empty string."
            )

        clean_person = person.strip()

        person_folders[clean_person] = _join_rclone_path(
            destination_root,
            destination,
        )

    if (
        not isinstance(fallback_person, str)
        or fallback_person.strip() not in person_folders
    ):
        raise ConfigurationError(
            "fallback_person must exactly match one entry "
            "inside the people mapping."
        )

    temp_setting = os.getenv(
        "SORTER_TEMP_DIR",
        str(storage.get("temp_dir", "runtime/tmp_gemini")),
    )

    temp_dir = _expanded_path(temp_setting)
    temp_dir.mkdir(parents=True, exist_ok=True)

    return SorterSettings(
        remote_scan=remote_scan,
        remote_sorted=remote_sorted,
        person_folders=person_folders,
        fallback_person=fallback_person.strip(),
        temp_dir=temp_dir,
    )


def _environment_bool(
    name: str,
    default: bool = False,
) -> bool:
    raw_value = os.getenv(name)

    if raw_value is None:
        return default

    normalized = raw_value.strip().lower()

    if normalized in {"1", "true", "yes", "on"}:
        return True

    if normalized in {"0", "false", "no", "off"}:
        return False

    raise ConfigurationError(
        f"{name} must be true or false, not {raw_value!r}."
    )


def load_calendar_settings() -> CalendarSettings:
    config_dir = _expanded_path(
        os.getenv("SORTER_CONFIG_DIR", "config")
    )

    state_dir = _expanded_path(
        os.getenv("SORTER_STATE_DIR", "state")
    )
    state_dir.mkdir(parents=True, exist_ok=True)

    credentials_file = _expanded_path(
        os.getenv(
            "GOOGLE_CREDENTIALS_FILE",
            str(config_dir / "credentials.json"),
        )
    )

    token_file = _expanded_path(
        os.getenv(
            "GOOGLE_TOKEN_FILE",
            str(state_dir / "token.json"),
        )
    )

    created_events_file = _expanded_path(
        os.getenv(
            "CALENDAR_STATE_FILE",
            str(state_dir / "calendar_created_events.json"),
        )
    )

    timezone = os.getenv(
        "SORTER_TIMEZONE",
        "Europe/Berlin",
    ).strip()

    if not timezone:
        raise ConfigurationError(
            "SORTER_TIMEZONE cannot be empty."
        )

    return CalendarSettings(
        enabled=_environment_bool(
            "CALENDAR_ENABLED",
            default=False,
        ),
        config_dir=config_dir,
        credentials_file=credentials_file,
        token_file=token_file,
        created_events_file=created_events_file,
        timezone=timezone,
    )
