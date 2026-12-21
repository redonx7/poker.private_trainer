"""Une table privée : joueurs connectés, minuteur, fin de partie et revanche."""

import asyncio
import logging
import random
import secrets
import time
import unicodedata
from datetime import datetime

from . import bots, cosmetics, levels, odds, personas, review
from .blindbluff import BlindBluffTable
from .duo import TEAM_COUNTS, TEAM_LABELS, TEAMS, DuoTable, game_label, team_name
from .engine import PokerError, Table
from .indian import IndianTable
from .structure import LEVELS, BlindClock

# Sans 0/O, 1/I/L pour que le code soit facile à lire et à dicter.
CODE_LETTERS = "ABCDEFGHJKMNPQRSTUVWXYZ23456789"
AWAY_DELAY = 2  # secondes avant de coucher un joueur absent
DISCONNECT_GRACE = 12  # secondes laissées pour se reconnecter pendant son tour
HOST_GRACE = 30  # secondes avant de confier la table à un autre joueur
MAX_TIMEOUTS = 2  # tours manqués de suite avant d'être noté absent
# Temps laissé à l'interface pour distribuer les cartes une par une.
DEAL_TIME_PER_CARD = 0.14  # secondes par carte de joueur
DEAL_TIME_STREET = 1.4  # secondes pour le flop, le turn ou la river
BOT_THINK = (0.6, 1.6)  # secondes de réflexion d'un bot, au hasard
RUNOUT_TIME_PER_CARD = 0.9  # secondes par carte du tableau après un tapis
# Réserve de temps, comme sur les sites : elle sert quand le temps normal est fini.
TIME_BANK = 30  # secondes au départ
TIME_BANK_REFILL = 5  # secondes ajoutées toutes les 10 mains
TIME_BANK_MAX = 60
MAX_SPECTATORS = 20
# Les réactions possibles : une liste fermée, donc rien à modérer.
EMOTES = (
    "clap", "laugh", "wow", "ouch", "fire", "think", "cool", "luck",
    "money", "cry", "angry", "sleep", "poker", "pray", "skull", "eyes",
    "muscle", "party", "clown", "salute",
)
EMOTE_GAP = 3  # secondes entre deux réactions d'un même joueur
# 2 contre 2 : les conseils possibles pour l'allié qui décide.
ADVICE = ("fold", "check", "call", "raise")
ADVICE_GAP = 2  # secondes entre deux conseils d'un même allié
# Les adversaires de l'entraîneur commentent les gros coups, pas tous.
BIG_POT = 15  # grosses blinds gagnées ou perdues dans une main
LINE_CHANCE = 0.6

GAMES = {"holdem": Table, "blind_bluff": BlindBluffTable, "duo": DuoTable, "indian": IndianTable}

# Les réglages que l'hôte peut choisir. La première valeur est celle par défaut.
SETTINGS = {
    "game": tuple(GAMES),  # Texas Hold'em, Blind Bluff, jeu en équipes ou poker indien
    "mode": ("free", "sng"),  # partie libre ou sit and go
    "stack": (1000, 1500, 2000, 5000),  # jetons de départ
    "turn_time": (30, 20, 60),  # secondes par tour
    "rising": (False, True),  # blinds qui montent en partie libre
    "level_time": (5, 3, 10),  # minutes par niveau de blinds
    "teams": TEAM_COUNTS,  # jeu en équipes : 2 contre 2, 2v2v2 ou 2v2v2v2
}


def new_code() -> str:
    return "".join(secrets.choice(CODE_LETTERS) for _ in range(6))


def clean_name(name) -> str:
    """Un pseudo lisible : sans caractère invisible ni accents empilés."""
    kept = []
    for char in unicodedata.normalize("NFC", str(name)):
        kind = unicodedata.category(char)
        if kind[0] == "C":
            continue  # contrôle, format (dont l'inversion du sens d'écriture), non attribué
        if kind == "Mn" and kept and unicodedata.category(kept[-1]) == "Mn":
            continue  # un seul signe ajouté par lettre
        kept.append(char)
    return " ".join("".join(kept).split())[:14]


def review_numbers(report: dict | None) -> dict:
    """Ce que le bilan d'une partie garde de sa review : la précision et ses décisions importantes."""
    if not report:
        return {"accuracy": None}
    counts = report["counts"]
    return {
        "accuracy": report["accuracy"],
        "important": report["important"],
        "well_played": sum(counts[rating] for rating in review.IMPORTANT_GOOD),
        "brilliant": counts["brilliant"],
    }


def capacity(settings: dict) -> int:
    """Le nombre de personnes qui peuvent s'asseoir pour ce jeu."""
    table = GAMES[settings["game"]]
    seats = settings["teams"] if table is DuoTable else table.MAX_SEATS
    return seats * table.TEAM_SIZE


def check_settings(changes: dict, current: dict | None = None) -> dict:
    """Ajoute les réglages demandés aux réglages actuels, s'ils sont permis."""
    settings = dict(current or {key: values[0] for key, values in SETTINGS.items()})
    for key, value in changes.items():
        allowed = SETTINGS.get(key)
        if allowed is None or type(value) is not type(allowed[0]) or value not in allowed:
            raise PokerError("Ce réglage n'existe pas.")
        settings[key] = value
    return settings


class Member:
    """Le lien entre une personne (son téléphone) et son joueur."""

    def __init__(self, pid: str, name: str, bot: bool = False, spectator: bool = False):
        self.pid = pid
        self.name = name
        self.bot = bot  # joué par le serveur, sans téléphone
        self.spectator = spectator  # regarde la table sans y être assis
        self.token = secrets.token_urlsafe(24)  # secret, sert à se reconnecter
        self.socket = None
        self.away = False
        self.timeouts = 0
        self.bank = TIME_BANK  # réserve de temps, en secondes
        self.last_emote = -EMOTE_GAP
        self.last_advice = -ADVICE_GAP
        self.since = -1  # 2 contre 2 : la main en cours à son arrivée (-1 : arrivé entre deux mains)
        self.account: int | None = None  # le compte connecté, s'il y en a un
        self.title: str | None = None  # son surnom, s'il en porte un
        self.level: str | None = None  # son niveau, avec un compte
        self.avatar: str | None = None  # son avatar dessiné (voir poker/cosmetics.py)
        self.persona: str | None = None  # un adversaire de l'entraîneur (voir poker/personas.py)
        self.photo: str | None = None  # l'adresse de sa photo de profil, avec un compte
        self.frame = 0  # le cadre de son avatar, vu de tous (voir poker/cosmetics.py)
        self.rewards: tuple[int, frozenset] = (0, frozenset())  # niveau et surnoms gagnés, avec un compte

    @property
    def present(self) -> bool:
        return self.bot or (self.socket is not None and not self.away)

    @property
    def human_here(self) -> bool:
        return not self.bot and self.socket is not None and not self.away


class Room:
    # Un joueur déconnecté qui laisse passer son tour est noté absent (les tournois le font) :
    # ses tours suivants ne font plus attendre la table.
    OFFLINE_AWAY = False

    def __init__(self, code: str, settings: dict | None = None, speed: float = 1, challenge: str | None = None):
        self.code = code
        self.speed = speed  # les tests accélèrent les délais
        # Un défi de l'entraîneur : un tête-à-tête contre ce personnage (sa clé dans poker/personas.py).
        self.challenge = challenge
        self.settings = check_settings(settings or {})
        # 2 contre 2 : équipe -> pids de ses membres, dans l'ordre des places
        self.teams: dict[str, list[str]] = {team: [] for team in self.team_keys}
        self.table = self._new_table()
        self.clock = self._new_clock()
        self.places = {}  # sit and go : pid -> place et bilan des joueurs éliminés
        self.entrants = 0  # sit and go : joueurs (ou équipes) au départ
        self.members: dict[str, Member] = {}
        self.spectators: dict[str, Member] = {}  # ils voient seulement ce qui est public
        self.host: str | None = None
        self.state = "lobby"  # lobby, playing, ended
        self.ending = False  # la partie s'arrête après la main en cours
        self.summary = None
        self.next_date = None  # {"when": ..., "votes": {pid: bool}}
        self.empty_since = time.monotonic()
        self._timer: asyncio.Task | None = None
        self._timer_key = None
        self._deadline = 0.0
        self._host_timer: asyncio.Task | None = None
        self._bank = None  # (turn_id, début) quand le joueur puise dans sa réserve
        self.reviews: dict[str, dict] = {}  # pid -> review de la partie terminée
        self._review_task: asyncio.Task | None = None
        self._advice_task: asyncio.Task | None = None  # le conseil d'un bot allié
        self._advice_key = None
        self._odds_task: asyncio.Task | None = None  # les chances d'un tapis, en calcul
        self._odds_for = None  # le résultat de main dont les chances sont calculées
        self._lines_for = None  # la dernière main commentée par les personnages
        self._chatter: set[asyncio.Task] = set()  # leurs répliques à venir
        # Le bilan de chaque compte, donné au serveur à la fin de la partie (voir server.py).
        self.on_result = None  # fonction (compte, bilan)
        self._results = None
        self.closed = False

    # ---------- Réglages ----------

    @property
    def sng(self) -> bool:
        return self.settings["mode"] == "sng"

    @property
    def rising(self) -> bool:
        """Les blinds montent toujours en sit and go, et en option en partie libre."""
        return self.sng or self.settings["rising"]

    @property
    def turn_time(self) -> int:
        return self.settings["turn_time"]

    @property
    def duo(self) -> bool:
        return self.settings["game"] == "duo"

    @property
    def team_keys(self) -> tuple[str, ...]:
        """Les équipes de la partie, dans l'ordre : aucune hors du jeu en équipes."""
        return TEAMS[:self.settings["teams"]] if self.duo else ()

    @property
    def max_players(self) -> int:
        return 2 if self.challenge else capacity(self.settings)

    def _new_table(self) -> Table:
        if not self.duo:
            return GAMES[self.settings["game"]](start_stack=self.settings["stack"])
        table = DuoTable(start_stack=self.settings["stack"], teams=self.settings["teams"])
        for team in self.team_keys:
            table.add_player(team, TEAM_LABELS[team])
        return table

    def _reseat(self):
        """Assied les membres à une table neuve, en gardant les équipes quand c'est possible."""
        if not self.duo:
            self.teams = {}
            for pid, member in self.members.items():
                self.table.add_player(pid, member.name)
            return
        old = self.teams
        self.teams = {team: [pid for pid in old.get(team, []) if pid in self.members][:DuoTable.TEAM_SIZE]
                      for team in self.team_keys}
        for member in self.members.values():
            member.since = -1  # nouvelle table : les numéros de main repartent de zéro
        for pid in self.members:
            if self._team_of(pid) is None:
                self.teams[self._free_team()].append(pid)
        for team in self.team_keys:
            self._name_team(team)

    def _new_clock(self) -> BlindClock:
        return BlindClock(self.settings["level_time"] * 60 * self.speed)

    def _change_settings(self, changes: dict):
        if self.state == "playing":
            raise PokerError("Les réglages se changent avant la partie.")
        settings = check_settings(changes, self.settings)
        if self.challenge and settings["game"] != "holdem":
            raise PokerError("Un défi se joue au Texas Hold'em.")
        seats = capacity(settings)
        if len(self.members) > seats:
            raise PokerError(f"Ce jeu se joue à {seats} au plus : retire des joueurs d'abord.")
        new_game = settings["game"] != self.settings["game"] or (
            settings["game"] == "duo" and settings["teams"] != self.settings["teams"])
        if new_game and self.state != "lobby":
            raise PokerError("Le jeu se choisit dans le salon.")  # la table et les équipes en dépendent
        self.settings = settings
        if self.state == "lobby":
            if new_game:
                self.table = self._new_table()
                self._reseat()
            stack = self.settings["stack"]
            self.table.start_stack = stack
            for player in self.table.players.values():
                player.stack = player.received = stack

    def _fresh_stack(self) -> int:
        """Un tapis neuf : autant de grosses blinds qu'au départ de la partie."""
        if not self.rising:
            return self.settings["stack"]
        big = LEVELS[self.clock.level()][1]
        return self.settings["stack"] * big // LEVELS[0][1]

    # ---------- Équipes du 2 contre 2 ----------

    def _team_of(self, pid: str) -> str | None:
        return next((team for team, pids in self.teams.items() if pid in pids), None)

    def _free_team(self) -> str:
        """L'équipe qui a le moins de membres, la première en cas d'égalité."""
        return min(self.team_keys, key=lambda team: len(self.teams[team]))

    def _name_team(self, team: str):
        player = self.table.players.get(team)
        if player:
            player.name = team_name([self.members[pid].name for pid in self.teams[team]], team)

    def _player_pid(self, member: Member) -> str | None:
        """Le joueur du moteur derrière ce membre : lui-même, ou son équipe."""
        return self._team_of(member.pid) if self.duo else member.pid

    def _members_of(self, player_pid: str) -> list[Member]:
        """Les personnes derrière un joueur du moteur : une seule, ou une équipe."""
        if self.duo:
            return [self.members[pid] for pid in self.teams.get(player_pid, [])]
        member = self.members.get(player_pid)
        return [member] if member else []

    def _captain(self, team: str) -> Member | None:
        """L'allié qui décide pour l'équipe pendant cette main.

        Entre deux humains présents, la décision passe de l'un à l'autre à
        chaque main. Un bot ne décide que si aucun humain de son équipe n'est là.
        Arrivé pendant la main, on attend la suivante pour décider.
        """
        running = self.table.hand_running
        people = [m for m in self._members_of(team) if not (running and m.since == self.table.hand_no)]
        pool = [m for m in people if m.human_here] or [m for m in people if m.bot] or people
        return pool[self.table.hand_no % len(pool)] if pool else None

    def _turn_member(self) -> Member | None:
        """Celui qui doit jouer maintenant."""
        turn = self.table.turn if self.table.hand_running else None
        if turn is None:
            return None
        return self._captain(turn) if self.duo else self.members.get(turn)

    def _acting(self, member: Member) -> str:
        """Le joueur du moteur pour qui ce membre joue. En 2 contre 2, seul le capitaine joue."""
        if not self.duo:
            return member.pid
        team = self._team_of(member.pid)
        if self.table.turn == team and self._captain(team) is not member:
            raise PokerError("C'est ton allié qui décide pour l'équipe cette main.")
        return team

    def _switch_team(self, member: Member):
        """Passe dans l'équipe suivante qui a de la place, sinon à la place d'un bot."""
        if not self.duo or self.state != "lobby":
            raise PokerError("Les équipes se choisissent dans le salon du jeu en équipes.")
        mine = self._team_of(member.pid)
        keys = self.team_keys
        start = keys.index(mine)
        after = [keys[(start + step) % len(keys)] for step in range(1, len(keys))]
        other = next((team for team in after if len(self.teams[team]) < DuoTable.TEAM_SIZE), None)
        if other is None:
            other, bot = next(((team, pid) for team in after for pid in self.teams[team] if self.members[pid].bot),
                              (None, None))
            if other is None:
                raise PokerError("Les autres équipes sont complètes.")
            self.teams[other].remove(bot)
            self.teams[mine].append(bot)
        self.teams[mine].remove(member.pid)
        self.teams[other].append(member.pid)
        self._name_team(mine)
        self._name_team(other)

    def _advice_options(self, team: str) -> list[str]:
        """Les conseils qui ont un sens pour l'équipe dont c'est le tour."""
        legal = self.table.legal_actions(team)
        if not legal:
            return []
        options = ["check"] if legal["check"] else ["fold", "call"]
        return options + (["raise"] if "raise" in legal else [])

    async def _advise(self, member: Member, advice):
        team = self._team_of(member.pid) if self.duo else None
        if team is None or self.state != "playing" or self.table.turn != team:
            raise PokerError("Tu peux conseiller ton allié quand c'est le tour de ton équipe.")
        if self._captain(team) is member:
            raise PokerError("C'est toi qui décides cette main.")
        if advice not in self._advice_options(team):
            raise PokerError("Ce conseil n'existe pas.")
        now = time.monotonic()
        if now - member.last_advice < ADVICE_GAP * self.speed:
            raise PokerError("Un conseil à la fois.")
        member.last_advice = now
        await self._send_advice(member, team, advice)

    async def _send_advice(self, member: Member, team: str, advice: str, amount: int = 0):
        """Le conseil part seulement vers l'équipe : les adversaires ne le voient pas."""
        event = {"type": "advice", "pid": member.pid, "advice": advice, "amount": amount, "turn_id": self.turn_id}
        await asyncio.gather(*(self.send(m, event) for m in self._members_of(team) if m.socket))

    def _schedule_advice(self):
        """Quand un humain décide et que son allié est un bot, le bot donne son avis."""
        if not self.duo or self.state != "playing" or not self.table.hand_running:
            return
        team = self.table.turn
        captain = self._captain(team)
        helper = next((m for m in self._members_of(team) if m.bot and m is not captain), None)
        if captain is None or captain.bot or helper is None or self._advice_key == self.turn_id:
            return
        self._advice_key = self.turn_id
        delay = (random.uniform(*BOT_THINK) + self._deal_time()) * self.speed
        self._advice_task = asyncio.create_task(self._bot_advice(helper, team, self.turn_id, delay))

    async def _bot_advice(self, helper: Member, team: str, key: str, delay: float):
        await asyncio.sleep(delay)
        if self.turn_id != key or self.table.turn != team or not self.table.hand_running:
            return
        try:
            action, amount = bots.choose(self.table, team, name=helper.name)
            await self._send_advice(helper, team, action, amount)
        except Exception:
            logging.exception("Le bot allié de la table %s n'a pas su conseiller", self.code)

    # ---------- Arrivées et départs ----------

    def join(self, name: str, bot: bool = False) -> Member:
        """Assied un nouveau joueur, ou le fait regarder si aucune place n'est libre."""
        name = clean_name(name)
        if not name:
            raise PokerError("Choisis un pseudo.")
        taken = {m.name.lower() for m in (*self.members.values(), *self.spectators.values())}
        base, number = name[:12], 2
        while name.lower() in taken:
            name = f"{base} {number}"
            number += 1
        member = Member(secrets.token_hex(4), name, bot)
        if bot:
            member.avatar = cosmetics.bot_character(name)  # un personnage assis à la table
        if self._seats_closed():
            if bot:
                raise PokerError("Pas de place libre à la table.")
            self._watch(member)
        else:
            self._seat(member)
        return member

    def _seats_closed(self) -> bool:
        """Plus de place : table pleine, ou sit and go déjà lancé."""
        full = len(self.members) >= self.max_players or len(self.table.players) >= self.max_players
        return full or (self.sng and self.state == "playing")

    def _seat(self, member: Member):
        if self.duo:
            # Une équipe garde son tapis : le nouveau venu le partage.
            team = self._free_team()
            self.members[member.pid] = member
            self.teams[team].append(member.pid)
            member.since = self.table.hand_no if self.table.hand_running else -1
            self._name_team(team)
        else:
            player = self.table.add_player(member.pid, member.name)
            if self.state == "playing" and self.rising:
                player.stack = player.received = self._fresh_stack()
            self.members[member.pid] = member
        member.spectator = False
        if self.host is None and not member.bot:
            self.host = member.pid

    def _watch(self, member: Member):
        if len(self.spectators) >= MAX_SPECTATORS:
            # On fait de la place en oubliant les spectateurs partis.
            for pid in [pid for pid, s in self.spectators.items() if s.socket is None]:
                del self.spectators[pid]
        if len(self.spectators) >= MAX_SPECTATORS:
            raise PokerError("La table est complète, même pour regarder.")
        member.spectator = True
        self.spectators[member.pid] = member

    def sit(self, member: Member):
        """Un spectateur prend une place libre."""
        if not member.spectator:
            raise PokerError("Tu es déjà assis.")
        if self._seats_closed():
            raise PokerError("Pas de place libre pour l'instant.")
        self._seat(member)
        del self.spectators[member.pid]

    def has(self, member: Member) -> bool:
        return member.pid in self.members or member.pid in self.spectators

    def _sockets(self) -> list[Member]:
        """Tous ceux qui ont l'app ouverte : joueurs et spectateurs."""
        everyone = (*self.members.values(), *self.spectators.values())
        return [m for m in everyone if m.socket]

    def add_bot(self, persona: str | None = None) -> Member:
        """Un bot du serveur, ou un des adversaires de l'entraîneur si persona est donné."""
        if persona is not None:
            character = personas.BY_KEY.get(persona) if isinstance(persona, str) else None
            if character is None:
                raise PokerError("Cet adversaire n'existe pas.")
            if any(m.name.lower() == character.name.lower() for m in (*self.members.values(), *self.spectators.values())):
                raise PokerError(f"{character.name} est déjà là.")
            member = self.join(character.name, bot=True)
            member.persona, member.avatar = character.key, character.avatar
            return member
        taken = {m.name for m in self.members.values()}
        free = [name for name in bots.BOT_NAMES if name not in taken]
        return self.join(free[0] if free else "Bot", bot=True)

    def remove_bot(self, pid) -> None:
        member = self.members.get(pid) if isinstance(pid, str) else None
        if member is None and pid is None:
            # Sans précision, on retire le dernier bot arrivé.
            member = next((m for m in reversed(self.members.values()) if m.bot), None)
        if member is None or not member.bot:
            raise PokerError("Ce bot n'existe pas.")
        self.leave(member)

    def find_by_token(self, token) -> Member | None:
        if not isinstance(token, str) or not token.isascii():
            return None
        for member in (*self.members.values(), *self.spectators.values()):
            if not member.bot and secrets.compare_digest(member.token, token):
                return member
        return None

    async def connect(self, member: Member, socket):
        old, member.socket = member.socket, socket
        member.away = False
        member.timeouts = 0
        self.empty_since = None
        if old is not None:
            try:
                await old.close(4001)  # la table est ouverte ailleurs
            except Exception:
                pass
        await self.update()

    async def disconnect(self, member: Member, socket):
        if member.socket is not socket:
            return  # une connexion plus récente a pris la place
        member.socket = None
        if not self._sockets():
            self.empty_since = time.monotonic()
        if member.pid == self.host:
            if self._host_timer:
                self._host_timer.cancel()
            self._host_timer = asyncio.create_task(self._replace_absent_host(member.pid))
        await self.update()

    async def _replace_absent_host(self, pid: str):
        await asyncio.sleep(HOST_GRACE * self.speed)
        member = self.members.get(pid)
        if self.host == pid and (member is None or member.socket is None):
            self._choose_host()
            await self.update()

    def _choose_host(self):
        connected = [pid for pid, m in self.members.items() if m.socket]
        if connected:
            self.host = connected[0]
        elif self.host not in self.members:
            humans = [pid for pid, m in self.members.items() if not m.bot]
            self.host = humans[0] if humans else None

    def leave(self, member: Member):
        if member.spectator:
            self.spectators.pop(member.pid, None)
            if not self._sockets():
                self.empty_since = time.monotonic()
            return
        pid = self._player_pid(member)
        last = len(self._members_of(pid)) == 1  # le dernier de son équipe (toujours, hors 2 contre 2)
        abandon = self.sng and self.state == "playing" and last
        if abandon and pid not in self.places:
            # Quitter un sit and go, c'est abandonner : on prend la place actuelle.
            player = self.table.players[pid]
            if player.stack > 0 or (self.table.hand_running and player.live):
                others = [p for p in self._alive() if p.pid != pid]
                self._place(player, len(others) + 1)
        if self.state == "playing":
            # Parti avant la fin (éliminé, abandon ou simple départ) : son bilan compte quand même.
            result = self._result_of(member)
            if result:
                self._give_result(result[0], {**result[1], "accuracy": None})
        del self.members[member.pid]
        if not self.duo:
            self.table.remove_player(member.pid)
        else:
            # Hors sit and go, l'équipe vide garde sa place et son tapis pour un nouveau venu.
            self.teams[pid].remove(member.pid)
            self._name_team(pid)
            if abandon:
                self.table.remove_player(pid)
        if self.next_date:
            self.next_date["votes"].pop(member.pid, None)
        if self.host == member.pid:
            self._choose_host()
        if not self._sockets():
            self.empty_since = time.monotonic()

    # ---------- Messages des joueurs ----------

    async def handle(self, member: Member, message: dict):
        kind = message.get("type")
        if member.spectator:
            if kind != "sit":
                raise PokerError("Tu regardes la partie : assieds-toi pour jouer.")
            self.sit(member)
            await self.update()
            return
        if kind == "emote":
            await self._emote(member, message.get("emote"))
            return
        if kind == "review_details":
            await self._send_review_details(member)
            return
        if kind == "advice":
            await self._advise(member, message.get("advice"))
            return
        if kind == "action":
            self._check_turn(message)
            self.table.act(self._acting(member), message.get("action"), message.get("amount", 0))
            self._use_bank(member)
            member.timeouts = 0
            member.away = False
        elif kind == "start":
            self._host_only(member)
            if self.state != "lobby":
                raise PokerError("La partie a déjà commencé.")
            self._start_playing()
        elif kind == "settings":
            self._host_only(member)
            self._change_settings({k: v for k, v in message.items() if k != "type"})
        elif kind == "add_bot":
            self._host_only(member)
            if self.state == "ended":
                raise PokerError("La partie est finie.")
            self.add_bot(message.get("persona"))
        elif kind == "remove_bot":
            self._host_only(member)
            self.remove_bot(message.get("pid"))
        elif kind == "team":
            self._switch_team(member)
        elif kind == "recharge":
            if self.state != "playing":
                raise PokerError("La partie n'est pas en cours.")
            if self.sng:
                raise PokerError("Pas de recharge en sit and go.")
            self.table.recharge(self._player_pid(member), self._fresh_stack())
        elif kind == "back":
            member.away = False
            member.timeouts = 0
        elif kind == "frame":
            # Sans compte, le cadre change depuis la table ; un compte passe par le serveur web.
            if member.account is not None:
                raise PokerError("Ton cadre se change depuis ton compte.")
            member.frame = cosmetics.guest_frame(message.get("frame"))
        elif kind == "end":
            self._host_only(member)
            if self.state != "playing":
                raise PokerError("La partie n'est pas en cours.")
            self.ending = True
            if not self.table.hand_running:
                self._end()
        elif kind == "rematch":
            self._host_only(member)
            if self.state != "ended":
                raise PokerError("La partie n'est pas finie.")
            self._rematch()
        elif kind == "date":
            self._host_only(member)
            self._set_date(member, message.get("when"))
        elif kind == "vote":
            if not self.next_date:
                raise PokerError("Aucune date n'est proposée.")
            self.next_date["votes"][member.pid] = message.get("yes") is True
        else:
            raise PokerError("Message inconnu.")
        await self.update()

    def _review_summary(self, pid: str) -> dict | None:
        """La review sans le détail des mains : elle part avec chaque état de la table."""
        mine = self.reviews.get(pid) if self.state == "ended" else None
        if not mine:
            return None
        summary = {key: value for key, value in mine.items() if key not in ("details", "hands")}
        summary["detail_count"] = len(mine["details"])
        return summary

    async def _send_review_details(self, member: Member):
        """Le détail main par main, envoyé seulement quand le joueur l'ouvre."""
        mine = self.reviews.get(member.pid) if self.state == "ended" else None
        if not mine:
            raise PokerError("Pas de review pour cette partie.")
        await self.send(member, {"type": "review_details", "details": mine["details"], "hands": mine["hands"]})

    async def _emote(self, member: Member, emote):
        special = isinstance(emote, str) and emote in cosmetics.SPECIAL_EMOTES
        if not special and emote not in EMOTES:
            raise PokerError("Cette réaction n'existe pas.")
        if special and emote not in cosmetics.special_emotes(*member.rewards):
            raise PokerError(f"Réaction à gagner : il faut le {cosmetics.requirement(cosmetics.SPECIAL_EMOTES[emote])}.")
        now = time.monotonic()
        if now - member.last_emote < EMOTE_GAP * self.speed:
            raise PokerError("Une réaction toutes les 3 secondes, pas plus.")
        member.last_emote = now
        event = {"type": "emote", "pid": member.pid, "emote": emote, "special": special}
        await asyncio.gather(*(self.send(m, event) for m in self._sockets()))

    def _host_only(self, member: Member):
        if member.pid != self.host:
            raise PokerError("Seul l'hôte peut faire ça.")

    def _check_turn(self, message: dict):
        """Refuse un clic en retard, prévu pour un tour déjà passé."""
        if self.state != "playing" or message.get("turn_id") != self.turn_id:
            raise PokerError("Trop tard, ce tour est passé.")

    @property
    def turn_id(self) -> str:
        records = self.table.records
        actions = len(records[-1]["actions"]) if records else 0
        return f"{self.table.hand_no}-{actions}"

    # ---------- Déroulement ----------

    def _present_with_chips(self) -> int:
        # Les bots ne jouent pas entre eux : il faut au moins un humain présent.
        if not any(m.human_here for m in self.members.values()):
            return 0
        return sum(
            1
            for pid, player in self.table.players.items()
            if player.stack > 0 and any(m.present for m in self._members_of(pid))
        )

    def _start_playing(self):
        if self.duo and len(self.members) < self.max_players:
            raise PokerError(f"Il faut {self.max_players} joueurs pour le {game_label(self.settings['teams'])} : ajoute des bots.")
        if self._present_with_chips() < 2:
            raise PokerError("Il faut au moins 2 joueurs connectés.")
        self.state = "playing"
        self.ending = False
        self.places = {}
        self.entrants = len(self.table.players)
        self.clock = self._new_clock()
        self.clock.run()
        self._start_hand()
        for member in self.members.values():
            persona = personas.BY_KEY.get(member.persona) if member.bot else None
            if persona:
                self._say_later(member, random.choice(persona.lines["hello"]), 0.6)

    def _start_hand(self):
        if self.rising:
            self.table.set_blinds(*LEVELS[self.clock.level()])
        self.table.start_hand()
        self._bank = None
        if self.table.hand_no % 10 == 0:
            for member in self.members.values():
                member.bank = min(TIME_BANK_MAX, member.bank + TIME_BANK_REFILL)

    def _use_bank(self, member: Member):
        """Retire de la réserve le temps pris après la fin du temps normal."""
        if self._bank and self._bank[2] == member.pid:
            member.bank = max(0, member.bank - (time.monotonic() - self._bank[1]) / self.speed)
            self._bank = None

    def _end(self):
        self.state = "ended"
        self.ending = False
        self.clock.stop()
        self.summary = self.table.summary()
        self.summary["mode"] = self.settings["mode"]
        if self.sng:
            self.summary["ranking"] = self._standings()
        self.summary["quote"] = self._last_word()
        self._results = self._game_results()
        self._start_reviews()

    def _last_word(self) -> dict | None:
        """Défi de l'entraîneur : le mot du personnage à la fin, selon qu'il a gagné ou perdu."""
        member = next((m for m in self.members.values() if m.bot and m.persona), None)
        if member is None or not self.challenge:
            return None
        persona = personas.BY_KEY[member.persona]
        player = self.table.players.get(member.pid)
        won = bool(player and player.stack > 0 and all(
            other.stack == 0 for pid, other in self.table.players.items() if pid != member.pid))
        lost = player is None or player.stack == 0
        if not (won or lost):
            return None  # partie arrêtée avant la fin
        return {"pid": member.pid, "name": persona.name, "avatar": persona.avatar, "won": won,
                "text": random.choice(persona.lines["victory" if won else "defeat"])}

    def _game_results(self) -> dict:
        """Le bilan de la partie pour chaque membre qui a un compte : pid -> (compte, bilan)."""
        results = {pid: self._result_of(member) for pid, member in self.members.items()}
        return {pid: result for pid, result in results.items() if result}

    def _result_of(self, member: Member):
        """Le bilan d'un membre qui a un compte, à cet instant : (compte, bilan), ou None."""
        player_pid = self._player_pid(member)
        player = self.table.players.get(player_pid)
        if member.account is None or player is None:
            return None
        hands = sum(1 for record in self.table.records if player_pid in record["players"])
        if not hands:
            return None  # rien joué, rien à garder
        place = self.places.get(player_pid)
        return member.account, {
            "game": self.settings["game"],
            "mode": self.settings["mode"],
            "hands": hands,
            "net": player.stack - player.received,
            "place": place["place"] if place else None,
            # Les places en jeu : les joueurs, ou les équipes en 2 contre 2.
            "players": self.entrants if self.sng else len(self.table.players),
            # Pour les surnoms : éliminations, plus petit tapis, 7-2 gagnant.
            "knockouts": player.knockouts,
            **levels.game_facts(self.table.records, player_pid),
            "opponent": self.challenge,  # défi de l'entraîneur : le personnage affronté
        }

    def _report(self):
        """Donne les bilans au serveur, avec la précision de la review quand elle existe. Une seule fois."""
        results, self._results = self._results, None
        if not results:
            return
        for pid, (account, result) in results.items():
            self._give_result(account, {**result, **review_numbers(self.reviews.get(pid))})

    def _give_result(self, account: int, result: dict):
        if self.on_result is None:
            return
        try:
            self.on_result(account, result)
        except Exception:
            logging.exception("Le bilan d'un compte de la table %s n'a pas été gardé", self.code)

    # ---------- Review ----------

    def _start_reviews(self):
        """Prépare la review de chaque humain, hors de la boucle principale."""
        records = list(self.table.records)
        heroes = [pid for pid, m in self.members.items() if not m.bot]
        self.reviews = {}
        if self._review_task:
            self._review_task.cancel()
            self._review_task = None
        if self.settings["game"] != "holdem":
            self._report()
            return  # la review ne note que le Texas Hold'em
        try:
            loop = asyncio.get_running_loop()
        except RuntimeError:
            self.reviews = review.review_players(records, heroes)
            self._report()
            return
        self._review_task = loop.create_task(self._compute_reviews(records, heroes))

    async def _compute_reviews(self, records, heroes):
        try:
            reviews = await asyncio.to_thread(review.review_players, records, heroes)
        except Exception:
            logging.exception("La review de la table %s a échoué", self.code)
            reviews = {}
        if self.state == "ended":
            self.reviews = reviews
            self._review_task = None
            self._report()
            await self.update()

    # ---------- Répliques des personnages ----------

    def _persona_lines(self):
        """Après un gros coup, un adversaire de l'entraîneur réagit parfois, comme à une vraie table."""
        table, result = self.table, self.table.result
        if self.duo or not result or self._lines_for is result or not table.records:
            return
        self._lines_for = result
        record = table.records[-1]
        # La réplique attend que le résultat s'affiche : après le tableau, s'il sort lentement.
        delay = 0.6
        if result["showdown"]:
            runout_from = result.get("runout_from")
            delay = 1.4 + (1.1 + (table.board_size() - runout_from) * RUNOUT_TIME_PER_CARD if runout_from is not None else 0)
        for pid, member in self.members.items():
            persona = personas.BY_KEY.get(member.persona) if member.bot else None
            if persona is None or pid not in record["players"] or pid not in table.players:
                continue
            change = table.players[pid].stack - record["players"][pid]["stack"]
            if abs(change) < BIG_POT * table.big_blind or random.random() > LINE_CHANCE:
                continue
            self._say_later(member, random.choice(persona.lines["win_big" if change > 0 else "lose_big"]), delay)
            emote = persona.emotes.get("win" if change > 0 else "lose")
            if emote:
                self._say_later(member, emote, delay + EMOTE_GAP, kind="emote")

    def _say_later(self, member: Member, text: str, delay: float, kind: str = "say"):
        """Une réplique dans la bulle du personnage, ou une réaction, un peu plus tard."""
        try:
            asyncio.get_running_loop()
        except RuntimeError:
            return  # hors de la boucle (certains tests) : rien à dire

        async def say():
            await asyncio.sleep(delay * self.speed)
            if not self.closed and member.pid in self.members:
                if kind == "emote":
                    event = {"type": "emote", "pid": member.pid, "emote": text,
                             "special": text in cosmetics.SPECIAL_EMOTES}
                else:
                    event = {"type": "say", "pid": member.pid, "text": text}
                await asyncio.gather(*(self.send(m, event) for m in self._sockets()))

        task = asyncio.create_task(say())
        self._chatter.add(task)
        task.add_done_callback(self._chatter.discard)

    # ---------- Chances pendant un tapis ----------

    def _start_odds(self):
        """Après un tapis, calcule à côté les chances de chaque main, carte après carte.

        Le résultat de la main part tout de suite ; les chances suivent dès
        qu'elles sont prêtes, avant que le reste du tableau ne finisse de sortir.
        """
        table = self.table
        result = table.result
        if table.phase != "showdown" or not result or result.get("runout_from") is None:
            return
        if self._odds_for is result or not self._sockets():
            return
        self._odds_for = result
        hands = {p.pid: list(p.cards) for p in table.players.values() if p.live}
        self._odds_task = asyncio.create_task(self._compute_odds(result, hands, list(table.board)))

    async def _compute_odds(self, result: dict, hands: dict, board: list):
        try:
            found = await asyncio.to_thread(odds.runout, hands, board, result["runout_from"])
        except Exception:
            logging.exception("Les chances du tapis de la table %s n'ont pas pu être calculées", self.code)
            return
        if self.closed or self.table.result is not result:
            return  # la main suivante a déjà commencé
        result["odds"] = found
        await self.update()

    @property
    def reviewing(self) -> bool:
        return self._review_task is not None and not self._review_task.done()

    def _rematch(self):
        if self._connected() < 2:
            raise PokerError("Il faut au moins 2 joueurs connectés.")
        self._report()  # la review n'a pas eu le temps de finir : le bilan part sans elle
        self.table = self._new_table()
        # Les absents perdent leur place, sinon ils paieraient des blinds.
        for pid in [pid for pid, m in self.members.items() if m.socket is None and not m.bot]:
            del self.members[pid]
        self._reseat()
        for member in self.members.values():
            member.away = False
            member.timeouts = 0
            member.bank = TIME_BANK
        while self.duo and len(self.members) < self.max_players:
            self.add_bot()  # 2 contre 2 : un bot remplace celui qui est parti
        self.summary = None
        self.next_date = None
        self._timer_key = None
        self.reviews = {}
        if self._review_task:
            self._review_task.cancel()
            self._review_task = None
        self._start_playing()

    def _connected(self) -> int:
        return sum(1 for m in self.members.values() if m.socket or m.bot)

    def _set_date(self, member: Member, when):
        try:
            date = datetime.strptime(str(when), "%Y-%m-%dT%H:%M")
        except ValueError:
            raise PokerError("Cette date n'est pas valide.") from None
        self.next_date = {
            "when": date.strftime("%Y-%m-%dT%H:%M"),
            "votes": {member.pid: True},
        }

    # ---------- Sit and go ----------

    def _alive(self) -> list:
        """Les joueurs encore en course dans le sit and go."""
        return [
            p for p in self.table.players.values() if p.stack > 0 and p.pid not in self.places
        ]

    def _place(self, player, place: int):
        self.places[player.pid] = {
            "name": player.name,
            "place": place,
            "wins": player.wins,
            "knockouts": player.knockouts,
        }

    def _eliminate(self):
        """Donne leur place aux joueurs qui viennent de perdre tous leurs jetons."""
        busted = [
            p for p in self.table.players.values() if p.stack == 0 and p.pid not in self.places
        ]
        if not busted:
            return
        record = self.table.records[-1]["players"] if self.table.records else {}
        # Éliminés pendant la même main : le plus gros tapis de départ finit devant.
        busted.sort(key=lambda p: record.get(p.pid, {}).get("stack", 0), reverse=True)
        first = len(self._alive()) + 1
        for index, player in enumerate(busted):
            self._place(player, first + index)

    def _decided(self) -> bool:
        """Le sit and go est joué : un seul joueur reste, ou plus aucun humain."""
        if not self.sng:
            return False
        alive = self._alive()
        humans = [p for p in alive if any(not m.bot for m in self._members_of(p.pid))]
        return len(alive) <= 1 or not humans

    def _standings(self) -> list[dict]:
        """Le classement : les joueurs restants selon leurs jetons, puis les éliminés."""
        alive = sorted(self._alive(), key=lambda p: p.stack, reverse=True)
        for index, player in enumerate(alive):
            self._place(player, index + 1)
        return sorted(self.places.values(), key=lambda line: line["place"])

    # ---------- Minuteur ----------

    def _result_delay(self) -> float:
        """Le temps laissé pour voir le résultat de la main avant la suite."""
        result = self.table.result
        delay = 7 if result and result["showdown"] else 3.5
        runout_from = result and result.get("runout_from")
        if runout_from is not None:
            # Après un tapis, le tableau sort lentement : on attend la fin.
            delay += 1.1 + (self.table.board_size() - runout_from) * RUNOUT_TIME_PER_CARD
        return delay

    def _schedule(self):
        """Prépare la prochaine action automatique, si la situation a changé."""
        table = self.table
        if self.state != "playing":
            key, delay = None, None
        elif table.hand_running:
            member = self._turn_member()
            if member is not None and member.bot:
                status, delay = "bot", random.uniform(*BOT_THINK) + self._deal_time()
            elif member is None or member.away:
                status, delay = "away", AWAY_DELAY
            elif member.socket is None:
                status, delay = "offline", DISCONNECT_GRACE
            elif self._bank and self._bank[2] == member.pid:
                status, delay = "bank", member.bank
            else:
                status, delay = "online", self.turn_time + self._deal_time()
            # Le statut reste en dernier : _run_timer le lit là.
            key = (table.hand_no, self.turn_id, member and member.pid, status)
        elif self.ending or self._decided():
            # La dernière main reste affichée un moment avant le résumé.
            key, delay = (table.hand_no, "end"), self._result_delay()
        elif self._present_with_chips() >= 2:
            key, delay = (table.hand_no, "next"), self._result_delay()
        else:
            key, delay = (table.hand_no, "paused"), None

        if key == self._timer_key:
            return
        same_turn = key and self._timer_key and key[:2] == self._timer_key[:2]
        now = time.monotonic()
        if delay is not None:
            delay *= self.speed
            if same_turn and self._deadline > now:
                # Se déconnecter puis revenir ne donne pas de temps en plus.
                delay = min(delay, self._deadline - now)
        self._timer_key = key
        if self._timer and self._timer is not asyncio.current_task():
            self._timer.cancel()
        self._timer = None
        self._deadline = now + delay if delay is not None else 0
        if delay is not None:
            self._timer = asyncio.create_task(self._run_timer(delay, key))

    def _deal_time(self) -> float:
        """Le temps de l'animation des cartes qui viennent d'être distribuées."""
        table = self.table
        actions = table.records[-1]["actions"] if table.records else []
        if not actions or actions[-1]["action"] in ("small_blind", "big_blind", "ante"):
            dealt = sum(1 for p in table.players.values() if p.in_hand)
            return 0.5 + table.HOLE_CARDS * dealt * DEAL_TIME_PER_CARD
        if actions[-1]["street"] != table.phase:
            return DEAL_TIME_STREET
        return 0

    async def _run_timer(self, delay: float, key):
        await asyncio.sleep(delay)
        if key != self._timer_key:
            return
        table = self.table
        if table.hand_running:
            member = self._turn_member()
            if member and member.bot:
                try:
                    table.act(table.turn, *bots.choose(table, table.turn, name=member.name))
                except Exception:  # ne doit pas arriver : la table ne doit jamais bloquer
                    logging.exception("Un bot de la table %s n'a pas su jouer", self.code)
                    legal = table.legal_actions(table.turn)
                    table.act(table.turn, "check" if legal["check"] else "fold")
                await self.update()
                return
            if member and member.socket and not member.away:
                if key[-1] == "online" and member.bank >= 1:
                    # Le temps normal est fini : la réserve prend le relais.
                    self._bank = (self.turn_id, time.monotonic(), member.pid)
                    await self.update()
                    return
                member.timeouts += 1
                if member.timeouts >= MAX_TIMEOUTS:
                    member.away = True
            elif member and member.socket is None and not member.bot and self.OFFLINE_AWAY:
                member.away = True  # il le reste jusqu'à son retour (voir connect)
            if member:
                self._use_bank(member)
            legal = table.legal_actions(table.turn)
            table.act(table.turn, "check" if legal["check"] else "fold")
        elif key[-1] == "end":
            self._end()
        elif self._present_with_chips() >= 2:
            self._start_hand()
        await self.update()

    # ---------- Envoi de l'état ----------

    async def update(self):
        between_hands = self.state == "playing" and not self.table.hand_running
        if between_hands:
            self._persona_lines()
        if between_hands and self.sng:
            self._eliminate()
        elif between_hands:
            # Partie libre : un bot sans jetons (ou une équipe de bots) reprend sa recharge gratuite.
            for pid, player in self.table.players.items():
                people = self._members_of(pid)
                if people and all(m.bot for m in people) and player.stack == 0:
                    self.table.recharge(pid, self._fresh_stack())
        if (
            self.state == "lobby"
            and self.sng
            and len(self.members) >= self.max_players
            and self._present_with_chips() >= 2
        ):
            self._start_playing()  # la table est pleine : le sit and go démarre
        # Les blinds ne montent pas pendant une pause.
        if self.state == "playing" and not self._paused():
            self.clock.run()
        else:
            self.clock.stop()
        self._schedule()
        self._schedule_advice()
        self._start_odds()
        await asyncio.gather(*(self.send(m, self.view(m)) for m in self._sockets()))

    def _paused(self) -> bool:
        return (
            self.state == "playing"
            and not self.table.hand_running
            and not self.ending
            and not self._decided()
            and self._present_with_chips() < 2
        )

    @staticmethod
    async def send(member: Member, data: dict):
        try:
            await asyncio.wait_for(member.socket.send_json(data), timeout=5)
        except Exception:
            pass  # la déconnexion sera traitée par le serveur

    def _level_view(self) -> dict | None:
        if not self.rising:
            return None
        index = self.clock.level()
        small, big, ante = LEVELS[index]
        following = LEVELS[index + 1] if index + 1 < len(LEVELS) else None
        next_in = self.clock.next_in()
        return {
            "number": index + 1,
            "blinds": [small, big],
            "ante": ante,
            "next": following and {"blinds": list(following[:2]), "ante": following[2]},
            "next_in": None if next_in is None else round(next_in, 1),
            "running": self.clock.running,
            "minutes": self.settings["level_time"],
        }

    def _duo_view(self, view: dict, member: Member) -> dict:
        """Une place par personne : chaque allié tient ses 2 cartes, la mise est chez celui qui décide."""
        captains, seats, players = {}, {}, []
        for entry in view["players"]:
            team = entry["pid"]
            people = self.teams.get(team, [])
            captain = self._captain(team)
            captains[team] = captain.pid if captain else None
            cards = entry["cards"]
            for index, pid in enumerate(people):
                lead = pid == captains[team]
                seat = len(self.team_keys) * index + self.team_keys.index(team)  # les alliés sont face à face
                if lead:
                    seats[entry["seat"]] = seat
                players.append({
                    **entry,
                    "pid": pid,
                    "name": self.members[pid].name,
                    "seat": seat,
                    "bet": entry["bet"] if lead else 0,
                    "last": entry["last"] if lead else "",
                    # Seul dans son équipe, on tient ses 4 cartes.
                    "cards": cards[2 * index:2 * index + 2] if cards and len(people) > 1 else cards,
                    "team": team,
                    "team_name": entry["name"],
                    "lead": lead,
                })
        view["players"] = sorted(players, key=lambda p: p["seat"])
        view["button"] = seats.get(view["button"], -1)
        team = self._team_of(member.pid)
        turn = view["turn"]
        view["turn"] = captains.get(turn)
        if view["turn"] != member.pid:
            view["actions"] = {}
        # L'allié qui ne décide pas peut conseiller pendant le tour de son équipe.
        view["advice"] = self._advice_options(turn) if team and turn == team and view["turn"] != member.pid else []
        result = view["result"]
        if result:
            # Le gain va vers celui qui a décidé ; la main montrée s'affiche chez les deux alliés.
            view["result"] = {
                **result,
                "winners": [
                    {**w, "pid": captains.get(w["pid"]) or w["pid"], "team": w["pid"]}
                    for w in result["winners"]
                ],
                "hands": {pid: text for t, text in result["hands"].items() for pid in self.teams.get(t, [])},
                "best": {captains.get(t) or t: cards for t, cards in result["best"].items()},
            }
            if result.get("odds"):
                # Les chances de l'équipe s'affichent chez les deux alliés, comme sa main.
                view["result"]["odds"] = [
                    stage and {pid: value for t, value in stage.items() for pid in self.teams.get(t, [])}
                    for stage in result["odds"]
                ]
        return view

    def view(self, member: Member) -> dict:
        team = self._team_of(member.pid) if self.duo else None
        table = self.table.view(team or member.pid)
        if self.duo:
            table = self._duo_view(table, member)
        for player in table["players"]:
            other = self.members.get(player["pid"])
            player["online"] = bool(other and (other.socket or other.bot))
            player["bot"] = bool(other and other.bot)
            if player["bot"]:
                player["style"] = bots.style_label(player["name"])
                if other.persona:
                    player["persona"] = other.persona
            elif other and other.account is not None:
                player["title"], player["level"] = other.title, other.level
            player["away"] = bool(other and other.away)
            if other and other.avatar:
                player["avatar"] = other.avatar
            if other and other.photo:
                player["photo"] = other.photo
            if other and other.frame:
                player["frame"] = other.frame
            place = self.places.get(player.get("team") or player["pid"])
            player["place"] = place["place"] if place and self.state == "playing" else None
        votes = self.next_date["votes"] if self.next_date else {}
        remaining = self._deadline - time.monotonic() if self._deadline else 0
        turn = self._turn_member()
        banking = bool(self._bank and turn and self._bank[2] == turn.pid)
        return {
            "type": "state",
            "code": self.code,
            "state": self.state,
            "challenge": self.challenge,
            "special_emotes": cosmetics.special_emotes(*member.rewards),
            "me": member.pid,
            "team": team,
            "host": self.host,
            "ending": self.ending,
            "settings": self.settings,
            "max_players": self.max_players,
            "start_stack": self.table.start_stack,
            "turn_time": self.turn_time,
            "turn_id": self.turn_id,
            "time_left": round(max(0, remaining) / self.speed, 1),
            # Durée du compte à rebours affiché : le temps normal, ou la réserve.
            "time_total": round(turn.bank) if banking else self.turn_time,
            "banking": banking,
            "bank": int(member.bank),
            "spectator": member.spectator,
            "spectators": len([s for s in self.spectators.values() if s.socket]),
            "can_sit": member.spectator and not self._seats_closed(),
            "paused": self._paused(),
            "level": self._level_view(),
            "alive": len(self._alive()) if self.sng and self.state == "playing" else None,
            "fresh_stack": self._fresh_stack(),
            "review": self._review_summary(member.pid),
            "reviewing": self.state == "ended" and self.reviewing,
            "table": table,
            "summary": self.summary,
            "next_date": self.next_date
            and {
                "when": self.next_date["when"],
                "yes": [self.members[p].name for p, v in votes.items() if v],
                "no": [self.members[p].name for p, v in votes.items() if not v],
                "mine": votes.get(member.pid),
            },
        }

    def close(self):
        if self.closed:
            return
        self.closed = True
        self._report()
        if self.state == "playing":
            # Personne n'a terminé la partie : chacun garde quand même le bilan de ce qu'il a joué.
            for account, result in self._game_results().values():
                self._give_result(account, {**result, "accuracy": None})
        for task in (self._timer, self._host_timer, self._review_task, self._advice_task, self._odds_task,
                     *self._chatter):
            if task:
                task.cancel()
