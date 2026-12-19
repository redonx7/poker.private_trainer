"""Une table privée : joueurs connectés, minuteur, fin de partie et revanche."""

import asyncio
import random
import secrets
import time
from datetime import datetime

from . import bots
from .engine import MAX_PLAYERS, PokerError, Table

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

STACKS = (1000, 2000, 5000)
TURN_TIMES = (20, 30, 60)


def new_code() -> str:
    return "".join(secrets.choice(CODE_LETTERS) for _ in range(6))


class Member:
    """Le lien entre une personne (son téléphone) et son joueur."""

    def __init__(self, pid: str, name: str, bot: bool = False):
        self.pid = pid
        self.name = name
        self.bot = bot  # joué par le serveur, sans téléphone
        self.token = secrets.token_urlsafe(24)  # secret, sert à se reconnecter
        self.socket = None
        self.away = False
        self.timeouts = 0

    @property
    def present(self) -> bool:
        return self.bot or (self.socket is not None and not self.away)

    @property
    def human_here(self) -> bool:
        return not self.bot and self.socket is not None and not self.away


class Room:
    def __init__(self, code: str, stack: int = 1000, turn_time: int = 30, speed: float = 1):
        self.code = code
        self.turn_time = turn_time
        self.speed = speed  # les tests accélèrent les délais
        self.table = Table(start_stack=stack)
        self.members: dict[str, Member] = {}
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

    # ---------- Arrivées et départs ----------

    def join(self, name: str, bot: bool = False) -> Member:
        name = " ".join(str(name).split())[:14]
        if not name:
            raise PokerError("Choisis un pseudo.")
        taken = {m.name.lower() for m in self.members.values()}
        base, number = name[:12], 2
        while name.lower() in taken:
            name = f"{base} {number}"
            number += 1
        if len(self.members) >= MAX_PLAYERS:
            raise PokerError("La table est complète.")
        member = Member(secrets.token_hex(4), name, bot)
        self.table.add_player(member.pid, name)
        self.members[member.pid] = member
        if self.host is None and not bot:
            self.host = member.pid
        return member

    def add_bot(self) -> Member:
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
        for member in self.members.values():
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
        if not any(m.socket for m in self.members.values()):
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
        del self.members[member.pid]
        self.table.remove_player(member.pid)
        if self.next_date:
            self.next_date["votes"].pop(member.pid, None)
        if self.host == member.pid:
            self._choose_host()
        if not any(m.socket for m in self.members.values()):
            self.empty_since = time.monotonic()

    # ---------- Messages des joueurs ----------

    async def handle(self, member: Member, message: dict):
        kind = message.get("type")
        if kind == "action":
            self._check_turn(message)
            self.table.act(member.pid, message.get("action"), message.get("amount", 0))
            member.timeouts = 0
            member.away = False
        elif kind == "start":
            self._host_only(member)
            if self.state != "lobby":
                raise PokerError("La partie a déjà commencé.")
            self._start_playing()
        elif kind == "add_bot":
            self._host_only(member)
            if self.state == "ended":
                raise PokerError("La partie est finie.")
            self.add_bot()
        elif kind == "remove_bot":
            self._host_only(member)
            self.remove_bot(message.get("pid"))
        elif kind == "recharge":
            if self.state != "playing":
                raise PokerError("La partie n'est pas en cours.")
            self.table.recharge(member.pid)
        elif kind == "back":
            member.away = False
            member.timeouts = 0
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
            for pid, member in self.members.items()
            if member.present and self.table.players[pid].stack > 0
        )

    def _start_playing(self):
        if self._present_with_chips() < 2:
            raise PokerError("Il faut au moins 2 joueurs connectés.")
        self.state = "playing"
        self.ending = False
        self.table.start_hand()

    def _end(self):
        self.state = "ended"
        self.ending = False
        self.summary = self.table.summary()

    def _rematch(self):
        old = self.table
        if self._connected() < 2:
            raise PokerError("Il faut au moins 2 joueurs connectés.")
        self.table = Table(old.start_stack, old.small_blind, old.big_blind)
        # Les absents perdent leur place, sinon ils paieraient des blinds.
        for pid in [pid for pid, m in self.members.items() if m.socket is None and not m.bot]:
            del self.members[pid]
        for pid, member in self.members.items():
            self.table.add_player(pid, member.name)
            member.away = False
            member.timeouts = 0
        self.summary = None
        self.next_date = None
        self._timer_key = None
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

    # ---------- Minuteur ----------

    def _schedule(self):
        """Prépare la prochaine action automatique, si la situation a changé."""
        table = self.table
        if self.state != "playing":
            key, delay = None, None
        elif table.hand_running:
            member = self.members.get(table.turn)
            if member is not None and member.bot:
                status, delay = "bot", random.uniform(*BOT_THINK) + self._deal_time()
            elif member is None or member.away:
                status, delay = "away", AWAY_DELAY
            elif member.socket is None:
                status, delay = "offline", DISCONNECT_GRACE
            else:
                status, delay = "online", self.turn_time + self._deal_time()
            key = (table.hand_no, self.turn_id, status)
        elif self._present_with_chips() >= 2:
            delay = 7 if table.result and table.result["showdown"] else 3.5
            runout_from = table.result and table.result.get("runout_from")
            if runout_from is not None:
                # Après un tapis, le tableau sort lentement : on attend la fin.
                delay += 1.1 + (5 - runout_from) * RUNOUT_TIME_PER_CARD
            key = (table.hand_no, "next")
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
        if not actions or actions[-1]["action"] in ("small_blind", "big_blind"):
            dealt = sum(1 for p in table.players.values() if p.in_hand)
            return 0.5 + 2 * dealt * DEAL_TIME_PER_CARD
        if actions[-1]["street"] != table.phase:
            return DEAL_TIME_STREET
        return 0

    async def _run_timer(self, delay: float, key):
        await asyncio.sleep(delay)
        if key != self._timer_key:
            return
        table = self.table
        if table.hand_running:
            member = self.members.get(table.turn)
            if member and member.bot:
                try:
                    table.act(table.turn, *bots.choose(table, table.turn))
                except PokerError:  # ne doit pas arriver : la table ne doit jamais bloquer
                    legal = table.legal_actions(table.turn)
                    table.act(table.turn, "check" if legal["check"] else "fold")
                await self.update()
                return
            if member and member.socket and not member.away:
                member.timeouts += 1
                if member.timeouts >= MAX_TIMEOUTS:
                    member.away = True
            legal = table.legal_actions(table.turn)
            table.act(table.turn, "check" if legal["check"] else "fold")
        elif self._present_with_chips() >= 2:
            table.start_hand()
        await self.update()

    # ---------- Envoi de l'état ----------

    async def update(self):
        if self.state == "playing" and self.ending and not self.table.hand_running:
            self._end()
        if self.state == "playing" and not self.table.hand_running:
            # Partie libre : un bot sans jetons reprend sa recharge gratuite.
            for pid, member in self.members.items():
                if member.bot and self.table.players[pid].stack == 0:
                    self.table.recharge(pid)
        self._schedule()
        connected = [m for m in self.members.values() if m.socket]
        await asyncio.gather(*(self.send(m, self.view(m)) for m in connected))

    @staticmethod
    async def send(member: Member, data: dict):
        try:
            await asyncio.wait_for(member.socket.send_json(data), timeout=5)
        except Exception:
            pass  # la déconnexion sera traitée par le serveur

    def view(self, member: Member) -> dict:
        table = self.table.view(member.pid)
        for player in table["players"]:
            other = self.members.get(player["pid"])
            player["online"] = bool(other and (other.socket or other.bot))
            player["bot"] = bool(other and other.bot)
            player["away"] = bool(other and other.away)
        votes = self.next_date["votes"] if self.next_date else {}
        remaining = self._deadline - time.monotonic() if self._deadline else 0
        return {
            "type": "state",
            "code": self.code,
            "state": self.state,
            "me": member.pid,
            "host": self.host,
            "ending": self.ending,
            "start_stack": self.table.start_stack,
            "turn_time": self.turn_time,
            "turn_id": self.turn_id,
            "time_left": round(max(0, remaining), 1),
            "paused": self.state == "playing"
            and not self.table.hand_running
            and self._present_with_chips() < 2,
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
        for task in (self._timer, self._host_timer):
            if task:
                task.cancel()
