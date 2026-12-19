"""Les mains de départ : leur force, les fourchettes de mains et l'équité.

Le classement vient d'un calcul fait une fois pour toutes : l'équité de chaque
main contre une main au hasard (24 000 tirages par main). Il sert à décrire
des fourchettes comme « les 20 % meilleures mains ».
"""

import random
from math import comb

from .cards import Card, best_hand

RANKS = "23456789TJQKA"

# Les 169 mains de départ, de la plus forte à la plus faible contre une main au hasard.
RANKING = [
    "AA", "KK", "QQ", "JJ", "TT", "99", "88", "AKs", "AQs", "77", "AKo", "AJs", "AQo",
    "ATs", "66", "AJo", "KQs", "ATo", "A9s", "KJs", "A8s", "KTs", "KQo", "A7s", "A9o",
    "KJo", "K9s", "A6s", "55", "A8o", "QJs", "A5s", "QTs", "A7o", "KTo", "A4s", "K8s",
    "A3s", "QJo", "K9o", "Q9s", "A6o", "JTs", "QTo", "A5o", "K7s", "44", "A2s", "K6s",
    "A4o", "Q8s", "K8o", "J9s", "K5s", "JTo", "K4s", "A3o", "K7o", "Q9o", "A2o", "Q7s",
    "J8s", "Q8o", "K3s", "T9s", "K6o", "K5o", "33", "Q6s", "J9o", "K2s", "Q5s", "K4o",
    "T8s", "J7s", "K3o", "Q4s", "Q7o", "T9o", "Q3s", "J8o", "Q2s", "K2o", "Q5o", "Q6o",
    "T7s", "22", "J6s", "98s", "J7o", "J5s", "T8o", "Q4o", "97s", "J4s", "T6s", "87s",
    "98o", "T7o", "J6o", "J3s", "Q3o", "96s", "T5s", "J2s", "Q2o", "J5o", "86s", "T4s",
    "T6o", "97o", "76s", "J4o", "95s", "T3s", "J3o", "87o", "T2s", "T5o", "96o", "85s",
    "J2o", "94s", "T4o", "75s", "86o", "93s", "65s", "92s", "T3o", "95o", "74s", "84s",
    "54s", "76o", "T2o", "85o", "64s", "83s", "94o", "73s", "75o", "93o", "65o", "82s",
    "53s", "84o", "63s", "92o", "74o", "72s", "54o", "43s", "64o", "62s", "83o", "52s",
    "42s", "82o", "73o", "63o", "53o", "32s", "43o", "72o", "52o", "62o", "42o", "32o",
]


def combos(hand: str) -> int:
    """Nombre de façons de recevoir cette main : 6 pour une paire, 4 assortie, 12 sinon."""
    return 6 if len(hand) == 2 else 4 if hand[2] == "s" else 12


# Pour chaque main, la part des mains au moins aussi fortes : AA = 0,5 %, 32o = 100 %.
PERCENTILE = {}
_seen = 0
for _hand in RANKING:
    _seen += combos(_hand)
    PERCENTILE[_hand] = round(100 * _seen / 1326, 1)


def hand_class(cards) -> str:
    """'AKs', 'T9o' ou '77' à partir de deux codes de cartes comme 'As' et 'Kd'."""
    first, second = sorted(cards, key=lambda code: RANKS.index(code[0]), reverse=True)
    if first[0] == second[0]:
        return first[0] + second[0]
    return first[0] + second[0] + ("s" if first[1] == second[1] else "o")


def top(percent: float) -> frozenset:
    """Les meilleures mains, jusqu'à ce pourcentage de toutes les mains."""
    return frozenset(hand for hand in RANKING if PERCENTILE[hand] <= percent)


def parse_range(text: str) -> frozenset:
    """Lit une fourchette écrite comme dans les tableaux : '77+ A9s+ KQo T9s K9s-K6s'."""
    hands = set()
    for token in text.split():
        plus = token.endswith("+")
        token = token.rstrip("+")
        if "-" in token:
            first, last = token.split("-")
            high, kind = first[0], first[2:]
            low_end, high_end = sorted((RANKS.index(first[1]), RANKS.index(last[1])))
            hands |= {high + RANKS[i] + kind for i in range(low_end, high_end + 1)}
        elif len(token) == 2:
            start = RANKS.index(token[0])
            hands |= {RANKS[i] * 2 for i in range(start, 13)} if plus else {token}
        else:
            high, low, kind = token
            if plus:
                hands |= {high + RANKS[i] + kind for i in range(RANKS.index(low), RANKS.index(high))}
            else:
                hands.add(token)
    unknown = hands - set(RANKING)
    if unknown:
        raise ValueError(f"Mains inconnues : {sorted(unknown)}")
    return frozenset(hands)


def share(hands) -> float:
    """La part de toutes les mains que représente une fourchette, en %."""
    return round(100 * sum(combos(hand) for hand in hands) / 1326, 1)


# ---------- Équité ----------

DECK = [Card(rank, suit).code for rank in range(2, 15) for suit in "cdhs"]
CARDS = {code: Card.from_code(code) for code in DECK}


def _all_combos(hand: str) -> list[tuple[str, str]]:
    """Toutes les façons de tenir cette main : 6 pour une paire, 4 assortie, 12 sinon."""
    high, low, kind = hand[0], hand[1], hand[2:]
    found = []
    for s1 in "cdhs":
        for s2 in "cdhs":
            if kind == "s" and s1 != s2 or kind == "o" and s1 == s2 or not kind and s1 >= s2:
                continue
            found.append((high + s1, low + s2))
    return found


COMBOS = {hand: _all_combos(hand) for hand in RANKING}


def equity_vs_range(hero, hands, board=(), samples=1500, rng=None, opponents=1) -> float:
    """Les chances de gagner (de 0 à 1) contre des mains tirées dans la fourchette.

    Calcul par tirages au hasard : une estimation, à quelques % près. Avec
    plusieurs adversaires, chacun reçoit une main de la fourchette.
    """
    rng = rng or random.Random()
    dead = set(hero) | set(board)
    # Trié : avec le même tirage, le même résultat, quel que soit l'ordre interne de l'ensemble.
    choices = [pair for hand in sorted(hands) for pair in COMBOS[hand] if pair[0] not in dead and pair[1] not in dead]
    if not choices:
        return 0.5
    hero_cards = [CARDS[code] for code in hero]
    board_cards = [CARDS[code] for code in board]
    rest = [code for code in DECK if code not in dead]
    missing = 5 - len(board_cards)
    won = 0.0
    for _ in range(samples):
        used, villains = set(), []
        for _ in range(opponents):
            pair = rng.choice(choices)
            for _ in range(8):  # deux adversaires ne tiennent pas la même carte
                if pair[0] not in used and pair[1] not in used:
                    break
                pair = rng.choice(choices)
            used.update(pair)
            villains.append(pair)
        drawn = rng.sample(rest, missing + 2 * opponents)
        runout = board_cards + [CARDS[code] for code in drawn if code not in used][:missing]
        mine = best_hand(hero_cards + runout)
        theirs = max(best_hand([CARDS[a], CARDS[b]] + runout) for a, b in villains)
        won += 1.0 if mine > theirs else 0.5 if mine == theirs else 0.0
    return won / samples


def draw_equity(outs: int, unseen: int, cards_to_come: int) -> float:
    """Les chances de toucher une des cartes utiles avant la fin du coup."""
    if cards_to_come >= 2:
        return 1 - comb(unseen - outs, 2) / comb(unseen, 2)
    return outs / unseen
