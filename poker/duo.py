"""Le 2 contre 2 : deux équipes de deux, chacune avec un tapis commun.

Le moteur voit chaque équipe comme un seul joueur de Hold'em à 4 cartes :
les 2 de chaque allié. La main de l'équipe, ce sont les 5 meilleures cartes
parmi ses 4 cartes et les 5 du tableau. La salle (room.py) fait le lien entre
les équipes et les personnes : qui décide, quelles cartes montrer à quelle place.

Règles choisies, faciles à changer :
- les alliés voient les cartes l'un de l'autre ; les adversaires et les
  spectateurs ne voient rien avant l'abattage ;
- un seul allié décide à chaque main pour l'équipe (Room._captain). Entre
  deux humains, la décision passe de l'un à l'autre à chaque main ; un bot
  ne décide que si aucun humain de son équipe n'est là ;
- l'autre allié peut conseiller celui qui décide, et seule leur équipe voit
  le conseil. Un bot allié conseille de lui-même ;
- il faut 4 joueurs pour commencer. Si quelqu'un part en partie libre, son
  allié continue seul avec les 4 cartes de l'équipe.
"""

from .engine import Table

TEAMS = ("team-a", "team-b")  # les deux joueurs du moteur
TEAM_LABELS = {"team-a": "Équipe 1", "team-b": "Équipe 2"}


class DuoTable(Table):
    VARIANT = "duo"
    MAX_SEATS = 2  # une place par équipe
    TEAM_SIZE = 2
    HOLE_CARDS = 4  # les 2 cartes de chaque allié


def team_name(names: list[str], team: str) -> str:
    """« Ana et Léo », ou le nom de l'équipe tant qu'elle est vide."""
    return " et ".join(names) if names else TEAM_LABELS[team]
