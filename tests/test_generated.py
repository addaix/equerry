"""equerry/types.py is what the generator makes from the schema file, never edited by hand."""

import importlib.util
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent


def _generator():
    spec = importlib.util.spec_from_file_location("generate_types", ROOT / "scripts" / "generate_types.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def test_types_are_up_to_date():
    pytest.importorskip("datamodel_code_generator", reason="needs the dev extra")
    gen = _generator()
    assert gen.TARGET.read_text(encoding="utf-8") == gen.python_types(), (
        "equerry/types.py is stale: run python scripts/generate_types.py"
    )


def test_a_keyword_key_keeps_its_name():
    from equerry import types

    assert "from" in types.StateChangedData.__annotations__
