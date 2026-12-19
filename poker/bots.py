"""Les bots de la table : une stratégie simple, sans réseau.

Un bot regarde seulement ses cartes, le tableau et le prix à payer, comme
un joueur humain. Il ne voit jamais les cartes des autres.
"""

import random

from .cards import best_hand
from .engine import Table

BOT_NAMES = [
    "Bot Ada", "Bot Max", "Bot Zoé", "Bot Léo", "Bot Inès",
    "Bot Tom", "Bot Lou", "Bot Sam", "Bot Nina",
]


def strength(cards, board) -> float:
    """Une estimation de 0 (très faible) à 1 (presque imbattable)."""
    high, low = sorted((card.rank for card in cards), reverse=True)
    if not board:
        if high == low:  # paire servie
            return 0.5 + high / 28
        value = (high + low) / 30
        if cards[0].suit == cards[1].suit:
            value += 0.05
        if high - low == 1:
            value += 0.04
        return min(value, 0.75)
    category, ranks = best_hand(cards + board)
    if category == 0:
        return 0.1 + high / 100
    if category == 1:
        pair = ranks[0]
        top = max(card.rank for card in board)
        # Une paire avec une de ses cartes vaut plus qu'une paire du tableau.
        mine = pair in (high, low)
        return 0.3 + (0.2 if mine and pair >= top else 0.08 if mine else 0)
    return min(0.55 + category * 0.07, 1)


def choose(table: Table, pid: str, rng=random) -> tuple[str, int]:
    """L'action du bot : ("fold" | "check" | "call" | "raise", montant)."""
    legal = table.legal_actions(pid)
    player = table.players[pid]
    power = strength(player.cards, table.board) + rng.uniform(-0.08, 0.08)
    to_call = legal["call"]
    price = to_call / (table.pot + to_call) if to_call else 0

    limits = legal.get("raise")
    wants_raise = power > 0.68 or (power < 0.2 and rng.random() < 0.06)  # un bluff de temps en temps
    if limits and wants_raise and rng.random() < 0.7:
        # Une mise entre la moitié du pot et le pot, arrondie à la grosse blind.
        target = table.current_bet + (table.pot + to_call) * rng.uniform(0.5, 1)
        target = round(target / table.big_blind) * table.big_blind
        return "raise", max(limits["min"], min(limits["max"], int(target)))
    if legal["check"]:
        return "check", 0
    if power > price + 0.12 or to_call <= table.big_blind and power > 0.25:
        return "call", 0
    return "fold", 0
