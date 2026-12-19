"""Upload a project to the Gira X1 - interactive, to be run by you in a terminal. EXPERIMENTAL.
(The MCP tools x1_upload / x1_upload_confirm do the same from anywhere, approved with a one-time code.)

    python x1_upload.py                 test 1: upload the X1's own current project unchanged
    python x1_upload.py edited.zip      upload an edited export (must be based on the current X1 project)
    python x1_upload.py --restore backup.zip   send a saved backup back to the X1
    python x1_upload.py --setup-code    once: set up the one-time code that approves uploads through MCP

The upload is refused if the file was not edited from what the X1 runs now, changes more than logic and new KNX data points (add_datapoint), or belongs to
another project. --force overrides that after one more typed confirmation.

Before anything is sent the current project is downloaded and saved as a backup. Connection data comes from the
environment or ~/.gira-x1.conf; what is missing is asked for (the password is not shown).
"""
import getpass
import http.client
import ipaddress
import sys
import time
import zipfile
from pathlib import Path

from gira_logic import deploy, totp, upload, x1
from gira_logic.config import export_login

ACKNOWLEDGE = "GPA-PROJEKT IST AKTUELL"
OVERRIDE = "TROTZDEM"


def run(args, ask=input, fetch=x1.fetch_export, send=upload.send_import, host=None, user=None, password=None,
        backup_dir=deploy.BACKUP_DIR, wait=30, attempts=20) -> int:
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
    backup = deploy.backup_current(current, backup_dir)
    print(f"   gespeichert: {backup} ({len(current) / 1e6:.1f} MB)")

    print("2) Prüfung und Vorbereitung (es wird noch nichts gesendet) ...")
    p = deploy.prepare(current, backup, source, restore, host)
    for warning in p.warnings:
        print("   WARNUNG:", warning)
    print(f"   Unterschiede zum Gerätestand: {len(p.changed)} Einträge ({deploy.overview(p.changed)})")
    print(f"   Anfrage: POST {p.url}  ({len(p.payload) / 1e6:.1f} MB)")
    for problem in p.problems:
        print("   PROBLEM:", problem)
    if p.problems and not force:
        print("Abgebrochen, nichts gesendet.")
        return 1
    if p.problems and ask(f'Tippe "{OVERRIDE}", um die Probleme oben zu übergehen: ').strip() != OVERRIDE:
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

    ok = deploy.send_and_verify(p, send, fetch, (host, user, password), confirmation, print, wait, attempts)
    return 0 if ok else 1


def setup_code(ask=input) -> int:
    if totp.configured() and ask('Es gibt schon einen Code. "ersetzen" tippen, um ihn zu ersetzen: ').strip() != "ersetzen":
        print("Unverändert.")
        return 1
    secret = totp.new_secret()
    print("Lege in deiner Authenticator-App einen Eintrag an (zeitbasiert, Schlüssel manuell eingeben):\n"
          f"   Name:      Gira X1 Upload\n   Schlüssel: {secret}\n   (oder als Link: {totp.uri(secret)})\n"
          "Schlüssel niemandem zeigen und nicht in einen Chat kopieren.")
    if totp.matching_step(secret, ask("Zur Kontrolle den 6-stelligen Code aus der App: ").replace(" ", ""),
                          time.time()) is None:
        print("Code passt nicht, nichts gespeichert.")
        return 1
    totp.save_secret(secret)
    print(f"Gespeichert in {totp.KEY_FILE}. Ab jetzt gibt dieser Code Uploads frei.")
    return 0


def main() -> int:
    if not sys.stdin.isatty():
        print("Nur interaktiv in einem Terminal ausführbar.")
        return 2
    if sys.argv[1:] == ["--setup-code"]:
        return setup_code()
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
