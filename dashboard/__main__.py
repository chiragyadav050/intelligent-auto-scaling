"""Allow ``python -m dashboard`` to invoke the CLI."""

from dashboard.cli import main

if __name__ == "__main__":
    raise SystemExit(main())
