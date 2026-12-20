"""Les cartes, le paquet et la comparaison des mains."""

import random
from collections import Counter
from dataclasses import dataclass
from itertools import combinations

SUITS = "cdhs"  # trèfle (clubs), carreau (diamonds), coeur (hearts), pique (spades)
RANK_CODES = {10: "T", 11: "J", 12: "Q", 13: "K", 14: "A"}

HAND_NAMES = [
    "Carte haute",
    "Paire",
    "Double paire",
    "Brelan",
    "Quinte",
    "Couleur",
    "Full",
    "Carré",
    "Quinte flush",
]


@dataclass(frozen=True)
class Card:
    rank: int  # de 2 à 14 (14 = as)
    suit: str  # une lettre de SUITS

    @property
    def code(self) -> str:
        """Écriture courte : 'As' = as de pique, 'Td' = dix de carreau."""
        return RANK_CODES.get(self.rank, str(self.rank)) + self.suit

    @classmethod
    def from_code(cls, code: str) -> "Card":
        ranks = {letter: rank for rank, letter in RANK_CODES.items()}
        return cls(ranks.get(code[0]) or int(code[0]), code[1])


class Deck:
    """Un paquet de 52 cartes mélangé.

    Par défaut le hasard vient du système (SystemRandom) : il ne peut pas être
    deviné. Les tests peuvent passer leur propre générateur pour être rejouables.
    """

    def __init__(self, rng=None):
        self.cards = [Card(rank, suit) for rank in range(2, 15) for suit in SUITS]
        (rng or random.SystemRandom()).shuffle(self.cards)

    def deal(self, count: int) -> list[Card]:
        dealt = self.cards[:count]
        self.cards = self.cards[count:]
        return dealt


def score_five(cards) -> tuple:
    """Donne un score à 5 cartes. Le plus grand score est la meilleure main."""
    ranks = sorted((card.rank for card in cards), reverse=True)
    # Les rangs groupés : d'abord les plus répétés, puis les plus hauts.
    groups = sorted(Counter(ranks).items(), key=lambda g: (g[1], g[0]), reverse=True)
    counts = [count for _, count in groups]
    ordered = tuple(rank for rank, _ in groups)

    flush = len({card.suit for card in cards}) == 1
    straight_high = 0
    if len(groups) == 5:
        if ranks[0] - ranks[4] == 4:
            straight_high = ranks[0]
        elif ranks == [14, 5, 4, 3, 2]:  # A-2-3-4-5 : l'as compte pour 1
            straight_high = 5

    if flush and straight_high:
        return (8, (straight_high,))
    if counts[0] == 4:
        return (7, ordered)
    if counts[:2] == [3, 2]:
        return (6, ordered)
    if flush:
        return (5, ordered)
    if straight_high:
        return (4, (straight_high,))
    if counts[0] == 3:
        return (3, ordered)
    if counts[:2] == [2, 2]:
        return (2, ordered)
    if counts[0] == 2:
        return (1, ordered)
    return (0, ordered)


def _straight_high(ranks) -> int:
    """La plus haute carte d'une quinte parmi ces rangs, ou 0 s'il n'y en a pas."""
    mask = 0
    for rank in ranks:
        mask |= 1 << rank
    return _straight_in(mask)


def _straight_in(mask: int) -> int:
    """La plus haute carte d'une quinte dans ce masque de rangs (bit n = rang n), ou 0."""
    if mask & (1 << 14):
        mask |= 1 << 1  # l'as compte aussi pour 1
    for high in range(14, 4, -1):
        if (mask >> (high - 4)) & 0b11111 == 0b11111:
            return high
    return 0


def best_hand(cards) -> tuple:
    """Le meilleur score possible avec 5 cartes parmi celles données (5 à 9).

    Donne le même résultat que score_five() sur la meilleure combinaison de
    5 cartes, mais sans essayer les 21 combinaisons : les bots, la review et
    les chances d'un tapis l'appellent des dizaines de milliers de fois.
    """
    counts = [0] * 15
    by_suit = {}
    mask = 0
    for card in cards:
        rank = card.rank
        counts[rank] += 1
        mask |= 1 << rank
        same = by_suit.get(card.suit)
        if same is None:
            by_suit[card.suit] = [rank]
        else:
            same.append(rank)

    flush = None
    for ranks in by_suit.values():
        if len(ranks) >= 5:
            flush = sorted(ranks, reverse=True)
            high = _straight_high(flush)
            if high:
                return (8, (high,))
            break  # 9 cartes au plus : une seule couleur peut en avoir 5

    # Les rangs par nombre d'exemplaires, du plus haut au plus bas.
    quads, trips, pairs, singles = [], [], [], []
    for rank in range(14, 1, -1):
        count = counts[rank]
        if count == 1:
            singles.append(rank)
        elif count == 2:
            pairs.append(rank)
        elif count == 3:
            trips.append(rank)
        elif count == 4:
            quads.append(rank)

    if quads:
        top = quads[0]
        return (7, (top, max(rank for rank in range(14, 1, -1) if counts[rank] and rank != top)))
    if trips and (len(trips) > 1 or pairs):
        # Le full : le plus haut brelan, puis la plus haute paire possible, brelan compris.
        top = trips[0]
        return (6, (top, max([*trips[1:], *pairs])))
    if flush:
        return (5, tuple(flush[:5]))
    high = _straight_in(mask)
    if high:
        return (4, (high,))
    if trips:
        return (3, (trips[0], *singles[:2]))
    if len(pairs) >= 2:
        top, second = pairs[0], pairs[1]
        kicker = max(rank for rank in range(14, 1, -1) if counts[rank] and rank not in (top, second))
        return (2, (top, second, kicker))
    if pairs:
        return (1, (pairs[0], *singles[:3]))
    return (0, tuple(singles[:5]))


def best_five(cards) -> list:
    """Les 5 cartes qui forment la meilleure main, pour les mettre en valeur."""
    return list(max(combinations(cards, 5), key=score_five))


def hand_name(score: tuple) -> str:
    if score == (8, (14,)):
        return "Quinte flush royale"
    return HAND_NAMES[score[0]]


# Le nom détaillé d'une main : « Paire de Rois », « Full aux As par les 7 »…
RANK_NAMES = {14: "As", 13: "Roi", 12: "Dame", 11: "Valet"}
RANK_PLURALS = {14: "As", 13: "Rois", 12: "Dames", 11: "Valets"}


def _plural(rank: int) -> str:
    return RANK_PLURALS.get(rank, str(rank))


def _of(rank: int) -> str:
    """« d'As », « de Rois », « de 7 »."""
    word = _plural(rank)
    return f"d'{word}" if word == "As" else f"de {word}"


def _to(rank: int) -> str:
    """« à l'As », « au Roi », « à la Dame », « au 9 »."""
    if rank == 14:
        return "à l'As"
    if rank == 12:
        return "à la Dame"
    return f"au {RANK_NAMES.get(rank, str(rank))}"


def describe(score: tuple) -> str:
    category, ranks = score
    if category == 8:
        return "Quinte flush royale" if ranks[0] == 14 else f"Quinte flush {_to(ranks[0])}"
    if category == 7:
        return f"Carré {_of(ranks[0])}"
    if category == 6:
        return f"Full aux {_plural(ranks[0])} par les {_plural(ranks[1])}"
    if category == 5:
        return f"Couleur {_to(ranks[0])}"
    if category == 4:
        return f"Quinte {_to(ranks[0])}"
    if category == 3:
        return f"Brelan {_of(ranks[0])}"
    if category == 2:
        return f"Double paire, {_plural(ranks[0])} et {_plural(ranks[1])}"
    if category == 1:
        return f"Paire {_of(ranks[0])}"
    return f"Hauteur {RANK_NAMES.get(ranks[0], str(ranks[0]))}"
