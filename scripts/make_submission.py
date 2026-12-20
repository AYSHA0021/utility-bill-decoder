"""Build the competition ZIP safely (you can submit only once).

  python scripts/make_submission.py --csv test/csv
  python scripts/make_submission.py --csv test/csv --demo demo.mp4

Checks before zipping:
  * both CSVs exist, are valid, match the template rows, have no empty cells
  * no real .env file and no API-key-looking strings in the source
  * ZIP is 15 MB or smaller
"""
from __future__ import annotations

import argparse
import re
import sys
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from app.checker import check_outputs  # noqa: E402

SOURCE_ITEMS = ["app", "web", "tests", "scripts", "samples", "cli.py", "server.py", "run.py", "start.bat", "start.sh",
                "README.md", ".env.example", "requirements.txt", ".gitignore"]
SKIP_PARTS = {"__pycache__", ".cache", ".pytest_cache", "run_details", "output", ".venv"}
SECRET = re.compile(r"(sk-ant-[A-Za-z0-9_\-]{20,}|sk-(proj-)?[A-Za-z0-9_\-]{30,}|AIza[0-9A-Za-z_\-]{30,})")
MAX_BYTES = 15 * 1024 * 1024
DEMO_EXTS = {".mp4", ".mov", ".webm"}
# The portal accepts only source code and text in source/ (no images, venv or binaries).
TEXT_EXTS = {".py", ".js", ".html", ".css", ".md", ".txt", ".json", ".csv", ".bat", ".sh", ".example", ".toml", ".cfg", ".ini"}
TEXT_NAMES = {".gitignore", ".env.example"}


def source_files(include_samples: bool = True) -> list[Path]:
    files: list[Path] = []
    for item in SOURCE_ITEMS:
        if item == "samples" and not include_samples:
            continue
        p = ROOT / item
        if p.is_file():
            files.append(p)
        elif p.is_dir():
            files += [f for f in p.rglob("*") if f.is_file() and not (SKIP_PARTS & set(f.parts))]
    # Keep only text/code files: images (logo, sample bills) and binaries are left out automatically.
    files = [f for f in files if f.suffix.lower() in TEXT_EXTS or f.name in TEXT_NAMES]
    return files


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", default="output", help="folder with level1.csv and level2.csv")
    ap.add_argument("--csv", help="folder with the original templates, to compare rows")
    ap.add_argument("--demo", help="optional demo video (.mp4, .mov or .webm)")
    ap.add_argument("--zip", default="submission.zip")
    ap.add_argument("--no-samples", action="store_true", help="kept for compatibility; images are never included now")
    args = ap.parse_args()

    out_dir = (ROOT / args.out) if not Path(args.out).is_absolute() else Path(args.out)
    csv_dir = None
    if args.csv:
        csv_dir = (ROOT / args.csv) if not Path(args.csv).is_absolute() else Path(args.csv)

    problems = check_outputs(out_dir, csv_dir)
    if not csv_dir:
        print("Note: pass --csv test/csv to also compare against the templates.")

    files = source_files(not args.no_samples)
    if any(f.name == ".env" for f in files):
        problems.append("a real .env file would be included")
    for f in files:
        if f.suffix in {".py", ".js", ".html", ".md", ".txt", ".example", ".json", ".css", ".bat", ".sh"}:
            if SECRET.search(f.read_text(encoding="utf-8", errors="ignore")):
                problems.append(f"possible API key in {f.relative_to(ROOT)}")

    demo = Path(args.demo) if args.demo else None
    if demo and (not demo.exists() or demo.suffix.lower() not in DEMO_EXTS):
        problems.append(f"demo must be an existing .mp4/.mov/.webm file: {demo}")

    if problems:
        print("NOT READY. Fix these first:\n  " + "\n  ".join(problems))
        return 1

    zip_path = ROOT / args.zip
    with zipfile.ZipFile(zip_path, "w", zipfile.ZIP_DEFLATED) as z:
        z.write(out_dir / "level1.csv", "output/level1.csv")
        z.write(out_dir / "level2.csv", "output/level2.csv")
        for f in files:
            z.write(f, f"source/{f.relative_to(ROOT).as_posix()}")
        if demo:
            z.write(demo, f"demo/demo{demo.suffix.lower()}")

    size = zip_path.stat().st_size
    with zipfile.ZipFile(zip_path) as z:
        names = z.namelist()
    print(f"Created {zip_path.name}: {size / 1024 / 1024:.2f} MB, {len(names)} files")
    for top in ("output/", "source/README.md", "source/.env.example", "source/requirements.txt", "demo/"):
        print(f"  {'ok ' if any(n.startswith(top) for n in names) else '-- '} {top}")
    if size > MAX_BYTES:
        print("ZIP is larger than 15 MB. Re-run with --no-samples or compress the demo video.")
        return 1
    print("Ready to upload at https://build.womentechquest.com/submit")
    return 0


if __name__ == "__main__":
    sys.exit(main())
