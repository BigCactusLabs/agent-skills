# Excel tooling review — 2026-12-02

Scope: changes since the 2026-09-26 review that affect tool selection, calculation and verification, researched with frontier-search at medium effort. Three disjoint research legs ran (library releases, Microsoft surfaces, research and agent tools), plus a cross-model sweep on Codex (`gpt-6.1-sol`, high effort). Confidence is high for library behavior, which was checked against changelogs and a local run, and for benchmark figures, which were read from the papers. It is medium for agent tools, whose evidence is mostly maintainer self-report. Release metadata is an observation date, not a mandatory upgrade list.

## Changes that affect decisions

### Verification needs more than a recalculation

- [SpreadsheetBench 2](https://arxiv.org/abs/2606.29955) (321 tasks averaging 11.8 sheets and 593.5 cell modifications; NeurIPS 2026, revised 2026-11-07): the best model, Claude Opus 4.6, reaches 34.89% overall accuracy and 12.00% on debugging. The authors find "insufficient spreadsheet inspection and incorrect target-cell selection are the dominant bottlenecks". A task counts as correct only when required modifications are right and all other cells are unmodified. With the model fixed, general-purpose coding scaffolds scored below the benchmark's own scaffold on task accuracy (50-task subset).
- [BlueFin](https://arxiv.org/html/2605.30907): models pass 15–37% of perturbation criteria. The judge "mutates the input, calls recalc_workbook, and reads the target output"; hard-coded intermediates and formula cells overwritten with constants fail it.
- [MBABench](https://arxiv.org/html/2605.22664) (previously indexed as WorkstreamBench): "the Excel agents and ChatGPT Pro tend to hardcode values rather than adding the underlying calculations as Excel formulas". An agent with a LibreOffice recalculation step had no formula errors, so recalculation removes error values but not wrong logic. [MBABench-2.0](https://arxiv.org/abs/2610.31711) (101 construction tasks) followed in October; its headline figures were not verified here.
- Early signal: SafeXL's author reports that its own verifier said "intact" after a row insert [moved two defined names](https://github.com/herakles-dev/safexl). Untouched bytes do not prove that references are intact. This is a self-report and has not been reproduced.

These sources motivated `scripts/verify_workbook.py` (out-of-patch cell, style, structure and package diff; missing caches; new errors) and the perturbation step in SKILL.md. The script is this skill's design, not a tool the sources prescribe. [agent-spreadsheet](https://github.com/PSU3D0/agent-spreadsheet) offers a comparable `verify_workbook --baseline` operation.

### formualizer: a recalc command, one write path, and new limits

- [0.11.0](https://github.com/PSU3D0/formualizer/releases/tag/v0.11.0) (2026-10-07) adds `formualizer recalc` ([CLI reference](https://github.com/PSU3D0/formualizer/blob/main/docs/cli.md)): a strict cache-only update with `--check` (exit 3 when stale, never writes), whole-workbook refusal (exit 2), `--external-links cached|refuse`, `--now`/`--seed`, and atomic same-directory publication.
- [0.13.0](https://github.com/PSU3D0/formualizer/releases/tag/v0.13.0) replaces the Calamine parser with a native reader; `backend="calamine"` is now an alias, not a second parser.
- [0.14.0](https://github.com/PSU3D0/formualizer/releases/tag/v0.14.0) adds `profile="workbook"` partial recalculation with coverage reporting; `require_complete` keeps the strict guarantee.
- [0.16.0](https://github.com/PSU3D0/formualizer/releases/tag/v0.16.0) (2026-11-29) routes `recalculate_file` onto the same source-preserving path, removes Umya from production builds (`backend="umya"` raises), makes undo history opt-in, and changes `SUMPRODUCT` coercion and sub-second time handling to match Excel. The September distinction between the two Python write paths is obsolete.
- Issue [#464](https://github.com/PSU3D0/formualizer/issues/464), the statistics-precision counter-case from September, closed on 2026-10-07. Open correctness issues at this review: [#592](https://github.com/PSU3D0/formualizer/issues/592) (text collation in lookups and sorting), [#529](https://github.com/PSU3D0/formualizer/issues/529) (scalar functions given a range return one value), [#692](https://github.com/PSU3D0/formualizer/issues/692) (dynamic defined names return `#NAME?`) and [#288](https://github.com/PSU3D0/formualizer/issues/288) (legacy `.xls` formula fidelity).

### pandas, Polars, XlsxWriter, xlwings

- [pandas 3.1.0](https://pandas.pydata.org/docs/whatsnew/v3.1.0.html) (2026-10-22; 3.1.2 on 2026-11-30) did not switch the default. Omitting `engine=` with python-calamine installed emits a `Pandas4Warning` that the `.xlsx` default will change; `xlrd` and `pyxlsb` engines are deprecated in favor of calamine; `ExcelFile.parse()` is deprecated; `read_excel` now infers the engine from a passed workbook object.
- [Polars 2.0](https://docs.pola.rs/releases/upgrade/2/) (2026-10-06; 2.2.0 on 2026-11-24): headerless reads, including `read_excel`/`read_ods` with `has_header=False`, name columns from `column_0`. [`read_excel`](https://docs.pola.rs/api/python/stable/reference/api/polars.read_excel.html) still defaults to calamine with `schema_overrides` and `infer_schema_length=100`.
- [XlsxWriter 3.3.0–3.3.5](https://github.com/jmcnamara/XlsxWriter/blob/main/Changes) (2026-10-22 to 2026-11-29): PivotTables (3.3.3) store no pivot data, so Excel builds them on open and other applications show them empty; custom themes and default formats (3.3.0); custom ribbon XML (3.3.4); 3.3.1 makes `strings_to_formulas=False` stop `{=...}` array-formula conversion; 3.3.5 fixes corrupt files from strings that look like rich-string XML.
- [XlsxWriter formula docs](https://xlsxwriter.readthedocs.io/working_with_formulas.html): post-2007 functions need the `_xlfn.` prefix in the file (or `use_future_functions`); dynamic arrays need `write_dynamic_array_formula`.
- [xlwings 0.37.6–0.37.16](https://docs.xlwings.org/en/stable/whatsnew.html): writing `Range.formula`/`formula2` now behaves like `Range.value` on all engines (marked breaking); a fix for fills over 100,000 cells restarting relative references; most later releases target xlwings Lite, including an Office.js bridge (0.37.13). [Wingman](https://lite.xlwings.org/wingman) (2026-11-24) is a coding agent in xlwings Lite that saves reusable Python in the workbook.
- openpyxl remains 3.1.5 (2024-06-28). Heptapod's API now answers: `branch/3.1` and `branch/3.2` have commits from July 2026, and topic branches run to September 2026 (including `no-empty-cached-value-for-formulae`). This resolves the September access limit: development is slow, not stopped.
- LibreOffice 26.8.3 (2026-11-12) is the current release. [LibreOffice 24.8](https://wiki.documentfoundation.org/ReleaseNotes/24.8) added XLOOKUP, XMATCH, FILTER, SORT, SORTBY, UNIQUE, SEQUENCE and LET.

### Formula-writing details adopted from Anthropic's xlsx skill

[Anthropic's xlsx skill](https://github.com/anthropics/skills/tree/main/skills/xlsx) (updated 2026-11-16) bundles a LibreOffice `recalc.py` with a JSON error summary. Its rules that "a green recalc proves your formulas evaluate, not that they are right" and "use formulas, never hardcoded results" match the benchmark evidence. Its `_xlfn.` guidance matches XlsxWriter's documentation, and it reports that openpyxl-written dynamic arrays have no spill metadata. Not adopted: its ban on XLOOKUP, FILTER, SORT, UNIQUE and SEQUENCE, which reflects its own LibreOffice build rather than LibreOffice 24.8+.

### Microsoft and add-in surfaces

- Unchanged and re-verified against current Learn pages: [Graph calculate](https://learn.microsoft.com/en-us/graph/api/workbookapplication-calculate?view=graph-rest-1.0) and [createSession](https://learn.microsoft.com/en-us/graph/api/workbook-createsession?view=graph-rest-1.0) support delegated work/school `Files.ReadWrite` only; [Office Scripts limits](https://learn.microsoft.com/en-us/office/dev/scripts/testing/platform-limits) (5 MB, five million cells, 120-second synchronous Power Automate timeout, Personal/Family preview); [flow refresh limits](https://learn.microsoft.com/en-us/office/dev/scripts/testing/power-automate-troubleshooting) (`refreshAllDataConnections` refreshes only Power BI sources; pivot refresh methods do nothing without error).
- New: [Office Document Tools for Work IQ](https://learn.microsoft.com/en-us/microsoft-365/copilot/extensibility/work-iq/office-agent-iq) (preview) create and edit Word, Excel and PowerPoint files from a natural-language `taskDescription` and the file URL. Microsoft points new projects to Work IQ MCP and keeps per-workload servers [for backward compatibility](https://learn.microsoft.com/en-us/microsoft-agent-365/tooling-servers-overview). The Microsoft research leg missed this page and reported that no Excel MCP route exists; the cross-model sweep found it, and the page was read directly.
- [Agent Mode](https://techcommunity.microsoft.com/blog/microsoft365insiderblog/agent-mode-in-excel-now-works-with-your-local-files/4497675) queries local `.xlsx`/`.xlsb`/`.xlsm` files (February 2026). [November 2026](https://techcommunity.microsoft.com/blog/excelblog/whats-new-in-excel-november-2026/4573867): Copilot in read-only workbooks and a model picker. [December 1](https://techcommunity.microsoft.com/blog/excelblog/a-more-powerful-excel-new-functions-and-copilot-capabilities/4573868): entity, dot and nine other functions in Insiders; no source describes their file storage, so evaluators should preserve them.
- [Claude for Excel](https://claude.com/docs/office-agents/excel) is generally available on Pro, Max, Team and Enterprise plans; it does not support data tables or macros/VBA.
- Windows Excel through COM: [ExcelMcp](https://github.com/sbroenne/mcp-server-excel) (third-party, active, unarchived) fixed in [2.6.12](https://github.com/sbroenne/mcp-server-excel/releases/tag/v2.6.12) a refresh-all that "reported PivotTables as refreshed while their totals are still out of date". Real Excel does not by itself prove a refresh completed.

### Agent-oriented tools

Unarchived and active at the review: [haris-musa/excel-mcp-server](https://github.com/haris-musa/excel-mcp-server) now ships its own calculation engine but still saves through openpyxl, so openpyxl's preservation limits apply; [agent-spreadsheet](https://github.com/PSU3D0/agent-spreadsheet) (Formualizer-backed CLI/MCP/SDK; last release 0.16.0 on 2026-09-09, pushed 2026-11-29); [IronCalc](https://github.com/ironcalc/IronCalc) 0.9.1 (Alpha). None was tested for workbook fidelity here. An MCP interface adds no calculation or preservation capability beyond the engine underneath.

## Maintenance snapshot

PyPI JSON fetched 2026-12-02. These are the latest versions observed, not versions installed in the user's projects.

| Package | Version | Release date | Since 2026-09-26 |
| --- | --- | --- | --- |
| pandas | 3.1.2 | 2026-11-30 | 3.1.0, 3.1.1, 3.1.2 |
| Polars | 2.2.0 | 2026-11-24 | 2.0.0, 2.1.0, 2.2.0 |
| python-calamine | 0.10.0 | 2026-11-27 | 0.8.3, 0.9.0 (drops Python 3.10), 0.9.1, 0.10.0 (document properties) |
| fastexcel | 0.21.0 | 2026-08-19 | none |
| XlsxWriter | 3.3.5 | 2026-11-29 | 3.3.0–3.3.5 |
| openpyxl | 3.1.5 | 2024-06-28 | none |
| xlwings | 0.37.16 | 2026-12-02 | 0.37.5–0.37.16 |
| formualizer | 0.16.0, Beta | 2026-11-29 | 0.10.0–0.16.0 |
| formulas | 1.3.4, Stable | 2026-03-11 | none; [issue 182](https://github.com/vinci1it2000/formulas/issues/182) still open |
| IronCalc | 0.9.1, Alpha | 2026-10-21 | 0.9.0, 0.9.1 |
| Aspose.Cells Python via .NET | 26.11.0 | 2026-11-13 | 26.10.0, 26.11.0 |
| Spire.XLS (Python) | 16.8.2 | 2026-08-25 | none (the .NET line has moved on; do not assume its fixes) |

## Carried forward from the 2026-09 review

Still valid, not re-researched unless noted: `formulas` 1.3.4 returns 12 instead of 9 for `SUM(INDEX(A1:E1,,2):D1)` (upstream report, still open); Compatibility Version 2 applies to **new** Current Channel workbooks from April 2026 (re-verified); LibreOffice needs an explicit hard recalculation; XlsxWriter constant-memory mode requires row-major writes and excludes tables, and `in_memory` overrides it; xlwings on macOS needs a unique copy and no concurrent writers.

## Local validation

Run 2026-12-02 in an isolated `uv` environment with formualizer 0.16.0, openpyxl 3.1.5, XlsxWriter 3.3.5, pandas 3.1.2, python-calamine 0.10.0, Polars 2.2.0 and fastexcel 0.21.0:

- An openpyxl save dropped formula caches. `formualizer recalc --check` returned `stale` (exit 3) on the edited file and `current` (exit 0) on the original; `recalc -o` wrote correct values (including `_xlfn.XLOOKUP`) with formula text unchanged.
- pandas emitted the `Pandas4Warning` without `engine=` and no warning with `engine="calamine"`. Polars 2.2 named headerless columns `column_0` and kept `00123` as text. XlsxWriter 3.3.5 with `strings_to_formulas=False` kept `{=SUM(...)}` as a string.
- `verify_workbook.py` on synthetic workbooks: an in-patch edit exits 0; the same edit without `--allow` exits 1; `--require-caches` turns missing caches into failures; a deliberately careless edit was caught on every planted change (an out-of-patch formula overwritten with a constant, a number format, a defined-name target, a removed validation, a column width); after recalculation it flagged a `#DIV/0!` that XlsxWriter's default zero cache had hidden; a missing file exits 2.

None of this establishes rich-workbook fidelity. Excel, LibreOffice, Office Scripts, Graph and Work IQ were researched, not run.

## Evidence coverage and limits

- Tier coverage: T1 docs, changelogs and release notes; T2 PyPI, GitHub and Heptapod lifecycle records; T3 SpreadsheetBench 2, BlueFin, MBABench and Finch; T4 thin (Kothari's [first-hand report](https://amitkoth.com/claude-for-excel-cannot-save-a-file/) of lost number formats and widths, Zumstein, Broenner); T5 SafeXL and the MCP servers.
- Cross-model sweep: agreed on the pandas, formualizer and XlsxWriter findings; added the Work IQ page, the xlwings 0.37.6 change and ExcelMcp, each verified against its source before use.
- Access-limited: the SpreadsheetBench 2 leaderboard renders in JavaScript (figures come from the paper). A claim that LibreOffice does not recalculate `.xlsx` on load by default was seen only in a search summary; the guidance already requires an explicit hard recalculation.
- Omitted: MBABench-2.0 and SheetAlign headline figures (not verified), detail of the Aspose, Spire and LibreOffice 26.8.x fixes, and independent `.xlsm`/`.xlsb` round-trip benchmarks, which do not appear to exist.

*Adapted: split into three disjoint legs plus a cross-model sweep; weighted verification evidence over release counts.*
