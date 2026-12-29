"""Command line entry point."""

import argparse
import sys
from collections.abc import Sequence

from room_voice import __version__


def main(argv: Sequence[str] | None = None) -> int:
    """Parse the arguments, run the command, return the exit code."""
    parser = argparse.ArgumentParser(
        prog="room_voice",
        description="A room microphone for a home server: waits for a wake word, listens, and speaks the answer",
    )
    parser.add_argument("--version", action="version", version=__version__)
    parser.parse_args(argv)
    parser.print_help()
    return 0


if __name__ == "__main__":
    sys.exit(main())
