"""Console interface."""

import argparse
import json
import sys
from pathlib import Path

from . import __version__
from .core import AuditError, make_report, to_sarif


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(
        description="Audit a Git tree before checkout; bare repositories work."
    )
    parser.add_argument("repository", type=Path)
    parser.add_argument("--ref", default="HEAD", help="Commit, tag, or tree object; default HEAD")
    parser.add_argument("--target", choices=("portable", "windows", "macos"), default="portable")
    parser.add_argument(
        "--checkout-root-units",
        type=int,
        default=0,
        metavar="N",
        help="Future absolute checkout root length in UTF-16 units; 0 disables the legacy path advisory",
    )
    parser.add_argument("--format", choices=("text", "json", "sarif"), default="text")
    parser.add_argument("--version", action="version", version=__version__)
    args = parser.parse_args(argv)
    try:
        report = make_report(args.repository, args.ref, args.target, args.checkout_root_units)
        if args.format in ("json", "sarif"):
            print(
                json.dumps(
                    to_sarif(report) if args.format == "sarif" else report,
                    indent=2,
                    ensure_ascii=True,
                )
            )
        else:
            print(
                f"Tree {report['tree']}: {report['entry_count']} entries, {report['finding_count']} findings"
            )
            for finding in report["findings"]:
                names = json.dumps([finding["path"], *finding["related"]], ensure_ascii=True)
                print(f"{finding['rule']}: {names}: {finding['message']}")
        return 1 if report["finding_count"] else 0
    except (AuditError, OSError, UnicodeError) as exc:
        print(f"refport: {exc}", file=sys.stderr)
        return 2
