"""Upload a project to the Gira X1 - interactive, to be run by you in a terminal. EXPERIMENTAL.

    python x1_upload.py                 test 1: upload the X1's own current project unchanged
    python x1_upload.py edited.zip      upload an edited export (must be based on the current X1 project)
    python x1_upload.py --restore backup.zip   send a saved backup back to the X1

The upload is refused if the file was not edited from what the X1 runs now, changes more than logic, or belongs to
another project. --force overrides that after one more typed confirmation.

Before anything is sent the current project is downloaded and saved as a backup. Connection data comes from the
environment or ~/.gira-x1.conf; what is missing is asked for (the password is not shown).
"""
import getpass
import http.client
import io
import ipaddress
import sys
import time
import zipfile
from collections import Counter
from datetime import datetime
from pathlib import Path

from gira_logic import upload, x1
from gira_logic.config import export_login
from gira_logic.edit import base_fingerprint, fingerprint

BACKUP_DIR = Path(__file__).resolve().parent.parent / "backups"  # outside the public repository
ACKNOWLEDGE = "GPA-PROJEKT IST AKTUELL"
OVERRIDE = "TROTZDEM"


def differences(a: bytes, b: bytes) -> list[str]:
    with zipfile.ZipFile(io.BytesIO(a)) as za, zipfile.ZipFile(io.BytesIO(b)) as zb:
        na, nb = set(za.namelist()), set(zb.namelist())
        return sorted((na ^ nb) | {n for n in na & nb if za.read(n) != zb.read(n)})


def overview(names: list[str]) -> str:
    """Entry counts per area (no content): projects/$p/<area>/..."""
    areas = Counter(n.split("/")[2].split("$")[0] or "projekt" if n.count("/") >= 2 else "projekt" for n in names)
    return ", ".join(f"{k}: {v}" for k, v in areas.most_common()) or "keine"


def run(args, ask=input, fetch=x1.fetch_export, send=upload.send_import, host=None, user=None, password=None,
        backup_dir=BACKUP_DIR, wait=30, attempts=20) -> int:
    force = "--force" in args
    args = [a for a in args if a != "--force"]
    restore = bool(args) and args[0] == "--restore"
    if restore:
        args = args[1:]
    if len(args) > 1 or (restore and not args):
        print(__doc__)
        return 2
    source = Path(args[0]).read_bytes() if args else None

    print(f"1) Sicherung: lade das aktuelle Projekt von {host} ...")
    current = fetch(host, user, password)
    backup_dir.mkdir(parents=True, exist_ok=True)
    backup = backup_dir / f"x1_backup_{datetime.now():%Y%m%d_%H%M%S}.zip"
    with open(backup, "xb") as f:
        f.write(current)
    print(f"   gespeichert: {backup} ({len(current) / 1e6:.1f} MB)")

    print("2) Prüfung und Vorbereitung (es wird noch nichts gesendet) ...")
    problems = []
    if restore:
        payload, url = source, upload.import_url(host)
        upload.self_check(payload)
        if upload.Archive(payload).project != upload.Archive(current).project:
            problems.append("Die Sicherung gehört zu einem anderen Projekt als dem auf dem X1.")
    elif source is None:
        upload.self_check(current)
        payload, url = current, upload.import_url(host)  # exactly what the device just delivered
    else:
        plan = upload.build_upload_plan(source, current, host)
        payload, url = plan.payload, plan.url
        for warning in plan.warnings:
            print("   WARNUNG:", warning)
        base = base_fingerprint(source)
        if base is None:
            problems.append("Die Datei sagt nicht, von welchem Stand sie ausgeht (nicht mit save_project erzeugt).")
        elif base != fingerprint(current):
            problems.append("Die Datei wurde nicht vom aktuellen Stand des X1 aus bearbeitet. Neuere Änderungen "
                            "gingen verloren. Neu laden (load_project x1) und erneut bearbeiten.")
        if plan.outside_logic:
            problems.append(f"{len(plan.outside_logic)} Einträge außerhalb der Logik würden mit hochgeladen.")
    changed = differences(current, payload)
    print(f"   Unterschiede zum Gerätestand: {len(changed)} Einträge ({overview(changed)})")
    print(f"   Anfrage: POST {url}  ({len(payload) / 1e6:.1f} MB)")
    for problem in problems:
        print("   PROBLEM:", problem)
    if problems and not force:
        print("Abgebrochen, nichts gesendet.")
        return 1
    if problems and ask(f'Tippe "{OVERRIDE}", um die Probleme oben zu übergehen: ').strip() != OVERRIDE:
        print("Abgebrochen, nichts gesendet.")
        return 1

    print(f"""
ACHTUNG: Ungetestet. Wie der X1 einen Import verarbeitet, ist unbekannt. Im Fehlerfall können Logik, Alarm- oder
Wasserfunktionen oder Benutzeranmeldungen ausfallen. Der sichere Rückweg ist eine Inbetriebnahme mit GPA aus einem
AKTUELLEN Projekt. Hast du das nicht, können Änderungen am X1 unwiederbringlich verloren gehen.
""")
    if ask(f'Tippe "{ACKNOWLEDGE}", wenn du so ein Projekt samt Projektpasswort hast: ').strip() != ACKNOWLEDGE:
        print("Abgebrochen, nichts gesendet.")
        return 1
    confirmation = ask(f'Tippe "{upload.CONFIRM_PHRASE}", um jetzt zu senden: ').strip()
    if confirmation != upload.CONFIRM_PHRASE:
        print("Abgebrochen, nichts gesendet.")
        return 1

    print("3) Sende ...")
    try:
        status, text = send(url, payload, user, password, confirmation)
    except (OSError, http.client.HTTPException) as e:
        print(f"   Verbindungsfehler: {e}\n   Zustand des X1 UNBEKANNT. Nicht wiederholen, erst Gerät und GPA prüfen.")
        return 1
    print(f"   HTTP {status}" + (f": {text[:1000]}" if text.strip() else ""))
    if not 200 <= status < 300:
        print("   Abgelehnt. Prüfe trotzdem, ob Logik und Anmeldung noch funktionieren.")
    elif status == 202:
        print("   Angenommen MIT WARNUNGEN.")

    print("4) Kontrolle: warte auf den X1 und lade das Projekt erneut ...")
    for _ in range(attempts):
        time.sleep(wait)
        try:
            after = fetch(host, user, password)
            break
        except RuntimeError as e:
            print("   noch nicht erreichbar:", e)
    else:
        print(f"   Der X1 antwortet nicht. Sicherung: {backup}. Gerät prüfen und mit GPA in Betrieb nehmen.")
        return 1
    print(f"   gegenüber dem Gesendeten abweichend: {overview(differences(payload, after))}")
    print(f"   gegenüber der Sicherung abweichend:  {overview(differences(current, after))}")
    print("Jetzt prüfen: Logik läuft, App-/Web-Anmeldung geht, GPA verbindet sich.")
    return 0 if 200 <= status < 300 else 1


def main() -> int:
    if not sys.stdin.isatty():
        print("Nur interaktiv in einem Terminal ausführbar.")
        return 2
    host, user, password, _ = export_login()
    host = host or input("IP des X1: ").strip()
    try:
        private = ipaddress.ip_address(host).is_private
    except ValueError:
        private = False
    if not private:
        print("Nur private IP-Adressen (Heimnetz).")
        return 2
    if not export_login(host)[3]:
        print("Kein Zertifikats-Fingerabdruck hinterlegt, es wird nichts gesendet. "
              "Erst 'python x1_logic.py --setup' ausführen.")
        return 2
    user = user or input("X1-Benutzer: ").strip()
    password = password or getpass.getpass("X1-Passwort: ")
    try:
        return run(sys.argv[1:], host=host, user=user, password=password)
    except (NotImplementedError, RuntimeError, OSError, ValueError, zipfile.BadZipFile,
            http.client.HTTPException) as e:
        print(f"Abbruch: {type(e).__name__}: {e}")
        return 1


if __name__ == "__main__":
    sys.exit(main())
