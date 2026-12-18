"""Read the logic page of the Gira X1 web interface (read-only).

    python x1_logic.py --setup     once, run by you: trust the X1 certificate and store the login
    python x1_logic.py             print the logic page
"""
import getpass
import hashlib
import ipaddress
import json
import os
import ssl
import sys

from gira_logic import live, livepage


def fingerprint(host: str) -> str:
    pem = ssl.get_server_certificate((host, 443))
    return hashlib.sha256(ssl.PEM_cert_to_DER_cert(pem)).hexdigest()


def read_page(web: "live.X1Web") -> str:
    try:
        return live.flatten_page(livepage.mask_tree(web.logic_page())) or "(Logik-Seite ist leer)"
    finally:
        web.logout()


def setup() -> int:
    if not sys.stdin.isatty():
        print("--setup bitte selbst in einem Terminal ausführen.")
        return 2
    host = os.environ.get("X1_HOST") or input("IP des X1: ").strip()
    if not ipaddress.ip_address(host).is_private:
        print("Nur private IP-Adressen (Heimnetz).")
        return 2
    pin = fingerprint(host)
    print("Zertifikat des X1, SHA-256:", ":".join(pin[i:i + 2] for i in range(0, 64, 2)).upper())
    print("Vergleiche das mit der Zertifikatsanzeige deines Browsers.")
    if input('Tippe "vertrauen", wenn es übereinstimmt: ').strip() != "vertrauen":
        print("Abgebrochen.")
        return 1
    user = input("X1-Benutzer (leer = device): ").strip() or "device"
    password = getpass.getpass("X1-Passwort: ")
    web = live.X1Web(host, user, password, cert_sha256=pin)
    try:
        web.call("getDeviceInfo")  # proves that the login works, independent of the logic engine
    finally:
        web.logout()
    print("Anmeldung funktioniert.")
    live.CONFIG_FILE.write_text(f"host={host}\nuser={user}\npassword={password}\ncert_sha256={pin}\n",
                                encoding="utf-8")
    print(f"Gespeichert in {live.CONFIG_FILE} (Passwort im Klartext; löschen widerruft den Zugriff).")
    try:
        print(read_page(live.X1Web())[:600])
    except live.X1WebError as e:
        print(f"Die Logik-Seite antwortet nicht: {e}")
    return 0


def main() -> int:
    sys.stdout.reconfigure(errors="replace")
    try:
        if sys.argv[1:] == ["--setup"]:
            return setup()
        cfg = live.load_config()
        missing = [k for k in ("host", "password", "cert_sha256") if k not in cfg]
        if missing:
            print(f"In {live.CONFIG_FILE} fehlt: {', '.join(missing)}")
            return 2
        print(read_page(live.X1Web()))
        return 0
    except (live.X1WebError, OSError, ValueError) as e:
        print(f"Fehler: {e}")
        return 1


if __name__ == "__main__":
    sys.exit(main())
