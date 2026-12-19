"""La review : elle note les décisions claires d'un joueur, jamais le résultat.

Elle se place au moment où le joueur a décidé et ne regarde que ce qu'il
savait : ses deux cartes, le tableau déjà sorti, les mises et les tapis.
Les cartes des adversaires ne sont jamais lues, même montrées à l'abattage.

Seuls les cas clairs sont notés (mains de départ, tapis, cote du pot) ; les
autres décisions sont « non notées ». Les notes restent des estimations.
"""

import random
from dataclasses import dataclass, field
from functools import lru_cache

from .cards import Card, best_hand
from .preflop import (
    DECK,
    PERCENTILE,
    draw_equity,
    equity_vs_range,
    hand_class,
    parse_range,
    top,
)

# ---------- Réglages : tous les seuils de la review sont ici ----------

# Relance quand personne n'est encore entré dans le coup, selon la place.
OPEN_RANGES = {
    "EP": parse_range("66+ A9s+ KTs+ QTs+ JTs AJo+ KQo"),
    "MP": parse_range("55+ A7s+ K9s+ Q9s+ J9s+ T9s ATo+ KJo+ QJo"),
    "HJ": parse_range("33+ A2s+ K8s+ Q9s+ J9s+ T9s 98s A9o+ KTo+ QJo"),
    "CO": parse_range("22+ A2s+ K6s+ Q8s+ J8s+ T8s+ 97s+ 87s 76s A7o+ KTo+ QTo+ JTo"),
    "BTN": parse_range(
        "22+ A2s+ K2s+ Q4s+ J6s+ T6s+ 96s+ 85s+ 75s+ 64s+ 54s A2o+ K7o+ Q8o+ J8o+ T8o+ 98o"
    ),
    "SB": parse_range(
        "22+ A2s+ K2s+ Q5s+ J7s+ T7s+ 97s+ 86s+ 75s+ 65s 54s A2o+ K8o+ Q9o+ J9o+ T9o"
    ),
    "HU": top(80),  # en tête à tête, le bouton joue presque tout
}
LATER = {"EP": "MP", "MP": "HJ", "HJ": "CO", "CO": "BTN"}  # la place suivante, plus large
PREMIUM = parse_range("QQ+ AKs AKo")  # à ne jamais jeter avant le flop
MONSTERS = parse_range("KK+")
STRONG = parse_range("TT+ AQs+ AQo+")

SHORT_STACK = 12  # BB : en dessous, on joue tapis ou couche quand on ouvre
COMMIT_STACK = 8  # BB : en dessous, une relance qui n'est pas un tapis est une imprécision
# Part des mains à pousser à tapis avec environ 10 BB, selon la place.
PUSH_PERCENT = {"EP": 12, "MP": 15, "HJ": 19, "CO": 25, "BTN": 35, "SB": 50, "HU": 70}
VERY_SHORT = 6  # BB : en dessous, on pousse encore plus large
VERY_SHORT_FACTOR = 1.5

# Les mains qu'un joueur pousse à tapis, selon la taille du tapis (en BB) : % des mains.
SHOVE_RANGES = [(10, 40), (15, 30), (25, 20), (50, 12), (float("inf"), 7)]
ALL_IN_MARGIN = 0.05  # écart d'équité pour qu'un tapis soit un cas clair
DRAW_MARGIN = 0.04  # même chose pour un tirage
BRILLIANT_PERCENT = 15  # payer un tapis avec une main hors des 15 % meilleures, à bon escient
EQUITY_SAMPLES = 1500
MAX_DETAILS = 40  # décisions notées envoyées au joueur, au plus
# Les types de décision : leur nom, et le thème de l'entraîneur qui les travaille.
KINDS = {
    "ouverture": ("Ouvertures", "ouverture"),
    "tapis": ("Tapis ou couche", "tapis"),
    "relance": ("Face à une relance", None),
    "payer": ("Tapis à payer", "payer"),
    "tirage": ("Tirages", "tirage"),
    "check": ("Checks gratuits", None),
}
GOOD = {"brilliant", "best", "great", "good"}
# La précision ne compte que les décisions importantes : un abandon évident (« Bon ») n'y entre pas.
IMPORTANT_GOOD = {"brilliant", "best", "great"}

RATINGS = ["brilliant", "best", "great", "good", "inaccuracy", "mistake", "blunder"]
LABELS = {
    "brilliant": "Brillant",
    "best": "Meilleur",
    "great": "Très bon",
    "good": "Bon",
    "inaccuracy": "Imprécision",
    "mistake": "Erreur",
    "blunder": "Gaffe",
}
POSITIONS = {
    "EP": "en début de parole",
    "MP": "en milieu de parole",
    "HJ": "au hijack",
    "CO": "au cutoff",
    "BTN": "au bouton",
    "SB": "en petite blind",
    "BB": "en grosse blind",
    "HU": "au bouton, en tête à tête",
}
FOLD_WHEN = {"preflop": "avant le flop", "flop": "au flop", "turn": "à la turn", "river": "à la river"}
BOARD_SIZE = {"preflop": 0, "flop": 3, "turn": 4, "river": 5}
DECISIONS = {"fold", "check", "call", "bet", "raise"}


# ---------- Les situations ----------


@dataclass
class Spot:
    """Ce que le joueur savait au moment de décider, et ce qu'il a fait."""

    hand: int
    index: int  # rang de l'action dans la main
    street: str
    cards: list
    board: list
    position: str
    big: int
    stack: int  # jetons devant lui avant d'agir
    bet: int  # sa mise déjà posée dans ce tour
    to_call: int
    pot: int  # tout ce qui est au milieu avant son action, mises comprises
    raises: int  # mises et relances avant lui dans ce tour
    limpers: int  # avant le flop, joueurs entrés en suivant la grosse blind
    opponents: int  # adversaires encore dans le coup
    shover_bb: float | None  # taille du tapis à suivre, en BB, si on fait face à un tapis
    no_more_betting: bool  # après sa décision, plus personne ne pourra miser
    action: str
    amount: int
    all_in: bool  # son action le met à tapis
    first_in: bool  # personne n'est entré avant lui (avant le flop)
    seed: int = 0
    extra: dict = field(default_factory=dict)

    @property
    def hand_class(self) -> str:
        return hand_class(self.cards)

    @property
    def depth(self) -> float:
        """Son tapis total, en grosses blinds."""
        return (self.stack + self.bet) / self.big


def _positions(record) -> tuple[list, dict]:
    """L'ordre de parole avant le flop et le nom de la place de chacun."""
    players = record["players"]
    button = players[record["button"]]["seat"]
    order = sorted(players, key=lambda pid: (players[pid]["seat"] - button - 1) % 9)
    # order commence à la petite blind et finit au bouton (en tête à tête : BB puis bouton).
    names = {}
    if len(order) == 2:
        names[order[1]], names[order[0]] = "HU", "BB"
        return [order[1], order[0]], names
    names[order[0]], names[order[1]] = "SB", "BB"
    preflop = order[2:] + order[:2]
    for index, pid in enumerate(preflop[:-2]):
        behind = len(preflop) - index - 1
        names[pid] = (
            "BTN" if behind == 2 else "CO" if behind == 3 else "HJ" if behind == 4
            else "MP" if behind <= 6 else "EP"
        )
    return preflop, names


def spots(record, hero: str, seed: int = 0):
    """Rejoue la main et donne chaque décision du joueur, avec ce qu'il savait alors."""
    players = record["players"]
    if hero not in players:
        return
    big = record["blinds"][1]
    _, names = _positions(record)
    stacks = {pid: info["stack"] for pid, info in players.items()}
    bets = dict.fromkeys(players, 0)
    folded = set()
    pot = 0
    street = "preflop"
    current = raises = limpers = 0
    entered = False  # quelqu'un est entré volontairement avant le flop
    hero_cards = players[hero]["cards"]
    full_board = record.get("board") or []
    for index, action in enumerate(record["actions"]):
        if action["street"] != street:
            street = action["street"]
            bets = dict.fromkeys(players, 0)
            current = raises = 0
        pid, kind, amount = action["player"], action["action"], action["amount"]
        if pid == hero and kind in DECISIONS:
            live = [p for p in players if p not in folded and p != hero]
            to_call = max(0, min(current - bets[hero], stacks[hero]))
            shover = None
            if to_call and live:
                # Le joueur qui a misé le plus haut est-il à tapis ?
                leader = max(live, key=lambda p: bets[p])
                if stacks[leader] == 0 and bets[leader] == current:
                    shover = players[leader]["stack"] / big  # tout son tapis du début de la main
            others_can_bet = [p for p in live if stacks[p] > 0]
            calls_all_in = to_call >= stacks[hero]
            no_more = bool(to_call) and (not others_can_bet or calls_all_in) and len(live) == 1
            added = {"call": amount, "bet": amount - bets[hero], "raise": amount - bets[hero]}.get(kind, 0)
            yield Spot(
                hand=record["hand"],
                index=index,
                street=street,
                cards=hero_cards,
                board=full_board[: BOARD_SIZE[street]],
                position=names[hero],
                big=big,
                stack=stacks[hero],
                bet=bets[hero],
                to_call=to_call,
                pot=pot,
                raises=raises,
                limpers=limpers,
                opponents=len(live),
                shover_bb=shover,
                no_more_betting=no_more,
                action=kind,
                amount=amount,
                all_in=kind != "fold" and kind != "check" and added >= stacks[hero],
                first_in=street == "preflop" and not entered,
                seed=seed * 1000 + record["hand"] * 50 + index,
            )
        if kind in ("small_blind", "big_blind"):
            stacks[pid] -= amount
            bets[pid] += amount
            pot += amount
            current = max(current, bets[pid])
        elif kind == "ante":
            stacks[pid] -= amount
            pot += amount
        elif kind == "call":
            stacks[pid] -= amount
            bets[pid] += amount
            pot += amount
            if street == "preflop":
                entered = True
                if raises == 0:
                    limpers += 1
        elif kind in ("bet", "raise"):
            added = amount - bets[pid]
            stacks[pid] -= added
            bets[pid] = amount
            pot += added
            current = max(current, amount)
            raises += 1
            if street == "preflop":
                entered = True
        elif kind in ("fold", "leave"):
            folded.add(pid)


# ---------- Les notes ----------


def _chips(value: float) -> str:
    return f"{round(value):,}".replace(",", "\u202f")


def _pct(value: float) -> str:
    return f"{round(value * 100)} %"


def _verdict(spot, rating, title, text, advice=""):
    return {"rating": rating, "title": title, "text": text, "advice": advice}


def _open_ranges(position: str):
    return OPEN_RANGES.get(position, OPEN_RANGES["BTN"])


def _judge_first_in(spot):
    """Personne n'est entré avant lui : ouvrir, suivre ou se coucher."""
    hand, pos = spot.hand_class, spot.position
    where = POSITIONS[pos]
    if spot.depth <= SHORT_STACK:
        return _judge_short(spot)
    in_range = hand in _open_ranges(pos)
    trash = hand not in OPEN_RANGES["BTN"] and pos != "HU"
    if spot.action == "fold":
        if hand in PREMIUM:
            return _verdict(spot, "blunder", "Main premium jetée",
                f"{hand} fait partie des meilleures mains de départ et personne n'avait relancé.",
                f"Avec {hand}, relance toujours quand personne n'est encore entré dans le coup.")
        if hand in OPEN_RANGES["EP"]:
            return _verdict(spot, "mistake", "Trop prudent",
                f"{hand} se relance de n'importe quelle place quand personne n'est entré.",
                "Les mains fortes rapportent quand tu les joues : relance-les.")
        if in_range:
            return _verdict(spot, "inaccuracy", "Ouverture manquée",
                f"{hand} se relance {where} quand personne n'est entré.",
                "Moins il reste de joueurs à parler après toi, plus tu peux ouvrir de mains.")
        return _verdict(spot, "good", "Bon abandon", f"{hand} est trop faible pour jouer {where}.")
    if spot.action == "call":
        if pos in ("SB", "HU"):
            return None  # compléter la petite blind se discute
        if hand in PREMIUM:
            return _verdict(spot, "inaccuracy", "Main forte jouée petit",
                f"Avec {hand}, suivre la grosse blind laisse tout le monde voir le flop pour pas cher.",
                "Relance : tu gagnes plus et tu fais partir les mains qui pourraient te battre.")
        if trash and pos in ("EP", "MP", "HJ"):
            return _verdict(spot, "mistake", "Entrée trop légère",
                f"{hand} est trop faible pour entrer dans le coup {where}, même pour juste suivre.",
                "Couche les mains faibles quand beaucoup de joueurs parlent après toi.")
        return _verdict(spot, "inaccuracy", "Suivre au lieu de relancer",
            "Entrer en payant juste la grosse blind laisse les autres voir le flop à bas prix.",
            "Si ta main mérite d'être jouée, relance. Sinon, couche-la.")
    if spot.action in ("bet", "raise"):
        if in_range:
            return _verdict(spot, "best", "Bonne ouverture", f"{hand} se joue {where} : relancer est le bon choix.")
        later = LATER.get(pos)
        if later and hand in OPEN_RANGES[later]:
            return None  # un peu large, mais défendable
        if trash and pos in ("EP", "MP", "HJ"):
            return _verdict(spot, "mistake", "Ouverture trop large",
                f"{hand} est trop faible pour ouvrir {where}.",
                "Plus il reste de joueurs à parler après toi, plus ta main doit être forte.")
        if hand in OPEN_RANGES["BTN"] and pos in ("CO", "SB"):
            return None
        return _verdict(spot, "inaccuracy", "Ouverture un peu large",
            f"{hand} est en dessous des mains qu'on ouvre d'habitude {where}.",
            "Garde les mains plus fortes quand plusieurs joueurs parlent encore après toi.")
    return None


def _judge_short(spot):
    """Petit tapis et personne n'est entré : tapis ou couche."""
    hand, pos, depth = spot.hand_class, spot.position, spot.depth
    percent = PUSH_PERCENT.get(pos, PUSH_PERCENT["BTN"])
    if depth <= VERY_SHORT:
        percent = min(90, percent * VERY_SHORT_FACTOR)
    rank = PERCENTILE[hand]
    where = POSITIONS[pos]
    bb = f"{depth:.0f}" if depth >= 2 else f"{depth:.1f}"
    shove = spot.all_in or (spot.action in ("bet", "raise") and spot.amount >= 0.7 * (spot.stack + spot.bet))
    if spot.action == "fold":
        if hand in PREMIUM:
            return _verdict(spot, "blunder", "Main premium jetée",
                f"Avec {bb} BB et {hand}, il fallait faire tapis.", "Avec un petit tapis, les grosses mains partent à tapis.")
        if rank <= percent * 0.5:
            return _verdict(spot, "mistake", "Occasion manquée",
                f"Avec seulement {bb} BB, {hand} vaut un tapis {where}. Attendre fait fondre ton tapis avec les blinds.",
                f"Sous {SHORT_STACK} BB, pousse à tapis les mains assez fortes plutôt que d'attendre.")
        if rank <= percent:
            return _verdict(spot, "inaccuracy", "Un peu trop prudent",
                f"Avec {bb} BB, {hand} est dans les mains à pousser à tapis {where}.")
        return _verdict(spot, "good", "Bon abandon", f"{hand} est trop faible pour un tapis {where}.")
    if shove:
        if rank <= percent:
            return _verdict(spot, "best", "Tapis bien choisi",
                f"Avec {bb} BB, {hand} est assez forte pour faire tapis {where}.")
        if rank > percent * 2.5:
            return _verdict(spot, "mistake", "Tapis trop large",
                f"{hand} est trop faible pour faire tapis {where}, même avec {bb} BB.",
                "Le tapis met tout en jeu : garde-le pour les mains qui gagnent souvent quand on te paie.")
        if rank > percent * 1.6:
            return _verdict(spot, "inaccuracy", "Tapis un peu large",
                f"{hand} est un peu juste pour faire tapis {where} avec {bb} BB.")
        return None
    if spot.action in ("bet", "raise") and depth <= COMMIT_STACK:
        return _verdict(spot, "inaccuracy", "Petite relance, petit tapis",
            f"Avec {bb} BB, une relance qui n'est pas un tapis te laisse coincé si quelqu'un relance derrière.",
            f"Sous {COMMIT_STACK} BB : tapis ou couche.")
    if spot.action == "call" and pos != "SB":
        return _verdict(spot, "inaccuracy", "Suivre avec un petit tapis",
            f"Avec {bb} BB, suivre la grosse blind donne aux autres le temps de te mettre la pression.",
            "Avec un petit tapis, fais tapis ou couche-toi.")
    return None


def _judge_facing_raise(spot):
    """Avant le flop, face à une ou plusieurs relances."""
    hand, pos = spot.hand_class, spot.position
    if spot.raises >= 2:
        if spot.action == "fold" and hand == "AA":
            return _verdict(spot, "blunder", "As jetés", "Personne ne peut avoir mieux que tes As avant le flop.",
                "Avec AA, relance ou suis toujours avant le flop.")
        if spot.action == "fold" and hand == "KK":
            return _verdict(spot, "mistake", "Rois jetés", "Les Rois battent toutes les mains sauf les As : se coucher coûte cher.")
        return None
    if spot.action == "fold":
        if hand in MONSTERS:
            return _verdict(spot, "blunder", "Main premium jetée",
                f"{hand} est devant toutes les mains qui relancent, ou presque.", f"Avec {hand}, relance par-dessus.")
        if hand in PREMIUM:
            return _verdict(spot, "mistake", "Trop prudent",
                f"{hand} est bien devant la plupart des mains qui relancent.", "Relance par-dessus ou suis, mais ne te couche pas.")
        if hand in STRONG:
            return _verdict(spot, "inaccuracy", "Un peu trop prudent", f"{hand} se défend bien face à une seule relance.")
        if hand not in OPEN_RANGES["BTN"]:
            return _verdict(spot, "good", "Bon abandon", f"{hand} gagne rarement contre une main qui relance.")
        return None
    if spot.action in ("bet", "raise"):
        if hand in PREMIUM:
            return _verdict(spot, "best", "Relance de valeur", f"Avec {hand}, relancer fait payer les mains plus faibles.")
        return None
    if spot.action == "call":
        if hand in MONSTERS:
            return _verdict(spot, "great", "Piège tendu",
                f"Suivre avec {hand} cache ta force. Relancer rapporte souvent plus.")
        if hand not in OPEN_RANGES["BTN"]:
            cost = spot.to_call / spot.big
            if pos == "BB" and cost < 3:
                return None  # la grosse blind paie déjà une partie : elle peut défendre large
            return _verdict(spot, "mistake" if pos != "BB" else "inaccuracy", "Trop faible pour payer",
                f"{hand} gagne rarement contre une main qui relance, et tu paies {cost:.0f} BB pour le découvrir.",
                "Face à une relance, couche les mains que tu n'ouvrirais même pas au bouton.")
    return None


def shove_range(shover_bb: float) -> int:
    """La part des mains (en %) qu'on prête à un joueur qui fait tapis avec ce nombre de BB."""
    for limit, percent in SHOVE_RANGES:
        if shover_bb <= limit:
            return percent
    return SHOVE_RANGES[-1][1]


@lru_cache(maxsize=512)
def _all_in_equity(cards: tuple, percent: int, seed: int, samples: int) -> float:
    """Les chances de la main contre un tapis. Gardées en mémoire : l'entraîneur note
    plusieurs choix pour la même situation."""
    return equity_vs_range(list(cards), top(percent), samples=samples, rng=random.Random(seed))


def _judge_all_in_preflop(spot):
    """Face à un tapis avant le flop, seul contre le joueur à tapis : suivre ou se coucher."""
    percent = shove_range(spot.shover_bb)
    equity = _all_in_equity(tuple(spot.cards), percent, spot.seed, EQUITY_SAMPLES)
    needed = spot.to_call / (spot.pot + spot.to_call)
    hand = spot.hand_class
    facts = (f"Il te fallait {_pct(needed)} de chances de gagner. Contre les mains qui font tapis "
             f"avec {spot.shover_bb:.0f} BB (environ {percent} % des mains), {hand} en a {_pct(equity)}.")
    spot.extra = {"equity": equity, "needed": needed}
    if equity >= needed + ALL_IN_MARGIN:
        if spot.action == "call":
            if PERCENTILE[hand] > BRILLIANT_PERCENT:
                return _verdict(spot, "brilliant", "Suivi courageux et juste", facts)
            return _verdict(spot, "best", "Bon suivi", facts)
        if spot.action == "fold":
            rating = "blunder" if equity >= needed + 0.2 else "mistake"
            return _verdict(spot, rating, "Tu avais la cote", facts, "Compare tes chances au prix à payer : ici, suivre rapportait.")
    if equity <= needed - ALL_IN_MARGIN:
        if spot.action == "fold":
            return _verdict(spot, "great", "Abandon discipliné", facts)
        if spot.action == "call":
            rating = "blunder" if equity <= needed - 0.2 else "mistake"
            return _verdict(spot, rating, "Suivi trop cher", facts, "Avant de suivre un tapis, demande-toi contre quelles mains tu joues.")
    return None


def out_cards(hole, board) -> list[str]:
    """Les cartes qui donnent au joueur une quinte ou une couleur grâce à ses propres cartes."""
    seen = set(hole) | set(board)
    hole_cards = [Card.from_code(code) for code in hole]
    board_cards = [Card.from_code(code) for code in board]
    found = []
    for code in DECK:
        if code in seen:
            continue
        card = Card.from_code(code)
        mine = best_hand(hole_cards + board_cards + [card])[0]
        if mine not in (4, 5, 8):
            continue
        shared = board_cards + [card]
        if len(shared) >= 5 and best_hand(shared)[0] >= mine:
            continue  # le tableau seul fait déjà aussi bien : tout le monde l'a
        found.append(code)
    return found


def outs(hole, board) -> int:
    return len(out_cards(hole, board))


def _made_hand(spot) -> bool:
    """Le joueur a-t-il déjà mieux qu'une carte haute (paire du tableau comprise) ?"""
    return best_hand([Card.from_code(code) for code in [*spot.cards, *spot.board]])[0] > 0


def _judge_draw(spot):
    """Après le flop, face à une mise, avec un tirage et rien d'autre."""
    if spot.street not in ("flop", "turn") or not spot.to_call or _made_hand(spot):
        return None
    count = outs(spot.cards, spot.board)
    if count < 4:
        return None
    unseen = 52 - 2 - len(spot.board)
    to_come = 2 if spot.street == "flop" and spot.no_more_betting else 1
    equity = draw_equity(count, unseen, to_come)
    needed = spot.to_call / (spot.pot + spot.to_call)
    spot.extra = {"equity": equity, "needed": needed, "outs": count}
    facts = (f"Ton tirage avait {count} cartes gagnantes, soit environ {_pct(equity)} de chances "
             f"{'d’ici la river' if to_come == 2 else 'à la carte suivante'}. Il t'en fallait {_pct(needed)}.")
    if spot.no_more_betting:
        if spot.action == "call" and equity >= needed + DRAW_MARGIN:
            return _verdict(spot, "brilliant", "Tirage bien payé", facts)
        if spot.action == "call" and equity <= needed - DRAW_MARGIN:
            rating = "blunder" if equity <= needed * 0.5 else "mistake"
            return _verdict(spot, rating, "Tirage trop cher", facts, "Compte tes cartes gagnantes avant de payer un tapis.")
        if spot.action == "fold" and equity >= needed + DRAW_MARGIN:
            return _verdict(spot, "mistake", "Tu avais la cote", facts, "Quand tes chances dépassent le prix à payer, suis.")
        if spot.action == "fold" and equity <= needed - DRAW_MARGIN:
            return _verdict(spot, "great", "Abandon discipliné", facts)
        return None
    if spot.action == "fold":
        if equity >= needed + DRAW_MARGIN:
            return _verdict(spot, "mistake", "Tu avais la cote", facts, "Avec la cote, suis : à la longue, ces suivis rapportent.")
        if equity >= needed:
            return _verdict(spot, "inaccuracy", "Un peu trop prudent", facts)
        return None
    if spot.action == "call":
        if equity >= needed:
            return _verdict(spot, "best", "Bonne cote", facts)
        if equity < needed * 0.6:
            return _verdict(spot, "inaccuracy", "Tirage payé cher", facts,
                "Un gros tirage peut se payer un peu cher s'il reste des jetons à gagner ensuite. Celui-ci coûtait trop.")
    return None


def judge(spot):
    """La note d'une décision, ou None si ce n'est pas un cas clair.

    La note dit aussi de quel type de décision il s'agit (kind) : ouverture,
    tapis ou couche, relance, tapis à payer, tirage ou check gratuit.
    """
    kind, verdict = _judge(spot)
    if verdict is not None:
        verdict["kind"] = kind
    return verdict


def _judge(spot):
    if spot.action == "fold" and spot.to_call == 0:
        return "check", _verdict(spot, "blunder", "Couché sans raison",
            "Personne n'avait misé : tu pouvais checker et voir la suite gratuitement.",
            "Quand le check est possible, ne te couche jamais : c'est gratuit.")
    if spot.street == "preflop":
        if spot.shover_bb is not None and spot.no_more_betting and spot.action in ("call", "fold"):
            return "payer", _judge_all_in_preflop(spot)
        if spot.first_in and spot.position != "BB":
            return ("tapis" if spot.depth <= SHORT_STACK else "ouverture"), _judge_first_in(spot)
        if spot.raises == 0 and spot.position != "BB":
            # Des joueurs ont seulement suivi : seuls les cas évidents sont notés.
            hand = spot.hand_class
            if hand in PREMIUM and spot.action == "fold":
                return "ouverture", _verdict(spot, "blunder", "Main premium jetée",
                    f"Personne n'avait relancé et tu tenais {hand}.")
            if hand in PREMIUM and spot.action in ("bet", "raise"):
                return "ouverture", _verdict(spot, "best", "Relance de valeur",
                    f"Avec {hand}, relancer fait payer ceux qui ont suivi.")
            if hand in PREMIUM and spot.action == "call":
                return "ouverture", _verdict(spot, "inaccuracy", "Main forte jouée petit",
                    f"Avec {hand}, relance pour faire payer les joueurs qui ont seulement suivi.")
            return None, None
        if spot.raises >= 1:
            return "relance", _judge_facing_raise(spot)
        return None, None
    return "tirage", _judge_draw(spot)


def _action_text(spot) -> str:
    if spot.action == "fold":
        return "Tu te couches"
    if spot.action == "check":
        return "Tu checkes"
    if spot.action == "call":
        return f"Tu suis à tapis ({_chips(spot.amount)})" if spot.all_in else f"Tu suis {_chips(spot.amount)}"
    if spot.all_in:
        return f"Tu fais tapis ({_chips(spot.amount)})"
    return f"Tu mises {_chips(spot.amount)}" if spot.action == "bet" else f"Tu relances à {_chips(spot.amount)}"


# ---------- Le moment clé ----------


def _net(record, hero: str) -> int:
    """Ce que le joueur a gagné ou perdu dans cette main."""
    totals = dict.fromkeys(record["players"], 0)
    dead = 0
    bets = dict.fromkeys(record["players"], 0)
    street = "preflop"
    for action in record["actions"]:
        if action["street"] != street:
            street, bets = action["street"], dict.fromkeys(record["players"], 0)
        pid, kind, amount = action["player"], action["action"], action["amount"]
        added = 0
        if kind in ("small_blind", "big_blind", "call"):
            added = amount
        elif kind in ("bet", "raise"):
            added = amount - bets[pid]
        elif kind == "ante" and pid == hero:
            dead += amount
        bets[pid] += added
        totals[pid] += added
    # La partie de la plus grosse mise que personne n'a suivie revient à son auteur.
    ranked = sorted(totals.values(), reverse=True)
    if len(ranked) > 1 and totals[hero] == ranked[0]:
        totals[hero] = ranked[1]
    won = sum(w["amount"] for w in record["result"]["winners"] if w["pid"] == hero)
    return won - totals[hero] - dead


def key_moment(records, hero: str):
    """La main qui a le plus fait bouger le tapis du joueur."""
    best = None
    for record in records:
        if hero not in record["players"] or not record.get("result"):
            continue
        net = _net(record, hero)
        if best is None or abs(net) > abs(best[0]):
            best = (net, record)
    if best is None or best[0] == 0:
        return None
    net, record = best
    result = record["result"]
    folded = any(a["player"] == hero and a["action"] == "fold" for a in record["actions"])
    if folded:
        street = next(a["street"] for a in record["actions"] if a["player"] == hero and a["action"] == "fold")
        text = f"Tu te couches {FOLD_WHEN[street]}."
    elif any(w["pid"] == hero for w in result["winners"]):
        text = f"Tu gagnes avec {result['hands'][hero].lower()}." if result["showdown"] else "Tout le monde se couche devant toi."
    else:
        winner = result["winners"][0] if result["winners"] else None
        text = f"{winner['name']} gagne avec {winner['hand'].lower()}." if winner and winner["hand"] else "Tu perds le coup."
    return {
        "hand": record["hand"],
        "net": net,
        "cards": record["players"][hero]["cards"],
        "board": record.get("board") or [],
        "text": text,
    }


# ---------- La review d'un joueur ----------


def hand_view(record, hero: str) -> dict:
    """Une main telle que le joueur l'a vue : ses cartes, le tableau, les actions et l'abattage."""
    players = record["players"]
    result = record.get("result") or {}
    shown = set(result.get("hands", {})) if result.get("showdown") else set()
    return {
        "hand": record["hand"],
        "net": _net(record, hero) if result else 0,
        "cards": players[hero]["cards"],
        "board": record.get("board") or [],
        "names": {pid: info["name"] for pid, info in players.items()},
        # Les cartes des autres, seulement si elles ont été montrées à l'abattage.
        "shown": {pid: players[pid]["cards"] for pid in shown if pid != hero},
        "hands": {pid: name for pid, name in result.get("hands", {}).items() if pid in shown},
        "actions": [
            {
                **{key: action[key] for key in ("street", "player", "action", "amount")},
                "all_in": action.get("stack") == 0 and action["action"] in ("call", "bet", "raise"),
            }
            for action in record["actions"]
        ],
        "winners": [{"name": w["name"], "amount": w["amount"], "hand": w["hand"]} for w in result.get("winners", [])],
    }


def _by_kind(rated) -> list[dict]:
    lines = []
    for kind, (label, theme) in KINDS.items():
        mine = [r for r in rated if r["kind"] == kind]
        if mine:
            good = sum(r["rating"] in GOOD for r in mine)
            lines.append({"kind": kind, "label": label, "theme": theme, "good": good, "bad": len(mine) - good})
    return lines


def review_player(records, hero: str, seed: int = 0) -> dict:
    """Toutes les décisions du joueur, les cas clairs notés, le meilleur coup et une erreur."""
    decisions, rated = 0, []
    by_hand = {}
    for record in records:
        for spot in spots(record, hero, seed):
            decisions += 1
            verdict = judge(spot)
            if verdict is None:
                continue
            by_hand[spot.hand] = record
            rated.append({
                "hand": spot.hand,
                "index": spot.index,
                "street": spot.street,
                "cards": spot.cards,
                "board": spot.board,
                "action": _action_text(spot),
                "pot": spot.pot + spot.to_call,
                **verdict,
                **({"equity": round(spot.extra["equity"], 3)} if "equity" in spot.extra else {}),
            })
    counts = {rating: sum(1 for r in rated if r["rating"] == rating) for rating in RATINGS}
    good = [r for r in rated if r["rating"] in ("brilliant", "best", "great")]
    bad = [r for r in rated if r["rating"] in ("inaccuracy", "mistake", "blunder")]
    best = max(good, key=lambda r: (-RATINGS.index(r["rating"]), r["pot"]), default=None)
    worst = max(bad, key=lambda r: (RATINGS.index(r["rating"]), r["pot"]), default=None)
    # Le détail : les erreurs et les beaux coups d'abord, puis les décisions simples.
    details = sorted(rated, key=lambda r: (r["rating"] == "good", r["hand"]))[:MAX_DETAILS]
    details.sort(key=lambda r: (r["hand"], r["index"]))
    important = [r for r in rated if r["rating"] != "good"]
    kinds = _by_kind(rated)
    # Le point à travailler : le type de décision qui a le plus d'erreurs.
    weakest = max((k for k in kinds if k["bad"]), key=lambda k: (k["bad"], k["bad"] / (k["good"] + k["bad"])),
                  default=None)
    return {
        "decisions": decisions,
        "rated": len(rated),
        "counts": counts,
        "accuracy": round(100 * sum(r["rating"] in IMPORTANT_GOOD for r in important) / len(important))
        if important else None,
        "important": len(important),
        "kinds": kinds,
        "weakest": weakest,
        "best": best,
        "mistake": worst,
        "details": details,
        "hands": {str(hand): hand_view(by_hand[hand], hero) for hand in sorted({r["hand"] for r in details})},
        "key": key_moment(records, hero),
    }


def review_players(records, heroes, seed: int = 0) -> dict:
    """La review de plusieurs joueurs d'un coup, pour un seul passage hors de la boucle."""
    return {hero: review_player(records, hero, seed) for hero in heroes}
