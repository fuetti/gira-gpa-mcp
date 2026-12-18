"""Command line front end to the same read-only analysis the MCP server offers (for scripts and sub-agents).

Usage: python gira_cli.py <project.zip|.gpa> <command> [args]
  pages                       list logic pages
  describe <page>             nodes + connections of one page
  validate [page] [--min info|warning|error]
  trace <ga> [--depth N]      effects of a telegram on a group address
  traceto <ga>                what makes the logic send on a group address
  gas [prefix]                group address table
  datapoint <query>           where data points matching the query are read/written
"""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
sys.stdout.reconfigure(encoding="utf-8")

from gira_logic import knx, server  # noqa: E402
from gira_logic.project import Project  # noqa: E402


def main(argv: list[str]) -> int:
    if len(argv) < 2:
        print(__doc__)
        return 2
    src, cmd, rest = argv[0], argv[1], argv[2:]
    server._state["prj"] = Project(open(src, "rb").read(), src)
    flags = {rest[i]: rest[i + 1] for i in range(len(rest) - 1) if rest[i].startswith("--")}
    pos = [a for i, a in enumerate(rest) if not a.startswith("--") and (i == 0 or not rest[i - 1].startswith("--"))]
    if cmd == "pages":
        print(server.t_list_logic_pages({"filter": pos[0] if pos else ""}))
    elif cmd == "describe":
        print(server.t_describe_logic_page({"page": " ".join(pos)}))
    elif cmd == "validate":
        a = {"min_severity": flags.get("--min", "info")}
        if pos:
            a["page"] = " ".join(pos)
        print(server.t_validate_logic(a))
    elif cmd == "trace":
        print(server.t_trace_group_address({"ga": pos[0], "depth": int(flags.get("--depth", 2))}))
    elif cmd == "traceto":
        print(server.t_trace_group_address({"ga": pos[0], "direction": "to"}))
    elif cmd == "gas":
        print(server.t_list_group_addresses({"prefix": pos[0] if pos else ""}))
    elif cmd == "datapoint":
        print(server.t_datapoint_usage({"query": " ".join(pos)}))
    else:
        print(__doc__)
        return 2
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
