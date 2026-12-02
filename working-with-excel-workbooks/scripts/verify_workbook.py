#!/usr/bin/env python3
"""Compare an edited workbook with its original and report what changed.

    python verify_workbook.py ORIGINAL OUTPUT [--allow RANGE ...] [--json]
                              [--require-caches] [--recalc-check] [--max-items N]

RANGE is the declared patch: 'Sheet!B2:D9', "'My Sheet'!A:A", or 'Sheet' for a
whole sheet. Repeat --allow for several ranges.

Checks .xlsx/.xlsm through openpyxl (read only; neither file is written):
  cells      formula text or literal value changed, added or removed, and
             cell style changes (number format, font, fill, alignment, border);
             anything outside --allow is unexpected
  caches     formula cells in OUTPUT with no cached value, and error values
             cached in OUTPUT that ORIGINAL did not hold at that cell
  structure  sheet order and visibility, defined names, tables, data
             validations, conditional-formatting ranges and rules, merged
             ranges, column widths, row heights, freeze panes, protection
  package    ZIP parts by kind (drawings, charts, slicers, pivots, VBA,
             Data Model, connections, external links, ...)

--recalc-check also runs 'formualizer recalc OUTPUT --check --json' when
formualizer is installed. 'stale' there means cached values differ from
formualizer's results: stale caches or an engine difference.

Exit codes: 0 nothing unexpected, 1 unexpected differences, 2 usage or read
error. Intended structural changes still appear; explain them in the report.

Not checked: whether values are right (use independent expectations and a
perturbation test), chart and drawing content, pivot caches, VBA content,
external refresh. Both workbooks are loaded fully twice; budget memory.
"""
from __future__ import annotations

import argparse
import json
import re
import shutil
import subprocess
import sys
import zipfile
from collections import Counter
from datetime import date, datetime, time, timedelta
from typing import Any

try:
    import openpyxl
    from openpyxl.utils import get_column_letter
    from openpyxl.utils.cell import range_boundaries
except ImportError:  # pragma: no cover
    sys.exit("verify_workbook: openpyxl is required (pip install openpyxl)")

ERRORS = {"#NULL!", "#DIV/0!", "#VALUE!", "#REF!", "#NAME?", "#NUM!", "#N/A",
          "#GETTING_DATA", "#SPILL!", "#CALC!", "#FIELD!", "#BLOCKED!",
          "#CONNECT!", "#BUSY!", "#UNKNOWN!"}
BENIGN_PARTS = {"calc chain", "shared strings", "document properties"}
PART_KINDS = [
    (r"xl/calcChain\.xml$", "calc chain"),
    (r"xl/sharedStrings\.xml$", "shared strings"),
    (r"docProps/", "document properties"),
    (r"xl/worksheets/sheet\d+\.xml$", "worksheet"),
    (r"xl/chartsheets/", "chartsheet"),
    (r"xl/drawings/(?!_rels/).*\.xml$", "drawing"),
    (r"xl/charts/chart\d+\.xml$", "chart"),
    (r"xl/media/", "image or media"),
    (r"xl/tables/", "table"),
    (r"xl/pivotTables/(?!_rels/)", "pivot table"),
    (r"xl/pivotCache/(?!_rels/)", "pivot cache"),
    (r"xl/slicers/|xl/slicerCaches/", "slicer"),
    (r"xl/timelines/|xl/timelineCaches/", "timeline"),
    (r"vbaProject\.bin$", "VBA project"),
    (r"xl/vbaProjectSignature", "VBA signature"),
    (r"xl/activeX/|xl/ctrlProps/", "form or ActiveX control"),
    (r"xl/externalLinks/(?!_rels/)", "external link"),
    (r"xl/connections\.xml$", "data connections"),
    (r"xl/queryTables/", "query table"),
    (r"xl/model/", "Data Model"),
    (r"customXml/(?!_rels/)", "custom XML"),
    (r"xl/threadedComments/|xl/persons/", "threaded comments"),
    (r"xl/comments\d*\.xml$", "comments"),
    (r"xl/richData/", "rich data"),
    (r"xl/embeddings/", "embedded object"),
    (r"xl/customUI|customUI/", "custom ribbon"),
]


def part_kinds(path):
    counts = Counter()
    with zipfile.ZipFile(path) as z:
        for name in z.namelist():
            for pattern, kind in PART_KINDS:
                if re.search(pattern, name):
                    counts[kind] += 1
                    break
    return counts


def parse_allow(specs):
    allowed = {}
    for spec in specs:
        sheet, _, ref = spec.rpartition("!") if "!" in spec else (spec, "", "")
        sheet = sheet.strip()
        if sheet.startswith("'") and sheet.endswith("'"):
            sheet = sheet[1:-1].replace("''", "'")
        bounds = range_boundaries(ref.replace("$", "")) if ref else (None,) * 4
        allowed.setdefault(sheet, []).append(bounds)
    return allowed


def is_allowed(allowed, sheet, row, col):
    for min_col, min_row, max_col, max_row in allowed.get(sheet, []):
        if ((min_col is None or col >= min_col) and (max_col is None or col <= max_col)
                and (min_row is None or row >= min_row) and (max_row is None or row <= max_row)):
            return True
    return False


def norm(value):
    if value is None or isinstance(value, (bool, int, float, str)):
        return value
    if isinstance(value, (datetime, date, time)):
        return value.isoformat()
    if isinstance(value, timedelta):
        return f"timedelta({value.total_seconds()})"
    text = getattr(value, "text", None)  # ArrayFormula
    if text is not None:
        return f"{{array {getattr(value, 'ref', '')}}} {text}"
    attrs = getattr(value, "__dict__", None)
    return f"{type(value).__name__}{sorted(attrs.items())}" if attrs else str(value)


def color(c):
    if c is None:
        return None
    kind = getattr(c, "type", None)
    if kind == "theme":
        return f"theme {c.theme} tint {c.tint}"
    if kind == "indexed":
        return f"indexed {c.indexed}"
    rgb = getattr(c, "rgb", None)
    return rgb if isinstance(rgb, str) else None


def style_sig(cell):
    if not getattr(cell, "has_style", False):
        return None
    f, fill, a, b = cell.font, cell.fill, cell.alignment, cell.border
    return (cell.number_format,
            (f.name, f.sz, f.b, f.i, f.u, f.strike, color(f.color)),
            (fill.fill_type, color(getattr(fill, "fgColor", None))),
            (a.horizontal, a.vertical, a.wrap_text, a.indent),
            tuple(getattr(getattr(b, side), "style", None) for side in ("left", "right", "top", "bottom")),
            cell.protection.locked if cell.protection else None)


def cells_of(ws) -> dict[tuple[int, int], Any]:
    store = getattr(ws, "_cells", None)  # sparse store; avoids walking empty rectangles
    if store is not None:
        return dict(store)
    return {(c.row or 0, c.column or 0): c for row in ws.iter_rows() for c in row}


def sheet_structure(ws):
    out = {}
    out["tables"] = sorted((name, getattr(t, "ref", t)) for name, t in ws.tables.items()) if hasattr(ws, "tables") else []
    dv = getattr(ws, "data_validations", None)
    out["data validations"] = sorted(
        (str(v.sqref), v.type, v.formula1, v.formula2, v.operator) for v in (dv.dataValidation if dv else []))
    cf = []
    for item in getattr(ws, "conditional_formatting", []):
        rules = tuple((r.type, tuple(r.formula or ()), r.operator, r.text) for r in item.rules)
        cf.append((str(item.sqref), rules))
    out["conditional formatting"] = sorted(cf, key=repr)
    merged = getattr(ws, "merged_cells", None)
    out["merged ranges"] = sorted(str(r) for r in merged.ranges) if merged is not None else []
    out["column widths"] = sorted((k, d.width, d.hidden) for k, d in getattr(ws, "column_dimensions", {}).items()
                                  if d.customWidth or d.hidden)
    out["row heights"] = sorted((k, d.height, d.hidden) for k, d in getattr(ws, "row_dimensions", {}).items()
                                if d.height is not None or d.hidden)
    out["freeze panes"] = str(getattr(ws, "freeze_panes", None))
    prot = getattr(ws, "protection", None)
    out["sheet protection"] = bool(prot and prot.sheet)
    out["scoped defined names"] = sorted((n, d.attr_text) for n, d in getattr(ws, "defined_names", {}).items())
    return out


def load(path, data_only):
    keep_vba = path.lower().endswith(".xlsm")
    return openpyxl.load_workbook(path, data_only=data_only, keep_vba=keep_vba, keep_links=True)


def compare(original, output, allowed, max_items, require_caches):
    report: dict[str, Any] = {"unexpected": {}, "in patch": {}, "warnings": {}, "info": {}}

    def add(bucket, key, item):
        report[bucket].setdefault(key, []).append(item)

    wb_a, wb_b = load(original, False), load(output, False)
    va, vb = load(original, True), load(output, True)

    sheets_a = [(n, wb_a[n].sheet_state) for n in wb_a.sheetnames]
    sheets_b = [(n, wb_b[n].sheet_state) for n in wb_b.sheetnames]
    if sheets_a != sheets_b:
        add("unexpected", "sheets", {"original": sheets_a, "output": sheets_b})
    names_a = sorted((n, d.attr_text, d.hidden) for n, d in wb_a.defined_names.items())
    names_b = sorted((n, d.attr_text, d.hidden) for n, d in wb_b.defined_names.items())
    if names_a != names_b:
        add("unexpected", "workbook defined names", {"removed": sorted(set(names_a) - set(names_b)),
                                                      "added": sorted(set(names_b) - set(names_a))})

    for name in [n for n in wb_a.sheetnames if n in wb_b.sheetnames]:
        a, b = wb_a[name], wb_b[name]
        if not hasattr(a, "cell"):  # chartsheet
            continue
        sa, sb = sheet_structure(a), sheet_structure(b)
        for key in sa:
            if sa[key] != sb[key]:
                add("unexpected", f"{name}: {key}", {"original": sa[key], "output": sb[key]})
        ca, cb = cells_of(a), cells_of(b)
        cache_a, cache_b = va[name], vb[name]
        for rc in sorted(set(ca) | set(cb)):
            x, y = ca.get(rc), cb.get(rc)
            row, col = rc
            coord = f"{name}!{get_column_letter(col)}{row}"
            ok = is_allowed(allowed, name, row, col)
            vx, vy = norm(x.value if x else None), norm(y.value if y else None)
            if vx != vy:
                add("in patch" if ok else "unexpected", "cell contents", {"cell": coord, "original": vx, "output": vy})
            sx, sy = style_sig(x) if x else None, style_sig(y) if y else None
            if sx != sy:
                add("in patch" if ok else "unexpected", "cell styles", {"cell": coord, "original": repr(sx), "output": repr(sy)})
            if y is not None and y.data_type == "f":
                cached = cache_b.cell(row=row, column=col).value
                before = cache_a.cell(row=row, column=col).value if x is not None else None
                if cached is None:
                    add("unexpected" if require_caches else "warnings", "formula cells with no cached value", coord)
                elif isinstance(cached, str) and cached in ERRORS and cached != before:
                    add("unexpected", "new cached error values", {"cell": coord, "value": cached, "original": norm(before)})
                elif norm(cached) != norm(before) and not ok:
                    add("info", "cached results changed outside the patch", {"cell": coord, "original": norm(before), "output": norm(cached)})

    ka, kb = part_kinds(original), part_kinds(output)
    for kind in sorted(set(ka) | set(kb)):
        if ka[kind] != kb[kind]:
            bucket = "info" if kind in BENIGN_PARTS else "unexpected"
            add(bucket, "package parts", {"kind": kind, "original": ka[kind], "output": kb[kind]})

    totals = {bucket: {k: len(v) for k, v in items.items()} for bucket, items in report.items()}
    for bucket in report.values():
        for key in bucket:
            bucket[key] = bucket[key][:max_items]
    report["totals"] = totals
    return report


def recalc_check(output):
    exe = shutil.which("formualizer")
    cmd = [exe] if exe else [sys.executable, "-m", "formualizer"]
    try:
        p = subprocess.run(cmd + ["recalc", output, "--check", "--json"], capture_output=True, text=True, timeout=600)
    except (OSError, subprocess.TimeoutExpired) as exc:
        return {"status": "unavailable", "detail": str(exc)}
    if p.returncode not in (0, 2, 3):
        return {"status": "unavailable", "detail": (p.stderr or p.stdout).strip()[:300]}
    try:
        data = json.loads(p.stdout.strip().splitlines()[-1])
    except (ValueError, IndexError):
        return {"status": "unavailable", "detail": p.stdout.strip()[:300]}
    keep = ("status", "formula_cells", "cache_cells_changed", "error_cells", "unknown_functions", "refusal", "message")
    return {k: data.get(k) for k in keep}


def main(argv=None):
    ap = argparse.ArgumentParser(description=(__doc__ or "").split("\n")[0])
    ap.add_argument("original")
    ap.add_argument("output")
    ap.add_argument("--allow", action="append", default=[], metavar="RANGE")
    ap.add_argument("--json", action="store_true")
    ap.add_argument("--require-caches", action="store_true", help="missing formula caches count as unexpected")
    ap.add_argument("--recalc-check", action="store_true", help="run formualizer recalc --check on OUTPUT")
    ap.add_argument("--max-items", type=int, default=20)
    args = ap.parse_args(argv)
    try:
        report = compare(args.original, args.output, parse_allow(args.allow), args.max_items, args.require_caches)
    except Exception as exc:  # unreadable file, bad range
        print(f"verify_workbook: {type(exc).__name__}: {exc}", file=sys.stderr)
        return 2
    if args.recalc_check:
        report["recalc check"] = rc = recalc_check(args.output)
        if rc.get("status") == "stale":
            report["totals"]["unexpected"]["recalc check: stale"] = 1
    failed = any(report["totals"]["unexpected"].values())
    report["result"] = "unexpected differences" if failed else "no unexpected differences"
    if args.json:
        print(json.dumps(report, indent=1, default=str))
    else:
        print(f"{report['result']}: {args.original} -> {args.output}")
        for bucket in ("unexpected", "warnings", "in patch", "info"):
            for key, count in report["totals"][bucket].items():
                print(f"\n[{bucket}] {key}: {count}")
                for item in report[bucket].get(key, []):
                    print(f"  {item}")
        if "recalc check" in report:
            print(f"\n[recalc check] {report['recalc check']}")
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
