"""Append a timestamped operational event to the project log.

This helper uses only the Python standard library, so batch and shell launchers
can log before the virtual environment or project dependencies are available.
"""

from __future__ import annotations

import argparse
import logging
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent
BACKEND = ROOT / "backend"
if str(BACKEND) not in sys.path:
    sys.path.insert(0, str(BACKEND))

from services.logging_config import configure_logging  # noqa: E402


def main() -> None:
    parser = argparse.ArgumentParser(description="Write one timestamped project event")
    parser.add_argument("level", choices=["DEBUG", "INFO", "WARNING", "ERROR", "CRITICAL"])
    parser.add_argument("source")
    parser.add_argument("event")
    parser.add_argument("details", nargs="*")
    args = parser.parse_args()

    configure_logging()
    logger = logging.getLogger(args.source.replace("\n", " "))
    message = args.event.replace("\n", " ")
    details = " ".join(part.replace("\n", " ") for part in args.details)
    logger.log(getattr(logging, args.level), "%s%s", message, f" {details}" if details else "")


if __name__ == "__main__":
    main()
