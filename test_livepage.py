"""Offline test of gira_logic.livepage and the live tools with a synthetic logic page (no real device, no real data)."""
import sys
from types import SimpleNamespace as NS

sys.path.insert(0, ".")
from gira_logic import live, livepage, server  # noqa: E402
from gira_logic.project import effective_connections  # noqa: E402
from gira_logic import config  # noqa: E402

config.CONFIG_FILE = __import__("pathlib").Path("no-such-config")  # never use a real login in tests


def table(side, rows):
    return {"type": "table",
            "header": [{"value": f"logic.{side}-name", "translate": True}, {"value": "logic.value", "translate": True},
                       {"value": "logic.connections", "translate": True}],
            "body": [[{"value": c} for c in row] for row in rows]}


def node(name, kind, executed, inputs=(), outputs=()):
    out = [{"type": "title", "title": name},
           {"type": "data-table", "entries": [{"label": "logic.node-type", "value": "LogicModule.Nodes." + kind},
                                              {"label": "logic.version", "value": "1.0.0"},
                                              {"label": "logic.executed", "value": executed}]}]
    out += [table("input", inputs)] if inputs else []
    out += [table("output", outputs)] if outputs else []
    return out


def content(level="5", ran="2030-01-01T10:00:00.1234567Z", loaded="2030-01-01T09:00:00.0000000Z"):
    return [
        {"type": "data-table", "title": "logic.general-status", "entries": [
            {"label": "logic.started-at", "value": "2030-01-01T08:00:00.0000000Z"},
            {"label": "logic.config-at", "value": loaded},
            {"label": "logic.num-pages", "value": "1"}, {"label": "logic.num-nodes", "value": "3"}]},
        {"type": "separator"},
        {"type": "panel", "title": "Demo page", "children":
            node("Sensor - A", "DatapointEvent", ran, outputs=[("Output", level, "Compare - Input1\nCompare 2 - Input1")])
            + node("Compare", "NumericCompare", ran, inputs=[("Input1", level, "Sensor - A - Output"), ("Input2", "10", "")],
                   outputs=[("Output", "false", "")])
            + node("Compare 2", "NumericCompare", "-", inputs=[("Input1", level, "Sensor - A - Output"),
                                                              ("ApiKey", "abc123secret", ""),
                                                              ("Url", "http://x.invalid/?appid=abc123secret&q=1", "")])},
    ]


def project(input2="10", extra_wire=False, converter=False):
    def pn(i, name, kind, inputs=()):
        return NS(id=i, name=name, type="LogicModule.Nodes." + kind, version="1.0.0", outputs=[NS(name="Output")],
                  inputs=[NS(name=n, value=v, datapoint_path=None) for n, v in inputs])

    def wire(s, sp, d, dp):
        return NS(src=s, src_port=sp, dst=d, dst_port=dp)

    nodes = {"1": pn("1", "Sensor - A", "DatapointEvent"),
             "2": pn("2", "Compare ", "NumericCompare", [("Input1", None), ("Input2", input2)]),
             "3": pn("3", "Compare 2", "NumericCompare")}
    wires = [wire("1", "Output", "2", "Input1"), wire("1", "Output", "3", "Input1")]
    if extra_wire:
        wires.append(wire("2", "Output", "3", "Input2"))
    if converter:  # an inverter hanging on the sensor output; the stored wires still start at the sensor
        nodes["4"] = NS(id="4", name="Inverter", type="LogicModule.Nodes.NotGate", version="1.0.0", is_converter=True,
                        previous_node="1", next_node="", parent_node="1", port_name="Output",
                        inputs=[NS(name="Input", value=None, datapoint_path=None)], outputs=[NS(name="Output")])
    return NS(pages={"p": NS(name="Demo page", active=True, nodes=nodes, connections=wires),
                     "q": NS(name="Parked", active=False, nodes={}, connections=[])})


class FakeWeb:
    def __init__(self, contents):
        self.contents = contents

    def logic_page(self):
        return self.contents[0]

    def watch_logic_page(self, seconds, interval):
        return iter(enumerate(self.contents))

    def logout(self):
        pass


def main():
    ok = True

    def check(name, cond):
        nonlocal ok
        print(("PASS " if cond else "FAIL ") + name)
        ok &= bool(cond)

    p = livepage.parse(content())
    nodes = p["pages"][0]["nodes"]
    check("structure", p["general"]["num-nodes"] == "3" and len(nodes) == 3 and livepage.node_count(p) == 3)
    check("links with ' - ' in node names",
          nodes[0]["outputs"]["Output"]["links"] == [("Compare", "Input1"), ("Compare 2", "Input1")]
          and nodes[1]["inputs"]["Input1"]["links"] == [("Sensor - A", "Output")])
    check("times", livepage.stamp(nodes[0]["executed"]) == "2030-01-01T10:00:00.123Z" and nodes[2]["executed"] is None)
    check("secrets masked", "abc123secret" not in repr(p) and "q=1" in repr(p))
    check("mask spellings", all("s3cretValue9" not in livepage.mask(t) for t in (
        "?key=s3cretValue9", "x-api-key: s3cretValue9", "Authorization: Bearer s3cretValue9",
        "https://u:s3cretValue9@h/", '{"password":"s3cretValue9"}', "token=s3cretValue9")))

    server._x1web = lambda: FakeWeb([content()])
    over = server.t_x1_logic_status({})
    check("overview", "Demo page | 3 | 1 | 2030-01-01T10:00:00.123Z" in over and "Compare" not in over)
    det = server.t_x1_logic_status({"page": "demo", "node": "compare", "since": "2030-01-01T09:59:00Z"})
    check("exact node filter + since", "RAN since: Compare [" in det and "Compare 2 [" not in det and "Input2 = 10" in det)
    det = server.t_x1_logic_status({"page": "demo", "since": "2030-01-01T11:00:00Z"})
    check("not run since", "NOT run since: Sensor - A" in det)
    check("reload warning", "WARNING" in server.t_x1_logic_status({"since": "2030-01-01T07:00:00Z"}))
    check("json", '"node": "Sensor - A"' in server.t_x1_logic_status({"node": "sensor", "format": "json"}))
    for raw in (False, True):
        text = server.t_x1_logic_page({"page": "Demo", "raw": raw})
        check(f"page text raw={raw} filtered and masked",
              "Compare" in text and "abc123secret" not in text and "general-status" not in text)

    server._x1web = lambda: FakeWeb([content(), content(), content("12", "2030-01-01T10:00:05.0000000Z")])
    w = server.t_x1_logic_watch({"page": "Demo", "node": "Compare"})
    check("watch: only the watched node", "Compare: ran 2030-01-01T10:00:05.000Z; in Input1: 5 => 12" in w
          and "Sensor - A: ran" not in w and w.count("--- t=") == 1)
    server._x1web = lambda: FakeWeb([content(), content()])
    check("watch: no change", "no change seen" in server.t_x1_logic_watch({}))
    server._x1web = lambda: FakeWeb([content(), content(loaded="2030-01-01T10:30:00.0000000Z")])
    check("watch: reload", "CONFIGURATION RELOADED" in server.t_x1_logic_watch({}))

    check("verify: match", "1 of 1 compared page(s) match" in livepage.compare(p, project()))
    bad = livepage.compare(p, project(input2="11", extra_wire=True))
    check("verify: differences", "value differs: Compare.Input2" in bad and "connections only in project" in bad
          and "0 of 1" in bad)
    conv = sorted(effective_connections(project(converter=True).pages["p"]))
    check("converter is spliced into the wires",
          conv == [("1", "Output", "4", "Input"), ("4", "Output", "2", "Input1"), ("4", "Output", "3", "Input1")])
    check("minimum poll interval", live.MIN_POLL_SECONDS == 5.0)
    print("ALL PASS" if ok else "SOME FAILED")
    sys.exit(0 if ok else 1)


if __name__ == "__main__":
    main()
