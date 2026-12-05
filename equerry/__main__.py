"""Command line: ``python -m equerry validate-file <path> [--kind Item]``, ``python -m equerry kinds``."""

from __future__ import annotations


def main(argv=None) -> int:
    """Dispatch the functions of :mod:`equerry.tools` as subcommands, printing JSON."""
    import cw
    from cw.egress import json_egress

    from equerry.tools import TOOLS

    return cw.dispatch(TOOLS, argv, egress=json_egress)


if __name__ == "__main__":
    raise SystemExit(main())
