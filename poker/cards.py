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


def best_hand(cards) -> tuple:
    """Le meilleur score possible avec 5 cartes parmi celles données (5 à 7)."""
    return max(score_five(five) for five in combinations(cards, 5))


def hand_name(score: tuple) -> str:
    if score == (8, (14,)):
        return "Quinte flush royale"
    return HAND_NAMES[score[0]]
