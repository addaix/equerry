"""Without the ``cli`` extra (a fresh ``uvx --from git+...`` has no ``cw``) ``equerry kit`` runs, and the other
commands say which install brings it."""

import builtins
import subprocess
import sys

import pytest

from equerry.__main__ import main


@pytest.fixture
def without_cw(monkeypatch):
    real_import = builtins.__import__

    def no_cw(name, *args, **kwargs):
        if name == "cw" or name.startswith("cw."):
            raise ModuleNotFoundError("No module named 'cw'", name="cw")
        return real_import(name, *args, **kwargs)

    monkeypatch.setattr(builtins, "__import__", no_cw)


def test_kit_help_does_not_import_cw(without_cw, capsys):
    with pytest.raises(SystemExit) as exc:
        main(["kit", "--help"])
    assert exc.value.code == 0
    assert "adopt" in capsys.readouterr().out


@pytest.mark.parametrize("argv", [[], ["--help"], ["kinds"], ["submit", "{}"]])
def test_the_other_commands_say_which_install_brings_them(without_cw, capsys, argv):
    assert main(argv) == 1
    said = capsys.readouterr()
    assert said.out == "" and said.err.count("\n") == 1
    assert 'pip install "equerry[cli] @ git+https://github.com/addaix/equerry"' in said.err


def test_another_missing_module_is_not_hidden(monkeypatch):
    real_import = builtins.__import__

    def broken(name, *args, **kwargs):
        if name == "cw":
            raise ModuleNotFoundError("No module named 'argh'", name="argh")  # one that cw itself needs
        return real_import(name, *args, **kwargs)

    monkeypatch.setattr(builtins, "__import__", broken)
    with pytest.raises(ModuleNotFoundError, match="argh"):
        main(["kinds"])


WITHOUT_CW = "import sys; sys.modules['cw'] = None; from equerry.__main__ import main; sys.exit(main(sys.argv[1:]))"


@pytest.mark.parametrize("command", ["kit", "ask", "projects", "client", "walls", "catalogue"])
def test_the_commands_the_message_names_need_no_extra(without_cw, capsys, command):
    # in a process of its own: here another test may have imported the command's module already
    done = subprocess.run([sys.executable, "-c", WITHOUT_CW, command, "--help"], capture_output=True, text=True)
    assert done.returncode == 0, done.stderr

    main(["kinds"])
    assert command in capsys.readouterr().err
