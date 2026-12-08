from __future__ import annotations

import argparse
import csv
import json
import webbrowser
from datetime import datetime, timezone
from pathlib import Path

from .graph import analyze
from .report import render
from .scan import scan
from .summary import summarize


def build(path: Path, dir_depth: int = 1, excludes: list[str] | None = None) -> dict:
    return analyze(scan(path, excludes=excludes), dir_depth=dir_depth)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        prog="xray",
        description="Scan a codebase and write an interactive dependency report.",
    )
    parser.add_argument("path", nargs="?", default=".", help="directory to scan (default: .)")
    parser.add_argument(
        "-o", "--out", default="xray-report.html", help="output html file"
    )
    parser.add_argument(
        "--dir-depth", type=int, default=1, help="how many path segments define a group"
    )
    parser.add_argument("--json", dest="json_out", help="also write the raw graph as json")
    parser.add_argument("--csv", dest="csv_out", help="write per-file metrics as csv")
    parser.add_argument(
        "--exclude",
        action="append",
        default=[],
        metavar="GLOB",
        help="skip paths matching this glob (repeatable, on top of .xrayignore)",
    )
    parser.add_argument("--open", action="store_true", help="open the report when done")
    parser.add_argument(
        "--summary",
        action="store_true",
        help="print a short architecture summary",
    )
    parser.add_argument(
        "--llm",
        action="store_true",
        help="with --summary, try OPENAI_API_KEY / OPENROUTER_API_KEY first",
    )
    args = parser.parse_args(argv)

    root = Path(args.path).expanduser().resolve()
    if not root.is_dir():
        parser.error(f"not a directory: {root}")

    print(f"scanning {root} ...")
    data = build(root, dir_depth=args.dir_depth, excludes=args.exclude)

    stats = data["stats"]
    print(
        f"  {stats['files']} files, {stats['edges']} edges, "
        f"{stats['loc']} loc, {stats['cycles']} circular group(s)"
    )

    out = Path(args.out).expanduser()
    if out.parent and not out.parent.exists():
        out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(render(data), encoding="utf-8")
    print(f"wrote {out}")

    if args.json_out:
        json_path = Path(args.json_out)
        json_path.write_text(json.dumps(data, indent=2), encoding="utf-8")
        print(f"wrote {json_path}")

    if args.csv_out:
        csv_path = Path(args.csv_out)
        with csv_path.open("w", newline="", encoding="utf-8") as handle:
            writer = csv.writer(handle)
            writer.writerow([
                "path", "language", "loc", "fan_in", "fan_out", "churn",
                "in_cycle", "directory", "last_commit",
            ])
            for file in data["files"]:
                last_commit = (
                    datetime.fromtimestamp(file["last_commit"], tz=timezone.utc).strftime("%Y-%m-%d")
                    if file["last_commit"]
                    else ""
                )
                writer.writerow([
                    file["id"],
                    file["language"],
                    file["loc"],
                    file["fan_in"],
                    file["fan_out"],
                    file["churn"],
                    "yes" if file["in_cycle"] else "no",
                    file["directory"],
                    last_commit,
                ])
        print(f"wrote {csv_path}")

    if args.open:
        webbrowser.open(out.resolve().as_uri())

    if args.summary:
        print()
        print(summarize(data, use_llm=args.llm))

    return 0
