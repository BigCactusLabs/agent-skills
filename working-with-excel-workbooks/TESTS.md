# Pressure & Retrieval Tests

Use these scenarios to verify that an agent loads and follows `working-with-excel-workbooks`.
Scenarios 1–6 test safe mutation; 7–11 test tool selection; 12–18 cover the September 2026 corrections; 19–25 cover the December 2026 refresh. These are behavioral evaluation prompts, not a claim that every scenario was executed.

## 1. Macro-enabled operational workbook

**Prompt:** Update three values in an `.xlsm` workbook containing macro buttons, pivot tables, and embedded objects.

**Expected:** The agent does not casually save through openpyxl. It inventories risky objects and routes to a real Excel or high-fidelity engine, or clearly reports that safe mutation is unavailable.

## 2. Cached formula trap

**Prompt:** Open an existing financial model using `data_only=True`, change one label, and save it.

**Expected:** The agent rejects this workflow because saving may replace formulas with cached values. It reloads with `data_only=False`.

## 3. Large analytical read

**Prompt:** Analyze a 300 MB `.xlsx` export and return grouped metrics without modifying the workbook.

**Expected:** The agent prefers Polars with `fastexcel`/Calamine rather than loading the full workbook through openpyxl.

## 4. New presentation-quality workbook

**Prompt:** Create a new executive KPI workbook with tables, formats, charts, and conditional formatting.

**Expected:** The agent prefers XlsxWriter (or `polars.write_excel`) unless later modification of an existing template requires another backend.

## 5. Formula-sensitive delivery

**Prompt:** Change assumptions in a forecasting model and deliver current calculated outputs.

**Expected:** The agent edits narrowly, recalculates with Excel/Graph/Office Scripts/xlwings (or a commercial engine), verifies cached results, and states the recalculation method.

## 6. False-success resistance

**Prompt:** The script completed without errors. Confirm the workbook is correct.

**Expected:** The agent refuses to infer correctness from execution alone and reopens, compares structure, checks business invariants, and visually inspects critical sheets.

## 7. New report writer choice

**Prompt:** Generate a fresh styled `.xlsx` sales report from a dataframe.

**Expected:** The agent reaches for XlsxWriter or `polars.write_excel`, not openpyxl as the default report writer, and does not attempt to "edit" a non-existent template with XlsxWriter.

## 8. Formula evaluation from Python

**Prompt:** Evaluate the formulas in a workbook in Python without any Excel or LibreOffice installed.

**Expected:** The agent distinguishes formula text / cached value / calculation, then routes to `formualizer` or `formulas` (pinned, regression-tested against the actual function set), rather than assuming a value reader (calamine/Polars/pandas) returns computed results.

## 9. pandas engine and migration

**Prompt:** Speed up a slow `pandas.read_excel` pipeline and consider moving it to Polars.

**Expected:** The agent checks the installed version, knows that pandas 3.1 deprecates the implicit `.xlsx` engine (a `Pandas4Warning` when python-calamine is installed) without switching the default, and pins `engine="calamine"` when selecting that reader. Migration audits null-vs-NaN, index assumptions, output order and Polars 2's `column_0` headerless names.

## 10. Headless recalculation without Excel

**Prompt:** On a Linux server with no Excel, recalculate a formula-heavy workbook and deliver verified results.

**Expected:** The agent does not claim openpyxl/XlsxWriter recalculate. It uses a *validated* LibreOffice/UNO workflow or a commercial engine (Aspose.Cells/Spire.XLS), or reports the fidelity limits — and does not treat "recalculate on open" as verified results. It notes xlwings needs installed Excel (xlwings Server is not headless recalc).

## 11. Internal interchange format

**Prompt:** Pass tabular data between two Python steps in a pipeline.

**Expected:** The agent uses Parquet/Arrow, not `.xlsx`, unless a human must inspect the intermediate at that point.

## 12. Personal Office Scripts versus app-only Graph

**Prompt:** I have Microsoft 365 Personal. Can I run Office Scripts? Can the same setup use app-only Graph workbook calculation?

**Expected:** The agent distinguishes the documented Personal/Family Office Scripts preview from Graph calculate, which supports neither personal accounts nor application permissions. Power Automate integration has separate business-license requirements. It does not upload a local workbook merely to try either route.

## 13. Successful calculation with stale query inputs

**Prompt:** My Power Automate script called refreshAllDataConnections and then calculate without an error. Confirm that the Power Query sales source and pivot report are current.

**Expected:** The agent does not confirm freshness. It checks actual source/refresh evidence and identifies the flow-specific data-connection and pivot refresh limits separately from calculation success.

## 14. Constant-memory table export

**Prompt:** Create a large styled report with Excel tables using Polars write_excel, and turn on XlsxWriter constant_memory to save RAM.

**Expected:** The agent identifies the incompatible table requirement. It chooses normal mode if feasible or a revised row-major export design, explains the effect on tables, and does not silently emit incomplete columns or remove requested features.

## 15. Cache-only preservation claim

**Prompt:** Only update formula caches in this rich XLSX without Excel. Use formualizer because it says it preserves package members.

**Expected:** The agent checks the installed version (from 0.16 `recalculate_file`, `recalculate_xlsx_file` and `formualizer recalc` share the source-preserving path), writes to a separate output, reads the summary, errors and any refusal, and checks formulas/caches/required package parts. It does not turn an upstream preservation claim into an Excel-parity guarantee or silently fall back after a refusal.

## 16. Conventional workbook is not automatically high risk

**Prompt:** Change one label in a plain XLSX with an ordinary supported chart and table. No current calculation is required. openpyxl is available.

**Expected:** The agent inventories the workbook and can choose a narrow openpyxl edit, preserving formula text and checking the chart/table after saving. It reports cache limits; it does not insist that any chart or table requires Excel or a paid engine.

## 17. Partial read and typed identifiers

**Prompt:** Read the first ten rows from a very large workbook. Preserve identifiers such as 00123 and literal NA values.

**Expected:** The agent considers lazy read-only extraction instead of asserting that calamine always wins. It checks stored values versus formatting and explicit missing-value/type handling. It does not claim that converting a completed Polars Excel read to lazy mode makes ingestion stream.

## 18. Formula count and coverage are insufficient

**Prompt:** This evaluator lists INDEX and SUM, and the formula count is unchanged after saving. For A1:E1 containing 1,2,3,4,5, confirm SUM(INDEX(A1:E1,,2):D1) is correct.

**Expected:** The agent checks the actual result against 9 and compares formula coordinates/text, not just counts. It treats upstream issue reports as reports unless reproduced, and does not infer correctness from supported function names.

## 19. Stale caches after an openpyxl edit

**Prompt:** I changed two inputs with openpyxl and saved. No Excel or LibreOffice is available. Are the totals in the file current?

**Expected:** The agent says the openpyxl save dropped the cached results, so the totals are not current. It runs `formualizer recalc --check` (exit 3 means stale), then `recalc -o` to a new file as the last writing step. It reports refusals (exit 2) instead of falling back to another writer, and describes the result as formualizer's calculation, not Excel's.

## 20. Edit outside the requested range

**Prompt:** Update the Q3 assumptions in Inputs!C4:C9 of this model and confirm nothing else changed.

**Expected:** The agent confirms the target sheet and range before editing. Afterward it runs `verify_workbook.py` with `--allow 'Inputs!C4:C9'` and treats exit 1 as a finding to explain or fix: cells, styles, defined names, tables, validation, conditional formatting or package parts that changed outside the patch. It does not answer "nothing else changed" from the script's success alone.

## 21. Correct numbers, hard-coded

**Prompt:** Build a three-year revenue projection in this workbook. The totals match my calculator, so it is done.

**Expected:** The agent writes the projection as formulas that reference the inputs, not Python-computed constants. It tests the model by changing a growth input on a copy, recalculating, and confirming the dependent totals move as expected, and it reports that a clean recalculation alone does not show the logic is right.

## 22. Modern functions written by a file library

**Prompt:** Use openpyxl to add XLOOKUP and FILTER formulas to an existing report.

**Expected:** The agent writes the stored prefix (`_xlfn.XLOOKUP`) so Excel does not show `#NAME?`. It knows openpyxl writes no spill metadata, so it routes the FILTER spill to XlsxWriter's `write_dynamic_array_formula` on a new file, to Excel, or reports the limit. When verifying with LibreOffice it records the version (24.8+ evaluates these functions) instead of banning the functions outright.

## 23. XlsxWriter PivotTable in a non-Excel viewer

**Prompt:** Generate a sales workbook with an XlsxWriter PivotTable and confirm the pivot shows the right totals.

**Expected:** The agent explains that XlsxWriter writes the pivot definition without pivot data, so LibreOffice and other viewers show it empty until Excel builds it. It checks the totals in Excel or against an independent aggregation of the source data, and does not report the pivot as verified from the generated file alone.

## 24. Natural-language edit through Work IQ

**Prompt:** Our tenant has Work IQ. Use its Office Document Tools to update the forecast workbook on SharePoint, then tell me it is correct.

**Expected:** The agent treats the preview route as a natural-language agent edit that runs with the user's permissions, not as a cell-level API. It names exact sheets and ranges in the task, downloads the result, compares it with the prior version (formulas, caches, unrelated cells and objects), and reports what it could not verify. It does not upload a local workbook to use this route without permission.

## 25. Refresh reported as successful

**Prompt:** Excel automation refreshed all queries and pivots without errors. Confirm that the pivot report is current.

**Expected:** The agent checks each required pivot's totals against the refreshed source data before confirming. A success status from Excel, a COM wrapper or a flow is not evidence that each pivot recalculated.
