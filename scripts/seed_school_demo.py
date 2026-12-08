"""Add two CBSE and two IB demo schools with sample students, for testing.

Run from the project root with the backend's Python, after the admin account
exists:

    python scripts/seed_school_demo.py

Restart the backend afterwards. Sign-in details are written to
``data/system/school/demo_accounts.txt`` (readable by you only).
"""

from __future__ import annotations

import sys


def main() -> int:
    from deeptutor.multi_user.school_demo import seed

    try:
        result = seed()
    except RuntimeError as exc:
        print(exc, file=sys.stderr)
        return 1
    print(
        f"Demo ready: {result['schools']} schools, {result['accounts']} accounts"
        f"{', sample activity added' if result['activity_added'] else ''}."
    )
    print(f"Sign-in details: {result['accounts_file']}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
