"""Les chances de gagner de chaque main pendant un tapis, carte après carte.

Quand plus personne ne peut miser, les mains encore en jeu sont montrées,
puis le reste du tableau sort lentement. Pour chaque carte qui sort, on
calcule la part des tableaux possibles où chaque main gagne ; une égalité
compte pour une part de chacun.

Seules les cartes montrées comptent : les mains retournées et le tableau.
Les cartes des joueurs couchés restent inconnues, comme pour les joueurs
à la table : sinon les chances trahiraient ce qu'ils avaient jeté.
"""

import random
from itertools import combinations
from math import comb

from .cards import SUITS, Card, best_hand

EXACT_LIMIT = 2000  # au-delà de ce nombre de tableaux possibles, on tire au hasard
# Mains évaluées par les tirages au hasard : avant le flop, les chiffres les plus
# regardés (As contre Rois…), donc plus de tirages ; pendant le flop, moins.
# Le calcul doit être prêt avant la première carte du flop, moins d'une seconde
# après le tapis, même sur un petit serveur.
PREFLOP_BUDGET = 24000  # 12 000 tirages à deux joueurs : à 0,4 % près, l'écran arrondit à l'unité
BUDGET = 8000  # le flop qui sort carte par carte : 1 ou 2 cartes posées

DECK = [Card(rank, suit) for rank in range(2, 15) for suit in SUITS]


def chances(hands: dict, board: list, rng=None, budget: int | None = None, size: int = 5) -> dict:
    """Les chances de gagner (en %) de chaque main, avec ce tableau déjà sorti.

    hands : pid -> cartes de la main (2, ou 4 pour une équipe du jeu en équipes).
    size : les cartes du tableau complet (5 en Hold'em, 3 dans le jeu en équipes).
    Le calcul est exact quand il reste peu de tableaux possibles (au turn, au
    flop) ; avant, il se fait par tirages au hasard. Un tirage ne prouve pas
    qu'une main est morte ou gagnée d'avance : il ne donne jamais 0 ni 100.
    """
    known = {card for cards in hands.values() for card in cards} | set(board)
    deck = [card for card in DECK if card not in known]
    missing = size - len(board)
    exact = comb(len(deck), missing) <= EXACT_LIMIT
    if exact:
        total = comb(len(deck), missing)
        runouts = combinations(deck, missing)
    else:
        budget = budget or (PREFLOP_BUDGET if not board else BUDGET)
        total = max(1000, budget // len(hands))
        rng = rng or random.Random()
        runouts = (rng.sample(deck, missing) for _ in range(total))

    shares = dict.fromkeys(hands, 0.0)
    for extra in runouts:
        full = [*board, *extra]
        scores = {pid: best_hand([*cards, *full]) for pid, cards in hands.items()}
        top = max(scores.values())
        winners = [pid for pid, score in scores.items() if score == top]
        for pid in winners:
            shares[pid] += 1 / len(winners)

    found = {}
    for pid, share in shares.items():
        percent = 100 * share / total
        if not exact:
            percent = min(max(percent, 0.1), 99.9)
        found[pid] = round(percent, 1)
    return found


def runout(hands: dict, board: list, start: int) -> list:
    """Les chances de chaque main pour chaque nombre de cartes du tableau (0 à 5, ou 0 à 3).

    board est le tableau complet : sa longueur dit combien de cartes il compte.

    Les cases avant start (les cartes déjà sorties pendant les mises) valent
    None. Le hasard part des cartes elles-mêmes : la même main donne toujours
    les mêmes chiffres, pour tous ceux qui regardent.
    """
    seed = " ".join(card.code for cards in hands.values() for card in cards)
    rng = random.Random(seed + "|" + " ".join(card.code for card in board))
    size = len(board)
    return [chances(hands, board[:count], rng, size=size) if count >= start else None for count in range(size + 1)]
