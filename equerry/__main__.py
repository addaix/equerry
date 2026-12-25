"""Command line: ``python -m equerry validate-file <path> [--kind Item]``, ``python -m equerry kinds``.

An argument the tool types as an object (``submit``'s item, ``record``'s and
``respond``'s invocation) is given as JSON text: ``python -m equerry submit '{"title": "x"}'``."""

from __future__ import annotations


def json_object(text: str) -> dict:
    """A command-line argument that must be a JSON object: parsed, or a usage error that
    never echoes the text (it may hold anything the caller pasted)."""
    import argparse

    from equerry.tools import _loads, _why

    try:
        value = _loads(text)
    except (ValueError, RecursionError) as exc:
        raise argparse.ArgumentTypeError(
            "a repeated key in the JSON object" if _why(exc).startswith("duplicate key") else "not JSON; give a JSON object") from None
    if not isinstance(value, dict):
        raise argparse.ArgumentTypeError(f"a JSON object, not a JSON {type(value).__name__}")
    return value


def decode_hint(param, hint):
    """cw's decode seam for the tools: a parameter typed ``dict`` takes a JSON object; any
    other hint infers nothing, so its token reaches the tool as text, as before."""
    import typing

    return {"type": json_object} if hint is dict or typing.get_origin(hint) is dict else {}


#: Subcommands whose ``{"ok": false}`` exits nonzero, so ``attempt ... && act`` never acts on a refusal.
REFUSING = frozenset({"attempt", "record-outcome"})
REFUSED_EXIT = 3

#: What to install for the commands that are not one of ``main``'s stdlib ones, in double quotes, which every shell takes.
CLI_INSTALL = '"equerry[cli] @ git+https://github.com/addaix/equerry"'


def main(argv=None) -> int:
    """Dispatch the functions of :mod:`equerry.tools` as subcommands, printing JSON."""
    import sys

    argv = list(sys.argv[1:] if argv is None else argv)
    if argv[:1] == ["kit"]:  # the safe-update installer: stdlib argparse, and it must run without the cli extra
        from equerry.kit.cli import main as kit_main

        return kit_main(argv[1:])

    if argv[:1] == ["ask"]:  # a local page for the principal's secrets and yes; stdlib only
        from equerry.ask import main as ask_main

        return ask_main(argv[1:])

    if argv[:1] == ["projects"]:  # stdlib argparse, like kit: runs without the cli extra
        from equerry.projects import main as projects_main

        return projects_main(argv[1:])

    if argv[:1] == ["client"]:  # a client team's repository: scaffold and check
        from equerry.client import main as client_main

        return client_main(argv[1:])

    if argv[:1] == ["walls"]:  # also run by its path, as a hook, where equerry is not installed
        from equerry.walls import main as walls_main

        return walls_main(argv[1:])

    if argv[:1] == ["catalogue"]:  # stdlib argparse, like kit
        from equerry.catalogue import main as catalogue_main

        return catalogue_main(argv[1:])

    import dataclasses

    try:
        import cw
        from cw.egress import json_egress
    except ModuleNotFoundError as exc:
        if (exc.name or "").partition(".")[0] != "cw":
            raise
        print(f"equerry: this needs the cli extra (kit, ask, projects, client, walls and catalogue do not): "
              f"pip install {CLI_INSTALL}, or uv tool install with the same", file=sys.stderr)
        return 1

    from equerry.tools import TOOLS

    seen = []

    def egress(result, *args, **kwargs):
        seen.append(result)
        return json_egress(result, *args, **kwargs)

    convention = dataclasses.replace(cw.dispatch.__kwdefaults__["convention"], resolve_hints=True, decode=decode_hint)
    code = cw.dispatch(TOOLS, argv, convention=convention, egress=egress)
    refused = argv[:1] and argv[0] in REFUSING and seen and isinstance(seen[-1], dict) and seen[-1].get("ok") is False
    return REFUSED_EXIT if (not code and refused) else code


if __name__ == "__main__":
    raise SystemExit(main())
