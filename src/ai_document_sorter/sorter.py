import os
import re
import json
import time
import subprocess
from google import genai
from .calendar_integration import create_calendar_event
from .config import load_calendar_settings, load_settings
from pathlib import Path
from dotenv import load_dotenv
from google import genai

# =========================
# CONFIG
# =========================

load_dotenv(Path.cwd() / ".env")

API_KEY = os.getenv("GEMINI_API_KEY")
MODEL = os.getenv("GEMINI_MODEL", "gemini-2.5-flash-lite")

SETTINGS = load_settings()
CALENDAR_SETTINGS = load_calendar_settings()
REMOTE_SCAN = SETTINGS.remote_scan
REMOTE_SORTED = SETTINGS.remote_sorted
PERSON_FOLDERS = SETTINGS.person_folders
FALLBACK_PERSON = SETTINGS.fallback_person
TMP_DIR = SETTINGS.temp_dir


TMP_DIR.mkdir(parents=True, exist_ok=True)

if not API_KEY:
    raise ValueError("GEMINI_API_KEY is missing. Configure it in .env or through the environment.")

client = genai.Client(api_key=API_KEY)


# =========================
# HELPERS
# =========================

def run(cmd):
    result = subprocess.run(cmd, shell=True, text=True, capture_output=True)
    if result.returncode != 0:
        raise RuntimeError(result.stderr.strip())
    return result.stdout.strip()


def safe_filename(text):
    if not text:
        return "Unbekannt"

    text = str(text).strip()
    text = re.sub(r"[^\w\s\-.äöüÄÖÜß]", "", text)
    text = re.sub(r"\s+", "_", text)
    return text[:120]


def list_pdfs():
    out = run(f'rclone lsf "{REMOTE_SCAN}" --files-only')
    return [x for x in out.splitlines() if x.lower().endswith(".pdf")]


def download_pdf(filename, retries=6, wait_seconds=10):
    """
    Copy the PDF from OneDrive/rclone to a local temp file.
    Retries are important because scanners/OneDrive may show a file before
    it is fully available.
    """
    local_path = TMP_DIR / filename
    last_error = None

    for attempt in range(1, retries + 1):
        try:
            if local_path.exists():
                local_path.unlink()

            print(f"Downloading PDF attempt {attempt}/{retries}: {filename}")
            run(f'rclone copyto "{REMOTE_SCAN}/{filename}" "{local_path}"')

            if local_path.exists() and local_path.stat().st_size > 0:
                return local_path

            last_error = "Downloaded file is missing or empty."

        except Exception as e:
            last_error = e
            print(f"Download attempt {attempt}/{retries} failed: {e}")

        if attempt < retries:
            print(f"Waiting {wait_seconds} seconds before retrying download...")
            time.sleep(wait_seconds)

    raise RuntimeError(f"Could not download PDF after {retries} attempts: {last_error}")


def extract_json(text):
    text = text.strip()
    text = text.replace("```json", "").replace("```", "").strip()

    start = text.find("{")
    end = text.rfind("}")

    if start == -1 or end == -1:
        raise ValueError(f"No JSON found in Gemini response: {text}")

    return json.loads(text[start:end + 1])


# =========================
# AI ANALYSIS
# =========================

def analyze_pdf(local_path):
    uploaded = client.files.upload(file=str(local_path))

    allowed_persons_text = "\n".join(
        f"- {person}" for person in PERSON_FOLDERS
    )
    example_person = next(
        (
            person
            for person in PERSON_FOLDERS
            if person != FALLBACK_PERSON
        ),
        FALLBACK_PERSON,
    )
    prompt = """
You are an expert German scanned document sorting assistant.

Analyze this PDF and return ONLY valid JSON. No markdown. No explanation.

Allowed persons:
__ALLOWED_PERSONS__

Allowed categories:
- Persoenliche_Dokumente
- Jobcenter
- Agentur_fuer_Arbeit
- Auslaenderbehoerde
- Landratsamt
- BAMF
- Standesamt
- Schule_Kita
- Arbeit_Lohn
- Krankenkasse
- Medizin_Arzt
- Bank_Finanzen
- Versicherung
- Wohnung_Miete
- Steuern_Finanzamt
- Rechnung
- Vertrag
- Auto_Fuehrerschein
- Gericht_Polizei
- Rente_Soziales
- Kirche_Religion
- Sonstiges

Category rules:
- category must be exactly one of the allowed categories.
- Never invent a new category.
- Avoid Sonstiges unless no listed category fits.
- Actual personal identity/status documents such as passports, IDs, Aufenthaltstitel/residence permit cards, Fiktionsbescheinigung, Einbuergerungsurkunde/naturalization papers, birth certificates, marriage certificates, and citizenship papers = Persoenliche_Dokumente.
- Jobcenter letters, Bürgergeld, SGB II, Bedarfsgemeinschaft, Unterkunftskosten, Mitwirkung, Bescheid = Jobcenter.
- Agentur für Arbeit, Arbeitslosengeld, Vermittlung, Berufsberatung = Agentur_fuer_Arbeit.
- Letters, appointments, requests, decisions, or general correspondence from Auslaenderbehoerde about residence, visa, Aufenthalt, documents, or appointments = Auslaenderbehoerde. But if the scanned PDF is the actual Aufenthaltstitel, Fiktionsbescheinigung, passport, ID, or certificate itself, use Persoenliche_Dokumente.
- Landratsamt, Landkreis, Bürgerbüro, local authority letters not fitting another category = Landratsamt.
- BAMF, asylum, refugee status, integration course decisions = BAMF.
- Standesamt, birth/marriage/death certificates = Standesamt.
- School, Kita, kindergarten, Zeugnis, Schulbescheinigung = Schule_Kita.
- Employer letters, salary slips, payslips, work contracts, employment = Arbeit_Lohn.
- AOK, health insurance, Pflegekasse, Krankenkasse letters = Krankenkasse.
- Doctor letters, medical reports, prescriptions, hospital, appointments = Medizin_Arzt.
- Bank accounts, statements, payments, loans, financial letters = Bank_Finanzen.
- Insurance policies, claims, liability, car insurance, household insurance = Versicherung.
- Rent, landlord, Nebenkosten, Betriebskosten, Heizkosten, Mietvertrag = Wohnung_Miete.
- Finanzamt, tax, Steuerbescheid, tax ID = Steuern_Finanzamt.
- Invoices and payment requests = Rechnung.
- General contracts and agreements = Vertrag.
- Car documents, driving license, vehicle registration, TÜV, fines related to driving = Auto_Fuehrerschein.
- Court, police, fines, legal cases, official penalties = Gericht_Polizei.
- Pension, social benefits not Jobcenter, Familienkasse, Kindergeld, Wohngeld = Rente_Soziales.
- Mosque/church/religious community letters = Kirche_Religion.

Other rules:
- person must be exactly one of the allowed persons.
- If unsure about the person, use __FALLBACK_PERSON__.
- date must be the document date in YYYY-MM-DD.
- If no document date is visible, use null.
- title_de should be a clean German file title, max 8 words.
- title_de should describe the actual document, not just the sender.
- confidence must be between 0 and 1.

Examples:
- Syrian passport for __EXAMPLE_PERSON__ = category Persoenliche_Dokumente, title_de Syrischer Reisepass
- Jobcenter request for documents = category Jobcenter, title_de Mitwirkung Unterlagenanforderung
- AOK health insurance letter = category Krankenkasse, title_de Schreiben Krankenkasse
- payslip = category Arbeit_Lohn, title_de Lohnabrechnung
- utility/rent cost statement = category Wohnung_Miete, title_de Betriebskostenabrechnung
- bank statement = category Bank_Finanzen, title_de Kontoauszug

Calendar event and deadline rules:
- Detect a calendar event if the document contains a date/time where the user must do something.
- This includes real appointments, payment deadlines, document submission deadlines, response deadlines, objection/appeal deadlines, authority deadlines, and medical/legal/school appointments.
- A date alone is NOT enough. A valid event/deadline needs:
  1. a date or calculable deadline,
  2. an action/obligation,
  3. the date must belong to that action.

Strong deadline/payment indicators:
- bis
- bis zum
- bis spätestens
- spätestens
- spätestens am
- spätestens bis
- Ihre Zahlung erwarte ich bis
- wir erwarten Ihre Zahlung bis
- zahlen Sie bis
- zahlen Sie spätestens bis
- zu zahlen bis
- zahlbar bis
- fällig am
- fällig bis
- faellig am
- faellig bis
- Fälligkeit
- Faelligkeit
- Zahlungsfrist
- Zahlungsziel
- Zahlungstermin
- Zahlungseingang bis
- muss bis eingehen
- muss spätestens eingehen
- muss spaetestens eingehen
- zu überweisen bis
- zu ueberweisen bis
- überweisen Sie bis
- ueberweisen Sie bis
- begleichen Sie bis
- auszugleichen bis
- Forderung ist fällig
- Forderung ist faellig
- Betrag ist fällig
- Betrag ist faellig
- Restbetrag ist fällig
- Restbetrag ist faellig
- Mahnung
- Zahlungserinnerung
- letzte Mahnung
- letzte Frist
- Nachfrist
- Frist
- Fristablauf
- Frist endet am
- Frist bis
- innerhalb der Frist
- innerhalb von
- binnen
- binnen 7 Tagen
- binnen 14 Tagen
- innerhalb von 7 Tagen
- innerhalb von 14 Tagen
- nach Zugang dieses Schreibens
- nach Erhalt dieses Schreibens

Authority/document obligation indicators:
- reichen Sie bis ein
- reichen Sie die Unterlagen bis ein
- einzureichen bis
- nachzureichen bis
- legen Sie bis vor
- legen Sie die Unterlagen bis vor
- vorzulegen bis
- senden Sie bis
- übersenden Sie bis
- uebersenden Sie bis
- antworten Sie bis
- Rückmeldung bis
- Rueckmeldung bis
- Stellungnahme bis
- Widerspruchsfrist
- Einspruchsfrist
- Anhörungsfrist
- Anhoerungsfrist
- Mitwirkung bis
- Mitwirkungspflicht
- fehlende Unterlagen bis
- Unterlagen nachreichen bis
- Nachweise bis
- Nachweis einreichen bis
- Antrag bis
- Formular bis
- Termin zur Abgabe

Appointment indicators:
- Termin am
- Ihr Termin
- Vorsprache am
- erscheinen Sie am
- persönliches Erscheinen
- persoenliches Erscheinen
- Einladung zum Termin
- Besprechung am
- Untersuchung am
- Arzttermin
- Gerichtstermin
- Anhörung am
- Anhoerung am
- Beratungstermin
- Gespräch am
- Gespraech am
- um ... Uhr
- Beginn
- findet statt am
- findet statt um

Consequence indicators:
- andernfalls
- falls nicht
- wenn Sie nicht
- bei Nichtzahlung
- bei Fristversäumnis
- bei Fristversaeumnis
- sonst
- ansonsten
- kann eingestellt werden
- kann abgelehnt werden
- wird angemahnt
- Mahngebühren
- Mahngebuehren
- Vollstreckung
- Inkasso
- Säumniszuschlag
- Saeumniszuschlag
- Leistung wird versagt
- Leistung wird entzogen
- Nachteile entstehen
- rechtliche Folgen

Usually NOT a calendar event/deadline:
- document date / letter date / Schreiben vom
- Bescheid vom
- Rechnungsdatum
- Ausstellungsdatum
- Druckdatum
- Bearbeitungsdatum
- Leistungszeitraum
- Zeitraum vom ... bis ...
- gültig ab / gueltig ab
- gültig bis / gueltig bis, unless the user must act before that date
- Geburtsdatum
- Kundennummer
- Aktenzeichen
- Rechnungsnummer
- Vertragsbeginn
- Vertragsende, unless action is required
- Kontoauszug date
- Buchungstag
- Wertstellung
- Abrechnungszeitraum

Examples that ARE calendar events/deadlines:
- "Ihr Termin ist am 28.03.2026 um 10:30 Uhr."
- "Bitte erscheinen Sie am 15.04.2026 um 09:00 Uhr."
- "Vorladung am 03.06.2026, 13:45 Uhr."
- "Bitte reichen Sie die Unterlagen bis 28.03.2026 ein."
- "Die Zahlung ist fällig am 01.04.2026."
- "Ihre Zahlung erwarte ich bis 09.06.2026."
- "Zahlbar bis 09.06.2026."
- "Antworten Sie innerhalb von 14 Tagen." only if the document date is clear enough to calculate the deadline.

Examples that are NOT calendar events/deadlines:
- "Schreiben vom 22.05.2026."
- "Rechnungsdatum: 01.06.2026."
- "Leistungszeitraum vom 01.05.2026 bis 31.05.2026."
- "Betrag: 50,00 EUR" without a due date.
- "Bescheid vom 22.05.2026."

For appointments:
- Use the real appointment time if visible.
- If no end time is written, use null.

For deadlines without an exact time:
- Set calendar_event.has_event to true.
- Set start_time to "09:00".
- Set end_time to "09:15".
- Use a clear title like "Frist: Unterlagen einreichen" or "Zahlungsfrist: Rechnung bezahlen".

Use date format YYYY-MM-DD.
Use time format HH:MM.
If location is visible, include it.
calendar_event.confidence must be between 0 and 1.
If calendar_event.has_event is true, include the exact short sentence proving the deadline/appointment in deadline_evidence.
If no event/deadline is detected, deadline_evidence must be null.

Return exactly this JSON structure:
{
  "person": "__FALLBACK_PERSON__",
  "date": null,
  "category": "Sonstiges",
  "title_de": "Unbekanntes Dokument",
  "confidence": 0.5,
  "deadline_evidence": null,
  "calendar_event": {
    "has_event": false,
    "title": null,
    "date": null,
    "start_time": null,
    "end_time": null,
    "location": null,
    "description": null,
    "confidence": 0.0
  }
}
"""
    prompt = (
        prompt.replace(
            "__ALLOWED_PERSONS__",
            allowed_persons_text,
        )
        .replace(
            "__FALLBACK_PERSON__",
            FALLBACK_PERSON,
        )
        .replace(
            "__EXAMPLE_PERSON__",
            example_person,
        )
    )

    response = client.models.generate_content(
        model=MODEL,
        contents=[prompt, uploaded],
    )

    return extract_json(response.text)


def analyze_with_retry(local_path, retries=5):
    last_error = None

    for attempt in range(1, retries + 1):
        try:
            print(f"AI analysis attempt {attempt}/{retries}")
            return analyze_pdf(local_path)

        except Exception as e:
            last_error = e
            print(f"AI ERROR attempt {attempt}: {e}")

            if attempt < retries:
                wait_time = attempt * 15
                print(f"Retrying in {wait_time} seconds...")
                time.sleep(wait_time)

    raise RuntimeError(f"AI failed after {retries} attempts: {last_error}")



# =========================
# TELEGRAM NOTIFICATIONS
# =========================

def send_telegram_document(file_path, display_name, caption):
    token = os.getenv("TELEGRAM_BOT_TOKEN")
    chat_id = os.getenv("TELEGRAM_CHAT_ID")

    if not token or not chat_id:
        print("Telegram disabled: TELEGRAM_BOT_TOKEN or TELEGRAM_CHAT_ID missing.")
        return

    try:
        import requests

        url = f"https://api.telegram.org/bot{token}/sendDocument"

        with open(file_path, "rb") as f:
            response = requests.post(
                url,
                data={
                    "chat_id": chat_id,
                    "caption": caption,
                    "parse_mode": "HTML",
                },
                files={
                    "document": (display_name, f, "application/pdf")
                },
                timeout=120,
            )

        if response.status_code == 200:
            print("Telegram document sent.")
        else:
            print(f"Telegram failed: HTTP {response.status_code} - {response.text}")

    except Exception as e:
        print(f"Telegram error: {e}")


# =========================
# PROCESSING
# =========================


def maybe_create_calendar_event(data, source_file_name, saved_file_name):
    """
    Creates a Google Calendar event if Gemini detected a real appointment.
    """

    if not CALENDAR_SETTINGS.enabled:
        print("Google Calendar integration disabled.")
        return None

    event_data = data.get("calendar_event") or {}

    if not event_data.get("has_event"):
        print("No calendar event detected.")
        return None

    try:
        confidence = float(event_data.get("confidence", 0))
    except Exception:
        confidence = 0

    if confidence < 0.80:
        print(f"Calendar event detected, but confidence too low: {confidence}")
        return None

    title = event_data.get("title") or data.get("title_de") or "Termin aus Dokument"
    date = event_data.get("date")
    start_time = event_data.get("start_time")
    end_time = event_data.get("end_time")
    location = event_data.get("location")
    description = event_data.get("description") or ""

    if not date or not start_time:
        print("Calendar event missing date or start_time. Skipping.")
        return None
    deadline_evidence = data.get("deadline_evidence")

    if deadline_evidence:
        description = (
            f"{description}\\n\\n"
            f"Deadline evidence from document:\\n"
            f"{deadline_evidence}"
        ).strip()

    description = (
        f"{description}\\n\\n"
        f"Detected from scanned document:\\n"
        f"Original file: {source_file_name}\\n"
        f"Saved as: {saved_file_name}"
    ).strip()

    dedupe_key = f"{date}_{start_time}_{safe_filename(title)}"

    try:
        created = create_calendar_event(
            title=title,
            date=date,
            start_time=start_time,
            end_time=end_time,
            location=location,
            description=description,
            reminder_minutes=[
                4320,  # 3 days before
                1440,  # 1 day before
                30,    # 30 minutes before
            ],
            dedupe_key=dedupe_key,
        )

        if created:
            print("Google Calendar event created:")
            print(created.get("htmlLink"))
            return created

        print("Google Calendar event skipped or already existed.")
        return None

    except Exception as e:
        print(f"Failed to create Google Calendar event: {e}")
        return None




def get_deadline_review_warning(data):
    """
    Warn if Gemini did NOT create a calendar event, but the document
    still looks like it may contain a deadline, payment, appointment,
    authority request, or important action.
    """
    event_data = data.get("calendar_event") or {}
    if event_data.get("has_event"):
        return None

    combined = " ".join([
        str(data.get("category") or ""),
        str(data.get("title_de") or ""),
        str(data.get("deadline_evidence") or ""),
    ]).lower()

    risky_keywords = [
        "zahlungserinnerung", "zahlung", "zahlen", "zahlbar",
        "zahlungsfrist", "zahlungsziel", "zahlungstermin",
        "fällig", "faellig", "forderung", "mahnung", "mahnbescheid",
        "frist", "nachfrist", "fristablauf", "spätestens", "spaetestens",
        "bis zum", "bis spätestens", "bis spaetestens",
        "einreichen", "nachreichen", "vorlegen", "vorzulegen",
        "unterlagen", "nachweis", "nachweise", "mitwirkung",
        "widerspruch", "einspruch", "anhörung", "anhoerung",
        "termin", "vorsprache", "erscheinen", "vorladung",
        "gerichtstermin", "arzttermin", "vollstreckung", "inkasso",
        "säumniszuschlag", "saeumniszuschlag",
    ]

    risky_categories = [
        "jobcenter", "auslaenderbehoerde", "agentur_fuer_arbeit",
        "krankenkasse", "medizin_arzt", "bank_finanzen",
        "versicherung", "wohnung_miete", "steuern_finanzamt",
        "rechnung", "gericht_polizei", "rente_soziales",
    ]

    category = str(data.get("category") or "").lower()

    if any(word in combined for word in risky_keywords) or category in risky_categories:
        return (
            "⚠️ <b>Bitte manuell prüfen:</b> Gemini hat keinen Kalendertermin erkannt, "
            "aber das Dokument könnte eine Frist, Zahlung, Aufforderung oder einen Termin enthalten."
        )

    return None

def process_file(filename):
    print(f"\nNew PDF: {filename}")

    local_path = download_pdf(filename)

    try:
        data = analyze_with_retry(local_path)

        person = data.get("person", FALLBACK_PERSON)
        if person not in PERSON_FOLDERS:
            person = FALLBACK_PERSON

        date = data.get("date") or time.strftime("%Y-%m-%d")
        category = safe_filename(data.get("category", "Sonstiges"))
        title = safe_filename(data.get("title_de", "Unbekanntes_Dokument"))

        new_name = f"{date}_{person}_{category}_{title}.pdf"
        dest = PERSON_FOLDERS[person]

        print(json.dumps(data, indent=2, ensure_ascii=False))
        print(f"Moving to: {dest}/{new_name}")

        source_move_warning = None

        run(f'rclone copyto "{local_path}" "{dest}/{new_name}"')

        try:
            run(f'rclone moveto "{REMOTE_SCAN}/{filename}" "{REMOTE_SORTED}/{filename}"')
        except Exception as e:
            source_move_warning = str(e)
            print(f"WARNING: Sorted copy was created, but original could not be moved to SortedScan: {e}")

        confidence = data.get("confidence", 0)
        try:
            confidence_percent = round(float(confidence) * 100)
        except Exception:
            confidence_percent = confidence

        review_warning = get_deadline_review_warning(data)

        caption = (
            "📄 <b>New document scanned</b>\n\n"
            f"<b>File:</b> {new_name}\n"
            f"<b>Person:</b> {person}\n"
            f"<b>Category:</b> {category}\n"
            f"<b>Confidence:</b> {confidence_percent}%"
        )

        if data.get("deadline_evidence"):
            caption += f"\n<b>Deadline evidence:</b> {data.get('deadline_evidence')}"

        if source_move_warning:
            caption += (
                "\n\n⚠️ <b>Source move warning:</b> Sorted copy was created, "
                "but the original scan could not be moved to SortedScan. "
                "Check Scan inbox / SortedScan manually."
            )

        if review_warning:
            print("Manual review warning: possible missed deadline/payment/appointment.")
            caption += "\n\n" + review_warning

        send_telegram_document(local_path, new_name, caption)

        maybe_create_calendar_event(
            data=data,
            source_file_name=filename,
            saved_file_name=new_name,
        )

        print("Done.")

    finally:
        if local_path.exists():
            local_path.unlink()


# =========================
# MAIN LOOP
# =========================

def main():
    print("Gemini document sorter started")
    print(f"Watching: {REMOTE_SCAN}")
    print(f"Model: {MODEL}")

    seen = set()

    while True:
        try:
            files = list_pdfs()

            for file in files:
                if file not in seen:
                    try:
                        process_file(file)
                        seen.add(file)

                    except Exception as e:
                        print(f"ERROR processing {file}: {e}")
                        print("File will be retried later.")

        except Exception as e:
            print(f"MAIN ERROR: {e}")

        time.sleep(10)


if __name__ == "__main__":
    main()
