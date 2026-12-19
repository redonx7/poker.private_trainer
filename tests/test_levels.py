"""Niveaux et surnoms : précision, niveaux qui restent acquis, surnoms, base, serveur et tables."""

import asyncio
import sqlite3

import pytest
from fastapi.testclient import TestClient

from poker import accounts as accounts_module
from poker import levels, server
from poker.accounts import AccountError, Accounts
from poker.room import Room, review_numbers

GAME = {"game": "holdem", "mode": "free", "hands": 60, "net": 0, "place": None, "players": 6, "accuracy": None}


@pytest.fixture(autouse=True)
def fast_hash(monkeypatch):
    monkeypatch.setattr(accounts_module, "SCRYPT_N", 2**8)  # le vrai coût ralentirait les tests


@pytest.fixture
def store():
    database = Accounts(":memory:")
    yield database
    database.close()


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


def reviewed(important, well, **extra):
    """Une partie de Hold'em notée par la review."""
    return {**GAME, "important": important, "well_played": well, "accuracy": round(100 * well / important), **extra}


# ---------- Règles ----------


def test_precision_reads_the_last_hundred_important_decisions():
    assert levels.precision([]) == (None, 0)
    assert levels.precision([(10, 9)]) == (None, 10)  # trop peu de décisions pour mesurer
    # La plus récente d'abord : la vieille partie ratée ne compte plus, 100 décisions sont atteintes avant.
    assert levels.precision([(60, 54), (50, 45), (40, 0)]) == (90, 110)


def test_a_level_needs_precision_and_hands():
    assert [step["name"] for step in levels.ladder()] == ["débutant", "initié", "régulier", "solide", "expert",
                                                         "maître"]
    assert levels.level_for(None, 5000) == 0  # précision pas encore mesurée
    assert levels.level_for(99, 50) == 0  # pas assez de mains
    assert levels.level_for(41, 100) == 1
    assert levels.level_for(80, 650) == 3
    assert levels.level_for(80, 5000) == 3  # la précision manque pour le niveau expert
    assert levels.level_for(96, 2000) == 5


def test_hand_facts_find_the_short_stack_and_the_winning_seven_deuce():
    record = {
        "variant": "holdem",
        "blinds": [10, 20],
        "players": {"a": {"stack": 80, "cards": ["7h", "2c"]}, "b": {"stack": 2000, "cards": ["7s", "2s"]}},
        "result": {"winners": [{"pid": "a"}, {"pid": "b"}]},
    }
    assert levels.hand_facts(record, "a") == {"lowest": 4.0, "seven_deuce": True}
    assert levels.hand_facts(record, "b")["seven_deuce"] is False  # assortis : ce n'est pas la pire main
    assert levels.hand_facts(record, "c") == {}  # pas à cette main
    later = {**record, "players": {"a": {"stack": 300, "cards": ["As", "Kd"]}}, "result": {"winners": []}}
    assert levels.game_facts([record, later], "a") == {"lowest": 4.0, "seven_deuce": True}
    bluff = {**record, "variant": "blind_bluff"}
    assert levels.hand_facts(bluff, "a")["seven_deuce"] is False  # le Culot se gagne au Texas Hold'em


@pytest.mark.parametrize("key, game, stats", [
    ("comete", {"mode": "sng", "place": 1, "players": 4}, {}),
    ("couronne", {"mode": "tournament", "place": 1, "players": 18}, {}),
    ("sentinelle", {"mode": "tournament", "place": 3, "players": 18}, {"podiums": 3}),
    ("phenix", {"mode": "sng", "place": 1, "players": 2, "lowest": 4.5}, {}),
    ("tempete", {"knockouts": 3}, {}),
    ("eclair", {"brilliant": 1}, {}),
    ("boussole", {"important": 10, "well_played": 10}, {}),
    ("metronome", {}, {"steady": [80, 90, 100, 85, 81]}),
    ("pilier", {}, {"hands": 1000}),
    ("cameleon", {"game": "duo"}, {"kinds": {"holdem", "blind_bluff", "duo"}}),
    ("tandem", {"game": "duo", "mode": "sng", "place": 1, "players": 2}, {}),
    ("sphinx", {"game": "blind_bluff", "mode": "sng", "place": 1, "players": 3}, {}),
    ("culot", {"seven_deuce": True}, {}),
])
def test_each_nickname_has_its_feat(key, game, stats):
    assert levels.earned({**GAME, **game}, stats) == {key}


def test_almost_is_not_enough():
    near = [
        {"mode": "sng", "place": 1, "players": 3},  # la Comète : 4 joueurs au moins
        {"mode": "sng", "place": 2, "players": 6, "lowest": 2},  # le Phénix : il faut gagner
        {"important": 9, "well_played": 9},  # la Boussole : 10 décisions au moins
        {"game": "blind_bluff", "mode": "sng", "place": 1, "players": 2},  # le Sphinx : 3 joueurs au moins
        {"knockouts": 2},
    ]
    for game in near:
        assert levels.earned({**GAME, **game}, {}) == set(), game
    assert levels.earned(GAME, {"steady": [90, 90, 90, 90]}) == set()  # 4 parties seulement
    assert levels.earned(GAME, {"steady": [90, 90, 79, 90, 90]}) == set()
    assert levels.earned(GAME, {"hands": 999, "podiums": 2, "kinds": {"holdem", "duo"}}) == set()


# ---------- Dans la base ----------


def test_levels_come_with_the_review_and_stay(store):
    ana = store.signup("Ana", "secret-123", True)[0]["id"]
    assert store.record_game(ana, reviewed(10, 9)) == {"titles": [], "level": None}  # précision pas encore mesurée
    assert store.record_game(ana, reviewed(10, 9))["level"] == 1  # 20 décisions à 90 %, 120 mains : initié
    for _ in range(2):
        assert store.record_game(ana, reviewed(10, 9))["level"] is None
    assert store.record_game(ana, reviewed(10, 9))["level"] == 2  # 300 mains : régulier
    award = store.record_game(ana, reviewed(100, 0))  # une partie ratée
    level = store.profile(ana)["level"]
    assert award["level"] is None and level["index"] == 2  # un niveau atteint reste acquis
    assert level["precision"] == 0 and level["sample"] == 100 and level["hands"] == 360
    # Les autres jeux et les parties sans review ne changent pas la précision.
    store.record_game(ana, {**GAME, "game": "duo", "important": None, "well_played": None})
    assert store.profile(ana)["level"]["hands"] == 360


def test_nicknames_are_kept_and_one_can_be_worn(store):
    account, token, _ = store.signup("Ana", "secret-123", True)
    ana = account["id"]
    with pytest.raises(AccountError):
        store.set_title(ana, "comete")  # pas encore gagné
    award = store.record_game(ana, {**GAME, "mode": "sng", "place": 1, "players": 6, "knockouts": 3})
    assert award["titles"] == ["comete", "tempete"]
    assert store.record_game(ana, {**GAME, "mode": "sng", "place": 1, "players": 6})["titles"] == []  # déjà là
    store.set_title(ana, "tempete")
    assert store.session(token)["title"] == "tempete"
    titles = {title["key"]: title for title in store.profile(ana)["titles"]}
    assert titles["comete"]["earned"] and titles["couronne"]["earned"] is None
    assert titles["tempete"]["name"] == "la Tempête"
    store.set_title(ana, None)
    assert store.session(token)["title"] is None


def test_an_older_base_gets_the_new_columns(tmp_path):
    path = tmp_path / "ancienne.db"
    old = sqlite3.connect(path)
    old.executescript("""
        CREATE TABLE accounts (id INTEGER PRIMARY KEY, name TEXT NOT NULL, name_key TEXT NOT NULL UNIQUE,
            password TEXT NOT NULL, recovery TEXT NOT NULL, created TEXT NOT NULL);
        CREATE TABLE games (id INTEGER PRIMARY KEY, account INTEGER NOT NULL, played TEXT NOT NULL,
            game TEXT NOT NULL, mode TEXT NOT NULL, hands INTEGER NOT NULL, net INTEGER NOT NULL, place INTEGER,
            players INTEGER NOT NULL, accuracy INTEGER);
        INSERT INTO accounts VALUES (1, 'Ana', 'ana', 'x', 'y', '2026-01-01T00:00:00+00:00');
        INSERT INTO games VALUES (1, 1, '2026-01-01T00:00:00+00:00', 'holdem', 'free', 40, 350, NULL, 5, 80);
    """)
    old.close()
    database = Accounts(path)
    try:
        profile = database.profile(1)
        assert profile["level"]["index"] == 0 and profile["stats"]["games"] == 1 and profile["account"]["title"] is None
        award = database.record_game(1, reviewed(30, 30))
        assert award == {"titles": ["boussole"], "level": 1}  # 100 mains de Hold'em, 100 % sur 30 décisions
    finally:
        database.close()


# ---------- Aux tables ----------


def test_the_worn_nickname_shows_at_the_table(client):
    data = client.post("/api/account/signup", json={"name": "Ana", "password": "secret-123", "adult": True}).json()
    headers = {"Authorization": f"Bearer {data['token']}"}
    assert client.post("/api/account/title", json={"title": "comete"}, headers=headers).status_code == 400
    assert client.post("/api/account/title", json={"title": "inconnu"}, headers=headers).status_code == 400
    server.store().record_game(data["account"]["id"], {**GAME, "mode": "sng", "place": 1, "players": 4})
    assert client.post("/api/account/title", json={"title": "comete"}, headers=headers).status_code == 200
    code = client.post("/api/rooms", json={}).json()["code"]
    with client.websocket_connect("/ws") as ws:
        ws.send_json({"code": code, "session": data["token"]})
        assert ws.receive_json()["type"] == "welcome"
        me = ws.receive_json()["table"]["players"][0]
        assert me["title"] == "la Comète" and me["level"] == "débutant"
    profile = client.get("/api/account", headers=headers).json()
    assert profile["account"]["title"] == "comete"
    assert [title["key"] for title in profile["titles"] if title["earned"]] == ["comete"]
    assert client.post("/api/account/title", json={"title": None}, headers=headers).json() == {"title": None}


def test_what_is_won_is_announced_at_the_table():
    sent = []

    class Socket:
        async def send_json(self, data):
            sent.append(data)

    async def run():
        room = Room("ANNONCE")
        member = room.join("Ana")
        member.account = 5
        member.socket = Socket()
        server.rooms[room.code] = room
        try:
            server.announce(5, {"titles": ["comete", "tempete"], "level": 2})
            for _ in range(20):
                await asyncio.sleep(0)
        finally:
            server.rooms.pop(room.code)
        assert member.level == "régulier"

    asyncio.run(run())
    assert sent == [{"type": "award", "level": "régulier", "titles": ["la Comète", "la Tempête"]}]


def test_the_review_gives_its_numbers_to_the_result():
    report = {"accuracy": 75, "important": 4,
              "counts": {"brilliant": 1, "best": 1, "great": 1, "good": 5, "inaccuracy": 1, "mistake": 0,
                         "blunder": 0}}
    assert review_numbers(report) == {"accuracy": 75, "important": 4, "well_played": 3, "brilliant": 1}
    assert review_numbers(None) == {"accuracy": None}
