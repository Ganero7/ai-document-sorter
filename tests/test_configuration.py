from __future__ import annotations

import json
import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from ai_document_sorter.config import load_settings
from ai_document_sorter.setup_wizard import (
    SetupData,
    write_configuration,
)


class ConfigurationTests(unittest.TestCase):
    def test_wizard_output_loads_successfully(self) -> None:
        with tempfile.TemporaryDirectory() as temp_name:
            project_dir = Path(temp_name)

            data = SetupData(
                source_path="test-remote:Incoming",
                sorted_originals_path=(
                    "test-remote:Sorted/Originals"
                ),
                destination_root=(
                    "test-remote:Sorted/Documents"
                ),
                people={
                    "Person One": "Person One",
                    "Unknown": "Unknown",
                },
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

            storage_file, people_file, env_file = (
                write_configuration(project_dir, data)
            )

            self.assertTrue(storage_file.is_file())
            self.assertTrue(people_file.is_file())
            self.assertTrue(env_file.is_file())

            storage = json.loads(
                storage_file.read_text(encoding="utf-8")
            )
            people = json.loads(
                people_file.read_text(encoding="utf-8")
            )

            self.assertEqual(
                storage["destination_root"],
                "test-remote:Sorted/Documents",
            )
            self.assertEqual(
                people["fallback_person"],
                "Unknown",
            )

            environment = {
                "SORTER_CONFIG_DIR": str(project_dir / "config"),
                "SORTER_STORAGE_CONFIG": str(storage_file),
                "SORTER_PEOPLE_CONFIG": str(people_file),
                "SORTER_TEMP_DIR": str(
                    project_dir / "runtime/tmp_gemini"
                ),
            }

            with patch.dict(
                os.environ,
                environment,
                clear=False,
            ):
                settings = load_settings()

            self.assertEqual(
                settings.person_folders["Person One"],
                (
                    "test-remote:Sorted/Documents/"
                    "Person One"
                ),
            )
            self.assertEqual(
                settings.fallback_person,
                "Unknown",
            )

    def test_complete_person_destination_is_preserved(self) -> None:
        with tempfile.TemporaryDirectory() as temp_name:
            project_dir = Path(temp_name)
            config_dir = project_dir / "config"
            config_dir.mkdir()

            storage_file = config_dir / "storage.json"
            people_file = config_dir / "people.json"

            storage_file.write_text(
                json.dumps(
                    {
                        "source": {
                            "path": "remote:Incoming",
                        },
                        "sorted_originals": {
                            "path": "remote:Originals",
                        },
                        "destination_root": "remote:Documents",
                    }
                ),
                encoding="utf-8",
            )

            people_file.write_text(
                json.dumps(
                    {
                        "fallback_person": "Unknown",
                        "people": {
                            "External": (
                                "different-remote:Special"
                            ),
                            "Unknown": "Unknown",
                        },
                    }
                ),
                encoding="utf-8",
            )

            with patch.dict(
                os.environ,
                {
                    "SORTER_CONFIG_DIR": str(config_dir),
                    "SORTER_STORAGE_CONFIG": str(storage_file),
                    "SORTER_PEOPLE_CONFIG": str(people_file),
                    "SORTER_TEMP_DIR": str(
                        project_dir / "runtime/tmp"
                    ),
                },
                clear=False,
            ):
                settings = load_settings()

            self.assertEqual(
                settings.person_folders["External"],
                "different-remote:Special",
            )


if __name__ == "__main__":
    unittest.main()
