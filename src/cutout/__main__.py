"""Allow running the app with ``python -m cutout``."""

import sys

from cutout.app import main

if __name__ == "__main__":
    sys.exit(main())
