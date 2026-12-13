"""Keeps the folders independent where it matters."""
import re
from pathlib import Path

from attestra import core


def test_core_uses_nothing_else_in_the_app():
    """Calculations and policy checks must stay free of the database, documents and the AI service."""
    for file in Path(core.__file__).parent.glob("*.py"):
        text = file.read_text(encoding="utf-8")
        assert not re.search(r"^\s*(from \.\.|from attestra|import attestra|(from|import) (sqlalchemy|fastapi|anthropic|pymupdf)\b)", text, re.M), file.name
