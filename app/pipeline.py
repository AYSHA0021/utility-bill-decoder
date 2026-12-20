"""Batch run: fill level1.csv and level2.csv from a folder of bill images.

Row order, column names, bill_id, question_id and question text are kept
exactly as in the templates. Every cell is always filled (fallbacks on error).
"""
from __future__ import annotations

import csv
import json
import logging
from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path
from typing import Any, Callable

from .answer import FALLBACK, answer_questions
from .config import settings
from .extract import extract_bill
from .imaging import ImageError
from .schema import empty_level1, to_submission
from .extract import provider_from_name

log = logging.getLogger("pipeline")
IMAGE_EXTS = (".png", ".jpg", ".jpeg", ".webp")
Progress = Callable[[str, dict[str, Any]], None]


def find_image(bills_dir: Path, bill_id: str) -> Path | None:
    for ext in IMAGE_EXTS:
        for candidate in (bills_dir / f"{bill_id}{ext}", bills_dir / f"{bill_id}{ext.upper()}"):
            if candidate.exists():
                return candidate
    return None


def read_csv(path: Path) -> tuple[list[str], list[dict[str, str]]]:
    with path.open(newline="", encoding="utf-8-sig") as f:
        reader = csv.DictReader(f)
        return list(reader.fieldnames or []), list(reader)


def write_csv(path: Path, fields: list[str], rows: list[dict[str, Any]]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", newline="", encoding="utf-8") as f:
        writer = csv.DictWriter(f, fieldnames=fields, quoting=csv.QUOTE_MINIMAL)
        writer.writeheader()
        for r in rows:
            writer.writerow({k: r.get(k, "") for k in fields})


def level1_cell(result: dict[str, Any]) -> str:
    return json.dumps(result["submission"], ensure_ascii=False, separators=(",", ":"))


def run_batch(bills_dir: Path, csv_dir: Path | None, out_dir: Path,
              progress: Progress | None = None, use_cache: bool = True) -> dict[str, Any]:
    settings.check()
    notify = progress or (lambda event, data: None)
    bills_dir, out_dir = Path(bills_dir), Path(out_dir)

    # ---- inputs ------------------------------------------------------------
    l1_fields, l1_rows = ["bill_id", "json"], []
    l2_fields, l2_rows = ["bill_id", "question_id", "question", "answer"], []
    if csv_dir and (Path(csv_dir) / "level1.csv").exists():
        l1_fields, l1_rows = read_csv(Path(csv_dir) / "level1.csv")
    else:
        l1_rows = [{"bill_id": p.stem, "json": ""} for p in sorted(bills_dir.iterdir())
                   if p.suffix.lower() in IMAGE_EXTS]
    if csv_dir and (Path(csv_dir) / "level2.csv").exists():
        l2_fields, l2_rows = read_csv(Path(csv_dir) / "level2.csv")

    bill_ids = list(dict.fromkeys([r["bill_id"] for r in l1_rows] + [r["bill_id"] for r in l2_rows]))
    questions: dict[str, list[tuple[str, str]]] = {}
    for r in l2_rows:
        questions.setdefault(r["bill_id"], []).append((r["question_id"], r["question"]))
    notify("start", {"bills": len(bill_ids), "questions": len(l2_rows)})

    # ---- per bill: extract then answer --------------------------------------
    def work(bill_id: str) -> tuple[str, dict[str, Any], dict[str, str]]:
        path = find_image(bills_dir, bill_id)
        if path is None:
            log.error("%s: image not found in %s", bill_id, bills_dir)
            res = {"name": bill_id, "level1": empty_level1(provider_from_name(bill_id)), "extras": {},
                   "checks": [], "score": 0, "error": "image not found"}
            res["submission"] = to_submission(res["level1"])
            return bill_id, res, {q: FALLBACK for q, _ in questions.get(bill_id, [])}
        raw = path.read_bytes()
        try:
            res = extract_bill(raw, name=bill_id, use_cache=use_cache)
        except ImageError as exc:
            res = {"name": bill_id, "level1": empty_level1(provider_from_name(bill_id)), "extras": {},
                   "checks": [], "score": 0, "error": str(exc)}
            res["submission"] = to_submission(res["level1"])
        notify("extracted", {"bill_id": bill_id, "score": res.get("score"), "error": res.get("error")})
        answers: dict[str, str] = {}
        if questions.get(bill_id):
            out = answer_questions(res, questions[bill_id], raw)
            answers = out["answers"]
            res["level2"] = out
        notify("answered", {"bill_id": bill_id, "count": len(answers)})
        return bill_id, res, answers

    results: dict[str, dict[str, Any]] = {}
    all_answers: dict[str, dict[str, str]] = {}
    with ThreadPoolExecutor(max_workers=max(1, settings.max_workers)) as pool:
        futures = [pool.submit(work, b) for b in bill_ids]
        for fut in as_completed(futures):
            try:
                bid, res, ans = fut.result()
            except Exception as exc:  # noqa: BLE001 - never let one bill stop the batch
                log.exception("unexpected error: %s", exc)
                continue
            results[bid], all_answers[bid] = res, ans

    # ---- outputs (template order preserved, no empty cells) -----------------
    for r in l1_rows:
        res = results.get(r["bill_id"])
        if res is None:
            lvl = empty_level1(provider_from_name(r["bill_id"]))
            r["json"] = json.dumps(to_submission(lvl), separators=(",", ":"))
        else:
            r["json"] = level1_cell(res)
    for r in l2_rows:
        r["answer"] = all_answers.get(r["bill_id"], {}).get(r["question_id"]) or FALLBACK

    write_csv(out_dir / "level1.csv", l1_fields, l1_rows)
    if l2_rows:
        write_csv(out_dir / "level2.csv", l2_fields, l2_rows)

    details_dir = out_dir.parent / "run_details"
    details_dir.mkdir(parents=True, exist_ok=True)
    for bid, res in results.items():
        (details_dir / f"{bid}.json").write_text(json.dumps(res, ensure_ascii=False, indent=2, default=str),
                                                 encoding="utf-8")

    summary = {
        "bills": len(l1_rows), "answers": len(l2_rows),
        "errors": {b: r.get("error") for b, r in results.items() if r.get("error")},
        "avg_audit_score": round(sum(r.get("score", 0) for r in results.values()) / max(len(results), 1)),
        "level1_csv": str(out_dir / "level1.csv"),
        "level2_csv": str(out_dir / "level2.csv") if l2_rows else None,
    }
    notify("done", summary)
    return summary
