"""Offline test of gira_logic.live against a local mock of the X1 /webservice endpoint (no real device is contacted).

Checks: salted login, session cookie required, logic page fetch/flatten/watch, and that state-changing commands are
refused by the client and never reach the server.
"""
import json
import sys
import threading
import time
from http.cookies import SimpleCookie
from http.server import BaseHTTPRequestHandler, HTTPServer

sys.path.insert(0, ".")
from gira_logic import live  # noqa: E402
from gira_logic import config  # noqa: E402

config.CONFIG_FILE = __import__("pathlib").Path("no-such-config")  # never use a real login in tests

PASSWORD = "test-pass-not-real"
SALT, SSALT = "abc123", "sess456"
received: list[str] = []
state = {"sessions": set(), "tick": 0}


class H(BaseHTTPRequestHandler):
    def log_message(self, *a):
        pass

    def _reply(self, obj, cookie=None):
        b = json.dumps(obj).encode()
        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        if cookie:
            self.send_header("Set-Cookie", f"sid={cookie}; Path=/")
        self.send_header("Content-Length", str(len(b)))
        self.end_headers()
        self.wfile.write(b)

    def do_POST(self):
        assert self.path == "/webservice"
        req = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
        cmd, data = req["command"], req.get("data")
        received.append(cmd)
        if "data" in req and data is None:  # the real X1 answers this to "data": null
            return self._reply({"error": "ERR_COMMUNICATION", "id": "234"})
        c = SimpleCookie(self.headers.get("Cookie", ""))
        authed = "sid" in c and c["sid"].value in state["sessions"]
        if cmd == "getPasswordSalt":
            return self._reply({"data": {"salt": SALT, "sessionSalt": SSALT}})
        if cmd == "doAuthenticateSession":
            if data["token"] == live.password_token(PASSWORD, SALT, SSALT):
                state["sessions"].add("S1")
                return self._reply({"data": {}}, cookie="S1")
            return self._reply({"error": "bad login", "id": "220"})
        if not authed:
            return self._reply({"error": "no session", "id": "215"})
        if cmd == "getLogicEnginePage":
            state["tick"] += 1
            step = min(state["tick"], 3)
            return self._reply({"data": {"content": [
                {"type": "panel", "title": "Logic engine", "content": [
                    {"type": "text", "text": f"Step {step}: Zisterne Fuellstand"},
                    {"type": "table", "rows": [["Ventil", "AUF" if step >= 2 else "ZU"]]}]}]}})
        if cmd == "doCloseSession":
            state["sessions"].discard("S1")
            return self._reply({"data": {}})
        return self._reply({"data": {"echo": cmd}})


def main():
    srv = HTTPServer(("127.0.0.1", 0), H)
    port = srv.server_address[1]
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    ok = True

    def check(name, cond):
        nonlocal ok
        print(("PASS " if cond else "FAIL ") + name)
        ok &= bool(cond)

    # wrong password is rejected
    bad = live.X1Web("127.0.0.1", "device", "wrong", use_https=False, port=port)
    try:
        bad.login()
        check("wrong password rejected", False)
    except live.X1WebError:
        check("wrong password rejected", True)

    w = live.X1Web("127.0.0.1", "device", PASSWORD, use_https=False, port=port)
    txt = live.flatten_page(w.logic_page())
    check("login + logic page", "Zisterne Fuellstand" in txt and "Ventil" in txt)

    live.MIN_POLL_SECONDS = 0.2  # the real minimum is 5 s
    snaps = list(w.watch_logic_page(seconds=0.5, interval=0.2))
    check("watch polls repeatedly", 2 <= len(snaps) <= 4 and "Ventil" in live.flatten_page(snaps[-1][1]))

    for cmd in ("restartLogicEngine", "DiagnosticSetValue", "factoryReset", "setAppValue", "somethingUnknown"):
        n_before = len(received)
        try:
            w.request(cmd, {})
            check(f"{cmd} refused", False)
        except live.X1WebError:
            check(f"{cmd} refused and not sent", len(received) == n_before)

    w.logout()
    check("no state-changing command reached the server",
          not {"restartLogicEngine", "DiagnosticSetValue", "factoryReset", "setAppValue"} & set(received))
    srv.shutdown()
    print("ALL PASS" if ok else "SOME FAILED")
    sys.exit(0 if ok else 1)


if __name__ == "__main__":
    main()
