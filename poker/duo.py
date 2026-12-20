"""Le jeu en équipes de deux : 2 contre 2, 2v2v2 ou 2v2v2v2, chaque équipe avec un tapis commun.

Le moteur voit chaque équipe comme un seul joueur de Hold'em à 4 cartes :
les 2 de chaque allié. Le tableau n'a que 3 cartes, retournées une par une,
avec un tour de mise avant la première et après chacune. La main de
l'équipe, ce sont les 5 meilleures cartes parmi ses 4 cartes et les 3 du
tableau. La salle (room.py) fait le lien entre les équipes et les personnes :
qui décide, quelles cartes montrer à quelle place.

Règles choisies, faciles à changer :
- de 2 à 4 équipes (réglage « teams » de la salle), donc 4, 6 ou 8 personnes ;
- les alliés voient les cartes l'un de l'autre ; les adversaires et les
  spectateurs ne voient rien avant l'abattage ;
- un seul allié décide à chaque main pour l'équipe (Room._captain). Entre
  deux humains, la décision passe de l'un à l'autre à chaque main ; un bot
  ne décide que si aucun humain de son équipe n'est là ;
- l'autre allié peut conseiller celui qui décide, et seule leur équipe voit
  le conseil. Un bot allié conseille de lui-même ;
- il faut que toutes les équipes soient complètes pour commencer. Si
  quelqu'un part en partie libre, son allié continue seul avec les 4 cartes
  de l'équipe.
"""

from .engine import Table

TEAMS = ("team-a", "team-b", "team-c", "team-d")  # les joueurs du moteur, une place par équipe
TEAM_LABELS = {team: f"Équipe {index + 1}" for index, team in enumerate(TEAMS)}
TEAM_COUNTS = (2, 3, 4)  # 2 contre 2, 2v2v2, 2v2v2v2


class DuoTable(Table):
    VARIANT = "duo"
    MAX_SEATS = len(TEAMS)  # au plus ; chaque salle en ouvre autant que d'équipes
    TEAM_SIZE = 2
    HOLE_CARDS = 4  # les 2 cartes de chaque allié
    DEAL = {"flop": 1, "turn": 1, "river": 1}  # 3 cartes communes, une par une

    def __init__(self, *args, teams: int = 2, **kwargs):
        super().__init__(*args, **kwargs)
        self.MAX_SEATS = teams


def game_label(teams: int) -> str:
    """« 2 contre 2 », « 2v2v2 » ou « 2v2v2v2 »."""
    return "2 contre 2" if teams == 2 else "v".join("2" * teams)


def team_name(names: list[str], team: str) -> str:
    """« Ana et Léo », ou le nom de l'équipe tant qu'elle est vide."""
    return " et ".join(names) if names else TEAM_LABELS[team]
