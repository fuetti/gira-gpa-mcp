"""Unit tests for small analysis and masking rules. Usage: python test_analysis.py"""
import sys
from types import SimpleNamespace as NS

from gira_logic import config, edit, knx, livepage, server

config.CONFIG_FILE = __import__("pathlib").Path("no-such-config")  # never use a real login in tests
ok = True


def check(cond, text):
    global ok
    ok &= bool(cond)
    print("PASS" if cond else "FAIL", text)


check(knx._matches("1/2/3", "1") and knx._matches("1/2/3", "1/2/") and not knx._matches("10/2/3", "1")
      and not knx._matches("1/20/3", "1/2"), "group address prefix compares whole levels")
check(livepage.stamp(livepage.parse_time("2026-01-31T13:00:00+01:00")) == "2026-01-31T12:00:00.000Z",
      "times are shown in UTC")
stamps = [edit._now() for _ in range(2000)]
check(len(set(stamps)) == len(stamps) and stamps == sorted(stamps), "creation times are strictly increasing")
for text in ("?access_key=zzz123", "?a=1&pass=zzz123", "X-Auth: zzz123", '{"password": "zzz 123"}'):
    check("zzz" not in livepage.mask(text) and "123" not in livepage.mask(text), f"masked: {text.split('zzz')[0]}")
check(livepage.mask_value("Kennwort", "zzz") == "***" and livepage.mask_value("Key", "zzz") == "***"
      and livepage.mask_value("Value", "zzz") == "zzz", "secret port names")
try:
    server.t_x1_read({"command": "getLogfile"})
    check(False, "x1_read refuses commands outside its list")
except ValueError:
    check(True, "x1_read refuses commands outside its list")
print("ALL PASS" if ok else "FAILED")
sys.exit(0 if ok else 1)
