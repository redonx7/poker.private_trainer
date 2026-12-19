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
    if mask & (1 << 14):
        mask |= 1 << 1  # l'as compte aussi pour 1
    for high in range(14, 4, -1):
        if (mask >> (high - 4)) & 0b11111 == 0b11111:
            return high
    return 0


def best_hand(cards) -> tuple:
    """Le meilleur score possible avec 5 cartes parmi celles données (5 à 7).

    Donne le même résultat que score_five() sur la meilleure combinaison de
    5 cartes, mais sans essayer les 21 combinaisons : les bots et la review
    l'appellent des milliers de fois.
    """
    counts, suits = {}, {}
    for card in cards:
        counts[card.rank] = counts.get(card.rank, 0) + 1
        suits.setdefault(card.suit, []).append(card.rank)

    flush = next((sorted(r, reverse=True) for r in suits.values() if len(r) >= 5), None)
    if flush:
        high = _straight_high(flush)
        if high:
            return (8, (high,))

    # Les rangs groupés : d'abord les plus répétés, puis les plus hauts.
    groups = sorted(counts.items(), key=lambda g: (g[1], g[0]), reverse=True)
    top, top_count = groups[0]
    others = sorted((rank for rank in counts if rank != top), reverse=True)
    if top_count == 4:
        return (7, (top, others[0]))
    if top_count == 3 and groups[1][1] >= 2:
        return (6, (top, groups[1][0]))
    if flush:
        return (5, tuple(flush[:5]))
    high = _straight_high(counts)
    if high:
        return (4, (high,))
    if top_count == 3:
        return (3, (top, *others[:2]))
    if top_count == 2 and groups[1][1] == 2:
        second = groups[1][0]
        kicker = max(rank for rank in counts if rank not in (top, second))
        return (2, (top, second, kicker))
    if top_count == 2:
        return (1, (top, *others[:3]))
    return (0, tuple(sorted(counts, reverse=True)[:5]))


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
