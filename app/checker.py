"""Pre-submission checks for the two output CSVs (you can submit only once)."""
from __future__ import annotations

import csv
import json
from pathlib import Path

from .schema import CHARGE_TYPES, LEVEL1_FIELDS, NUMERIC_FIELDS, TAX_TYPES


def _rows(path: Path) -> tuple[list[str], list[dict[str, str]]]:
    with path.open(newline="", encoding="utf-8-sig") as f:
        r = csv.DictReader(f)
        return list(r.fieldnames or []), list(r)


def check_outputs(out_dir: Path, template_dir: Path | None = None) -> list[str]:
    """Return a list of problems; empty list means ready to submit."""
    problems: list[str] = []
    l1, l2 = Path(out_dir) / "level1.csv", Path(out_dir) / "level2.csv"
    for p in (l1, l2):
        if not p.exists():
            problems.append(f"missing file: {p}")
    if problems:
        return problems

    f1, r1 = _rows(l1)
    if f1 != ["bill_id", "json"]:
        problems.append(f"level1.csv columns are {f1}, expected ['bill_id', 'json']")
    for row in r1:
        bid = row.get("bill_id")
        try:
            obj = json.loads(row.get("json") or "")
        except json.JSONDecodeError:
            problems.append(f"level1 {bid}: json cell is empty or invalid")
            continue
        if "\n" in row["json"]:
            problems.append(f"level1 {bid}: JSON spans several lines")
        missing = [k for k in LEVEL1_FIELDS if k not in obj]
        if missing:
            problems.append(f"level1 {bid}: missing fields {missing}")
        for k in NUMERIC_FIELDS:
            if obj.get(k) is not None and not isinstance(obj[k], (int, float)):
                problems.append(f"level1 {bid}: {k} is not a number")
        for c in obj.get("charges") or []:
            if c.get("type") not in CHARGE_TYPES or not isinstance(c.get("amount"), (int, float)):
                problems.append(f"level1 {bid}: bad charge entry {c}")
        for t in obj.get("taxes") or []:
            if t.get("type") not in TAX_TYPES or not isinstance(t.get("amount"), (int, float)):
                problems.append(f"level1 {bid}: bad tax entry {t}")

    f2, r2 = _rows(l2)
    if f2 != ["bill_id", "question_id", "question", "answer"]:
        problems.append(f"level2.csv columns are {f2}")
    for row in r2:
        if not (row.get("answer") or "").strip():
            problems.append(f"level2 {row.get('bill_id')} {row.get('question_id')}: empty answer")

    if template_dir:
        for name, out_rows, keys in (("level1.csv", r1, ["bill_id"]),
                                     ("level2.csv", r2, ["bill_id", "question_id", "question"])):
            tpl = Path(template_dir) / name
            if tpl.exists():
                _, t_rows = _rows(tpl)
                if len(t_rows) != len(out_rows):
                    problems.append(f"{name}: {len(out_rows)} rows, template has {len(t_rows)}")
                for i, (a, b) in enumerate(zip(t_rows, out_rows)):
                    if any(a.get(k) != b.get(k) for k in keys):
                        problems.append(f"{name}: row {i + 2} differs from the template ({keys})")
                        break
    return problems
