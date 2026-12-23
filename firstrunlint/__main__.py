import argparse
import json
import sys
from pathlib import Path

from . import __version__, scan
from .demo import demo
from .render import annotations, console, html_report


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(prog="firstrunlint",
        description="Find Python file references that could break a fresh clone.")
    parser.add_argument("root", nargs="?", default=".", help="project directory (default: current)")
    parser.add_argument("--version", action="version", version=__version__)
    parser.add_argument("--tracked", action="store_true", help="limit checks to Git-indexed files")
    parser.add_argument("--exclude", action="append", default=[], metavar="DIR",
                        help="skip a directory basename everywhere, repeat as needed")
    parser.add_argument("--format", choices=["text", "github", "json"], default="text")
    parser.add_argument("--html", type=Path, metavar="REPORT.html", help="write an offline HTML report")
    parser.add_argument("--strict", action="store_true", help="also fail on warnings")
    parser.add_argument("--demo", action="store_true", help="compare two temporary sample projects")
    args = parser.parse_args(argv)
    if args.demo and (args.root != "." or args.format != "text" or args.tracked or args.exclude):
        parser.error("Use --demo on its own or with --html.")
    try:
        if args.demo:
            report, corrected = demo()
            title = "Trip analysis · Before fixes"
        else:
            report = scan(args.root, tracked=args.tracked, exclude=args.exclude)
            title = Path(args.root).resolve().name
        if args.html:
            if args.html.suffix.lower() != ".html" or args.html.is_symlink():
                raise ValueError("Use a regular .html report path.")
            html_report(args.html, report, title)
    except (ValueError, OSError) as exc:
        print(f"firstrunlint: {exc}", file=sys.stderr)
        return 2
    if args.demo:
        print("BEFORE\n" + console(report) + "\n\nAFTER\n" + console(corrected))
        return int(report.errors != 3 or bool(corrected.findings))
    if args.format == "json":
        print(json.dumps(report.as_dict(), indent=2))
    elif args.format == "github":
        print(annotations(report))
    else:
        print(console(report))
    return int(bool(report.errors or (args.strict and report.warnings)))


if __name__ == "__main__":
    sys.exit(main())
