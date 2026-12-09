"""Write ``release.json`` for a checkout: ``python scripts/build_release.py [--source DIR] [--out FILE]``.

A thin wrapper over ``python -m equerry kit build-release`` for CI, which generates the manifest
(it is not committed) and signs it.
"""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))  # run from a checkout

from equerry.kit.cli import main  # noqa: E402

if __name__ == "__main__":
    sys.exit(main(["build-release", *sys.argv[1:]]))
