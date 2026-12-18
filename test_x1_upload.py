"""Run the whole x1_upload flow against a local mock X1 on 127.0.0.1. Usage: python test_x1_upload.py <export.zip>"""
import base64
import sys
import tempfile
import threading
import urllib.request
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path

import x1_upload
from gira_logic import upload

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

srv.shutdown()
print("ALL PASS" if ok else "FAILED")
sys.exit(0 if ok else 1)
