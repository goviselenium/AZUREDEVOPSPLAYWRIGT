"""Module entrypoint: ``python -m atlc``."""

import sys

from atlc.cli import main


if __name__ == "__main__":
    sys.exit(main())
