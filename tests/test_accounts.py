"""Comptes : inscription, connexion, code de secours, sessions, bilans et suppression."""

import asyncio
from datetime import timedelta

import pytest
from fastapi.testclient import TestClient

from poker import accounts as accounts_module
from poker import server
from poker.accounts import AccountError, Accounts
from poker.room import Room

GAME = {"game": "holdem", "mode": "free", "hands": 40, "net": 350, "place": None, "players": 5, "accuracy": 80}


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
    for window in (server.CREATIONS, server.WRONG_CODES, server.SIGNUPS, server.LOGINS,
                   server.NAME_TRIES, server.RECOVERIES):
        window.reset()
    server.sockets_per_ip.clear()
    server.accounts = Accounts(":memory:")
    with TestClient(server.app) as test_client:
        yield test_client
    server.accounts = None


def auth(token):
    return {"Authorization": f"Bearer {token}"}


def signup(client, name="Ana", password="secret-123"):
    response = client.post("/api/account/signup", json={"name": name, "password": password, "adult": True})
    assert response.status_code == 200, response.text
    return response.json()


class FakeSocket:
    async def send_json(self, data):
        pass

    async def close(self, code=1000):
        pass


def test_signup_login_and_sessions(store):
    account, token, recovery = store.signup("Ana", "secret-123", True)
    assert account["name"] == "Ana" and len(recovery) == 19
    assert store.session(token)["id"] == account["id"]
    with pytest.raises(AccountError):
        store.signup("ANA", "autre-secret", True)  # le même pseudo, en majuscules
    with pytest.raises(AccountError):
        store.signup("Léo", "court", True)
    with pytest.raises(AccountError):
        store.signup("Léo", "assez-long", False)  # réservé aux adultes
    with pytest.raises(AccountError):
        store.signup("Bot Max", "assez-long", True)
    assert store.signup("Botan", "assez-long", True)[0]["name"] == "Botan"
    with pytest.raises(AccountError):
        store.login("Ana", "mauvais-mot")
    with pytest.raises(AccountError):
        store.login("Personne", "secret-123")
    again, second = store.login("ana", "secret-123")
    assert again["id"] == account["id"] and second != token
    store.logout(token)
    assert store.session(token) is None and store.session(second)["name"] == "Ana"
    assert store.session("x" * 30) is None and store.session(None) is None


def test_secrets_are_never_stored_in_clear(store):
    _, token, recovery = store.signup("Ana", "secret-123", True)
    dump = "\n".join(store.db.iterdump())
    assert "secret-123" not in dump and token not in dump
    assert recovery not in dump and recovery.replace("-", "") not in dump


def test_the_recovery_code_changes_the_password_and_closes_sessions(store):
    _, token, recovery = store.signup("Ana", "secret-123", True)
    with pytest.raises(AccountError):
        store.recover("Ana", "AAAA-BBBB-CCCC-DDDD", "nouveau-123")
    _, fresh_token, fresh = store.recover("Ana", recovery.lower().replace("-", " "), "nouveau-123")
    assert store.session(token) is None and store.session(fresh_token)
    with pytest.raises(AccountError):
        store.login("Ana", "secret-123")
    store.login("Ana", "nouveau-123")
    assert fresh != recovery
    with pytest.raises(AccountError):
        store.recover("Ana", recovery, "encore-1234")  # l'ancien code ne sert plus


def test_unused_sessions_expire(store, monkeypatch):
    _, token, _ = store.signup("Ana", "secret-123", True)
    later = accounts_module.now() + timedelta(days=accounts_module.SESSION_DAYS + 1)
    monkeypatch.setattr(accounts_module, "now", lambda: later)
    assert store.session(token) is None


def test_games_make_the_profile_and_deletion_erases_everything(store):
    account, token, _ = store.signup("Ana", "secret-123", True)
    store.record_game(account["id"], GAME)
    store.record_game(account["id"], {**GAME, "mode": "sng", "hands": 30, "net": 3000, "place": 1, "players": 4,
                                      "accuracy": None})
    store.record_game(account["id"], {**GAME, "game": "duo", "mode": "sng", "hands": 20, "net": -1000, "place": 2,
                                      "players": 2, "accuracy": None})
    profile = store.profile(account["id"])
    stats = profile["stats"]
    assert stats["games"] == 3 and stats["hands"] == 90
    assert stats["free"] == 1 and stats["net"] == 350  # les sit and go se jugent à la place, pas aux jetons
    assert stats["sng"] == 2 and stats["sng_wins"] == 1 and stats["accuracy"] == 80
    assert [game["game"] for game in profile["games"]] == ["duo", "holdem", "holdem"]
    with pytest.raises(AccountError):
        store.delete(account["id"], "mauvais-mot")
    store.delete(account["id"], "secret-123")
    assert store.profile(account["id"]) is None and store.session(token) is None
    store.record_game(account["id"], GAME)  # un compte supprimé ne reçoit plus rien
    assert store.db.execute("SELECT COUNT(*) FROM games").fetchone()[0] == 0


def test_the_account_api(client):
    data = signup(client)
    token = data["token"]
    assert client.get("/api/account").status_code == 401
    profile = client.get("/api/account", headers=auth(token)).json()
    assert profile["account"]["name"] == "Ana" and profile["stats"]["games"] == 0
    assert client.post("/api/account/signup", json={"name": "ana", "password": "secret-123", "adult": True}).status_code == 400
    assert client.post("/api/account/login", json={"name": "Ana", "password": "faux-faux"}).status_code == 400
    other = client.post("/api/account/login", json={"name": "Ana", "password": "secret-123"}).json()["token"]
    assert client.post("/api/account/logout", headers=auth(other)).status_code == 200
    assert client.get("/api/account", headers=auth(other)).status_code == 401
    recovered = client.post("/api/account/recover",
                            json={"name": "Ana", "recovery": data["recovery"], "password": "nouveau-123"}).json()
    assert client.get("/api/account", headers=auth(token)).status_code == 401  # sessions fermées
    token = recovered["token"]
    assert client.post("/api/account/delete", json={"password": "secret-123"}, headers=auth(token)).status_code == 400
    assert client.post("/api/account/delete", json={"password": "nouveau-123"}, headers=auth(token)).status_code == 200
    assert client.get("/api/account", headers=auth(token)).status_code == 401


def test_password_guessing_is_slowed_down(client):
    signup(client)
    codes = [
        client.post("/api/account/login", json={"name": "Ana", "password": f"essai-{i:03}"}).status_code
        for i in range(12)
    ]
    assert codes == [400] * 10 + [429, 429]
    # Même le bon mot de passe attend : sinon on pourrait continuer à deviner.
    assert client.post("/api/account/login", json={"name": "ANA", "password": "secret-123"}).status_code == 429


def test_big_requests_are_refused(client):
    body = b'{"name": "' + b"a" * 10_000 + b'", "password": "x"}'
    response = client.post("/api/account/login", content=body, headers={"Content-Type": "application/json"})
    assert response.status_code == 413


def test_a_signed_in_player_takes_the_account_name_at_the_table(client):
    token = signup(client)["token"]
    code = client.post("/api/rooms", json={}).json()["code"]
    with client.websocket_connect("/ws") as ws:
        ws.send_json({"code": code, "session": token})  # sans pseudo ni âge : le compte suffit
        assert ws.receive_json()["type"] == "welcome"
        state = ws.receive_json()
        assert [p["name"] for p in state["table"]["players"]] == ["Ana"]
    member = next(iter(server.rooms[code].members.values()))
    assert member.account is not None and server.rooms[code].on_result is server.record_result
    with client.websocket_connect("/ws") as ws:
        ws.send_json({"code": code, "session": "pas-une-vraie-session-du-tout"})
        assert ws.receive_json()["type"] == "need_name"


def test_a_finished_game_is_reported_once_for_each_account():
    async def run():
        reported = []
        room = Room("BILANS", speed=0.01)
        room.on_result = lambda account, result: reported.append((account, result))
        ana = room.join("Ana")
        ana.account = 7
        await room.connect(ana, FakeSocket())
        ben = room.join("Ben")  # sans compte
        await room.connect(ben, FakeSocket())
        await room.handle(ana, {"type": "start"})
        await room.handle(room.members[room.table.turn], {"type": "action", "action": "fold", "turn_id": room.turn_id})
        await room.handle(ana, {"type": "end"})
        for _ in range(200):
            if reported:
                break
            await asyncio.sleep(0.02)
        assert [account for account, _ in reported] == [7]
        result = reported[0][1]
        assert result["game"] == "holdem" and result["hands"] == 1 and result["players"] == 2
        assert "accuracy" in result
        # Pour les niveaux et les surnoms : les chiffres de la review et les faits de la partie.
        assert {"important", "well_played", "brilliant", "knockouts", "lowest", "seven_deuce"} <= set(result)
        assert result["knockouts"] == 0 and result["lowest"] > 0
        room.close()
        assert len(reported) == 1

    asyncio.run(run())


def test_leaving_a_running_game_keeps_its_result_once():
    async def run():
        reported = []
        room = Room("PARTIS", {"mode": "sng"}, speed=0.01)
        room.on_result = lambda account, result: reported.append((account, result))
        host = room.join("Moi")
        await room.connect(host, FakeSocket())
        await room.handle(host, {"type": "add_bot"})
        await room.handle(host, {"type": "add_bot"})
        ana = room.join("Ana")
        ana.account = 7
        await room.connect(ana, FakeSocket())
        await room.handle(host, {"type": "start"})
        room.leave(ana)  # abandonner un sit and go donne la place actuelle, et le bilan
        assert [account for account, _ in reported] == [7]
        result = reported[0][1]
        assert result["mode"] == "sng" and result["place"] == 4 and result["players"] == 4
        assert result["hands"] == 1 and result["accuracy"] is None
        room.close()
        assert len(reported) == 1  # pas une deuxième fois à la fermeture

    asyncio.run(run())


def test_a_room_closed_during_the_game_keeps_the_results():
    async def run():
        reported = []
        room = Room("FERMEE", speed=0.01)
        room.on_result = lambda account, result: reported.append((account, result))
        ana = room.join("Ana")
        ana.account = 7
        await room.connect(ana, FakeSocket())
        await room.handle(ana, {"type": "add_bot"})
        await room.handle(ana, {"type": "start"})
        room.close()  # tout le monde est parti sans terminer la partie
        room.close()
        assert [(account, result["mode"], result["place"]) for account, result in reported] == [(7, "free", None)]

    asyncio.run(run())


def test_a_taken_name_is_refused_before_any_hashing(store, monkeypatch):
    store.signup("Ana", "secret-123", True)
    calls = []
    original = accounts_module.hash_secret
    monkeypatch.setattr(accounts_module, "hash_secret", lambda secret: calls.append(1) or original(secret))
    with pytest.raises(AccountError, match="déjà pris"):
        store.signup("ANA", "autre-secret", True)  # même pseudo, autre casse
    assert calls == []  # rien à hacher : un refus ne coûte rien au serveur
