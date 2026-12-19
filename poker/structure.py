"""Les blinds qui montent, comme dans les sit and go des sites de poker.

La structure suit celle des sit and go classiques en ligne. À partir du
niveau 7, la grosse blind paie aussi une ante pour toute la table (l'ante de
grosse blind des tournois actuels). Chaque niveau dure le même temps.
"""

import time

# (petite blind, grosse blind, ante de grosse blind)
LEVELS = [
    (10, 20, 0),
    (15, 30, 0),
    (25, 50, 0),
    (50, 100, 0),
    (75, 150, 0),
    (100, 200, 0),
    (100, 200, 200),
    (200, 400, 400),
    (300, 600, 600),
    (400, 800, 800),
    (600, 1200, 1200),
    (800, 1600, 1600),
    (1000, 2000, 2000),
    (1500, 3000, 3000),
    (2000, 4000, 4000),
    (3000, 6000, 6000),
    (4000, 8000, 8000),
    (5000, 10000, 10000),
    (7500, 15000, 15000),
    (10000, 20000, 20000),
    (15000, 30000, 30000),
    (20000, 40000, 40000),
    (30000, 60000, 60000),
    (50000, 100000, 100000),
]

# Minutes par niveau, avec le nom donné par les sites.
SPEEDS = {3: "Hyper", 5: "Turbo", 10: "Normal"}


class BlindClock:
    """Le temps qui fait monter les blinds.

    Il s'arrête quand la partie est en pause : personne ne voit ses blinds
    monter pendant qu'il attend un joueur.
    """

    def __init__(self, level_seconds: float):
        self.level_seconds = level_seconds
        self.elapsed = 0.0
        self.since = None  # heure de départ quand l'horloge tourne

    @property
    def running(self) -> bool:
        return self.since is not None

    def run(self):
        if self.since is None:
            self.since = time.monotonic()

    def stop(self):
        if self.since is not None:
            self.elapsed += time.monotonic() - self.since
            self.since = None

    def seconds(self) -> float:
        running = time.monotonic() - self.since if self.since is not None else 0
        return self.elapsed + running

    def level(self) -> int:
        """Le numéro du niveau actuel, à partir de 0."""
        return min(int(self.seconds() // self.level_seconds), len(LEVELS) - 1)

    def next_in(self) -> float | None:
        """Les secondes avant le niveau suivant, ou None au dernier niveau."""
        if self.level() == len(LEVELS) - 1:
            return None
        return (self.level() + 1) * self.level_seconds - self.seconds()
