"""CLI entrypoint that forwards to the package implementation."""

import sys

from macroci.cli import main


if __name__ == "__main__":
    sys.exit(main())
