"""Command line: ``python -m equerry validate-file <path> [--kind Item]``, ``python -m equerry kinds``."""

from __future__ import annotations


#: Subcommands whose ``{"ok": false}`` exits nonzero, so ``attempt ... && act`` never acts on a refusal.
REFUSING = frozenset({"attempt"})
REFUSED_EXIT = 3


def main(argv=None) -> int:
    """Dispatch the functions of :mod:`equerry.tools` as subcommands, printing JSON."""
    import sys

    import cw
    from cw.egress import json_egress

    from equerry.tools import TOOLS

    argv = list(sys.argv[1:] if argv is None else argv)
    seen = []

    def egress(result, *args, **kwargs):
        seen.append(result)
        return json_egress(result, *args, **kwargs)

    code = cw.dispatch(TOOLS, argv, egress=egress)
    refused = argv[:1] and argv[0] in REFUSING and seen and isinstance(seen[-1], dict) and seen[-1].get("ok") is False
    return REFUSED_EXIT if (not code and refused) else code


if __name__ == "__main__":
    raise SystemExit(main())
