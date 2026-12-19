"""Blind Bluff (nom provisoire) : deux cartes, une que tu es seul à voir, une
que tous voient sauf toi.

Il n'y a pas de cartes communes : un seul tour de mise, puis l'abattage.
Les mises, les blinds, les tapis et les pots secondaires sont ceux du Hold'em.

Règles choisies, faciles à changer (voir le README) :
- de 2 à 6 joueurs ;
- la première carte est privée, la seconde est la carte « front » ;
- une paire bat une carte haute ; entre deux cartes hautes, la plus forte
  gagne, puis la seconde départage ; les couleurs et les suites ne comptent pas ;
- seuls les joueurs servis dans la main voient les cartes front des autres :
  un spectateur ou un joueur hors du coup ne voit rien avant l'abattage ;
- à la fin de la main, chacun découvre sa propre carte front ; les cartes
  privées des joueurs couchés restent cachées.
"""

from .cards import RANK_NAMES, describe
from .engine import Player, Table

MAX_SEATS = 6


def two_card_score(cards) -> tuple:
    """La force d'une main de deux cartes : (1, (paire,)) ou (0, (haute, basse))."""
    high, low = sorted((card.rank for card in cards), reverse=True)
    if high == low:
        return (1, (high,))
    return (0, (high, low))


def describe_two(score: tuple) -> str:
    """« Paire de 9 » ou « As-Roi »."""
    category, ranks = score
    if category == 1:
        return describe(score)
    return "-".join(RANK_NAMES.get(rank, str(rank)) for rank in ranks)


class BlindBluffTable(Table):
    VARIANT = "blind_bluff"
    MAX_SEATS = MAX_SEATS
    LAST_STREET = "preflop"

    def _score(self, player: Player) -> tuple:
        return two_card_score(player.cards)

    @staticmethod
    def _describe(score: tuple) -> str:
        return describe_two(score)

    def _best_cards(self, player: Player) -> list[str]:
        return [card.code for card in player.cards]

    def _my_hand(self, me: Player | None) -> str:
        return ""  # sa main n'est jamais connue avant la fin : il manque sa carte front

    def _cards_for(self, player: Player, viewer: str) -> list | None:
        if not player.cards:
            return None if player.pid != viewer else []
        private, front = (card.code for card in player.cards)
        over = self.phase == "showdown"
        if over and self.result["showdown"] and player.live:
            return [private, front]
        if player.pid == viewer:
            return [private, front if over else None]
        me = self.players.get(viewer)
        if me and me.in_hand:
            return [None, front]
        return None

    def _history_cards(self, record: dict, pid: str, viewer: str, running: bool, shown: set) -> list | None:
        private, front = record["players"][pid]["cards"]
        if pid in shown:
            return [private, front]
        if pid == viewer:
            return [private, None if running else front]
        if viewer in record["players"]:
            return [None, front]
        return None

    def visible_cards(self, viewer: str) -> dict:
        """Ce que viewer voit des cartes de chacun, pour les bots : la même règle que l'écran."""
        return {pid: self._cards_for(player, viewer) for pid, player in self.players.items()}
