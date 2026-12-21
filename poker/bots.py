"""Les bots de la table : des joueurs crédibles, chacun avec son style.

Un bot regarde seulement ses cartes, le tableau et les mises, comme un joueur
humain. Il ne voit jamais les cartes des autres : il estime ses chances contre
les mains que les autres pourraient avoir, d'après leurs mises.

Il ouvre selon sa place, pousse à tapis quand il lui reste peu de jetons,
suit un tapis quand la cote le permet, mise ses bonnes mains et bluffe un peu.
"""

import random

from . import personas
from .cards import best_hand
from .engine import Table
from .preflop import CARDS, DECK, PERCENTILE, equity_vs_range, top
from .review import (
    MONSTERS,
    OPEN_RANGES,
    PREMIUM,
    PUSH_PERCENT,
    SHORT_STACK,
    STRONG,
    VERY_SHORT,
    outs,
    shove_range,
    spots,
)

# Les 9 premiers servent aux tables privées ; les tournois en demandent jusqu'à 17.
BOT_NAMES = [
    "Bot Ada", "Bot Max", "Bot Zoé", "Bot Léo", "Bot Inès",
    "Bot Tom", "Bot Lou", "Bot Sam", "Bot Nina",
    "Bot Yann", "Bot Eva", "Bot Hugo", "Bot Lina", "Bot Noé",
    "Bot Jade", "Bot Paul", "Bot Mia", "Bot Théo",
]

# Le style de chaque bot. loose : largeur des mains jouées ; aggression : goût
# pour miser plutôt que suivre ; bluff : fréquence des bluffs ; call : marge
# demandée pour suivre (négative = suit plus volontiers).
STYLES = {
    "solide": {"loose": 1.0, "aggression": 0.7, "bluff": 0.08, "call": 0.0},
    "prudent": {"loose": 0.75, "aggression": 0.5, "bluff": 0.03, "call": 0.05},
    "joueur": {"loose": 1.35, "aggression": 0.85, "bluff": 0.16, "call": -0.03},
    "curieux": {"loose": 1.25, "aggression": 0.3, "bluff": 0.04, "call": -0.08},
}
BOT_STYLES = {
    "Bot Ada": "solide", "Bot Max": "joueur", "Bot Zoé": "prudent", "Bot Léo": "curieux",
    "Bot Inès": "solide", "Bot Tom": "joueur", "Bot Lou": "curieux", "Bot Sam": "prudent",
    "Bot Nina": "solide", "Bot Yann": "joueur", "Bot Eva": "prudent", "Bot Hugo": "curieux",
    "Bot Lina": "joueur", "Bot Noé": "prudent", "Bot Jade": "curieux", "Bot Paul": "solide",
    "Bot Mia": "joueur", "Bot Théo": "prudent",
}
STYLE_NAMES = {"solide": "solide", "prudent": "prudent", "joueur": "agressif", "curieux": "curieux"}
# Les réglages que seuls les adversaires de l'entraîneur changent (voir poker/personas.py).
DEFAULT_STYLE = {"respect": 1.0, "trap": 0.0, "shove": 0.0, "call_cost": 4, "sizing": 1.0}
WIDE_OPEN = 30  # % des mains ouvertes par point de « loose », pour les joueurs très larges
SHOVE_WIDTH = {40: 12, 25: 20, 15: 32, 0: 50}  # « tapis ou couche » : % des mains poussées, selon la profondeur (BB)
TIGHTER = {"MP": "EP", "HJ": "MP", "CO": "HJ", "BTN": "CO", "SB": "CO", "HU": "BTN"}
LOOSER = {"EP": "MP", "MP": "HJ", "HJ": "CO", "CO": "BTN", "BTN": "HU", "SB": "BTN"}
SAMPLES = 150  # tirages pour estimer ses chances après le flop
ALL_IN_SAMPLES = 300  # tirages face à un tapis avant le flop
RAISE_PERCENT = 20  # les mains qu'on prête à une relance qu'on ne peut payer qu'à tapis
ISOLATE_PERCENT = 12  # grosse blind : relance derrière des joueurs entrés pour pas cher
RESHOVE_PERCENT = 8  # petit tapis : renvoyer tapis sur une relance
DEFEND_HEADS_UP = 55  # grosse blind seule face à une relance
DEFEND_MULTIWAY = 30
DEFEND_OTHERS = 16  # payer une relance depuis une autre place
RESPECT = {"flop": 0.03, "turn": 0.06, "river": 0.09}  # face à une mise, après le flop
LIMP_FACTOR = 0.5  # entrer en suivant plutôt qu'en relançant : (1 - agressivité) × ce facteur
BLUFF_SAMPLES = 300  # Blind Bluff : tirages pour estimer ses chances
# 2 contre 2 : tirages, et chances à partir desquelles l'équipe mise ou relance
DUO_SAMPLES = 200
DUO_VALUE = 0.62
DUO_STRONG = 0.72


def style_of(name: str) -> dict:
    persona = personas.BY_NAME.get(name)
    return {**DEFAULT_STYLE, **(persona.style if persona else STYLES[BOT_STYLES.get(name, "solide")])}


def style_label(name: str) -> str:
    """Le style du bot, en un mot, pour la salle d'attente."""
    persona = personas.BY_NAME.get(name)
    if persona:
        return persona.label.lower()
    return STYLE_NAMES[BOT_STYLES.get(name, "solide")]


def _spot(table: Table, pid: str):
    """La situation du bot, vue par lui seul : la même lecture que la review."""
    record = dict(table.records[-1])
    record["board"] = [card.code for card in table.board]
    record["actions"] = [*record["actions"], {"street": table.phase, "player": pid, "action": "check", "amount": 0}]
    *_, spot = spots(record, pid)
    return spot


def _raise_to(table: Table, legal: dict, target: float) -> tuple[str, int]:
    """Une mise ou une relance arrondie à la petite blind, dans les limites permises."""
    limits = legal["raise"]
    unit = table.small_blind or 1
    amount = int(round(target / unit) * unit)
    amount = max(limits["min"], min(limits["max"], amount))
    if amount >= 0.85 * limits["max"]:
        amount = limits["max"]  # si près du tapis, autant y aller
    return "raise", amount


def _all_in(legal: dict) -> tuple[str, int]:
    return "raise", legal["raise"]["max"]


def _passive(legal: dict) -> tuple[str, int]:
    """Checker si c'est gratuit, sinon se coucher."""
    return ("check", 0) if legal["check"] else ("fold", 0)


def _opens(hand: str, position: str, style: dict) -> bool:
    if style["loose"] >= 1.5:
        return PERCENTILE[hand] <= WIDE_OPEN * style["loose"]  # bien au-delà des tableaux d'ouverture
    if style["loose"] > 1.1:
        position = LOOSER.get(position, position)
    elif style["loose"] < 0.9:
        position = TIGHTER.get(position, position)
    return hand in OPEN_RANGES.get(position, OPEN_RANGES["BTN"])


def _preflop(table, spot, legal, style, rng):
    hand, position, big = spot.hand_class, spot.position, spot.big
    to_call = legal["call"]
    can_raise = "raise" in legal
    rank = PERCENTILE[hand]

    # Payer finirait les mises (tapis adverse, ou le sien) : il suit si ses
    # chances dépassent le prix à payer.
    if spot.no_more_betting and to_call:
        percent = shove_range(spot.shover_bb) if spot.shover_bb is not None else RAISE_PERCENT
        equity = equity_vs_range(spot.cards, top(percent), samples=ALL_IN_SAMPLES, rng=rng)
        needed = to_call / (spot.pot + to_call)
        return ("call", 0) if equity >= needed + style["call"] else ("fold", 0)

    # Le style « tapis ou couche » : il pousse tout ou rien, quelle que soit sa profondeur.
    if style["shove"] and can_raise and spot.raises <= 1:
        width = next((share for depth, share in SHOVE_WIDTH.items() if spot.depth > depth), 50) * style["loose"]
        if spot.raises:
            width /= 2  # face à une relance, il lui faut mieux
        if rank <= width and rng.random() < style["shove"]:
            return _all_in(legal)
        if style["shove"] >= 1:
            return _passive(legal)

    # Petit tapis et personne n'a relancé : tapis ou couche.
    if spot.depth <= SHORT_STACK and spot.raises == 0:
        percent = PUSH_PERCENT.get(position, PUSH_PERCENT["BTN"]) * style["loose"]
        if spot.depth <= VERY_SHORT:
            percent *= 1.5
        if position == "BB":
            percent *= 0.6  # des joueurs sont déjà entrés : il faut plus fort
        if can_raise and rank <= percent:
            return _all_in(legal)
        return _passive(legal)

    if spot.raises == 0:
        if position == "BB":
            # Des joueurs sont entrés pour pas cher : il relance ses bonnes mains, sinon il checke.
            if can_raise and rank <= ISOLATE_PERCENT * style["loose"]:
                return _raise_to(table, legal, big * (3.5 + spot.limpers))
            return "check", 0
        if _opens(hand, position, style):
            # Les joueurs passifs entrent parfois en suivant, jamais avec une grosse main.
            limp = hand not in STRONG and rng.random() < (1 - style["aggression"]) * LIMP_FACTOR
            if can_raise and not limp:
                return _raise_to(table, legal, big * (3 if position == "SB" else 2.5 + spot.limpers))
            return ("check", 0) if legal["check"] else ("call", 0)
        if legal["check"]:
            return "check", 0
        # Compléter la petite blind, ou suivre derrière des joueurs entrés pour pas cher.
        if position == "SB" and not spot.limpers and rank <= 55 * style["loose"] and rng.random() > style["aggression"]:
            return "call", 0
        if spot.limpers and rank <= 22 * style["loose"]:
            return "call", 0
        return "fold", 0

    cost = to_call / big
    facing = spot.to_call + spot.bet  # la mise à suivre
    if spot.raises == 1:
        if hand in PREMIUM or (hand in STRONG and rng.random() < style["aggression"] * 0.4):
            if can_raise:
                return _all_in(legal) if spot.depth <= 25 else _raise_to(table, legal, 3 * facing)
            return "call", 0
        if can_raise and spot.depth <= SHORT_STACK + 3 and rank <= RESHOVE_PERCENT * style["loose"]:
            return _all_in(legal)  # peu de jetons : on renvoie tapis plutôt que de payer
        if hand in STRONG and cost <= spot.depth * 0.3:
            return "call", 0
        if position == "BB":
            defend = DEFEND_HEADS_UP if spot.opponents == 1 else DEFEND_MULTIWAY
        else:
            defend = DEFEND_OTHERS
        share = 0.25 if style["call_cost"] <= 4 else 0.5  # les joueurs qui paient tout paient plus cher
        if cost <= style["call_cost"] and rank <= defend * style["loose"] and to_call <= share * spot.stack:
            return "call", 0
        late = position in ("CO", "BTN", "SB", "BB")
        if can_raise and late and rank <= 45 and rng.random() < style["bluff"] * 0.5:
            return _raise_to(table, legal, 3 * facing)  # une relance de bluff, de temps en temps
        return _passive(legal)

    # Deux relances ou plus : seules les très grosses mains continuent.
    if hand in MONSTERS:
        if can_raise and (spot.depth <= 40 or rng.random() < 0.5):
            return _all_in(legal) if spot.depth <= 40 else _raise_to(table, legal, 2.3 * facing)
        return "call", 0
    if hand in PREMIUM and to_call <= 0.35 * (spot.stack + spot.bet):
        return "call", 0
    return _passive(legal)


def _postflop(table, spot, legal, style, rng):
    can_raise = "raise" in legal
    to_call = legal["call"]
    raised = any(a["street"] == "preflop" and a["action"] in ("bet", "raise") for a in table.records[-1]["actions"])
    hands = top(30 if raised else 55)  # les mains que les autres ont pu garder
    equity = equity_vs_range(spot.cards, hands, spot.board, samples=SAMPLES, rng=rng, opponents=min(spot.opponents, 3))
    pot = spot.pot

    size = style["sizing"]
    # Le piège : avant la river, checker ou suivre avec une grosse main, pour relancer plus tard.
    trapping = spot.street != "river" and equity >= 0.75 and rng.random() < style["trap"]
    if to_call == 0:
        if can_raise and equity >= 0.62 and not trapping and rng.random() < 0.5 + style["aggression"] / 2:
            return _raise_to(table, legal, pot * rng.choice((0.5, 0.66, 0.75)) * size)
        draw = spot.street != "river" and outs(spot.cards, spot.board) >= 8
        if can_raise and draw and rng.random() < style["aggression"] * 0.5:
            return _raise_to(table, legal, pot * 0.55 * size)  # semi-bluff avec un gros tirage
        if can_raise and equity < 0.3 and spot.opponents == 1 and rng.random() < style["bluff"]:
            return _raise_to(table, legal, pot * 0.5 * size)
        return "check", 0

    # Une mise annonce souvent une main : il en demande un peu plus pour suivre.
    needed = to_call / (pot + to_call) + RESPECT[spot.street] * style["respect"]
    if can_raise and equity >= 0.8 and rng.random() < style["aggression"]:
        if trapping and spot.street == "flop":
            return "call", 0  # il attend la turn pour relancer
        return _raise_to(table, legal, 3 * (spot.to_call + spot.bet))
    # Avec des jetons encore à gagner ensuite, un tirage peut se payer un peu cher.
    implied = 0.05 if not spot.no_more_betting and spot.street != "river" else 0
    if equity + implied >= needed + style["call"]:
        return "call", 0
    if can_raise and spot.opponents == 1 and spot.street != "river" and rng.random() < style["bluff"] * 0.3:
        return _raise_to(table, legal, 3 * (spot.to_call + spot.bet))
    return "fold", 0


def _two_cards(first: str, second: str) -> tuple:
    high, low = sorted((CARDS[first].rank, CARDS[second].rank), reverse=True)
    return (1, high, 0) if high == low else (0, high, low)


def _blind_bluff(table, pid, legal, style, rng):
    """Blind Bluff : il connaît sa carte privée et les cartes front des autres, rien de plus."""
    seen = table.visible_cards(pid)
    mine = seen[pid][0]
    fronts = {other: cards[1] for other, cards in seen.items() if other != pid and cards and cards[1]}
    opponents = [p.pid for p in table._live() if p.pid != pid]
    unseen = [code for code in DECK if code != mine and code not in fronts.values()]
    won = 0.0
    for _ in range(BLUFF_SAMPLES):
        # Sa carte front et les cartes privées des autres sont tirées parmi les cartes inconnues.
        drawn = rng.sample(unseen, 1 + len(opponents))
        me = _two_cards(mine, drawn[0])
        best = max(_two_cards(card, fronts[other]) for card, other in zip(drawn[1:], opponents))
        won += 1.0 if me > best else 0.5 if me == best else 0.0
    equity = won / BLUFF_SAMPLES
    fair = 1 / (len(opponents) + 1)  # les chances d'une main moyenne
    can_raise = "raise" in legal
    to_call = legal["call"]
    pot = table.pot
    if to_call == 0:
        if can_raise and (equity > fair * 1.6 and rng.random() < 0.5 + style["aggression"] / 2
                          or rng.random() < style["bluff"]):
            return _raise_to(table, legal, pot * rng.choice((0.5, 0.75, 1)))
        return "check", 0
    needed = to_call / (pot + to_call)
    # Plafonné : à deux, 2,2 fois la part équitable dépasserait 100 % et le bot ne relancerait jamais.
    if can_raise and equity > min(0.9, max(0.6, fair * 2.2)) and rng.random() < style["aggression"]:
        return _raise_to(table, legal, 3 * table.current_bet)
    if equity >= needed + 0.03 + style["call"]:
        return "call", 0
    if can_raise and len(opponents) == 1 and rng.random() < style["bluff"] * 0.4:
        return _raise_to(table, legal, 3 * table.current_bet)
    return "fold", 0


def _indian(table, pid, legal, style, rng):
    """Poker indien : il voit la carte de chacun des autres, jamais la sienne."""
    seen = table.visible_cards(pid)
    opponents = [p.pid for p in table._live() if p.pid != pid]
    fronts = [CARDS[seen[other][0]].rank for other in opponents if seen.get(other) and seen[other][0]]
    shown = {cards[0] for other, cards in seen.items() if other != pid and cards and cards[0]}
    unseen = [CARDS[code].rank for code in DECK if code not in shown]
    top = max(fronts, default=0)
    # Sa carte est une des cartes inconnues : la part de celles qui battent la plus haute en face.
    won = sum(1.0 if rank > top else 0.5 if rank == top else 0.0 for rank in unseen)
    equity = won / len(unseen)
    fair = 1 / (len(opponents) + 1)
    can_raise = "raise" in legal
    to_call = legal["call"]
    pot = table.pot
    if to_call == 0:
        if can_raise and (equity > max(0.55, fair * 1.6) and rng.random() < 0.5 + style["aggression"] / 2
                          or rng.random() < style["bluff"]):
            return _raise_to(table, legal, pot * rng.choice((0.5, 0.75, 1)))
        return "check", 0
    needed = to_call / (pot + to_call)
    if can_raise and equity > min(0.9, max(0.7, fair * 2.2)) and rng.random() < style["aggression"]:
        return _raise_to(table, legal, 3 * table.current_bet)
    if equity >= needed + 0.03 + style["call"]:
        return "call", 0
    # Une carte basse en face de tout le monde : bluffer ici se voit moins qu'ailleurs.
    if can_raise and top <= 6 and rng.random() < style["bluff"] * 0.6:
        return _raise_to(table, legal, 3 * table.current_bet)
    return "fold", 0


def _duo_equity(table, pid, rng) -> float:
    """2 contre 2 : les chances de l'équipe, qui connaît ses 4 cartes et le tableau, rien de plus."""
    known = [*table.players[pid].cards, *table.board]
    codes = {card.code for card in known}
    unseen = [CARDS[code] for code in DECK if code not in codes]
    opponents = sum(1 for p in table._live() if p.pid != pid)
    missing = table.board_size() - len(table.board)
    won = 0.0
    for _ in range(DUO_SAMPLES):
        # Le reste du tableau et les 4 cartes de chaque équipe adverse sont tirés au hasard.
        drawn = rng.sample(unseen, missing + 4 * opponents)
        board = [*table.board, *drawn[:missing]]
        mine = best_hand([*table.players[pid].cards, *board])
        others = drawn[missing:]
        best = max(best_hand([*others[4 * i:4 * i + 4], *board]) for i in range(opponents))
        won += 1.0 if mine > best else 0.5 if mine == best else 0.0
    return won / DUO_SAMPLES


def _duo(table, pid, legal, style, rng):
    equity = _duo_equity(table, pid, rng)
    # La force comparée à la part équitable : 50 % à deux équipes, 33 % à trois, 25 % à quatre.
    strength = min(1.0, equity * len(table._live()) / 2)
    can_raise = "raise" in legal
    to_call = legal["call"]
    pot = table.pot
    if to_call == 0:
        if can_raise and (strength > DUO_VALUE and rng.random() < 0.4 + style["aggression"] / 2
                          or rng.random() < style["bluff"]):
            return _raise_to(table, legal, max(pot * rng.choice((0.5, 0.66, 0.75)), table.big_blind))
        return "check", 0
    needed = to_call / (pot + to_call)
    if can_raise and strength > DUO_STRONG and rng.random() < style["aggression"]:
        return _raise_to(table, legal, 3 * table.current_bet)
    if equity >= needed + 0.03 + style["call"]:
        return "call", 0
    if can_raise and rng.random() < style["bluff"] * 0.4:
        return _raise_to(table, legal, 3 * table.current_bet)
    return "fold", 0


def choose(table: Table, pid: str, rng=random, name: str | None = None) -> tuple[str, int]:
    """L'action du bot : ("fold" | "check" | "call" | "raise", montant total de la mise).

    name : le bot qui décide, quand la place est celle d'une équipe.
    """
    legal = table.legal_actions(pid)
    style = style_of(name or table.players[pid].name)
    if table.VARIANT == "blind_bluff":
        kind, amount = _blind_bluff(table, pid, legal, style, rng)
    elif table.VARIANT == "indian":
        kind, amount = _indian(table, pid, legal, style, rng)
    elif table.VARIANT == "duo":
        kind, amount = _duo(table, pid, legal, style, rng)
    elif table.phase == "preflop":
        kind, amount = _preflop(table, _spot(table, pid), legal, style, rng)
    else:
        kind, amount = _postflop(table, _spot(table, pid), legal, style, rng)
    # Garde-fous : le choix doit toujours être permis.
    if kind == "raise" and "raise" not in legal:
        kind = "call" if legal["call"] else "check"
    if kind == "call" and not legal["call"]:
        kind = "check"
    if kind == "check" and not legal["check"]:
        kind = "fold"
    if kind == "fold" and legal["check"]:
        kind = "check"  # ne jamais jeter une main quand le check est gratuit
    return kind, amount if kind == "raise" else 0
