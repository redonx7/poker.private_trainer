"""Les tournois : plusieurs tables, gratuits et sans lot de valeur.

Choix, faciles à changer avec les constantes ci-dessous :
- un tournoi par jour à 21 h 30, heure de Paris, puis trois par jour (13 h, 18 h
  et 21 h 30) dès qu'un tournoi s'est rempli sans bots ;
- 18 places, tables de 6. Au départ, les bots prennent les places libres ;
- il faut un compte pour s'inscrire, jusqu'à l'heure du départ. Pas d'inscription tardive ;
- 1 500 jetons et des niveaux de 5 minutes (Turbo), avec la structure des sit and go.
  L'horloge est la même pour toutes les tables et ne s'arrête jamais ;
- un inscrit absent est couché à chaque tour, comme sur les sites ;
- quitter sa table, c'est abandonner : on prend la place du moment ;
- entre deux mains, les tables s'équilibrent : le joueur qui paierait la grosse
  blind à la main suivante change de table. Une table en trop est cassée ;
- s'il ne reste plus d'humain en course, les bots sont classés selon leurs jetons ;
- un redémarrage du serveur arrête les tournois en cours : les places déjà
  données restent, le tournoi est noté annulé ;
- la review ne note pas encore les tournois.
"""

import asyncio
import logging
import math
import os
import random
import secrets
import time
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from . import bots, levels
from .accounts import parse_stamp, stamp
from .engine import PokerError
from .room import Member, Room, new_code
from .structure import LEVELS, BlindClock

try:
    ZONE = ZoneInfo("Europe/Paris")
except ZoneInfoNotFoundError:  # sans données de fuseaux (le paquet tzdata les apporte) : heure d'hiver
    ZONE = timezone(timedelta(hours=1))

SEATS = 18
TABLE_SIZE = 6
STACK = 1500
LEVEL_MINUTES = 5
TIMES = ("21:30",)
BUSY_TIMES = ("13:00", "18:00", "21:30")  # dès qu'un tournoi s'est rempli sans bots
# Pour essayer sans attendre : POKER_TOURNOIS=14:05 (ou 14:05,14:30) remplace ces horaires.
if os.environ.get("POKER_TOURNOIS"):
    TIMES = BUSY_TIMES = tuple(part.strip() for part in os.environ["POKER_TOURNOIS"].split(","))
START_GRACE = timedelta(minutes=10)  # serveur arrêté à l'heure du départ : le tournoi part s'il revient vite
SHOWN_AFTER = timedelta(hours=12)  # un tournoi fini reste visible sur l'accueil
KEEP_TABLES = 30 * 60  # secondes : la table finale reste ouverte après la fin, pour son résumé

CLOSED = "Cette table est fermée : ses joueurs sont partis aux autres tables du tournoi."


def next_start(moment: datetime, busy: bool) -> datetime:
    """Le prochain départ après ce moment, en UTC."""
    local = moment.astimezone(ZONE)
    times = sorted(_clock_time(text) for text in (BUSY_TIMES if busy else TIMES))
    for days in range(2):
        day = local.date() + timedelta(days=days)
        for hour, minute in times:
            start = datetime(day.year, day.month, day.day, hour, minute, tzinfo=ZONE)
            if start > local:
                return start.astimezone(timezone.utc)
    raise ValueError("Aucun horaire de tournoi")


def _clock_time(text: str) -> tuple[int, int]:
    """« 21:30 » -> (21, 30), en refusant ce qui n'est pas une heure."""
    try:
        hour, minute = (int(part) for part in text.split(":"))
    except ValueError:
        raise ValueError(f"Horaire de tournoi illisible : {text!r} (il faut HH:MM)") from None
    if not (0 <= hour < 24 and 0 <= minute < 60):
        raise ValueError(f"Horaire de tournoi impossible : {text!r}")
    return hour, minute


def label(starts: datetime) -> str:
    """« Tournoi de 21 h 30 », « Tournoi de 13 h »."""
    local = starts.astimezone(ZONE)
    return f"Tournoi de {local.hour} h" + (f" {local.minute:02d}" if local.minute else "")


@dataclass
class Entry:
    """Un joueur du tournoi, de son inscription à sa place."""

    pid: str
    name: str
    account: int | None = None  # None pour un bot
    bot: bool = False
    room: "TournamentRoom | None" = None  # sa table, tant qu'il y est assis
    place: int | None = None
    hands: int = 0
    wins: int = 0
    knockouts: int = 0
    chips: int = STACK  # ses jetons quand il sort
    new_here: bool = False  # déplacé, pas encore de main jouée à sa nouvelle table
    lowest: float | None = None  # son plus petit tapis en grosses blinds, au début d'une main
    seven_deuce: bool = False  # un pot gagné avec 7-2


class TournamentRoom(Room):
    """Une table de tournoi : le tournoi y assied les joueurs, les déplace et les classe."""

    OFFLINE_AWAY = True

    def __init__(self, code: str, tournament: "Tournament", number: int, speed: float = 1):
        super().__init__(code, {"mode": "sng", "stack": STACK, "level_time": LEVEL_MINUTES}, speed)
        self.tournament = tournament
        self.number = number  # « Table 2 »
        self.clock = tournament.clock  # la même horloge pour toutes les tables
        self.retired = False  # table cassée : ses joueurs sont partis ailleurs
        self.empty_since = None

    # ---------- Places, données par le tournoi ----------

    def _seats_closed(self) -> bool:
        return True  # on n'entre ici que pour regarder

    def seat(self, member: Member, stack: int):
        """Assied un joueur du tournoi. Pendant une main, il joue à partir de la suivante."""
        player = self.table.add_player(member.pid, member.name)
        player.stack = stack
        player.received = STACK
        member.spectator = False
        self.members[member.pid] = member

    def release(self, pid: str) -> tuple[Member | None, int]:
        """Retire un joueur entre deux mains : son membre et son tapis."""
        player = self.table.players[pid]
        entry = self.tournament.entries[pid]
        entry.wins += player.wins
        entry.knockouts += player.knockouts
        stack = player.stack
        self.table.remove_player(pid)
        return self.members.pop(pid, None), stack

    def find_by_account(self, account: int) -> Member | None:
        return next((m for m in self.members.values() if m.account == account), None)

    def seated(self) -> list[str]:
        """Les joueurs encore en course assis ici."""
        entries = self.tournament.entries
        return [pid for pid in self.members if entries[pid].place is None]

    def next_big_blind(self, skip=(), spare=()) -> str:
        """Le joueur qui paierait la grosse blind à la main suivante : c'est lui qui change de table.

        Ceux de spare, arrivés d'une autre table, restent si quelqu'un d'autre peut partir :
        sans cela, le même joueur ferait parfois l'aller-retour entre deux tables.
        """
        seated = set(self.seated()) - set(skip)
        order = [p.pid for p in self.table._ordered(self.table.button + 1) if p.pid in seated]
        # order[0] sera le bouton ; à deux, le bouton paie la petite blind.
        start = 2 if len(order) >= 3 else len(order) - 1
        turns = order[start:] + order[:start]  # de la prochaine grosse blind à la suivante, etc.
        return next((pid for pid in turns if pid not in spare), turns[0])

    # ---------- Déroulement ----------

    def _present_with_chips(self) -> int:
        # La table joue même sans humain : le tournoi doit avancer.
        if self.retired or self.state != "playing" or self.tournament.state != "running":
            return 0
        return sum(1 for player in self.table.players.values() if player.stack > 0)

    def _decided(self) -> bool:
        return False  # c'est le tournoi qui décide de la fin

    def _result_of(self, member: Member):
        return None  # le tournoi garde lui-même le bilan de chacun

    def _start_hand(self):
        self.tournament.before_hand(self)
        if self._present_with_chips() < 2:
            return  # table cassée, ou seule : elle attend qu'on lui envoie quelqu'un
        super()._start_hand()
        for pid, player in self.table.players.items():
            if player.in_hand:
                entry = self.tournament.entries[pid]
                entry.hands += 1
                entry.new_here = False

    def _end(self):
        self.state = "ended"
        self.ending = False
        self.summary = self.table.summary()
        self.summary["mode"] = "sng"
        self.summary["ranking"] = self.tournament.ranking()
        self.summary["by_chips"] = self.tournament.by_chips

    def leave(self, member: Member):
        if member.pid in self.members:
            self.tournament.abandon(self, member)
        else:
            super().leave(member)

    async def handle(self, member: Member, message: dict):
        if member.spectator:
            raise PokerError("Tu regardes cette table du tournoi.")
        if message.get("type") not in ("action", "emote", "back", "frame"):
            raise PokerError("Pas pendant un tournoi.")
        await super().handle(member, message)

    async def update(self):
        if self.state == "playing" and not self.table.hand_running and not self.retired:
            self.tournament.hand_over(self)
        self._schedule()
        self._start_odds()
        await asyncio.gather(*(self.send(m, self.view(m)) for m in self._sockets()))

    def view(self, member: Member) -> dict:
        view = super().view(member)
        tournament = self.tournament
        running = tournament.state == "running"
        view["host"] = None
        view["alive"] = len(tournament.alive()) if running else None
        for player in view["table"]["players"]:
            entry = tournament.entries.get(player["pid"])
            player["place"] = entry.place if entry and running else None
        view["tournament"] = tournament.facts(self, member)
        return view


class Tournament:
    """Un tournoi qui se joue : ses joueurs, ses tables et son classement."""

    def __init__(self, tid: int, starts: datetime, players, new_room, speed: float = 1, rng=None):
        self.id = tid
        self.starts = starts
        self.label = label(starts)
        self.speed = speed
        self.rng = rng or random.Random()
        self.new_room = new_room  # (tournoi, numéro) -> TournamentRoom joignable par son code
        self.clock = BlindClock(LEVEL_MINUTES * 60 * speed)
        self.state = "waiting"  # waiting, running, finished
        self.rooms: list[TournamentRoom] = []
        self.entries: dict[str, Entry] = {}
        self.finished_at = None
        self.by_chips = False  # fini sans vainqueur à la table : les bots restants classés à leurs jetons
        self.on_out = None  # (tournoi, entrée) : un joueur vient de recevoir sa place
        self.on_finish = None  # (tournoi)
        self._tasks = set()
        for account, name in list(players)[:SEATS]:
            self._enter(name, account=account)
        names = list(bots.BOT_NAMES)
        self.rng.shuffle(names)
        for index in range(SEATS - len(self.entries)):
            suffix = f" {index // len(names) + 1}" if index >= len(names) else ""
            self._enter(names[index % len(names)] + suffix, bot=True)

    def _enter(self, name: str, account: int | None = None, bot: bool = False):
        pid = secrets.token_hex(4)
        self.entries[pid] = Entry(pid, name, account, bot)

    # ---------- Lecture ----------

    def alive(self) -> list[Entry]:
        return [entry for entry in self.entries.values() if entry.place is None]

    def tables(self) -> list[TournamentRoom]:
        return [room for room in self.rooms if not room.retired]

    def chips(self, entry: Entry) -> int:
        """Les jetons d'un joueur en course, mises de la main en cours comprises."""
        player = entry.room.table.players.get(entry.pid) if entry.room else None
        return player.stack + player.total + player.dead if player else 0

    def entry_of(self, account: int | None) -> Entry | None:
        if account is None:
            return None
        return next((entry for entry in self.entries.values() if entry.account == account), None)

    def counts(self, entry: Entry) -> tuple[int, int]:
        """Pots gagnés et éliminations : ceux des tables quittées, plus ceux de sa table actuelle."""
        player = entry.room.table.players.get(entry.pid) if entry.room else None
        return entry.wins + (player.wins if player else 0), entry.knockouts + (player.knockouts if player else 0)

    def ranking(self) -> list[dict]:
        placed = sorted((e for e in self.entries.values() if e.place), key=lambda e: e.place)
        lines = []
        for entry in placed:
            wins, knockouts = self.counts(entry)
            lines.append({"name": entry.name, "place": entry.place, "wins": wins, "knockouts": knockouts,
                          "bot": entry.bot})
        return lines

    def standings(self) -> list[dict]:
        """Ceux qui restent, du plus gros tapis au plus petit, puis les éliminés."""
        alive = sorted(self.alive(), key=self.chips, reverse=True)
        lines = [{"name": e.name, "chips": self.chips(e), "table": e.room.number if e.room else None, "bot": e.bot}
                 for e in alive]
        out = sorted((e for e in self.entries.values() if e.place), key=lambda e: e.place)
        return lines + [{"name": e.name, "place": e.place, "bot": e.bot} for e in out]

    def facts(self, room: TournamentRoom, member: Member) -> dict:
        """Ce que la table montre du tournoi."""
        mine = self.entries.get(member.pid)
        alive = self.alive()
        return {
            "id": self.id,
            "label": self.label,
            "state": self.state,
            "table": room.number,
            "tables": len(self.tables()),
            "entrants": len(self.entries),
            "alive": len(alive),
            "average": sum(self.chips(e) for e in alive) // len(alive) if alive else 0,
            "place": mine.place if mine else None,
        }

    # ---------- Déroulement ----------

    def start(self):
        """Assied tout le monde au hasard et lance la première main de chaque table."""
        entries = list(self.entries.values())
        self.rng.shuffle(entries)
        count = math.ceil(len(entries) / TABLE_SIZE)
        self.rooms = [self.new_room(self, number) for number in range(1, count + 1)]
        for index, entry in enumerate(entries):
            room = self.rooms[index % count]
            member = Member(entry.pid, entry.name, bot=entry.bot)
            member.account = entry.account
            member.away = not entry.bot  # absent tant qu'il n'a pas ouvert sa table
            room.seat(member, STACK)
            entry.room = room
        self.state = "running"
        self.clock.run()
        for room in self.rooms:
            room.state = "playing"
            room._start_hand()
        self._refresh(self.rooms)

    def hand_over(self, room: TournamentRoom):
        """Après chaque main : ceux qui n'ont plus de jetons sortent, et le tournoi finit peut-être."""
        if self.state != "running":
            return
        busted = [self.entries[pid] for pid, player in room.table.players.items()
                  if player.stack == 0 and self.entries[pid].place is None]
        if room.table.records:  # pour les surnoms : plus petit tapis, 7-2 gagnant
            record = room.table.records[-1]
            for pid in record["players"]:
                facts = {"lowest": self.entries[pid].lowest, "seven_deuce": self.entries[pid].seven_deuce}
                levels.merge(facts, levels.hand_facts(record, pid))
                self.entries[pid].lowest, self.entries[pid].seven_deuce = facts["lowest"], facts["seven_deuce"]
        if busted:
            start = room.table.records[-1]["players"] if room.table.records else {}
            # Sortis pendant la même main : le plus gros tapis de départ finit devant.
            busted.sort(key=lambda e: start.get(e.pid, {}).get("stack", 0), reverse=True)
            for entry in busted:
                entry.chips = 0
            self._out(busted)
        self._check_end()

    def before_hand(self, room: TournamentRoom):
        """Avant chaque main : les éliminés quittent la table, puis les tables s'équilibrent."""
        if self.state != "running" or room.retired:
            return
        for pid in [pid for pid in room.members if self.entries[pid].place is not None]:
            member, _ = room.release(pid)
            self.entries[pid].room = None
            if member and not member.bot:
                self._watch(room, member)  # il regarde la suite depuis sa table
        self._balance(room)

    def abandon(self, room: TournamentRoom, member: Member):
        """Quitter sa table, c'est abandonner : on prend la place du moment."""
        entry = self.entries[member.pid]
        player = room.table.players.get(member.pid)
        if self.state == "running":  # après la fin, partir ne change plus rien
            if entry.place is None:
                entry.chips = player.stack if player else 0
                self._out([entry])
            if player is not None:
                entry.wins += player.wins
                entry.knockouts += player.knockouts
                room.table.remove_player(member.pid)  # pendant une main : couché, retiré à la suivante
        room.members.pop(member.pid, None)
        entry.room = None
        self._check_end()

    def _out(self, gone: list[Entry]):
        """Donne leur place à ceux qui sortent, le meilleur d'abord."""
        first = len(self.alive()) - len(gone) + 1
        for index, entry in enumerate(gone):
            entry.place = first + index
            self._report(entry)

    def _check_end(self):
        alive = self.alive()
        if self.state == "running" and (len(alive) <= 1 or all(entry.bot for entry in alive)):
            self.finish()

    def finish(self):
        """Classe ceux qui restent selon leurs jetons, puis arrête les tables."""
        alive = self.alive()
        for entry in alive:
            entry.chips = self.chips(entry)
        self.state = "finished"
        self.finished_at = time.monotonic()
        self.by_chips = len(alive) > 1  # plus que des bots : classés sans finir de jouer
        self.clock.stop()
        alive.sort(key=lambda e: e.chips, reverse=True)
        for place, entry in enumerate(alive, start=1):
            entry.place = place
            self._report(entry)
        for room in self.tables():
            if room.table.hand_running:
                room.ending = True  # la main en cours se termine, puis le résumé
            else:
                room._end()
        if self.on_finish:
            try:
                self.on_finish(self)
            except Exception:
                logging.exception("La fin du tournoi %s n'a pas été gardée", self.id)
        self._refresh(self.tables())

    def _report(self, entry: Entry):
        if self.on_out:
            try:
                self.on_out(self, entry)
            except Exception:
                logging.exception("La place de %s au tournoi %s n'a pas été gardée", entry.name, self.id)

    # ---------- Équilibre des tables ----------

    def _balance(self, room: TournamentRoom):
        """Déplace des joueurs de cette table, qui est entre deux mains, vers les autres."""
        tables = self.tables()
        counts = {table: len(table.seated()) for table in tables}
        needed = max(1, math.ceil(sum(counts.values()) / TABLE_SIZE))
        breaking = None
        if len(tables) > needed:
            # Une table de trop : la moins remplie est cassée, quand elle est entre deux mains.
            breaking = min(tables, key=lambda table: (counts[table], -table.number))
        others = [table for table in tables if table is not breaking]
        moves = []
        if breaking is room:
            for pid in room.seated():
                target = min(others, key=lambda table: (counts[table], table.number))
                moves.append((pid, target))
                counts[target] += 1
        else:
            newcomers = [pid for pid in room.seated() if self.entries[pid].new_here]
            while True:
                target = min(others, key=lambda table: (counts[table], table.number))
                if target is room or counts[room] - counts[target] < 2:
                    break
                moves.append((room.next_big_blind(skip=[pid for pid, _ in moves], spare=newcomers), target))
                counts[room] -= 1
                counts[target] += 1
        for pid, target in moves:
            self._move(room, pid, target)
        if breaking is room:
            self._retire(room)
        self._refresh({target for _, target in moves})

    def _move(self, source: TournamentRoom, pid: str, target: TournamentRoom):
        member, stack = source.release(pid)
        self.entries[pid].room = target
        self.entries[pid].new_here = True
        socket, member.socket = member.socket, None  # il se reconnecte à sa nouvelle table
        target.seat(member, stack)
        if socket is not None:
            self._tell(socket, {"type": "moved", "code": target.code, "table": target.number,
                                "token": member.token}, close=4002)

    def _retire(self, room: TournamentRoom):
        """Une table cassée : ceux qui la regardaient retournent à la page du tournoi."""
        room.retired = True
        for member in list(room.spectators.values()):
            if member.socket is not None:
                self._tell(member.socket, {"type": "closed", "message": CLOSED, "tournament": self.id}, close=4003)
        room.spectators.clear()

    def _watch(self, room: TournamentRoom, member: Member):
        try:
            room._watch(member)
        except PokerError:  # trop de monde à regarder cette table
            if member.socket is not None:
                self._tell(member.socket, {"type": "closed", "message": CLOSED, "tournament": self.id}, close=4003)

    # ---------- Outils ----------

    def _tell(self, socket, message: dict, close: int | None = None):
        async def tell():
            try:
                await asyncio.wait_for(socket.send_json(message), timeout=5)
                if close:
                    await socket.close(close)
            except Exception:
                pass  # la connexion est déjà perdue

        self._spawn(tell())

    def _refresh(self, rooms):
        for room in rooms:
            self._spawn(self._update(room))

    async def _update(self, room: TournamentRoom):
        try:
            await room.update()
        except Exception:
            logging.exception("La table %s du tournoi %s n'a pas suivi", room.number, self.id)

    def _spawn(self, coroutine):
        try:
            loop = asyncio.get_running_loop()
        except RuntimeError:
            coroutine.close()  # hors du serveur (tests sans boucle) : rien à envoyer
            return
        task = loop.create_task(coroutine)
        self._tasks.add(task)
        task.add_done_callback(self._tasks.discard)


class Calendar:
    """Les tournois prévus (dans la base), en cours et finis (en mémoire).

    Le serveur appelle tick() toutes les quelques secondes.
    """

    def __init__(self, store, rooms: dict, on_result, speed: float = 1, rng=None):
        self.store = store  # fonction qui rend la base
        self.rooms = rooms  # les tables joignables par leur code : celles du serveur
        self.on_result = on_result  # (compte, bilan), comme pour les tables privées
        self.speed = speed
        self.rng = rng
        self.live: dict[int, Tournament] = {}
        self._first = True

    def tick(self, moment: datetime | None = None):
        moment = moment or datetime.now(timezone.utc)
        db = self.store()
        if self._first:
            db.stop_running(keep=self.live)  # ceux d'avant un redémarrage sont perdus
            self._first = False
        for row in db.due_tournaments(moment):
            self._launch(db, row, moment)
        db.plan_tournament(next_start(moment, db.tournament_filled()), SEATS)
        self._tidy()

    def _launch(self, db, row: dict, moment: datetime):
        players = [(line["account"], line["name"]) for line in db.entries(row["id"])]
        if not players or moment - parse_stamp(row["starts"]) > START_GRACE:
            db.set_tournament(row["id"], state="cancelled")
            return
        tournament = Tournament(row["id"], parse_stamp(row["starts"]), players, self._new_room, self.speed, self.rng)
        tournament.on_out = self._out
        tournament.on_finish = self._finished
        self.live[row["id"]] = tournament
        db.set_tournament(row["id"], state="running", entrants=len(tournament.entries), humans=len(players))
        tournament.start()

    def _new_room(self, tournament: Tournament, number: int) -> TournamentRoom:
        code = new_code()
        while code in self.rooms:
            code = new_code()
        room = TournamentRoom(code, tournament, number, self.speed)
        self.rooms[code] = room
        return room

    def _out(self, tournament: Tournament, entry: Entry):
        if entry.account is None:
            return
        self.store().set_place(tournament.id, entry.account, entry.place)
        self.on_result(entry.account, {
            "game": "holdem",
            "mode": "tournament",
            "hands": entry.hands,
            "net": entry.chips - STACK,
            "place": entry.place,
            "players": len(tournament.entries),
            "accuracy": None,
            "knockouts": tournament.counts(entry)[1],
            "lowest": entry.lowest,
            "seven_deuce": entry.seven_deuce,
        })

    def _finished(self, tournament: Tournament):
        winner = next((e.name for e in tournament.entries.values() if e.place == 1), None)
        self.store().set_tournament(tournament.id, state="finished", winner=winner,
                                    finished=stamp(datetime.now(timezone.utc)))

    def _tidy(self):
        """Ferme les tables cassées, puis celles des tournois finis depuis un moment."""
        now = time.monotonic()
        for tid, tournament in list(self.live.items()):
            over = tournament.state == "finished" and now - tournament.finished_at > KEEP_TABLES
            for room in tournament.rooms:
                if (room.retired or over) and not room.closed:
                    if self.rooms.get(room.code) is room:
                        del self.rooms[room.code]
                    room.close()
            if over:
                del self.live[tid]

    def forget(self, account: int):
        """Un compte supprimé : ses places ne sont plus gardées."""
        for tournament in self.live.values():
            entry = tournament.entry_of(account)
            if entry:
                entry.account = None

    # ---------- Pour l'interface ----------

    def overview(self, account: int | None, moment: datetime | None = None) -> list[dict]:
        """Les tournois à venir, en cours et finis depuis peu."""
        moment = moment or datetime.now(timezone.utc)
        db = self.store()
        rows = db.tournaments(moment - SHOWN_AFTER, moment + timedelta(days=2))
        return [self._describe(db, row, account) for row in rows if row["state"] != "cancelled"]

    def detail(self, tid: int, account: int | None) -> dict | None:
        db = self.store()
        row = db.tournament(tid)
        if row is None:
            return None
        item = self._describe(db, row, account)
        live = self.live.get(tid)
        if row["state"] == "open":
            item["players"] = [{"name": line["name"], "title": levels.title_name(line["title"])}
                               for line in db.entries(tid)]
        elif live:
            item["standings"] = live.standings()
            if live.state == "running":  # fini : plus de table à regarder
                item["tables"] = [{"number": room.number, "code": room.code, "players": len(room.seated())}
                                  for room in live.tables()]
        else:
            placed = sorted((line for line in db.entries(tid) if line["place"]), key=lambda line: line["place"])
            item["standings"] = [{"name": line["name"], "place": line["place"]} for line in placed]
        return item

    def _describe(self, db, row: dict, account: int | None) -> dict:
        live = self.live.get(row["id"])
        item = {
            "id": row["id"],
            "label": label(parse_stamp(row["starts"])),
            "starts": row["starts"],
            "state": row["state"],
            "seats": row["seats"],
            "registered": row["registered"],
            "entrants": row["entrants"] or row["seats"],
            "mine": account is not None and db.registered(row["id"], account),
            "winner": row["winner"],
            "place": None,
            "table": None,
        }
        entry = live.entry_of(account) if live else None
        if live and live.state == "running":
            index = live.clock.level()
            small, big, ante = LEVELS[index]
            item.update({
                "alive": len(live.alive()),
                "level": {"number": index + 1, "blinds": [small, big], "ante": ante},
                "table": entry.room.code if entry and entry.place is None and entry.room else None,
            })
        if entry:
            item["place"] = entry.place
        elif item["mine"] and row["state"] == "finished":
            item["place"] = next((line["place"] for line in db.entries(row["id"]) if line["account"] == account), None)
        return item
