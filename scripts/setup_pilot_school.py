"""Set up the ULL Auremont pilot school with the full CBSE syllabus, Nursery to Class 10.

Run from the project root with the backend's Python:

    python scripts/setup_pilot_school.py                  # school, classes, curricula
    python scripts/setup_pilot_school.py --sections A,B   # two sections per grade
    python scripts/setup_pilot_school.py --fill           # then AI-write every lesson
    python scripts/setup_pilot_school.py --fill --limit 20

``--fill`` uses the AI model set in Settings. It goes chapter by chapter and
saves after each one, so it can be stopped and run again: finished chapters
are skipped. Restart the backend afterwards so the new classes appear.
"""

from __future__ import annotations

import argparse
import asyncio
from datetime import date
import sys


def _list(value: str) -> list[str]:
    return [part.strip() for part in value.split(",") if part.strip()]


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--sections", default="A", help="Sections per grade, e.g. A,B (default A)")
    parser.add_argument("--grades", default="", help="Only these grades, e.g. Nursery,LKG,1,2")
    parser.add_argument(
        "--start", default="", help="First lesson date YYYY-MM-DD (default: school year start)"
    )
    parser.add_argument(
        "--replace", action="store_true", help="Rebuild curricula that already exist"
    )
    parser.add_argument("--fill", action="store_true", help="AI-write notes, practice and tests")
    parser.add_argument(
        "--fill-only", action="store_true", help="Skip setup, only run the fill loop"
    )
    parser.add_argument("--limit", type=int, default=None, help="At most this many AI calls")
    args = parser.parse_args()

    from deeptutor.multi_user import school_pilot

    if not args.fill_only:
        result = school_pilot.setup(
            sections=_list(args.sections),
            grades=_list(args.grades) or None,
            start=date.fromisoformat(args.start) if args.start else None,
            replace=args.replace,
        )
        print(
            f"{result['school']}: {len(result['classes'])} classes "
            f"({', '.join(result['grades'])}); {result['created']} curricula created, "
            f"{result['kept']} kept as they were."
        )
    if args.fill or args.fill_only:
        totals = asyncio.run(school_pilot.fill(limit=args.limit, report=print))
        print(
            f"Fill: {totals['written']} chapters written, {totals['cached']} reused, "
            f"{totals['failed']} failed, {totals['left']} of {totals['chapters']} still to write."
        )
        if totals["failed"]:
            print("Run the same command again to retry the failed chapters.", file=sys.stderr)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
