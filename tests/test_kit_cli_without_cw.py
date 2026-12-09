"""``equerry kit`` runs without the ``cli`` extra: a fresh install (``uvx --from git+...``) has no ``cw``."""

import builtins

import pytest

from equerry.__main__ import main


def test_kit_help_does_not_import_cw(monkeypatch, capsys):
    real_import = builtins.__import__

    def no_cw(name, *args, **kwargs):
        if name == "cw" or name.startswith("cw."):
            raise ModuleNotFoundError("No module named 'cw'")
        return real_import(name, *args, **kwargs)

    monkeypatch.setattr(builtins, "__import__", no_cw)
    with pytest.raises(SystemExit) as exc:
        main(["kit", "--help"])
    assert exc.value.code == 0
    assert "adopt" in capsys.readouterr().out
