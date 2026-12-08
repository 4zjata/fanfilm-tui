#!/usr/bin/env python3
"""Command-line entry point; parse options before the legacy core rewrites argv."""
import argparse
import json
import os
import sys


def main(argv=None) -> int:
    from tui import __version__

    parser = argparse.ArgumentParser(description="FanFilm terminal media browser")
    parser.add_argument("--version", action="version", version=f"fanfilm-tui {__version__}")
    parser.add_argument("--profile", metavar="DIR", help="Profile directory (also FF_PROFILE_DIR)")
    parser.add_argument("--check", action="store_true", help="Check packaged resources, providers and resolvers without network access")
    args = parser.parse_args(argv)
    if args.profile:
        os.environ["FF_PROFILE_DIR"] = args.profile
    stdout, stderr = sys.stdout, sys.stderr
    try:
        import tui.environment  # noqa: F401  MUST precede lib.* imports
        if args.check:
            from tui.diagnostics import check_installation
            report = check_installation()
        else:
            from tui.app import FanFilmApp
            app = FanFilmApp()
            app.run()
            return 0
    except Exception as error:
        sys.stdout, sys.stderr = stdout, stderr
        print(f"fanfilm-tui: {type(error).__name__}: {error}", file=stderr)
        return 1
    finally:
        sys.stdout, sys.stderr = stdout, stderr
    print(json.dumps(report, indent=2))
    return 0 if report["ok"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
