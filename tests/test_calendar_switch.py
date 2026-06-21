from __future__ import annotations

import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from ai_document_sorter.config import (
    ConfigurationError,
    load_calendar_settings,
)
from ai_document_sorter.setup_wizard import (
    SetupData,
    write_configuration,
)


class CalendarSwitchTests(unittest.TestCase):
    def test_calendar_disabled_by_default(self) -> None:
        with tempfile.TemporaryDirectory() as temp_name:
            root = Path(temp_name)

            with patch.dict(
                os.environ,
                {
                    "SORTER_CONFIG_DIR": str(root / "config"),
                    "SORTER_STATE_DIR": str(root / "state"),
                },
                clear=True,
            ):
                settings = load_calendar_settings()

            self.assertFalse(settings.enabled)

    def test_calendar_can_be_enabled(self) -> None:
        with tempfile.TemporaryDirectory() as temp_name:
            root = Path(temp_name)

            with patch.dict(
                os.environ,
                {
                    "CALENDAR_ENABLED": "true",
                    "SORTER_CONFIG_DIR": str(root / "config"),
                    "SORTER_STATE_DIR": str(root / "state"),
                },
                clear=True,
            ):
                settings = load_calendar_settings()

            self.assertTrue(settings.enabled)

    def test_invalid_calendar_value_is_rejected(self) -> None:
        with tempfile.TemporaryDirectory() as temp_name:
            root = Path(temp_name)

            with patch.dict(
                os.environ,
                {
                    "CALENDAR_ENABLED": "sometimes",
                    "SORTER_CONFIG_DIR": str(root / "config"),
                    "SORTER_STATE_DIR": str(root / "state"),
                },
                clear=True,
            ):
                with self.assertRaises(ConfigurationError):
                    load_calendar_settings()

    def test_wizard_writes_disabled_calendar_setting(self) -> None:
        with tempfile.TemporaryDirectory() as temp_name:
            root = Path(temp_name)

            data = SetupData(
                source_path="remote:Incoming",
                sorted_originals_path="remote:Originals",
                destination_root="remote:Documents",
                people={"Unknown": "Unknown"},
                fallback_person="Unknown",
                gemini_model="gemini-2.5-flash",
                gemini_api_key="",
                telegram_bot_token="",
                telegram_chat_id="",
                enable_calendar=False,
                calendar_credentials_file=Path(
                    "config/credentials.json"
                ),
                timezone="Europe/Berlin",
            )

            _, _, env_file = write_configuration(root, data)

            self.assertIn(
                "CALENDAR_ENABLED=false",
                env_file.read_text(encoding="utf-8"),
            )


if __name__ == "__main__":
    unittest.main()
