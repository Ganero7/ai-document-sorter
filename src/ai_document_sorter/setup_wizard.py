from __future__ import annotations

import argparse
import getpass
import json
import os
import re
import sys
from dataclasses import dataclass
from pathlib import Path


DEFAULT_MODEL = "gemini-2.5-flash"
DEFAULT_TIMEZONE = "Europe/Berlin"


@dataclass(frozen=True)
class SetupData:
    source_path: str
    sorted_originals_path: str
    destination_root: str
    people: dict[str, str]
    fallback_person: str
    gemini_model: str
    gemini_api_key: str
    telegram_bot_token: str
    telegram_chat_id: str
    enable_calendar: bool
    calendar_credentials_file: Path
    timezone: str


def _prompt(
    label: str,
    default: str | None = None,
    *,
    secret: bool = False,
) -> str:
    suffix = f" [{default}]" if default else ""
    prompt_text = f"{label}{suffix}: "

    if secret:
        value = getpass.getpass(prompt_text)
    else:
        value = input(prompt_text)

    value = value.strip()

    if not value and default is not None:
        return default

    return value


def _confirm(label: str, default: bool = False) -> bool:
    suffix = " [Y/n]: " if default else " [y/N]: "

    while True:
        value = input(label + suffix).strip().lower()

        if not value:
            return default

        if value in {"y", "yes"}:
            return True

        if value in {"n", "no"}:
            return False

        print("Please answer yes or no.")


def _require_rclone_path(label: str, default: str | None = None) -> str:
    while True:
        value = _prompt(label, default)

        first_component = value.split("/", 1)[0]

        if ":" in first_component:
            return value.rstrip("/")

        print(
            "Enter a complete rclone path, for example "
            "my-remote:Incoming."
        )


def _parse_people(value: str) -> list[str]:
    people: list[str] = []

    for raw_name in value.split(","):
        name = raw_name.strip()

        if not name:
            continue

        if name not in people:
            people.append(name)

    return people


def _safe_subfolder_default(person: str) -> str:
    cleaned = re.sub(r"[\\/]+", "_", person).strip()
    return cleaned or "Unknown"


def collect_setup_data() -> SetupData:
    print("AI Document Sorter configuration")
    print("--------------------------------")
    print(
        "This wizard writes local configuration only. "
        "Credential files are ignored by Git."
    )
    print()

    source_path = _require_rclone_path(
        "rclone folder containing incoming scanned PDFs",
        "your-remote:Incoming",
    )

    sorted_originals_path = _require_rclone_path(
        "rclone folder for archived original scans",
        "your-remote:Sorted/Originals",
    )

    destination_root = _require_rclone_path(
        "rclone root folder for classified documents",
        "your-remote:Sorted/Documents",
    )

    while True:
        people_input = _prompt(
            "People, separated by commas",
            "Person One, Person Two, Unknown",
        )
        person_names = _parse_people(people_input)

        if person_names:
            break

        print("At least one person is required.")

    fallback_default = (
        "Unknown"
        if "Unknown" in person_names
        else person_names[-1]
    )

    while True:
        fallback_person = _prompt(
            "Fallback person",
            fallback_default,
        )

        if fallback_person in person_names:
            break

        print(
            "The fallback person must exactly match one "
            "of the configured people."
        )

    people: dict[str, str] = {}

    print()
    print(
        "Enter a destination subfolder for each person. "
        "A complete remote:path is also accepted."
    )

    for person in person_names:
        people[person] = _prompt(
            f"Destination for {person}",
            _safe_subfolder_default(person),
        )

    print()
    gemini_model = _prompt(
        "Gemini model",
        DEFAULT_MODEL,
    )

    gemini_api_key = _prompt(
        "Gemini API key, or leave empty to add later",
        secret=True,
    )

    telegram_bot_token = ""
    telegram_chat_id = ""

    if _confirm("Enable Telegram document delivery?"):
        telegram_bot_token = _prompt(
            "Telegram bot token",
            secret=True,
        )
        telegram_chat_id = _prompt(
            "Telegram chat ID",
            secret=True,
        )

    enable_calendar = _confirm(
        "Enable Google Calendar integration?"
    )

    calendar_credentials_file = Path(
        "config/credentials.json"
    )
    timezone = DEFAULT_TIMEZONE

    if enable_calendar:
        calendar_credentials_file = Path(
            _prompt(
                "Google OAuth credentials file",
                "config/credentials.json",
            )
        )
        timezone = _prompt(
            "Calendar timezone",
            DEFAULT_TIMEZONE,
        )

    return SetupData(
        source_path=source_path,
        sorted_originals_path=sorted_originals_path,
        destination_root=destination_root,
        people=people,
        fallback_person=fallback_person,
        gemini_model=gemini_model,
        gemini_api_key=gemini_api_key,
        telegram_bot_token=telegram_bot_token,
        telegram_chat_id=telegram_chat_id,
        enable_calendar=enable_calendar,
        calendar_credentials_file=calendar_credentials_file,
        timezone=timezone,
    )


def _env_value(value: str) -> str:
    if not value:
        return ""

    if re.fullmatch(r"[A-Za-z0-9_./:@+-]+", value):
        return value

    escaped = (
        value.replace("\\", "\\\\")
        .replace("\"", "\\\"")
        .replace("\n", "\\n")
    )
    return f"\"{escaped}\""


def write_configuration(
    project_dir: Path,
    data: SetupData,
    *,
    force: bool = False,
) -> tuple[Path, Path, Path]:
    project_dir = project_dir.expanduser().resolve()
    config_dir = project_dir / "config"
    state_dir = project_dir / "state"
    runtime_dir = project_dir / "runtime"

    storage_file = config_dir / "storage.json"
    people_file = config_dir / "people.json"
    env_file = project_dir / ".env"

    existing = [
        path
        for path in (storage_file, people_file, env_file)
        if path.exists()
    ]

    if existing and not force:
        names = ", ".join(str(path) for path in existing)
        raise FileExistsError(
            f"Refusing to overwrite existing files: {names}. "
            "Use --force to replace them."
        )

    config_dir.mkdir(parents=True, exist_ok=True)
    state_dir.mkdir(parents=True, exist_ok=True)
    runtime_dir.mkdir(parents=True, exist_ok=True)

    storage = {
        "provider": "rclone",
        "source": {
            "path": data.source_path,
        },
        "sorted_originals": {
            "path": data.sorted_originals_path,
        },
        "destination_root": data.destination_root,
        "temp_dir": str(runtime_dir / "tmp_gemini"),
    }

    people = {
        "fallback_person": data.fallback_person,
        "people": data.people,
    }

    credentials_path = data.calendar_credentials_file

    if not credentials_path.is_absolute():
        credentials_path = project_dir / credentials_path

    env_lines = [
        "# Generated by ai-document-sorter-configure",
        f"GEMINI_API_KEY={_env_value(data.gemini_api_key)}",
        f"GEMINI_MODEL={_env_value(data.gemini_model)}",
        "",
        f"TELEGRAM_BOT_TOKEN={_env_value(data.telegram_bot_token)}",
        f"TELEGRAM_CHAT_ID={_env_value(data.telegram_chat_id)}",
        "",
        f"SORTER_CONFIG_DIR={_env_value(str(config_dir))}",
        f"SORTER_STORAGE_CONFIG={_env_value(str(storage_file))}",
        f"SORTER_PEOPLE_CONFIG={_env_value(str(people_file))}",
        (
            "SORTER_TEMP_DIR="
            + _env_value(str(runtime_dir / "tmp_gemini"))
        ),
        f"SORTER_STATE_DIR={_env_value(str(state_dir))}",
        "",
        (
            "CALENDAR_ENABLED="
            + ("true" if data.enable_calendar else "false")
        ),
        (
            "GOOGLE_CREDENTIALS_FILE="
            + _env_value(str(credentials_path))
        ),
        (
            "GOOGLE_TOKEN_FILE="
            + _env_value(str(state_dir / "token.json"))
        ),
        (
            "CALENDAR_STATE_FILE="
            + _env_value(
                str(state_dir / "calendar_created_events.json")
            )
        ),
        f"SORTER_TIMEZONE={_env_value(data.timezone)}",
        "",
    ]

    storage_file.write_text(
        json.dumps(storage, indent=2, ensure_ascii=False) + "\n",
        encoding="utf-8",
    )

    people_file.write_text(
        json.dumps(people, indent=2, ensure_ascii=False) + "\n",
        encoding="utf-8",
    )

    env_file.write_text(
        "\n".join(env_lines),
        encoding="utf-8",
    )

    os.chmod(storage_file, 0o600)
    os.chmod(people_file, 0o600)
    os.chmod(env_file, 0o600)

    return storage_file, people_file, env_file


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description=(
            "Create private local configuration for "
            "AI Document Sorter."
        )
    )

    parser.add_argument(
        "--project-dir",
        type=Path,
        default=Path.cwd(),
        help=(
            "Directory where config, state, runtime and "
            ".env will be created. Default: current directory."
        ),
    )

    parser.add_argument(
        "--force",
        action="store_true",
        help="Replace existing generated configuration files.",
    )

    return parser


def main() -> None:
    parser = build_parser()
    args = parser.parse_args()

    try:
        data = collect_setup_data()
        storage_file, people_file, env_file = write_configuration(
            args.project_dir,
            data,
            force=args.force,
        )
    except (EOFError, KeyboardInterrupt):
        print("\nConfiguration cancelled.", file=sys.stderr)
        raise SystemExit(130)
    except (FileExistsError, ValueError) as exc:
        print(f"Configuration failed: {exc}", file=sys.stderr)
        raise SystemExit(1)

    print()
    print("Configuration created successfully:")
    print(f"- Storage: {storage_file}")
    print(f"- People:  {people_file}")
    print(f"- Secrets: {env_file}")
    print()
    print(
        "The .env file and local JSON configuration are "
        "excluded from Git."
    )

    if data.enable_calendar:
        print(
            "Place your Google OAuth client file at: "
            f"{data.calendar_credentials_file}"
        )


if __name__ == "__main__":
    main()
