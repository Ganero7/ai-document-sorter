
# AI Document Sorter

AI Document Sorter automatically analyzes scanned PDF documents, identifies
their owner and category, renames them, moves them into organized storage,
and detects appointments or deadlines.

The project uses Google Gemini for document analysis and `rclone` for storage
access. Telegram delivery and Google Calendar integration are optional.

## Features

* Analyze scanned PDF documents with Google Gemini
* Detect the person associated with a document
* Categorize documents into configurable folders
* Generate descriptive filenames
* Move original files into an archive location
* Store processed documents by person and category
* Send processed PDFs through Telegram
* Detect appointments, deadlines, and required actions
* Create Google Calendar events when enabled
* Prevent duplicate Calendar events
* Configurable fallback person for uncertain documents
* Interactive configuration wizard
* systemd service support
* Private local configuration excluded from Git

## Current status

This repository contains the first portable release of the document sorter.

The core processing workflow is functional, but the project is still under
active development. Before using it with important documents, test it with
copies and verify the generated filenames, categories, and destinations.

## Requirements

* Debian or Ubuntu Linux
* Python 3.11 or newer
* `rclone`
* A Google Gemini API key
* A configured storage remote supported by `rclone`

Optional integrations require:

* A Telegram bot and chat ID
* Google OAuth desktop credentials for Google Calendar

## Automatic installation

Clone the repository and run:

```bash
sudo ./scripts/install.sh
```

The installer:

1. Installs Python, `rclone`, and required operating-system packages
2. Creates the `ai-document-sorter` service account
3. Installs the application into `/opt/ai-document-sorter`
4. Creates a private Python virtual environment
5. Starts the interactive configuration wizard
6. Installs the systemd service without starting it

Installer options:

```bash
sudo ./scripts/install.sh --help
```

The service is deliberately not started automatically. This gives you time
to configure and test the storage remote first.

## Configure rclone

The default installation expects the rclone configuration at:

```text
/opt/ai-document-sorter/config/rclone.conf
```

Configure it as the service account:

```bash
sudo -u ai-document-sorter rclone config \
  --config /opt/ai-document-sorter/config/rclone.conf
```

Test access to a configured remote:

```bash
sudo -u ai-document-sorter rclone lsd your-remote: \
  --config /opt/ai-document-sorter/config/rclone.conf
```

Replace `your-remote` with the remote name created in `rclone`.

## Start the service

After configuration and testing:

```bash
sudo systemctl enable --now ai-document-sorter
```

View its status:

```bash
sudo systemctl status ai-document-sorter
```

Follow live logs:

```bash
sudo journalctl -u ai-document-sorter -f
```

Restart after changing configuration:

```bash
sudo systemctl restart ai-document-sorter
```

## Manual installation

Create a virtual environment:

```bash
python3 -m venv .venv
.venv/bin/python -m pip install --upgrade pip setuptools wheel
.venv/bin/python -m pip install -e .
```

Run the interactive configuration wizard:

```bash
.venv/bin/ai-document-sorter-configure --project-dir .
```

Run the sorter:

```bash
.venv/bin/ai-document-sorter
```

## Configuration files

The wizard creates private local configuration files:

```text
.env
config/storage.json
config/people.json
state/
runtime/
```

These files are excluded from Git.

Example files are provided under:

```text
.env.example
config/examples/storage.example.json
config/examples/people.example.json
```

### Storage configuration

Example:

```json
{
  "provider": "rclone",
  "source": {
    "path": "your-remote:Incoming"
  },
  "sorted_originals": {
    "path": "your-remote:Sorted/Originals"
  },
  "destination_root": "your-remote:Sorted/Documents",
  "temp_dir": "runtime/tmp_gemini"
}
```

* `source.path` is where new PDF documents are discovered.
* `sorted_originals.path` is where processed source files are archived.
* `destination_root` contains organized person and category folders.
* `temp_dir` is used for temporary processing files.

### People configuration

Example:

```json
{
  "fallback_person": "Unknown",
  "people": {
    "Person One": "Person One",
    "Person Two": "Person Two",
    "Unknown": "Unknown"
  }
}
```

Each value may be:

* A relative folder under `destination_root`
* A complete rclone destination such as `other-remote:Documents/Person`

The fallback person must also exist in the `people` mapping.

## Environment variables

Required:

```dotenv
GEMINI_API_KEY=
GEMINI_MODEL=gemini-2.5-flash
```

Optional Telegram integration:

```dotenv
TELEGRAM_BOT_TOKEN=
TELEGRAM_CHAT_ID=
```

Optional Google Calendar integration:

```dotenv
CALENDAR_ENABLED=false
GOOGLE_CREDENTIALS_FILE=config/credentials.json
GOOGLE_TOKEN_FILE=state/token.json
CALENDAR_STATE_FILE=state/calendar_created_events.json
SORTER_TIMEZONE=Europe/Berlin
```

Calendar integration remains completely inactive while
`CALENDAR_ENABLED=false`.

When Calendar is enabled, place Google OAuth desktop credentials at the path
specified by `GOOGLE_CREDENTIALS_FILE`.

## Testing

Run the test suite:

```bash
PYTHONPATH=src python3 -m unittest discover \
  -s tests \
  -p 'test_*.py' \
  -v
```

The current tests cover:

* Configuration generated by the setup wizard
* Relative and complete person destinations
* Default Calendar-disabled behavior
* Calendar enablement
* Invalid Boolean configuration values
* Wizard output for the Calendar switch

## Security

Never commit any of the following:

* Gemini API keys
* Telegram bot tokens
* Telegram chat IDs
* Google OAuth credentials
* Google OAuth access or refresh tokens
* `rclone.conf`
* Real documents
* Private configuration files
* Processing logs containing personal information

The repository `.gitignore` excludes the standard locations for these files,
but configuration should still be reviewed before every public push.

Documents may contain highly sensitive personal information. Consider:

* Running the sorter on a private server
* Restricting filesystem permissions
* Encrypting storage
* Limiting access to logs
* Reviewing third-party API privacy policies
* Keeping backups of original documents
* Testing with copies before enabling automated movement

## Known limitations

* The current storage backend is `rclone`.
* The application currently runs as a continuous sorter process.
* There is not yet a web dashboard or mobile monitoring application.
* There is not yet an automatic local-printer integration.
* AI classifications can be incorrect and should be reviewed.
* Calendar detection depends on the quality and clarity of the document.
* Scanned documents may require readable text or OCR before analysis.

## Roadmap

Planned areas include:

* Additional storage providers
* Improved installation and update workflows
* Monitoring dashboard and mobile status view
* Queue, retry, and failure management
* Local and email printing workflows
* Expanded tests
* More configurable document-processing rules
* Improved OCR and document validation
* Container deployment support

## License

This project is licensed under the MIT License. See [LICENSE](LICENSE).
