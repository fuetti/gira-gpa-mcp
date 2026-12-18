"""Read-only retrieval of the active project from a Gira X1 (HTTP GET only, nothing is written)."""
from __future__ import annotations

import base64
import os
import ssl
import urllib.error
import urllib.request


def fetch_export(host: str | None = None, user: str | None = None, password: str | None = None) -> bytes:
    host = host or os.environ.get("X1_HOST")
    user = user or os.environ.get("X1_USER")
    password = password or os.environ.get("X1_PASS")
    if not (host and user and password):
        raise RuntimeError("Set X1_HOST, X1_USER and X1_PASS in the MCP server environment.")
    ctx = ssl.create_default_context()
    ctx.check_hostname = False
    ctx.verify_mode = ssl.CERT_NONE  # X1 uses a self-signed certificate (GPA accepts it as well)
    url = f"https://{host}:4433/service/configuration/operations/export"
    token = base64.b64encode(f"{user}:{password}".encode("utf-8")).decode()
    req = urllib.request.Request(url, headers={"Authorization": "Basic " + token}, method="GET")
    try:
        with urllib.request.urlopen(req, context=ctx, timeout=180) as r:
            return r.read()
    except urllib.error.HTTPError as e:
        raise RuntimeError(f"X1 answered HTTP {e.code} {e.reason}") from None
    except OSError as e:
        raise RuntimeError(f"X1 not reachable: {e}") from None
