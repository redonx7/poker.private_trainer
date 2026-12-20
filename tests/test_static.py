"""L'interface : des erreurs que le navigateur ne signale pas."""

import re
from collections import Counter
from pathlib import Path

STATIC = Path(__file__).resolve().parent.parent / "static"
SCRIPTS = sorted(STATIC.glob("*.js"))
TOP_LEVEL = re.compile(r"^(?:async\s+)?function\s+([A-Za-z_$][\w$]*)|^(?:const|let|class)\s+([A-Za-z_$][\w$]*)", re.M)


def test_no_global_name_is_declared_twice():
    # Deux « function badge » : la seconde remplace la première sans le moindre message.
    names = Counter()
    for script in SCRIPTS:
        for match in TOP_LEVEL.finditer(script.read_text(encoding="utf-8")):
            names[match.group(1) or match.group(2)] += 1
    assert [name for name, count in names.items() if count > 1] == []


def test_the_page_loads_scripts_that_exist_in_the_right_order():
    page = (STATIC / "index.html").read_text(encoding="utf-8")
    loaded = re.findall(r'<script src="/static/([\w.]+)"', page)
    assert all((STATIC / name).exists() for name in loaded)
    assert loaded[-1] == "app.js"  # l'app se sert des autres : elle vient en dernier
    assert {script.name for script in SCRIPTS} <= set(loaded)


def test_characters_are_the_same_on_both_sides():
    from poker import cosmetics

    script = (STATIC / "avatars.js").read_text(encoding="utf-8")
    drawn = re.findall(r'\{ name: "([^"]+)", category: "(\w+)"', script)
    assert drawn == [(name, category) for category, name in cosmetics.CHARACTERS]


def test_every_reaction_has_a_glyph_on_both_sides():
    from poker import cosmetics
    from poker.room import EMOTES

    script = (STATIC / "app.js").read_text(encoding="utf-8")
    shown = set(re.findall(r"^  (\w+): \[\"", script, re.M))
    assert set(EMOTES) | set(cosmetics.SPECIAL_EMOTES) <= shown
