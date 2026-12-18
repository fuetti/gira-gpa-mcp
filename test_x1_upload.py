"""Run the whole x1_upload flow against a local mock X1 on 127.0.0.1. Usage: python test_x1_upload.py <export.zip>"""
import base64
import io
import sys
import tempfile
import threading
import urllib.request
from http.server import BaseHTTPRequestHandler, HTTPServer
import zipfile
from pathlib import Path

import x1_upload
from gira_logic import config, upload

config.CONFIG_FILE = Path("no-such-config")  # never use a real login or fingerprint in tests

export = Path(sys.argv[1]).read_bytes()
state = {"project": export, "posts": [], "status": 200}


class Mock(BaseHTTPRequestHandler):
    def log_message(self, *a):
        pass

    def do_GET(self):
        self.send_response(200)
        self.end_headers()
        self.wfile.write(state["project"])

    def do_POST(self):
        body = self.rfile.read(int(self.headers["Content-Length"]))
        state["posts"].append((self.path, self.headers["Content-Type"], self.headers["Authorization"], body))
        if state["status"] == 302:
            self.send_response(302)
            self.send_header("Location", "/elsewhere")
        else:
            self.send_response(state["status"])
        self.end_headers()


srv = HTTPServer(("127.0.0.1", 0), Mock)
threading.Thread(target=srv.serve_forever, daemon=True).start()
base = f"http://127.0.0.1:{srv.server_port}"


def fetch(*_):
    return urllib.request.urlopen(base).read()


def send(url, *rest):  # keep path and query, point at the mock
    return upload.send_import(base + url.split(":4433", 1)[1], *rest)


ok = True


def check(cond, text):
    global ok
    ok &= bool(cond)
    print(("PASS " if cond else "FAIL ") + text)


with tempfile.TemporaryDirectory() as tmp:
    def go(answers, args=()):
        it = iter(answers)
        return x1_upload.run(list(args), ask=lambda _: next(it), fetch=fetch, send=send, host="127.0.0.1",
                             user="user", password="test-pass-not-real", backup_dir=Path(tmp, str(len(state["posts"])) + str(go.n)), wait=0)
    go.n = 0
    for answers in (["nein"], [x1_upload.ACKNOWLEDGE, "ja"]):
        go.n += 1
        check(go(answers) == 1 and not state["posts"], f"nothing is sent after answers {answers}")
    good = [x1_upload.ACKNOWLEDGE, upload.CONFIRM_PHRASE]
    go.n += 1
    check(go(good) == 0 and len(state["posts"]) == 1, "confirmed upload sends one request")
    path, ctype, auth, body = state["posts"][0]
    check(path == "/service/configuration/operations/import", "path as GPA uses it, no query flags")
    check(ctype == "application/octet-stream" and auth == "Basic " + base64.b64encode(b"user:test-pass-not-real").decode(),
          "headers as GPA sends them")
    check(body == export, "test 1 sends the device's export byte for byte")
    check(any(p.read_bytes() == export for p in Path(tmp).rglob("x1_backup_*.zip")), "backup was written")
    for status in (500, 302):
        state["status"], n = status, len(state["posts"])
        go.n += 1
        check(go(good) == 1 and len(state["posts"]) == n + 1, f"HTTP {status}: reported as failure, sent once only")

    # state checks: the edited file must start from what the device runs now
    from gira_logic.edit import EditError, LogicEditor
    state["status"] = 200
    state["project"] = export
    editor = LogicEditor(export)
    editor.apply([{"op": "create_page", "name": "Mock test page"}])
    edited = Path(tmp, "edited.zip")
    edited.write_bytes(editor.to_bytes())

    def attempt(answers, args, expected, sent, text):
        n = len(state["posts"])
        go.n += 1
        check(go(answers, args) == expected and len(state["posts"]) == n + sent, text)

    attempt(good, [str(edited)], 0, 1, "file edited from the current state is sent")
    check(b"gira-mcp-base" not in state["posts"][-1][3], "the state marker is not part of the upload")
    other = LogicEditor(export)
    other.apply([{"op": "create_page", "name": "Changed elsewhere"}])
    state["project"] = upload.build_upload_plan(other.to_bytes(), export).payload
    attempt(good, [str(edited)], 1, 0, "outdated file is refused")
    attempt(["nein"] + good, [str(edited), "--force"], 1, 0, "--force still needs its own confirmation")
    attempt([x1_upload.OVERRIDE] + good, [str(edited), "--force"], 0, 1, "--force with confirmation sends")
    state["project"] = export
    old, new = upload.Archive(export).project.split("$")[1], "99999999-0000-4000-8000-000000000000"
    buf = io.BytesIO()
    with zipfile.ZipFile(io.BytesIO(export)) as a, zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as b:
        for name in a.namelist():
            b.writestr(name.replace(old, new), a.read(name))
    foreign = Path(tmp, "foreign.zip")
    foreign.write_bytes(buf.getvalue())
    attempt(good, ["--restore", str(foreign)], 1, 0, "backup of another project is refused")

    delay = next((p, n) for p in LogicEditor(export).project().pages.values() for n in p.nodes.values()
                 if n.type.endswith(".Delay"))
    try:
        LogicEditor(export).apply([{"op": "set_node", "page": delay[0].id, "node": delay[1].id,
                                    "values": {"Delay": "soon"}}])
        check(False, "editor refuses a bad value")
    except EditError:
        check(True, "editor refuses a bad value")

srv.shutdown()
print("ALL PASS" if ok else "FAILED")
sys.exit(0 if ok else 1)
