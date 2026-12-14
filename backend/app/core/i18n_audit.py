"""Find untranslated text in templates and Python sources (used by tests and translators).

python -m app.core.i18n_audit [path ...]   # prints leftovers and missing English entries
"""

from __future__ import annotations

import ast
import re
import sys
from collections.abc import Iterator
from dataclasses import dataclass
from pathlib import Path

APP_DIR = Path(__file__).resolve().parents[1]
TEMPLATES_DIR = APP_DIR / "templates"

CYRILLIC = re.compile(r"[А-Яа-яЁёІіЇїЄєҐґ]")
# String literal arguments of _("...") / tr("...") calls, with either quote style.
CALL_ARG = re.compile(r"""\b(?:_|tr)\(\s*(?P<q>["'])(?P<text>(?:\\.|(?!(?P=q)).)*)(?P=q)""", re.S)
JINJA_COMMENT = re.compile(r"\{#.*?#\}", re.S)


@dataclass(frozen=True)
class Leftover:
    path: Path
    line: int
    text: str


def template_keys(source: str) -> list[str]:
    """Ukrainian strings passed to _() in a template."""
    # Translators use the other quote type instead of backslash escapes, so the text is literal.
    return [m.group("text") for m in CALL_ARG.finditer(source) if CYRILLIC.search(m.group("text"))]


def template_leftovers(path: Path) -> Iterator[Leftover]:
    """Cyrillic outside _() arguments and outside Jinja comments."""
    source = JINJA_COMMENT.sub(lambda m: "\n" * m.group(0).count("\n"), path.read_text("utf-8-sig"))
    blanked = CALL_ARG.sub(lambda m: "_(" + " " * (len(m.group(0)) - 2), source)
    for number, line in enumerate(blanked.splitlines(), start=1):
        if CYRILLIC.search(line):
            yield Leftover(path, number, source.splitlines()[number - 1].strip())


def python_keys(path: Path) -> list[str]:
    """Ukrainian literals passed to tr() in a Python module."""
    tree = ast.parse(path.read_text("utf-8"))
    keys: list[str] = []
    for node in ast.walk(tree):
        if (
            isinstance(node, ast.Call)
            and isinstance(node.func, ast.Name)
            and node.func.id == "tr"
            and node.args
            and isinstance(node.args[0], ast.Constant)
            and isinstance(node.args[0].value, str)
            and CYRILLIC.search(node.args[0].value)
        ):
            keys.append(node.args[0].value)
    return keys


def all_keys() -> dict[str, Path]:
    keys: dict[str, Path] = {}
    for path in sorted(TEMPLATES_DIR.glob("*.html")):
        for key in template_keys(path.read_text("utf-8-sig")):
            keys.setdefault(key, path)
    for path in sorted(APP_DIR.rglob("*.py")):
        if "i18n_en" in path.parts:
            continue
        for key in python_keys(path):
            keys.setdefault(key, path)
    return keys


def missing_english() -> dict[str, Path]:
    from app.i18n_en import EN

    return {key: path for key, path in all_keys().items() if key not in EN}


def main(argv: list[str]) -> int:
    paths = [Path(p) for p in argv] or sorted(TEMPLATES_DIR.glob("*.html"))
    left = [item for p in paths if p.suffix == ".html" for item in template_leftovers(p)]
    for item in left:
        print(f"{item.path.name}:{item.line}: {item.text}")
    names = {p.resolve() for p in paths}
    missing = {k: p for k, p in missing_english().items() if not argv or p.resolve() in names}
    for key, path in missing.items():
        print(f"missing EN ({path.name}): {key!r}")
    print(f"{len(left)} untranslated lines, {len(missing)} missing English entries")
    return 1 if left or missing else 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
