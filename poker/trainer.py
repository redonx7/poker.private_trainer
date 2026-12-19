"""L'entraîneur : des exercices courts, notés avec les mêmes règles que la review.

Chaque exercice est une situation tirée au hasard, avec plusieurs choix. La
note de chaque choix vient de review.judge : l'entraîneur et la review disent
toujours la même chose. Seules les situations où la review tranche nettement
sont gardées : un seul bon choix, et une note pour chacun des autres.
"""

import random
from dataclasses import replace

from .cards import RANK_PLURALS, Card, best_hand
from .preflop import COMBOS, DECK, RANKING, RANKS, draw_equity, equity_vs_range, share, top
from .review import (
    ALL_IN_MARGIN,
    DRAW_MARGIN,
    OPEN_RANGES,
    POSITIONS,
    PUSH_PERCENT,
    VERY_SHORT,
    VERY_SHORT_FACTOR,
    Spot,
    judge,
    out_cards,
    shove_range,
)

THEMES = {
    "ouverture": {
        "title": "Ouvrir ou se coucher",
        "text": "Personne n'est entré avant toi : relancer, suivre ou se coucher, selon ta place.",
    },
    "tapis": {
        "title": "Tapis ou couche",
        "text": "Moins de 12 grosses blinds : pousser à tapis ou attendre une meilleure main.",
    },
    "payer": {
        "title": "Payer un tapis",
        "text": "Un joueur pousse à tapis : ta main a-t-elle assez de chances pour le prix ?",
    },
    "tirage": {
        "title": "Tirage contre un tapis",
        "text": "Tu as un tirage et l'adversaire pousse à tapis : la cote suffit-elle ?",
    },
    "outs": {
        "title": "Compter les outs",
        "text": "Combien de cartes te donnent une quinte ou une couleur ?",
    },
}
MIX = "melange"  # un thème au hasard à chaque exercice

BIG, SMALL = 100, 50  # les blinds des exercices, en jetons
GOOD = {"brilliant", "best", "great", "good"}
BAD = {"inaccuracy", "mistake", "blunder"}
MAX_TRIES = 400

# Une table de 9, dans l'ordre de parole avant le flop : le nom affiché et la place pour la review.
SEATS = [("UTG", "EP"), ("UTG+1", "EP"), ("MP", "MP"), ("MP+1", "MP"), ("HJ", "HJ"),
         ("CO", "CO"), ("BTN", "BTN"), ("SB", "SB"), ("BB", "BB")]
OPEN_POSITIONS = ["EP", "MP", "HJ", "CO", "BTN", "SB"]
PUSH_POSITIONS = ["EP", "MP", "HJ", "CO", "BTN", "SB", "HU"]
DEPTHS = [25, 30, 40, 50, 60, 80, 100]  # BB, pour les ouvertures
SHORT_DEPTHS = range(3, 13)  # BB, pour tapis ou couche
SHOVES = [4, 5, 6, 8, 10, 12, 15, 20, 25]  # BB, la taille du tapis à payer
SHOVERS = {
    "SB": "Tout le monde se couche jusqu'à la petite blind, qui pousse à tapis",
    "BTN": "Tout le monde se couche jusqu'au bouton, qui pousse à tapis",
    "CO": "Tout le monde se couche jusqu'au cutoff, qui pousse à tapis",
    "HJ": "Tout le monde se couche jusqu'au hijack, qui pousse à tapis",
}
POTS = [4, 6, 8, 10, 12, 16, 20]  # BB, le pot avant le tapis, après le flop
SUIT_WORDS = {"c": "trèfles", "d": "carreaux", "h": "cœurs", "s": "piques"}
STREET_WORDS = {"flop": "Au flop", "turn": "À la turn"}


def _bb(value: float) -> str:
    """2.5 -> « 2,5 », 12.0 -> « 12 »."""
    text = f"{value:.1f}".rstrip("0").rstrip(".")
    return text.replace(".", ",")


def _cards(hand: str, rng) -> list[str]:
    return list(rng.choice(COMBOS[hand]))


def _spot(**fields) -> Spot:
    base = {
        "hand": 0, "index": 0, "street": "preflop", "cards": [], "board": [], "position": "BTN",
        "big": BIG, "stack": 0, "bet": 0, "to_call": BIG, "pot": SMALL + BIG, "raises": 0,
        "limpers": 0, "opponents": 1, "shover_bb": None, "no_more_betting": False,
        "action": "fold", "amount": 0, "all_in": False, "first_in": True,
    }
    return Spot(**{**base, **fields})


def _rate(spot: Spot, choices) -> tuple[list, dict] | None:
    """Note chaque choix avec la review. None si la situation n'est pas un cas clair."""
    options, facts = [], {}
    for key, label, action, amount in choices:
        tried = replace(spot, action=action, amount=amount, extra={},
                        all_in=action not in ("fold", "check") and amount >= spot.stack + spot.bet)
        verdict = judge(tried)
        if verdict is None:
            return None
        facts.update(tried.extra)
        options.append({"key": key, "label": label, "verdict": verdict})
    good = [option for option in options if option["verdict"]["rating"] in GOOD]
    if len(good) != 1 or any(o["verdict"]["rating"] not in BAD for o in options if o is not good[0]):
        return None
    return options, facts


def _seats(hero: int, states: dict | None = None) -> list[dict]:
    """La table, dans l'ordre de parole : qui s'est couché, qui parle après le joueur."""
    states = states or {}
    seats = []
    for index, (name, _) in enumerate(SEATS):
        if index in states:
            state, amount = states[index]
        elif index == hero:
            state, amount = "hero", None
        elif index < hero:
            state, amount = "fold", None
        else:
            state, amount = "wait", None
        seats.append({"name": name, "state": state, "amount": amount})
    return seats


def _hero_seat(position: str, rng) -> int:
    return rng.choice([i for i, (_, place) in enumerate(SEATS) if place == position])


def _exercise(theme, question, spot, options, facts, **extra) -> dict:
    best = next(o["key"] for o in options if o["verdict"]["rating"] in GOOD)
    return {
        "theme": theme,
        "title": THEMES[theme]["title"],
        "question": question,
        "street": spot.street,
        "position": spot.position if spot.street == "preflop" else None,
        "cards": spot.cards,
        "board": spot.board,
        "options": options,
        "best": best,
        "facts": {key: round(value, 3) if isinstance(value, float) else value for key, value in facts.items()},
        "seats": None,
        "numbers": None,
        "range": None,
        "outs": None,
        **extra,
    }


def _range(title: str, hands) -> dict:
    return {"title": title, "hands": sorted(hands, key=RANKING.index), "share": share(hands)}


# ---------- Les thèmes ----------


def _opening(rng):
    """Personne n'est entré : relancer, suivre ou se coucher."""
    position = rng.choice(OPEN_POSITIONS)
    hands = OPEN_RANGES[position]
    if rng.random() < 0.5:
        hand = rng.choice(sorted(hands))
    else:  # une main un peu en dessous : c'est là qu'on apprend
        hand = rng.choice(sorted(top(min(100, share(hands) * 2.2)) - hands))
    depth = rng.choice(DEPTHS)
    sb = position == "SB"
    bet = SMALL if sb else 0
    spot = _spot(cards=_cards(hand, rng), position=position, stack=depth * BIG - bet, bet=bet, to_call=BIG - bet)
    size = 3 if sb else 2.5
    choices = [("raise", f"Relancer à {_bb(size)} BB", "raise", int(size * BIG))]
    if not sb:  # compléter la petite blind se discute : la review ne le note pas
        choices.append(("call", "Suivre 1 BB", "call", BIG))
    choices.append(("fold", "Se coucher", "fold", 0))
    rated = _rate(spot, choices)
    if not rated:
        return None
    where = POSITIONS[position]
    hero = _hero_seat(position, rng)
    return _exercise(
        "ouverture",
        f"Personne n'est entré avant toi. Tu es {where} avec {depth} BB.",
        spot, *rated,
        seats=_seats(hero, {7: ("blind", 0.5), 8: ("blind", 1)} if not sb else {7: ("hero", None), 8: ("blind", 1)}),
        numbers={"stack": depth, "pot": 1.5, "to_call": (BIG - bet) / BIG},
        range=_range(f"Les mains à ouvrir {where}", hands),
    )


def _push_percent(position: str, depth: float) -> float:
    percent = PUSH_PERCENT[position]
    return min(90, percent * VERY_SHORT_FACTOR) if depth <= VERY_SHORT else percent


def _shove(rng):
    """Petit tapis, personne n'est entré : tapis ou couche."""
    position = rng.choice(PUSH_POSITIONS)
    depth = rng.choice(SHORT_DEPTHS)
    percent = _push_percent(position, depth)
    pushes = top(percent)
    if rng.random() < 0.5:
        hand = rng.choice(sorted(pushes))
    else:
        hand = rng.choice(sorted(top(min(100, percent * 3)) - pushes) or RANKING)
    small = position in ("SB", "HU")
    bet = SMALL if small else 0
    spot = _spot(cards=_cards(hand, rng), position=position, stack=depth * BIG - bet, bet=bet, to_call=BIG - bet)
    rated = _rate(spot, [
        ("shove", f"Tapis ({depth} BB)", "raise", depth * BIG),
        ("fold", "Se coucher", "fold", 0),
    ])
    if not rated:
        return None
    where = POSITIONS[position]
    if position == "HU":
        seats = [{"name": "BTN", "state": "hero", "amount": None}, {"name": "BB", "state": "blind", "amount": 1}]
    else:
        hero = _hero_seat(position, rng)
        seats = _seats(hero, {8: ("blind", 1)} if small else {7: ("blind", 0.5), 8: ("blind", 1)})
    return _exercise(
        "tapis",
        f"Personne n'est entré avant toi. Tu es {where} avec seulement {depth} BB.",
        spot, *rated,
        seats=seats,
        numbers={"stack": depth, "pot": 1.5, "to_call": (BIG - bet) / BIG},
        range=_range(f"Les mains à pousser {where} avec {depth} BB", pushes),
    )


def _call_all_in(rng):
    """En grosse blind, face à un tapis : payer ou se coucher."""
    shover_bb = rng.choice(SHOVES)
    shover = rng.choice(["SB", "SB", "BTN", "CO"] if shover_bb <= 15 else ["SB", "BTN", "CO", "HJ"])
    percent = shove_range(shover_bb)
    hands = top(percent)
    # Une fois sur deux, une main assez forte pour que payer soit souvent juste.
    hand = rng.choice(sorted(top(min(100, percent * 1.2)))) if rng.random() < 0.5 else rng.choice(RANKING)
    cards = _cards(hand, rng)
    pot = shover_bb * BIG + BIG + (0 if shover == "SB" else SMALL)
    to_call = shover_bb * BIG - BIG
    # Un premier calcul rapide écarte les mains trop proches de la limite.
    needed = to_call / (pot + to_call)
    if abs(equity_vs_range(cards, hands, samples=300, rng=rng) - needed) < ALL_IN_MARGIN + 0.02:
        return None
    depth = shover_bb + rng.choice([0, 5, 10, 20, 30])
    spot = _spot(cards=cards, position="BB", stack=depth * BIG - BIG, bet=BIG, to_call=to_call, pot=pot,
                 raises=1, opponents=1, shover_bb=shover_bb, no_more_betting=True, first_in=False,
                 seed=rng.randrange(10**9))
    rated = _rate(spot, [
        ("call", f"Payer {_bb(to_call / BIG)} BB", "call", to_call),
        ("fold", "Se coucher", "fold", 0),
    ])
    if not rated:
        return None
    index = next(i for i, (name, _) in enumerate(SEATS) if name == shover)
    states = {index: ("shove", shover_bb)}
    if shover != "SB":
        states[7] = ("fold", None)
    return _exercise(
        "payer",
        f"{SHOVERS[shover]} {shover_bb} BB. Tu es en grosse blind avec {depth} BB.",
        spot, *rated,
        seats=_seats(8, states),
        numbers={"stack": depth, "pot": pot / BIG, "to_call": to_call / BIG},
        range=_range(f"Les mains qu'on prête à un tapis de {shover_bb} BB", hands),
    )


def _draw(rng, street=None):
    """Deux cartes et un tableau sans paire, avec un tirage à quinte ou à couleur."""
    street = street or ("flop" if rng.random() < 0.6 else "turn")
    size = 3 if street == "flop" else 4
    while True:
        deck = DECK[:]
        rng.shuffle(deck)
        hole, board = deck[:2], deck[2 : 2 + size]
        if best_hand([Card.from_code(code) for code in hole + board])[0] > 0:
            continue  # déjà une paire : ce n'est plus un simple tirage
        found = out_cards(hole, board)
        if len(found) >= 4:
            return street, sorted(hole, key=lambda c: RANKS.index(c[0]), reverse=True), board, found


def _draw_call(rng):
    """Un tirage, et l'adversaire pousse à tapis : payer ou se coucher."""
    street, hole, board, found = _draw(rng)
    pot_bb = rng.choice(POTS)
    # La cote demandée est S / (P + 2S). Une fois sur deux, un tapis assez petit pour
    # que le tirage le paie ; sinon un tapis trop gros pour lui.
    equity = draw_equity(len(found), 52 - 2 - len(board), 2 if street == "flop" else 1)
    if rng.random() < 0.5:
        price = equity - DRAW_MARGIN - 0.02
        largest = price * pot_bb / (1 - 2 * price) if price > 0 else 0
        if largest < 1:
            return None
        shove_bb = rng.randint(1, int(largest))
    else:
        price = equity + DRAW_MARGIN + 0.02
        if price >= 0.5:
            return None
        smallest = max(1, int(price * pot_bb / (1 - 2 * price)) + 1)
        shove_bb = rng.randint(smallest, smallest * 2 + 2)
    depth = shove_bb + rng.choice([0, 10, 25, 50])
    spot = _spot(street=street, cards=hole, board=board, position="BB", stack=depth * BIG, to_call=shove_bb * BIG,
                 pot=(pot_bb + shove_bb) * BIG, raises=1, opponents=1, no_more_betting=True, first_in=False)
    rated = _rate(spot, [
        ("call", f"Payer {shove_bb} BB", "call", shove_bb * BIG),
        ("fold", "Se coucher", "fold", 0),
    ])
    if not rated:
        return None
    return _exercise(
        "tirage",
        f"{STREET_WORDS[street]}, le pot est de {pot_bb} BB. Ton adversaire pousse à tapis {shove_bb} BB.",
        spot, *rated,
        numbers={"stack": depth, "pot": pot_bb + shove_bb, "to_call": shove_bb},
        outs=found,
    )


def describe_outs(hole, board, found) -> str:
    """« 9 cœurs pour la couleur et 3 cartes pour la quinte (les 8) »."""
    flush, straight = [], []
    for code in found:
        made = best_hand([Card.from_code(c) for c in [*hole, *board, code]])[0]
        (flush if made in (5, 8) else straight).append(code)
    parts = []
    if flush:
        parts.append(f"{len(flush)} {SUIT_WORDS[flush[0][1]]} pour la couleur")
    if straight:
        ranks = sorted({Card.from_code(code).rank for code in straight}, reverse=True)
        names = " et les ".join(RANK_PLURALS.get(rank, str(rank)) for rank in ranks)
        parts.append(f"{len(straight)} {'carte' if len(straight) == 1 else 'cartes'} pour la quinte (les {names})")
    return " et ".join(parts)


def _count_outs(rng):
    """Combien de cartes complètent le tirage ?"""
    street, hole, board, found = _draw(rng)
    count = len(found)
    candidates = {count - 4, count - 3, count - 2, count - 1, count + 1, count + 2, count + 3, 4, 8, 9, 12, 15}
    wrong = sorted(n for n in candidates if n > 0 and n != count)
    picks = sorted([count, *rng.sample(wrong, 3)])
    unseen = 52 - 2 - len(board)
    to_come = 2 if street == "flop" else 1
    equity = draw_equity(count, unseen, to_come)
    rule = "par 4 au flop" if street == "flop" else "par 2 à la turn"
    detail = (f"Il y a {count} outs : {describe_outs(hole, board, found)}. Cela fait environ "
              f"{round(equity * 100)} % de chances {'d’ici la river' if to_come == 2 else 'à la river'}.")
    advice = f"Pour estimer tes chances, multiplie tes outs {rule} : ici, environ {count * (4 if to_come == 2 else 2)} %."
    options = []
    for n in picks:
        if n == count:
            verdict = {"rating": "best", "title": "Bien compté", "text": detail, "advice": advice}
        elif abs(n - count) == 1:
            verdict = {"rating": "inaccuracy", "title": "Presque", "text": detail, "advice": advice}
        else:
            verdict = {"rating": "mistake", "title": "Pas tout à fait", "text": detail, "advice": advice}
        options.append({"key": str(n), "label": str(n), "verdict": verdict})
    spot = _spot(street=street, cards=hole, board=board)
    return _exercise(
        "outs",
        f"{STREET_WORDS[street]} : combien de cartes te donnent une quinte ou une couleur ?",
        spot, options, {"equity": equity},
        outs=found,
    )


GENERATORS = {
    "ouverture": _opening,
    "tapis": _shove,
    "payer": _call_all_in,
    "tirage": _draw_call,
    "outs": _count_outs,
}


def themes() -> list[dict]:
    return [{"key": key, **theme} for key, theme in THEMES.items()]


def exercise(theme: str, rng=None) -> dict:
    """Un exercice du thème demandé (ou d'un thème au hasard pour « melange »)."""
    rng = rng or random.Random()
    if theme == MIX:
        theme = rng.choice(list(THEMES))
    make = GENERATORS[theme]
    for _ in range(MAX_TRIES):
        built = make(rng)
        if built:
            return built
    raise RuntimeError(f"Aucun cas clair trouvé pour le thème {theme}")
