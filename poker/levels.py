"""Niveaux et surnoms : ce qu'un compte gagne en jouant.

Choix, faciles à changer ici :
- le niveau vient de la précision de la review au Texas Hold'em : la part des
  décisions importantes bien jouées, sur les SAMPLE dernières. Le 2 contre 2 et
  Blind Bluff n'y comptent pas, ni les tournois, que la review ne note pas encore ;
- chaque niveau demande aussi des mains de Texas Hold'em, pour que la précision
  repose sur assez de jeu ;
- un niveau atteint reste acquis, un surnom gagné aussi : rien ne se perd en
  arrêtant de jouer ;
- les surnoms se gagnent en jouant, jamais en boutique. Chacun en porte un au
  plus, choisi sur la page de son compte, et les autres le voient à la table ;
- on écrit « niveau expert » : l'adjectif va avec le niveau, pas avec la personne.

Repères mesurés sur des milliers de mains : les bots les plus sûrs font 93 à 94 %
de précision, les plus prudents 65 %, les plus curieux 54 %, des coups au hasard 5 %.
"""

# Le niveau, la précision qu'il demande (en %) et les mains de Texas Hold'em jouées.
LEVELS = [
    ("débutant", 0, 0),
    ("initié", 40, 100),
    ("régulier", 60, 300),
    ("solide", 75, 600),
    ("expert", 85, 1000),
    ("maître", 95, 2000),
]
SAMPLE = 100  # la précision porte sur les 100 dernières décisions importantes, environ
MIN_SAMPLE = 20  # en dessous, la précision n'est pas encore mesurée

# Les surnoms : la clé gardée dans la base, le surnom, et comment le gagner.
TITLES = [
    ("comete", "la Comète", "Gagner un sit and go de Texas Hold'em à 4 joueurs ou plus"),
    ("couronne", "la Couronne", "Gagner un tournoi"),
    ("sentinelle", "la Sentinelle", "Finir 3 tournois sur le podium"),
    ("phenix", "le Phénix", "Gagner un sit and go ou un tournoi en revenant de moins de 5 grosses blinds"),
    ("tempete", "la Tempête", "Éliminer 3 joueurs dans la même partie"),
    ("eclair", "l'Éclair", "Jouer un coup noté « Brillant » par la review"),
    ("boussole", "la Boussole", "Faire 100 % de précision sur une partie d'au moins 10 décisions importantes"),
    ("metronome", "le Métronome",
     "Faire au moins 80 % de précision sur 5 parties de suite, d'au moins 5 décisions importantes chacune"),
    ("pilier", "le Pilier", "Jouer 1 000 mains"),
    ("cameleon", "le Caméléon", "Jouer au Texas Hold'em, à Blind Bluff et au 2\u00a0contre\u00a02"),
    ("tandem", "le Tandem", "Gagner un sit and go en 2\u00a0contre\u00a02"),
    ("sphinx", "le Sphinx", "Gagner un sit and go de Blind Bluff à 3 joueurs ou plus"),
    ("culot", "le Culot", "Gagner un pot avec un 7 et un 2 de couleurs différentes, la plus faible main de départ"),
]
TITLE_NAMES = {key: name for key, name, _ in TITLES}

COMEBACK_BB = 5  # le Phénix : revenir de moins de 5 grosses blinds
STEADY_GAMES, STEADY_DECISIONS, STEADY_PRECISION = 5, 5, 80  # le Métronome
SHARP_DECISIONS = 10  # la Boussole
GAMES = {"holdem", "blind_bluff", "duo"}  # le Caméléon


def level_name(index: int | None) -> str | None:
    return LEVELS[index][0] if index is not None and 0 <= index < len(LEVELS) else None


def title_name(key: str | None) -> str | None:
    return TITLE_NAMES.get(key) if key else None


def precision(recent) -> tuple[int | None, int]:
    """La précision sur les dernières décisions importantes : (pourcentage ou None, décisions).

    recent : (décisions importantes, bien jouées) de chaque partie notée, la plus récente d'abord.
    Les parties comptent en entier, jusqu'à dépasser SAMPLE décisions.
    """
    important = well = 0
    for count, good in recent:
        if important >= SAMPLE:
            break
        important += count
        well += good
    if important < MIN_SAMPLE:
        return None, important
    return round(100 * well / important), important


def level_for(accuracy: int | None, hands: int) -> int:
    """Le plus haut niveau que permettent cette précision et ces mains de Texas Hold'em."""
    if accuracy is None:
        return 0
    return max(index for index, (_, needed, played) in enumerate(LEVELS) if accuracy >= needed and hands >= played)


def ladder() -> list[dict]:
    return [{"name": name, "precision": needed, "hands": played} for name, needed, played in LEVELS]


# ---------- Ce que montre une partie ----------


def seven_deuce(cards) -> bool:
    """Un 7 et un 2 de couleurs différentes."""
    return len(cards) == 2 and {code[0] for code in cards} == {"7", "2"} and cards[0][1] != cards[1][1]


def hand_facts(record: dict, pid: str) -> dict:
    """Ce qu'une main montre d'un joueur : son tapis en grosses blinds au départ, et s'il a gagné avec 7-2."""
    mine = record["players"].get(pid)
    if mine is None:
        return {}
    winners = {winner["pid"] for winner in (record.get("result") or {}).get("winners", [])}
    return {
        "lowest": mine["stack"] / record["blinds"][1],
        "seven_deuce": record.get("variant") == "holdem" and pid in winners and seven_deuce(mine["cards"]),
    }


def game_facts(records, pid: str) -> dict:
    """Le plus petit tapis en grosses blinds et le 7-2 gagnant, sur toutes les mains d'une partie."""
    facts = {"lowest": None, "seven_deuce": False}
    for record in records:
        merge(facts, hand_facts(record, pid))
    return facts


def merge(facts: dict, hand: dict):
    if "lowest" in hand:
        facts["lowest"] = hand["lowest"] if facts["lowest"] is None else min(facts["lowest"], hand["lowest"])
    facts["seven_deuce"] = facts["seven_deuce"] or hand.get("seven_deuce", False)


# ---------- Les surnoms gagnés ----------


def earned(game: dict, stats: dict) -> set[str]:
    """Les surnoms que méritent cette partie et le bilan du compte, cette partie comprise.

    stats : hands (toutes les mains jouées), podiums (tournois finis dans les 3 premières places),
    kinds (les jeux joués), steady (précision des dernières parties notées assez longues).
    """
    won = game.get("place") == 1
    sng = game["mode"] == "sng"
    kind = game["game"]
    important, well = game.get("important") or 0, game.get("well_played") or 0
    lowest = game.get("lowest")
    steady = stats.get("steady", [])
    checks = {
        "comete": won and sng and kind == "holdem" and game["players"] >= 4,
        "couronne": won and game["mode"] == "tournament",
        "sentinelle": stats.get("podiums", 0) >= 3,
        "phenix": won and game["mode"] in ("sng", "tournament") and lowest is not None and lowest < COMEBACK_BB,
        "tempete": (game.get("knockouts") or 0) >= 3,
        "eclair": (game.get("brilliant") or 0) >= 1,
        "boussole": important >= SHARP_DECISIONS and well == important,
        "metronome": len(steady) >= STEADY_GAMES and all(value >= STEADY_PRECISION for value in steady[:STEADY_GAMES]),
        "pilier": stats.get("hands", 0) >= 1000,
        "cameleon": GAMES <= set(stats.get("kinds", ())),
        "tandem": won and sng and kind == "duo",
        "sphinx": won and sng and kind == "blind_bluff" and game["players"] >= 3,
        "culot": bool(game.get("seven_deuce")),
    }
    return {key for key, ok in checks.items() if ok}
