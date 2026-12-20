"""Adversaires de l'entraîneur : styles, défi en tête-à-tête, répliques et adversaires battus."""

import asyncio
import random

import pytest
from fastapi.testclient import TestClient

from poker import accounts as accounts_module
from poker import bots, cosmetics, personas, server
from poker.accounts import Accounts
from poker.engine import Table
from poker.room import Room


@pytest.fixture(autouse=True)
def fast_hash(monkeypatch):
    monkeypatch.setattr(accounts_module, "SCRYPT_N", 2**8)


@pytest.fixture
def client():
    server.rooms.clear()
    for window in (server.CREATIONS, server.WRONG_CODES, server.SIGNUPS, server.LOGINS):
        window.reset()
    server.sockets_per_ip.clear()
    server.accounts = Accounts(":memory:")
    with TestClient(server.app) as test_client:
        yield test_client
    server.accounts = None


def test_each_persona_is_complete_and_invented():
    keys = set()
    for persona in personas.PERSONAS:
        assert persona.key not in keys
        keys.add(persona.key)
        assert cosmetics.parse_avatar(persona.avatar) is not None
        assert len(persona.name) <= 14 and not persona.name.startswith("Bot")
        assert set(persona.lines) == {"hello", "win_big", "lose_big", "victory", "defeat"}
        assert all(persona.lines.values())
        assert set(persona.style) <= {"loose", "aggression", "bluff", "call"} | set(bots.DEFAULT_STYLE)
    levels = [persona.level for persona in personas.PERSONAS]
    assert levels == sorted(levels) and levels[0] == 0 and levels[-1] == 5


def play_hands(name, count=300, seed=3):
    """Le personnage contre un bot solide : la part des mains jouées et le nombre de tapis avant le flop."""
    rng = random.Random(seed)
    table = Table(start_stack=2000, rng=rng)
    table.add_player("p", name)
    table.add_player("r", "Bot Ada")
    played = shoves = 0
    for _ in range(count):
        for player in table.players.values():
            player.stack = 2000
        table.start_hand()
        entered = False
        while table.hand_running:
            pid = table.turn
            action, amount = bots.choose(table, pid, rng, name=table.players[pid].name)
            if pid == "p" and table.phase == "preflop" and action in ("call", "raise"):
                entered = True
                shoves += action == "raise" and amount == table.players[pid].stack + table.players[pid].bet
            table.act(pid, action, amount)
        played += entered
    return played / count, shoves


def test_the_styles_really_differ():
    gaston, _ = play_hands("Gaston")
    rose, _ = play_hands("Mamie Rose")
    jo, jo_shoves = play_hands("Tonton Jo")
    assert gaston > 0.5 > rose  # celui qui paie tout joue bien plus de mains que la prudente
    assert jo_shoves > 0 and jo_shoves == round(jo * 300)  # Tonton Jo n'entre qu'à tapis


async def challenge_room():
    room = Room("DEFI01", server.CHALLENGE_SETTINGS, speed=0.01, challenge="kiki")
    kiki = room.add_bot("kiki")
    return room, kiki


class Socket:
    def __init__(self):
        self.sent = []

    async def send_json(self, data):
        self.sent.append(data)

    async def close(self, code=1000):
        pass


def test_a_challenge_is_a_heads_up_that_starts_alone():
    async def run():
        room, kiki = await challenge_room()
        assert kiki.persona == "kiki" and kiki.avatar == personas.BY_KEY["kiki"].avatar
        with pytest.raises(Exception, match="Texas"):
            room._change_settings({"game": "duo"})
        me = room.join("Ana")
        socket = Socket()
        await room.connect(me, socket)
        assert room.state == "playing"  # la table est pleine : le sit and go démarre
        view = room.view(me)
        assert view["challenge"] == "kiki"
        seen = {p["name"]: p for p in view["table"]["players"]}
        assert seen["Kiki"]["persona"] == "kiki" and seen["Kiki"]["style"] == "agressive à l'extrême"
        assert room.join("Ben").spectator  # pas de troisième place
        await asyncio.sleep(0.05)
        hello = [m for m in socket.sent if m.get("type") == "say"]
        assert hello and hello[0]["text"] in personas.BY_KEY["kiki"].lines["hello"]
        room.close()

    asyncio.run(run())


def test_a_persona_cannot_sit_twice_and_unknown_ones_are_refused():
    room = Room("DEFI02")
    room.join("Ana")
    room.add_bot("gaston")
    with pytest.raises(Exception, match="déjà là"):
        room.add_bot("gaston")
    with pytest.raises(Exception, match="n'existe pas"):
        room.add_bot("magnus")


def test_big_pots_are_commented_and_the_end_has_a_last_word():
    async def run():
        room, kiki = await challenge_room()
        me = room.join("Ana")
        socket = Socket()
        await room.connect(me, socket)
        table = room.table
        while table.hand_running:
            pid = table.turn
            legal = table.legal_actions(pid)
            action = ("raise", legal["raise"]["max"]) if "raise" in legal else ("call", 0)
            table.act(pid, *action)
        random.seed(1)
        room._lines_for = None
        for _ in range(20):  # le hasard peut le faire taire : on rejoue le même coup
            room._lines_for = None
            room._persona_lines()
        await asyncio.sleep(0.2)
        said = [m["text"] for m in socket.sent if m.get("type") == "say"]
        lines = personas.BY_KEY["kiki"].lines
        assert any(text in lines["win_big"] + lines["lose_big"] for text in said)
        room._end()
        quote = room.summary["quote"]
        assert quote["name"] == "Kiki" and quote["text"] in lines["victory"] + lines["defeat"]
        assert quote["won"] == (room.table.players[kiki.pid].stack > 0)
        room.close()

    asyncio.run(run())


def test_a_won_challenge_is_kept_by_the_account(client):
    data = client.post("/api/account/signup", json={"name": "Ana", "password": "secret-123", "adult": True}).json()
    headers = {"Authorization": f"Bearer {data['token']}"}
    listed = client.get("/api/personas", headers=headers).json()
    assert [p["key"] for p in listed["personas"]][0] == "gaston" and listed["beaten"] == []
    assert client.post("/api/challenge", json={"persona": "inconnu"}).status_code == 400
    code = client.post("/api/challenge", json={"persona": "rose"}).json()["code"]
    room = server.rooms[code]
    assert room.challenge == "rose" and [m.name for m in room.members.values()] == ["Mamie Rose"]
    store = server.store()
    game = {"game": "holdem", "mode": "sng", "hands": 30, "net": 1500, "players": 2}
    store.record_game(data["account"]["id"], {**game, "place": 2, "opponent": "baron"})
    store.record_game(data["account"]["id"], {**game, "place": 1, "opponent": "rose"})
    assert client.get("/api/personas", headers=headers).json()["beaten"] == ["rose"]
    assert client.get("/api/account", headers=headers).json()["beaten"] == ["rose"]


def test_every_persona_reacts_with_a_real_emote():
    from poker import cosmetics
    from poker.room import EMOTES
    for persona in personas.PERSONAS:
        assert set(persona.emotes) == {"win", "lose"}
        for emote in persona.emotes.values():
            assert emote in EMOTES or emote in cosmetics.SPECIAL_EMOTES
