# gira-gpa-mcp — logic analysis and offline editing for Gira X1 / GPA projects

> **Inoffizielles Projekt, Nutzung auf eigenes Risiko.** Dieses Projekt steht in keiner Verbindung zu Gira und wird von Gira weder unterstützt noch geprüft. "Gira", "Gira X1" und "Gira Project Assistant" sind Marken ihrer Inhaber. Dateiformat und Schnittstellen wurden durch Analyse ermittelt, sind nicht offiziell dokumentiert und können sich mit jedem Update ändern. Die Prüfergebnisse können falsch oder unvollständig sein und ersetzen keine Prüfung durch eine Elektrofachkraft. Die Live-Funktionen melden sich an deiner Anlage an und sind bisher nicht an einem echten Gerät getestet. Sicherheitsrelevante Funktionen (Alarm, Wasser, Heizung) solltest du immer selbst prüfen. Es wird keine Gewähr übernommen.

MCP server (Python 3.10+, **no third-party dependencies**) that lets an AI assistant read, understand and check
the logic pages of a Gira Project Assistant project or of the project running on a Gira X1.

**Nothing is written to the X1, and no existing file is changed.** Editing happens in memory and is saved to a new
file that you open in GPA. Towards the X1 the server only sends the `HTTP GET` of the export endpoint and, for the
live tools, the web-UI login plus allow-listed read commands (see below).
Users, passwords and access rights in the project are not parsed.

## Tested versions

These are the versions the project was actually run against. Other versions may work but are untested.

| Component | Version | What was tested |
|---|---|---|
| Gira X1 firmware | 2.8.874.0 | project export via `HTTP GET` |
| Gira Project Assistant | 6.0.0.9058 | format and node semantics analysed; X1 export (project version 6.0.0, data model 51.0) loads and validates |
| Older project file | version 5.0.1, data model 38.0 | a `.gpa` file loads and validates |
| Node library `LogicModule.Nodes` | 1.2.107 | basis of the behaviour assumed by rules such as `W017` |
| Python | 3.10 (Windows 11) | server and tests |

**Not tested on a real device:** the live tools (`x1_logic_page`, `x1_logic_watch`, `x1_read`). Their protocol was read
from the X1 web UI (app version 1.0.0-build.1532) and checked against a local mock only. GPA 5.2 was not analysed, and
no other devices (for example HomeServer or One Server) were tried.

## Tools

| Tool | Purpose |
|---|---|
| `load_project` | `source="x1"` (live export via GET) or a path to a `.gpa` / export ZIP |
| `list_logic_pages` | Pages with node/connection counts and active state |
| `describe_logic_page` | Nodes (type, name, bound data point incl. KNX group address and R/W/E), parameters, connections |
| `validate_logic` | Static checks, whole project or one page (see codes below) |
| `find_datapoints` | Search KNX/internal data points by name |
| `datapoint_usage` | Which pages read/write a data point |
| `list_node_types` | Building blocks used, with ports |
| `list_node_libraries` | Node libraries (built-in and custom) with version and usage |
| `list_group_addresses` | **E2E join table**: every KNX group address the logic touches, who sends on it, what it triggers (`format=json` for machines) |
| `trace_group_address` | What a telegram on a GA causes (`direction=from`, follows re-triggered pages up to `depth` hops) or what makes the logic send on it (`direction=to`) |
| `page_graph_mermaid` | Mermaid flowchart of a page |
| `edit_logic` | Create, copy, change or delete logic pages, nodes and connections (in memory, all-or-nothing) |
| `save_project` | Write the edited project to a new `.gpa` / `.zip`; never overwrites |

## Editing logic (experimental)

> GPA 6.0.0.9058 opened a saved test file (from a version 5.0.1 project, one small new page with three nodes) and
> showed the page correctly. Commissioning an edited file, and larger or other kinds of edits, are **not tested**.
> Check every saved file in GPA before you commission anything, and keep a backup of your project.

Workflow: `load_project` with your **current** `.gpa` (saved from GPA), `edit_logic`, `save_project`, then open the new
file in GPA, review and commission it there. Commissioning an outdated file replaces newer logic on the X1.

* New and copied pages are **parked** (assigned to no device, so they do not run) until `assign_page`.
* New nodes are cloned from a node of the same type in the project; types the project does not use yet cannot be
  added. Cloned parameters keep the template's values unless you set them.
* The saved file is a full copy of the project, including any passwords stored in it.

Test: `python test_edit.py <project.gpa>`.

### End-to-end with a KNX bus MCP

The join key is the 3-level group address `main/middle/sub`. Typical flow: the bus tool reports a telegram or
state on `7/5/0`; `trace_group_address` shows which logic pages it triggers and on which group addresses the
logic answers; the bus tool then verifies those telegrams. Direction semantics are inferred from the GPA field
names (Action sends on the *write* GA; Event listens on *read*/*listener* GAs) and should be confirmed with live
traffic. **Traces are structural**: they follow every wire and do not evaluate conditions, thresholds, delays or
formulas, so they show what *can* happen, not what *will*.

### Which pages really run

A logic page runs on the X1 only if it is **assigned to a device** (`DeviceId` is not all zeros) and `IsActive`
is true. GPA creates the logic graphs for commissioning only for pages with `DeviceId == device`
(`LogicModuleCommissioningPlugin`). Pages with an all-zero `DeviceId` are parked in GPA's "no device" area:
they are shown as `UNASSIGNED`, are ignored by the cross-page checks, the group-address table and the traces,
and get only the note `I009` (plus structural errors) in project-wide validation. Validate such a page by id
to lint it completely. Old/alternative versions of a logic are typically parked this way.

### Check codes

Errors: `E001` dangling connection · `E002` unknown port · `E003` missing data point · `E004` missing node library ·
`E005` duplicate connection id · `E007` data point node unbound.

Warnings: `W001`/`W002` IsConnected flag mismatch · `W003` write to non-writable data point · `W004` input without
source or value · `W005` isolated node · `W006` feedback loop inside a page · `W008` loop across data points/pages ·
`W009` gate input not wired (InputCount larger than wired inputs) · `W010` wired input hidden by InputCount ·
`W011` incompatible port types (bool/number/text/time family) · `W012` node port type vs data point value type ·
`W013` dead branch (fed node whose output is unused) · `W014` node drives others but is never triggered ·
`W015` bound data point is disabled · `W016` KNX data point without any group address · `W017` switch data point fed only by edge-detector outputs
(`RisingEdge`/`FallingEdge` emit TRUE only, verified in the decompiled node library), so the logic can never write FALSE.

Info: `I001`–`I008` (empty/inactive page, type change inside a family, several active writers, fan-in, a data point
that is read and written back through the logic …).

Calibration: the rules were tuned on a real X1 project (31 pages, 844 nodes, 925 connections) and a second small
project so they report no errors on working projects. Several sources feeding one input is legal in GPA
(only `I007`). Type families come from the connections found there; `ANY` is never flagged.

Tests: `negative_test.py` (E001–E004) and `negative_test_rules2.py` (W009, W011–W015) break a copy on purpose
and assert that the finding appears.

## Live access to the X1 (read-only, not yet tested on a real device)

The X1 web UI has a **Logic** page (`/logic`) fed by the web-service command `getLogicEnginePage` (the UI polls it every
5 s). The wire format was read from the X1's own web UI script and is exercised only against a local mock
(`test_live.py`); the first real run may show differences.

| Tool | What it does |
|---|---|
| `x1_logic_page` | one snapshot of the logic page as text (`raw=true` for the JSON tree) |
| `x1_logic_watch` | polls the page for up to 300 s and reports only changes |
| `x1_read` | one allow-listed read command (`getDeviceInfo`, `GetDiagnosticDeviceList`, ...) |

Login follows the web UI (`getPasswordSalt` then `doAuthenticateSession` with a salted SHA-256 token, the password is
never sent in clear). Env: `X1_HOST`, `X1_PASS`, and `X1_USER` only if user management is on (default user `device`).
Only commands on an allow-list are sent; `restartLogicEngine`, `DiagnosticSetValue`, every `set*` command,
`factoryReset` and `doFirmwareUpdate` are refused in code (`gira_logic/live.py`). The GDS WebSocket API
(`wss://<x1>:4432/gds/api`: process view, value-change events) is not implemented yet.

## Use

Claude Code:

```powershell
claude mcp add gira-logic --env X1_HOST=<x1-ip> --env X1_USER=<user> --env X1_PASS=<password> -- python C:\path\to\gira-gpa-mcp\run_server.py
```

Claude Desktop (`claude_desktop_config.json`):

```json
{
  "mcpServers": {
    "gira-logic": {
      "command": "python",
      "args": ["C:\\path\\to\\gira-gpa-mcp\\run_server.py"],
      "env": { "X1_HOST": "<x1-ip>", "X1_USER": "...", "X1_PASS": "..." }
    }
  }
}
```

The X1 variables are only needed for `load_project source="x1"`; for files they can be omitted.
Optional: `GIRA_CACHE_DIR` stores the downloaded export as `x1_export.zip`.

Test without a client: `python smoke_test.py <export.zip>`.

## Format notes (reverse engineered, not officially documented by Gira)

* A `.gpa` / the X1 export is a ZIP; entities are XML (`conf:` namespace `http://service.schema.gira.de/configuration`).
* Logic lives under `projects/$<id>/applications/$<app>/logic/$<id>/logicpages/$<page>.xml` with children
  `…/$<page>/logicnodes/$<node>.xml` and `…/logicconnections/$<conn>.xml`; there is no central index.
* Data point bindings are node parameters `Type="datapoint" EntityId="/projectparts/…/knxdatapoints/$<id>"`.
* X1 export: `GET https://<ip>:4433/service/configuration/operations/export` with HTTP Basic auth
  (service URL announced via SSDP as `CONFIGURATIONSERVICEURI`).

## License

MIT, see [LICENSE](LICENSE).
