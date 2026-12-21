"""Le poker indien : une seule carte, portée sur le front.

Chaque joueur voit la carte de tous les autres, jamais la sienne. Il n'y a
pas de cartes communes : un seul tour de mise, puis l'abattage, où la plus
haute carte gagne. Les mises, les blinds, les tapis et les pots secondaires
sont ceux du Hold'em.

Règles choisies, faciles à changer (voir le README) :
- de 2 à 8 joueurs ;
- l'As est la plus haute carte, le 2 la plus basse ; les couleurs ne comptent
  pas, deux cartes de même valeur partagent le pot ;
- seuls les joueurs servis dans la main voient les cartes des autres : un
  spectateur ou un joueur hors du coup ne voit rien avant l'abattage, sinon
  un joueur pourrait regarder sa propre carte depuis un autre appareil ;
- à la fin de la main, chacun découvre sa carte, même s'il s'est couché :
  c'est tout le sel du jeu (« je me suis couché avec un As ! »).
"""

from .cards import RANK_NAMES
from .engine import Player, Table

MAX_SEATS = 8


def card_name(rank: int) -> str:
    """« As », « Roi », « 7 »."""
    return RANK_NAMES.get(rank, str(rank))


class IndianTable(Table):
    VARIANT = "indian"
    MAX_SEATS = MAX_SEATS
    HOLE_CARDS = 1
    LAST_STREET = "preflop"

    def _score(self, player: Player) -> tuple:
        return (0, (player.cards[0].rank,))

    @staticmethod
    def _describe(score: tuple) -> str:
        return card_name(score[1][0])

    def _best_cards(self, player: Player) -> list[str]:
        return [card.code for card in player.cards]

    def _my_hand(self, me: Player | None) -> str:
        return ""  # sa carte n'est jamais connue avant la fin

    def _cards_for(self, player: Player, viewer: str) -> list | None:
        if not player.cards:
            return None if player.pid != viewer else []
        front = player.cards[0].code
        if self.phase == "showdown":
            # Fin de la main : chacun découvre sa carte ; celles des autres restent visibles pour qui jouait.
            if player.pid == viewer or (self.result["showdown"] and player.live):
                return [front]
        elif player.pid == viewer:
            return [None]
        me = self.players.get(viewer)
        if me and me.in_hand:
            return [front]
        return None

    def _history_cards(self, record: dict, pid: str, viewer: str, running: bool, shown: set) -> list | None:
        (front,) = record["players"][pid]["cards"]
        if pid in shown or (pid == viewer and not running):
            return [front]
        if pid == viewer:
            return [None]
        if viewer in record["players"]:
            return [front]
        return None

    def visible_cards(self, viewer: str) -> dict:
        """Ce que viewer voit des cartes de chacun, pour les bots : la même règle que l'écran."""
        return {pid: self._cards_for(player, viewer) for pid, player in self.players.items()}
