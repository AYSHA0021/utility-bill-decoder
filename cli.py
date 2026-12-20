"""Command line entry point.

  python cli.py run --bills test/bills --csv test/csv --out output
  python cli.py extract samples/KESC_0008.png
  python cli.py ask samples/KESC_0008.png "How much of my bill is taxes?"
  python cli.py check --out output --csv test/csv
  python cli.py clear-cache
"""
from __future__ import annotations

import argparse
import json
import logging
import sys
from pathlib import Path

from app import cache
from app.checker import check_outputs
from app.config import settings


def _setup_logging(verbose: bool) -> None:
    logging.basicConfig(level=logging.INFO if verbose else logging.WARNING,
                        format="%(asctime)s %(levelname)-7s %(name)s: %(message)s", datefmt="%H:%M:%S")


def cmd_run(a: argparse.Namespace) -> int:
    from app.pipeline import run_batch

    def progress(event: str, data: dict) -> None:
        if event == "start":
            print(f"Processing {data['bills']} bills and {data['questions']} questions with "
                  f"{settings.provider}/{settings.model}")
        elif event == "extracted":
            flag = f"ERROR: {data['error']}" if data.get("error") else f"audit {data.get('score')}%"
            print(f"  [L1] {data['bill_id']:<14} {flag}")
        elif event == "answered" and data["count"]:
            print(f"  [L2] {data['bill_id']:<14} {data['count']} answers")

    summary = run_batch(Path(a.bills), Path(a.csv) if a.csv else None, Path(a.out), progress, not a.no_cache)
    print(json.dumps(summary, indent=2))
    problems = check_outputs(Path(a.out), Path(a.csv) if a.csv else None) if summary.get("level2_csv") else []
    print("Output check:", "all good" if not problems else "\n  " + "\n  ".join(problems))
    return 0 if not problems else 1


def cmd_extract(a: argparse.Namespace) -> int:
    from app.extract import extract_bill

    settings.check()
    p = Path(a.image)
    res = extract_bill(p.read_bytes(), name=p.stem, use_cache=not a.no_cache)
    print(json.dumps(res["submission"], indent=2, ensure_ascii=False))
    for c in res.get("checks", []):
        print(f"  [{c['status']:>4}] {c['label']}: {c['detail']}")
    if res.get("insights"):
        print("\nInsights and recommendations:")
        for i in res["insights"]:
            tag = " (estimate)" if i.get("estimate") else ""
            print(f"  [{i['level']:>5}] {i['title']}{tag}\n          {i['detail']}")
            if i.get("action"):
                print(f"          What you can do: {i['action']}")
    return 0 if not res.get("error") else 1


def cmd_ask(a: argparse.Namespace) -> int:
    from app.answer import answer_questions
    from app.extract import extract_bill

    settings.check()
    p = Path(a.image)
    raw = p.read_bytes()
    res = extract_bill(raw, name=p.stem)
    out = answer_questions(res, [("ASK1", a.question)], raw)
    print(out["answers"]["ASK1"])
    return 0


def cmd_check(a: argparse.Namespace) -> int:
    problems = check_outputs(Path(a.out), Path(a.csv) if a.csv else None)
    print("All good: ready to submit." if not problems else "Problems:\n  " + "\n  ".join(problems))
    return 0 if not problems else 1


def main() -> int:
    ap = argparse.ArgumentParser(description="Utility Bill Decoder")
    ap.add_argument("-v", "--verbose", action="store_true")
    sub = ap.add_subparsers(dest="cmd", required=True)

    r = sub.add_parser("run", help="fill level1.csv and level2.csv for a folder of bills")
    r.add_argument("--bills", required=True)
    r.add_argument("--csv", help="folder with the level1.csv / level2.csv templates")
    r.add_argument("--out", default="output")
    r.add_argument("--no-cache", action="store_true")
    r.set_defaults(fn=cmd_run)

    e = sub.add_parser("extract", help="Level 1 JSON for one image")
    e.add_argument("image")
    e.add_argument("--no-cache", action="store_true")
    e.set_defaults(fn=cmd_extract)

    q = sub.add_parser("ask", help="ask one question about one bill")
    q.add_argument("image")
    q.add_argument("question")
    q.set_defaults(fn=cmd_ask)

    c = sub.add_parser("check", help="validate output CSVs before submitting")
    c.add_argument("--out", default="output")
    c.add_argument("--csv")
    c.set_defaults(fn=cmd_check)

    x = sub.add_parser("clear-cache", help="delete cached model results")
    x.set_defaults(fn=lambda a: print(f"Removed {cache.clear()} cached results") or 0)

    args = ap.parse_args()
    _setup_logging(args.verbose)
    try:
        return args.fn(args)
    except ValueError as exc:  # configuration problems
        print(f"Error: {exc}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main())
