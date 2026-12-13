"""Check the school's Google sign-in setup.

Run from the project root with the backend's Python:

    python scripts/check_google_sign_in.py

It prints the redirect URI, scopes and APIs to enter in Google Cloud Console,
says what is still missing, and tests the client ID and secret with Google.
Pass --offline to skip the test with Google.
"""

from __future__ import annotations

import argparse
import sys


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--offline", action="store_true", help="do not contact Google")
    args = parser.parse_args()

    from deeptutor.multi_user.google_setup_check import (
        check_settings,
        console_steps,
        probe_client,
    )
    from deeptutor.multi_user.school_config import load_school_settings, settings_path
    from deeptutor.services.auth import AUTH_ENABLED, list_users

    settings = load_school_settings()
    admin_exists = any(user.get("role") == "admin" for user in list_users())
    print(f"Settings file: {settings_path()}\n")
    print("\n".join(console_steps(settings)))
    print()

    findings = check_settings(settings, auth_enabled=AUTH_ENABLED, admin_exists=admin_exists)
    google = settings["google"]
    if not args.offline and google["client_id"] and google["client_secret"]:
        findings.append(probe_client(settings))
    for finding in findings:
        print(f"[{'ok' if finding.ok else 'TODO'}] {finding.message}")

    ready = all(finding.ok for finding in findings)
    print('\nReady: restart the backend and use "Sign in with Google".' if ready else "")
    return 0 if ready else 1


if __name__ == "__main__":
    sys.exit(main())
