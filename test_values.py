"""Unit test of the parameter value check. Usage: python test_values.py"""
import sys

from gira_logic.values import normalise

GOOD = [("BINARY", True, "TRUE"), ("BOOL", "false", "FALSE"), ("INTEGER", "7", "7"), ("INTEGER", 7.0, "7"),
        ("NUMBER", 5.0, "5"), ("NUMBER", 1e-05, "0.00001"), ("NUMBER", "22.50", "22.5"), ("NUMBER", -3, "-3"),
        ("NUMBER", 0, "0"), ("TIMESPAN", "00:15:00", "00:15:00"), ("TIMESPAN", "1.00:00:00", "1.00:00:00"),
        ("STRING", "a; b", "a; b"), ("ANY", 3, "3"), ("COMPAREOPERATOR", ">=", ">=")]
BAD = [("BINARY", "yes"), ("BINARY", 1), ("INTEGER", "abc; DROP"), ("INTEGER", 1.5), ("INTEGER", True),
       ("BYTE", 300), ("NUMBER", "1,5"), ("NUMBER", float("nan")), ("NUMBER", "1_000"), ("TIMESPAN", "15 min"),
       ("TIMESPAN", "25:00:00"), ("TIMESPAN", 60), ("COMPAREOPERATOR", "~"), ("STRING", [1])]

ok = True
for port_type, value, expected in GOOD:
    got = normalise(port_type, value, {">=", "<="})
    ok &= got == expected
    if got != expected:
        print("FAIL", port_type, value, got)
for port_type, value in BAD:
    try:
        normalise(port_type, value, {">=", "<="})
        ok = False
        print("FAIL accepted", port_type, value)
    except ValueError:
        pass
print("ALL PASS" if ok else "FAILED")
sys.exit(0 if ok else 1)
