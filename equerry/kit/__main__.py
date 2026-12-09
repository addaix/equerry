"""``python -m equerry.kit <command>`` (the same commands as ``equerry kit``)."""

import sys

from .cli import main

sys.exit(main())
