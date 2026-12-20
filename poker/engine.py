"""Le moteur de Texas Hold'em No Limit.

Il ne connaît ni le réseau ni l'interface : on peut le tester tout seul.
Déroulement d'une main : start_hand(), puis act() jusqu'à la phase "showdown".
"""

from dataclasses import dataclass, field

from .cards import Deck, best_five, best_hand, describe

MAX_PLAYERS = 9
STREETS = ["preflop", "flop", "turn", "river"]
MAX_RECORDS = 1000
HISTORY_SIZE = 20  # mains envoyées aux joueurs dans l'historique


class PokerError(Exception):
    """Une action refusée. Le message peut être montré au joueur."""


@dataclass
class Player:
    pid: str
    name: str
    seat: int
    stack: int
    cards: list = field(default_factory=list)
    bet: int = 0  # mise pendant le tour de mise actuel
    total: int = 0  # mise pendant toute la main, sans l'ante
    dead: int = 0  # ante payée pendant la main : elle va au pot, sans compter comme mise
    in_hand: bool = False
    folded: bool = False
    acted: bool = False  # a parlé depuis la dernière relance complète
    left: bool = False  # a quitté la table, sera retiré après la main
    last: str = ""  # dernière action, pour l'affichage
    # Statistiques de la soirée
    received: int = 0  # jetons reçus : le tapis de départ et les recharges
    recharges: int = 0
    wins: int = 0
    knockouts: int = 0

    @property
    def live(self) -> bool:
        return self.in_hand and not self.folded

    @property
    def can_bet(self) -> bool:
        return self.live and self.stack > 0


class Table:
    VARIANT = "holdem"
    MAX_SEATS = MAX_PLAYERS
    TEAM_SIZE = 1  # personnes derrière chaque place (2 en 2 contre 2)
    HOLE_CARDS = 2  # cartes distribuées à chaque place
    LAST_STREET = "river"  # après cette rue, l'abattage
    # Les cartes posées sur le tableau à l'ouverture de chaque rue (5 en tout en Hold'em).
    DEAL = {"flop": 3, "turn": 1, "river": 1}

    @classmethod
    def board_size(cls) -> int:
        """Le nombre de cartes du tableau complet : 5 en Hold'em, 0 en Blind Bluff."""
        streets = STREETS[1:STREETS.index(cls.LAST_STREET) + 1]
        return sum(cls.DEAL[street] for street in streets)

    def __init__(self, start_stack=1000, small_blind=10, big_blind=20, rng=None, ante=0):
        self.start_stack = start_stack
        self.small_blind = small_blind
        self.big_blind = big_blind
        self.ante = ante  # ante de grosse blind : la grosse blind la paie pour tous
        self.rng = rng
        self.players: dict[str, Player] = {}
        self.phase = "waiting"
        self.board = []
        self.deck = None
        self.button = -1  # numéro de siège du bouton
        self.turn: str | None = None  # pid du joueur qui doit parler
        self.current_bet = 0
        self.min_raise = big_blind
        self.hand_no = 0
        self.result = None
        self.runout_from = None  # cartes du tableau déjà sorties quand tout le monde est à tapis
        self.records = []  # toutes les mains jouées, pour la future review
        self.biggest_pot = None
        self.biggest_all_in = None
        self.departed = []  # bilan des joueurs partis, pour le résumé

    # ---------- Joueurs ----------

    def add_player(self, pid: str, name: str) -> Player:
        taken = {p.seat for p in self.players.values()}
        free = [seat for seat in range(MAX_PLAYERS) if seat not in taken]
        if not free or len(self.players) >= self.MAX_SEATS:
            raise PokerError("La table est complète.")
        player = Player(pid, name, free[0], self.start_stack, received=self.start_stack)
        self.players[pid] = player
        return player

    def remove_player(self, pid: str):
        player = self.players[pid]
        if self.hand_running and player.in_hand:
            player.left = True
            if not player.folded:
                player.folded = True
                player.last = "Left"
                self._record(player, "leave", 0)
                self._progress(self.players[self.turn].seat)
        else:
            self.departed.append(self._line(player))
            del self.players[pid]

    def recharge(self, pid: str, amount: int | None = None):
        """Une recharge gratuite : le tapis de départ, ou le montant donné."""
        player = self.players[pid]
        if player.stack > 0 or (self.hand_running and player.in_hand):
            raise PokerError("Tu peux recharger seulement quand tu n'as plus de jetons.")
        amount = amount or self.start_stack
        player.stack = amount
        player.received += amount
        player.recharges += 1

    def set_blinds(self, small: int, big: int, ante: int = 0):
        """Change les blinds. Elles comptent à partir de la prochaine main."""
        if self.hand_running:
            raise PokerError("Les blinds changent seulement entre deux mains.")
        self.small_blind, self.big_blind, self.ante = small, big, ante

    # ---------- Outils ----------

    @property
    def hand_running(self) -> bool:
        return self.phase in STREETS

    @property
    def pot(self) -> int:
        return sum(p.total + p.dead for p in self.players.values())

    def _ordered(self, from_seat: int) -> list[Player]:
        """Les joueurs dans l'ordre de la table, à partir de ce siège inclus."""
        return sorted(
            self.players.values(), key=lambda p: (p.seat - from_seat) % MAX_PLAYERS
        )

    def _live(self) -> list[Player]:
        return [p for p in self.players.values() if p.live]

    def _bet_to_match(self, player: Player) -> int:
        """Le total à atteindre pour suivre."""
        others = [p for p in self._live() if p is not player]
        if not any(p.can_bet for p in others):
            # Tous les autres sont à tapis : inutile de miser plus qu'eux.
            return min(self.current_bet, max((p.bet for p in others), default=0))
        return self.current_bet

    def _must_act(self, player: Player) -> bool:
        if not player.can_bet:
            return False
        if player.bet < self._bet_to_match(player):
            return True
        others_can_bet = any(p.can_bet for p in self._live() if p is not player)
        return others_can_bet and not player.acted

    def _pay(self, player: Player, amount: int):
        amount = min(amount, player.stack)
        player.stack -= amount
        player.bet += amount
        player.total += amount

    def _record(self, player: Player, action: str, amount: int):
        self.records[-1]["actions"].append(
            {
                "street": self.phase,
                "player": player.pid,
                "action": action,
                "amount": amount,
                "pot": self.pot,
                "stack": player.stack,
            }
        )

    # ---------- Une main ----------

    def start_hand(self):
        if self.hand_running:
            raise PokerError("Une main est déjà en cours.")
        self._remove_gone()
        ready = [p for p in self.players.values() if p.stack > 0]
        if len(ready) < 2:
            raise PokerError("Il faut au moins 2 joueurs avec des jetons.")

        self.hand_no += 1
        self.phase = "preflop"
        self.board = []
        self.result = None
        self.runout_from = None
        self.deck = Deck(self.rng)
        for p in self.players.values():
            p.cards, p.bet, p.total, p.dead, p.last = [], 0, 0, 0, ""
            p.folded = p.acted = False
            p.in_hand = p.stack > 0

        order = [p for p in self._ordered(self.button + 1) if p.in_hand]
        button = order[0]
        self.button = button.seat
        for p in order:
            p.cards = self.deck.deal(self.HOLE_CARDS)

        self.records.append(
            {
                "hand": self.hand_no,
                "variant": self.VARIANT,
                "button": button.pid,
                "blinds": [self.small_blind, self.big_blind],
                "ante": self.ante,
                "players": {
                    p.pid: {
                        "name": p.name,
                        "seat": p.seat,
                        "stack": p.stack,
                        "cards": [c.code for c in p.cards],
                    }
                    for p in order
                },
                "actions": [],
            }
        )
        del self.records[:-MAX_RECORDS]

        # En duel, le bouton paie la petite blind. Sinon c'est le joueur suivant.
        small, big = (order[0], order[1]) if len(order) == 2 else (order[1], order[2])
        self._pay(small, self.small_blind)
        small.last = "Small blind"
        self._record(small, "small_blind", small.bet)
        self._pay(big, self.big_blind)
        big.last = "Big blind"
        self._record(big, "big_blind", big.bet)
        # Comme dans les tournois actuels, la grosse blind paie l'ante de
        # toute la table, après sa blind. C'est de l'argent mort.
        ante = min(self.ante, big.stack)
        if ante:
            big.stack -= ante
            big.dead += ante
            self._record(big, "ante", ante)

        self.current_bet = self.big_blind
        self.min_raise = self.big_blind
        self._progress(big.seat + 1)

    def legal_actions(self, pid: str) -> dict:
        """Ce que le joueur peut faire maintenant (vide si ce n'est pas son tour)."""
        if not self.hand_running or self.turn != pid:
            return {}
        player = self.players[pid]
        to_call = min(self._bet_to_match(player) - player.bet, player.stack)
        to_call = max(to_call, 0)
        actions = {"fold": True, "check": to_call == 0, "call": to_call}
        others_can_bet = any(p.can_bet for p in self._live() if p is not player)
        # Après un tapis trop petit pour être une vraie relance, ceux qui ont
        # déjà parlé peuvent suivre ou se coucher, mais pas relancer.
        if others_can_bet and not player.acted and player.stack > to_call:
            maximum = player.bet + player.stack
            actions["raise"] = {
                "min": min(self.current_bet + self.min_raise, maximum),
                "max": maximum,
            }
        return actions

    def act(self, pid: str, action: str, amount: int = 0):
        """Joue une action. Pour "raise", amount est le total de la mise."""
        if not self.hand_running or self.turn != pid:
            raise PokerError("Ce n'est pas ton tour.")
        player = self.players[pid]
        legal = self.legal_actions(pid)

        if action == "fold":
            player.folded = True
            player.last = "Fold"
            self._record(player, "fold", 0)
        elif action == "check":
            if not legal["check"]:
                raise PokerError("Tu ne peux pas checker, il faut suivre.")
            player.last = "Check"
            self._record(player, "check", 0)
        elif action == "call":
            if legal["call"] == 0:
                raise PokerError("Il n'y a rien à suivre.")
            self._pay(player, legal["call"])
            player.last = "All-in" if player.stack == 0 else "Call"
            self._record(player, "call", legal["call"])
        elif action == "raise":
            limits = legal.get("raise")
            if not limits:
                raise PokerError("Tu ne peux pas relancer maintenant.")
            if type(amount) is not int or not limits["min"] <= amount <= limits["max"]:
                raise PokerError(
                    f"La mise doit être entre {limits['min']} et {limits['max']}."
                )
            opening = self.current_bet == 0
            raise_size = amount - self.current_bet
            self._pay(player, amount - player.bet)
            self.current_bet = amount
            if raise_size >= self.min_raise:  # relance complète : tous reparlent
                self.min_raise = raise_size
                for other in self.players.values():
                    other.acted = False
            player.last = "Bet" if opening else "Raise"
            if player.stack == 0:
                player.last = "All-in"
            self._record(player, "bet" if opening else "raise", amount)
        else:
            raise PokerError("Action inconnue.")

        player.acted = True
        self._progress(player.seat + 1)

    def _progress(self, from_seat: int):
        """Trouve le prochain joueur, ou passe à la rue suivante."""
        while True:
            if len(self._live()) == 1:
                return self._finish()
            for player in self._ordered(from_seat):
                if self._must_act(player):
                    self.turn = player.pid
                    return
            if self.phase == self.LAST_STREET:
                return self._finish()
            if self.runout_from is None and sum(p.can_bet for p in self._live()) < 2:
                # Plus personne ne peut miser : les cartes seront montrées
                # avant le reste du tableau.
                self.runout_from = len(self.board)

            self.phase = STREETS[STREETS.index(self.phase) + 1]
            self.board += self.deck.deal(self.DEAL[self.phase])
            self.current_bet = 0
            self.min_raise = self.big_blind
            for p in self.players.values():
                p.bet = 0
                p.acted = False
                if p.can_bet:
                    p.last = ""
            from_seat = self.button + 1

    # ---------- Fin de main ----------

    def _finish(self):
        everyone = [p for p in self.players.values() if p.in_hand]
        live = self._live()
        showdown = len(live) > 1
        final_pot = self.pot
        gains = {p.pid: 0 for p in everyone}

        # 1. Rendre la partie de la plus grosse mise que personne n'a suivie.
        by_total = sorted(everyone, key=lambda p: p.total, reverse=True)
        refund = by_total[0].total - by_total[1].total
        if refund:
            by_total[0].total -= refund
            by_total[0].stack += refund
            final_pot -= refund

        # 2. Découper en pot principal et pots secondaires, puis les distribuer.
        scores = {}
        if showdown:
            scores = {p.pid: self._score(p) for p in live}
        pots = self._split_pots(everyone, live)
        pots[0]["amount"] += sum(p.dead for p in everyone)  # l'ante va au pot principal
        pots = [pot for pot in pots if pot["amount"]]
        for pot in pots:
            contenders = pot["players"]
            best = max((scores.get(p.pid, ()) for p in contenders), default=())
            winners = [p for p in contenders if scores.get(p.pid, ()) == best]
            # Les jetons indivisibles vont aux premiers joueurs après le bouton.
            winners.sort(key=lambda p: (p.seat - self.button - 1) % MAX_PLAYERS)
            share, extra = divmod(pot["amount"], len(winners))
            for index, winner in enumerate(winners):
                gains[winner.pid] += share + (1 if index < extra else 0)
            pot["winners"] = winners

        for p in everyone:
            p.stack += gains[p.pid]
            if gains[p.pid]:
                p.wins += 1

        self._update_stats(everyone, live, pots, gains, final_pot, showdown)
        self.result = {
            "showdown": showdown,
            "pot": final_pot,
            "winners": [
                {
                    "pid": p.pid,
                    "name": p.name,
                    "amount": gains[p.pid],
                    "hand": self._describe(scores[p.pid]) if showdown else "",
                }
                for p in everyone
                if gains[p.pid]
            ],
            "hands": {pid: self._describe(score) for pid, score in scores.items()},
            # Les cartes qui font chaque main montrée, pour les mettre en valeur.
            "best": {p.pid: self._best_cards(p) for p in live} if showdown else {},
            "runout_from": self.runout_from if showdown else None,
        }
        self.records[-1]["board"] = [c.code for c in self.board]
        self.records[-1]["result"] = self.result
        self.phase = "showdown"
        self.turn = None
        for p in everyone:
            p.bet = p.total = p.dead = 0

    # Ce qui change d'un jeu à l'autre : la force d'une main et les cartes qui la font.
    def _score(self, player: Player) -> tuple:
        return best_hand(player.cards + self.board)

    @staticmethod
    def _describe(score: tuple) -> str:
        return describe(score)

    def _best_cards(self, player: Player) -> list[str]:
        return [c.code for c in best_five(player.cards + self.board)]

    @staticmethod
    def _split_pots(everyone, live) -> list[dict]:
        pots, previous = [], 0
        for level in sorted({p.total for p in live}):
            amount = sum(min(p.total, level) - min(p.total, previous) for p in everyone)
            pots.append(
                {"amount": amount, "players": [p for p in live if p.total >= level]}
            )
            previous = level
        # Un joueur parti peut avoir misé plus que tous ceux qui restent.
        pots[-1]["amount"] += sum(max(0, p.total - previous) for p in everyone)
        return pots

    def _update_stats(self, everyone, live, pots, gains, final_pot, showdown):
        winners = [p for p in everyone if gains[p.pid]]
        if not self.biggest_pot or final_pot > self.biggest_pot["amount"]:
            self.biggest_pot = {
                "amount": final_pot,
                "names": [p.name for p in winners],
                "hand": self.hand_no,
            }
        for p in winners:
            # À tapis et gagnant : il ne lui reste que ce qu'il vient de gagner.
            if showdown and p.stack == gains[p.pid] and gains[p.pid] > p.total:
                if not self.biggest_all_in or p.total > self.biggest_all_in["amount"]:
                    self.biggest_all_in = {"amount": p.total, "name": p.name}
        for p in live:
            if p.stack == 0:
                last_pot = [pot for pot in pots if p in pot["players"]][-1]
                for winner in last_pot["winners"]:
                    winner.knockouts += 1

    def _remove_gone(self):
        for pid in [p.pid for p in self.players.values() if p.left]:
            self.departed.append(self._line(self.players[pid]))
            del self.players[pid]

    # ---------- Résumé et nouvelle partie ----------

    @staticmethod
    def _line(player: Player) -> dict:
        """Le bilan d'un joueur pour le résumé de la soirée."""
        return {
            "name": player.name,
            "net": player.stack - player.received,
            "wins": player.wins,
            "knockouts": player.knockouts,
            "recharges": player.recharges,
            "left": player.left,
        }

    def summary(self) -> dict:
        # Ceux qui sont partis restent dans le résumé, avec leur bilan au départ.
        ranking = [self._line(p) for p in self.players.values()] + [
            {**line, "left": True} for line in self.departed
        ]
        ranking.sort(key=lambda line: line["net"], reverse=True)
        return {
            "hands": self.hand_no,
            "biggest_pot": self.biggest_pot,
            "biggest_all_in": self.biggest_all_in,
            "ranking": ranking,
        }

    # ---------- Ce qu'un joueur a le droit de voir ----------

    def _cards_for(self, player: Player, viewer: str) -> list | None:
        """Les cartes d'un joueur que viewer a le droit de voir (None : aucune)."""
        shown = self.phase == "showdown" and self.result["showdown"] and player.live
        if player.pid == viewer or shown:
            return [c.code for c in player.cards]
        return None

    def _history_cards(self, record: dict, pid: str, viewer: str, running: bool, shown: set) -> list | None:
        """Les cartes d'une main passée que viewer a le droit de voir."""
        return record["players"][pid]["cards"] if pid == viewer or pid in shown else None

    def _my_hand(self, me: Player | None) -> str:
        if me and me.live and self.board and len(me.cards) + len(self.board) >= 5:
            return describe(best_hand(me.cards + self.board))
        return ""

    def view(self, viewer: str) -> dict:
        """L'état de la table pour un joueur, sans les cartes cachées des autres."""
        players = []
        for p in self._ordered(0):
            if p.left:
                continue
            players.append(
                {
                    "pid": p.pid,
                    "name": p.name,
                    "seat": p.seat,
                    "stack": p.stack,
                    "bet": p.bet,
                    "in_hand": p.in_hand,
                    "folded": p.folded,
                    "all_in": self.hand_running and p.live and p.stack == 0,
                    "last": p.last,
                    "cards": self._cards_for(p, viewer),
                }
            )
        return {
            "variant": self.VARIANT,
            "phase": self.phase,
            "hand_no": self.hand_no,
            "board": [c.code for c in self.board],
            "pot": self.pot,
            "button": self.button,
            "turn": self.turn,
            "blinds": [self.small_blind, self.big_blind],
            "ante": self.ante,
            "players": players,
            "actions": self.legal_actions(viewer),
            "my_hand": self._my_hand(self.players.get(viewer)),
            "result": self.result,
            "history": self.history(viewer),
        }

    def history(self, viewer: str) -> list[dict]:
        """Les dernières mains, de la plus récente à la plus ancienne.

        Un joueur voit ses propres cartes et celles montrées à l'abattage,
        jamais celles des autres.
        """
        hands = []
        for record in reversed(self.records[-HISTORY_SIZE:]):
            running = "result" not in record
            result = record.get("result")
            shown = set(result["hands"]) if result and result["showdown"] else set()
            players = record["players"]
            hands.append(
                {
                    "hand": record["hand"],
                    "running": running,
                    "board": [c.code for c in self.board]
                    if running
                    else record.get("board", []),
                    "players": {
                        pid: {
                            "name": info["name"],
                            "cards": self._history_cards(record, pid, viewer, running, shown),
                        }
                        for pid, info in players.items()
                    },
                    "button": record["button"],
                    "actions": [
                        {
                            **{k: a[k] for k in ("street", "player", "action", "amount")},
                            "all_in": a["stack"] == 0
                            and a["action"] in ("call", "bet", "raise"),
                        }
                        for a in record["actions"]
                    ],
                    "result": result
                    and {
                        "showdown": result["showdown"],
                        "pot": result["pot"],
                        "winners": result["winners"],
                        "hands": result["hands"],
                    },
                }
            )
        return hands
