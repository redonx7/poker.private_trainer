"""Avatars dessinés : bornes des traits, traits à gagner, compte, joueurs sans compte et tables."""

import pytest
from fastapi.testclient import TestClient

from poker import accounts as accounts_module
from poker import cosmetics, server
from poker.accounts import AccountError, Accounts

GAME = {"game": "holdem", "mode": "sng", "hands": 60, "net": 0, "place": 1, "players": 4, "accuracy": None}
FREE = "2-3-1-1-0-0-1-2-4"
CROWN = "2-3-1-1-0-0-0-6-4"  # couronne : surnom la Couronne
TOP_HAT = "2-3-1-1-0-0-0-4-4"  # haut-de-forme : niveau solide


@pytest.fixture(autouse=True)
def fast_hash(monkeypatch):
    monkeypatch.setattr(accounts_module, "SCRYPT_N", 2**8)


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


@pytest.mark.parametrize("code", ["", "1-2-3", "9-0-0-0-0-0-0-0-0", "0-0-0-0-0-0-0-0-8", "a-0-0-0-0-0-0-0-0",
                                  "0-0-0-0-0-0-0-0--1", "00-0-0-0-0-0-0-0-0-0", None, 12, "0-" * 40])
def test_a_badly_written_avatar_is_refused(code):
    assert cosmetics.parse_avatar(code) is None
    with pytest.raises(ValueError):
        cosmetics.check_avatar(code)


def test_free_traits_are_open_and_the_others_are_won_by_playing():
    assert cosmetics.check_avatar("02-3-1-1-0-0-1-2-4") == FREE  # réécrit proprement
    with pytest.raises(ValueError, match="niveau solide"):
        cosmetics.check_avatar(TOP_HAT, level=2)
    assert cosmetics.check_avatar(TOP_HAT, level=3) == TOP_HAT
    with pytest.raises(ValueError, match="la Couronne"):
        cosmetics.check_avatar(CROWN, level=5)
    assert cosmetics.check_avatar(CROWN, titles={"couronne"}) == CROWN
    assert cosmetics.guest_avatar(CROWN) is None and cosmetics.guest_avatar(FREE) == FREE


def test_the_catalog_says_what_is_open():
    items = {(item["trait"], item["value"]): item for item in cosmetics.catalog(level=3)["avatar"]}
    assert items[("hat", 4)]["open"] and not items[("glasses", 4)]["open"]
    assert items[("glasses", 4)]["need"] == "niveau expert"
    assert items[("hat", 6)]["need"] == "surnom la Couronne"


def test_the_account_keeps_its_avatar(store):
    account, token, _ = store.signup("Ana", "secret-123", True)
    ana = account["id"]
    assert account["avatar"] is None
    assert store.set_avatar(ana, FREE) == FREE
    assert store.session(token)["avatar"] == FREE
    with pytest.raises(AccountError, match="Couronne"):
        store.set_avatar(ana, CROWN)
    store.db.execute("INSERT INTO titles VALUES (?, 'couronne', '2026-12-19')", (ana,))
    assert store.set_avatar(ana, CROWN) == CROWN
    rewards = {(item["trait"], item["value"]): item["open"] for item in store.profile(ana)["rewards"]["avatar"]}
    assert rewards[("hat", 6)] and not rewards[("hat", 4)]


def test_avatars_are_seen_at_the_table(client):
    data = client.post("/api/account/signup", json={"name": "Ana", "password": "secret-123", "adult": True}).json()
    headers = {"Authorization": f"Bearer {data['token']}"}
    assert client.post("/api/account/avatar", json={"avatar": CROWN}, headers=headers).status_code == 400
    assert client.post("/api/account/avatar", json={"avatar": FREE}, headers=headers).json() == {"avatar": FREE}
    rewards = client.get("/api/rewards").json()["avatar"]
    assert rewards and not any(item["open"] for item in rewards)
    code = client.post("/api/rooms", json={}).json()["code"]
    with client.websocket_connect("/ws") as ana, client.websocket_connect("/ws") as ben, \
            client.websocket_connect("/ws") as cleo:
        ana.send_json({"code": code, "session": data["token"]})
        ana.receive_json()
        ben.send_json({"code": code, "name": "Ben", "adult": True, "avatar": "1-4-2-0-1-0-0-0-3"})
        ben.receive_json()
        cleo.send_json({"code": code, "name": "Cléo", "adult": True, "avatar": CROWN})  # pas gagné : ignoré
        cleo.receive_json()
        for _ in range(5):
            state = cleo.receive_json()
            if len(state["table"]["players"]) == 3:
                break
        players = {p["name"]: p.get("avatar") for p in state["table"]["players"]}
        assert players == {"Ana": FREE, "Ben": "1-4-2-0-1-0-0-0-3", "Cléo": None}
        # Un nouvel avatar se voit tout de suite à la table.
        assert client.post("/api/account/avatar", json={"avatar": "5-0-0-2-3-1-3-1-7"}, headers=headers).status_code == 200
        for _ in range(5):
            state = ben.receive_json()
            seen = {p["name"]: p.get("avatar") for p in state["table"]["players"]}
            if seen["Ana"] == "5-0-0-2-3-1-3-1-7":
                break
        assert seen["Ana"] == "5-0-0-2-3-1-3-1-7"


# ---------- Photos de profil ----------

WEBP = b"RIFF\x24\x00\x00\x00WEBPVP8 " + b"\x00" * 40
SVG = b'<svg xmlns="http://www.w3.org/2000/svg"><script>alert(1)</script></svg>'


def test_only_real_small_images_are_kept(store):
    account, token, _ = store.signup("Ana", "secret-123", True)
    ana = account["id"]
    with pytest.raises(AccountError):
        store.set_photo(ana, SVG)
    with pytest.raises(AccountError):
        store.set_photo(ana, b"\xff\xd8\xff" + b"\x00" * cosmetics.PHOTO_MAX)
    url = store.set_photo(ana, WEBP)
    assert store.session(token)["photo"] == url
    assert store.photo(url.rsplit("/", 1)[1]) == ("webp", WEBP)
    second = store.set_photo(ana, b"\x89PNG\r\n\x1a\n" + b"\x00" * 20)
    assert second != url and store.photo(url.rsplit("/", 1)[1]) is None  # nouvelle adresse à chaque photo
    store.delete(ana, "secret-123")
    assert store.photo(second.rsplit("/", 1)[1]) is None  # partie avec le compte


def test_photos_are_served_safely_and_seen_at_the_table(client):
    data = client.post("/api/account/signup", json={"name": "Ana", "password": "secret-123", "adult": True}).json()
    headers = {"Authorization": f"Bearer {data['token']}"}
    assert client.post("/api/account/photo", content=WEBP).status_code == 401
    assert client.post("/api/account/photo", content=SVG, headers=headers).status_code == 400
    big = b"\xff\xd8\xff" + b"\x00" * (cosmetics.PHOTO_MAX + 10)
    assert client.post("/api/account/photo", content=big, headers=headers).status_code == 413
    url = client.post("/api/account/photo", content=WEBP, headers={**headers, "Content-Type": "text/html"}).json()["photo"]
    served = client.get(url)
    assert served.content == WEBP and served.headers["content-type"] == "image/webp"  # le type vient des octets
    assert served.headers["x-content-type-options"] == "nosniff" and "sandbox" in served.headers["content-security-policy"]
    assert client.get("/photos/inconnue").status_code == 404
    code = client.post("/api/rooms", json={}).json()["code"]
    with client.websocket_connect("/ws") as ws:
        ws.send_json({"code": code, "session": data["token"]})
        ws.receive_json()
        assert ws.receive_json()["table"]["players"][0]["photo"] == url
        client.post("/api/account/photo/remove", headers=headers)
        assert "photo" not in ws.receive_json()["table"]["players"][0]
    assert client.get(url).status_code == 404


# ---------- Skins ----------

@pytest.mark.parametrize("code", ["", "0-0-0", "9-0-0-0", "0-0-0-7", "0-a-0-0", None, 3, "0-0-0-0-0"])
def test_badly_written_skins_are_refused(code):
    with pytest.raises(ValueError):
        cosmetics.check_skins(code)
    assert cosmetics.frame_of(code) == 0


def test_skins_are_free_or_won_by_playing():
    assert cosmetics.check_skins("01-2-1-1") == "1-2-1-1"  # libres dès le départ
    with pytest.raises(ValueError, match="niveau maître"):
        cosmetics.check_skins("6-0-0-0", level=4)
    assert cosmetics.check_skins("6-0-0-3", level=5) == "6-0-0-3"
    with pytest.raises(ValueError, match="la Comète"):
        cosmetics.check_skins("7-0-0-0", level=5)
    assert cosmetics.check_skins("7-0-0-0", titles={"comete"}) == "7-0-0-0"
    # Chaque skin à gagner existe bien dans les bornes.
    counts = dict(cosmetics.SKIN_TRAITS)
    assert all(value < counts[key] for key, value in cosmetics.LOCKED_SKINS)


def test_guests_only_wear_a_free_frame():
    assert cosmetics.guest_frame(1) == 1
    assert cosmetics.guest_frame(3) == 0  # halo du maître : à gagner
    assert cosmetics.guest_frame("1") == 0 and cosmetics.guest_frame(True) == 0 and cosmetics.guest_frame(40) == 0


def test_the_account_keeps_its_skins_and_others_see_the_frame(client):
    data = client.post("/api/account/signup", json={"name": "Ana", "password": "secret-123", "adult": True}).json()
    headers = {"Authorization": f"Bearer {data['token']}"}
    assert client.get("/api/account", headers=headers).json()["account"]["skins"] == cosmetics.NO_SKINS
    assert client.post("/api/account/skins", json={"skins": "0-0-0-2"}, headers=headers).status_code == 400
    assert client.post("/api/account/skins", json={"skins": "1-3-0-1"}, headers=headers).status_code == 400
    assert client.post("/api/account/skins", json={"skins": "2-1-1-1"}, headers=headers).json() == {"skins": "2-1-1-1"}
    assert client.get("/api/account", headers=headers).json()["account"]["skins"] == "2-1-1-1"
    skins = client.get("/api/rewards").json()["skins"]
    assert skins and not any(item["open"] for item in skins)
    code = client.post("/api/rooms", json={}).json()["code"]
    with client.websocket_connect("/ws") as ana, client.websocket_connect("/ws") as ben, \
            client.websocket_connect("/ws") as cleo:
        ana.send_json({"code": code, "session": data["token"]})
        ana.receive_json()
        ben.send_json({"code": code, "name": "Ben", "adult": True, "frame": 1})
        ben.receive_json()
        cleo.send_json({"code": code, "name": "Cléo", "adult": True, "frame": 3})  # pas gagné : ignoré
        cleo.receive_json()
        for _ in range(5):
            state = cleo.receive_json()
            if len(state["table"]["players"]) == 3:
                break
        frames = {p["name"]: p.get("frame") for p in state["table"]["players"]}
        assert frames == {"Ana": 1, "Ben": 1, "Cléo": None}
        client.post("/api/account/skins", json={"skins": "2-1-1-0"}, headers=headers)
        for _ in range(5):
            state = ben.receive_json()
            seen = {p["name"]: p.get("frame") for p in state["table"]["players"]}
            if seen["Ana"] is None:
                break
        assert seen["Ana"] is None


# ---------- Réactions spéciales ----------

def test_special_emotes_are_won_by_playing():
    assert cosmetics.special_emotes() == []
    assert cosmetics.special_emotes(level=2) == ["rocket", "handshake"]
    assert "crown" in cosmetics.special_emotes(titles={"couronne"})
    emotes = {item["emote"]: item for item in cosmetics.catalog(level=1)["emotes"]}
    assert emotes["rocket"]["open"] and not emotes["hat"]["open"] and emotes["hat"]["need"] == "niveau maître"


def test_only_won_special_emotes_reach_the_table(client):
    data = client.post("/api/account/signup", json={"name": "Ana", "password": "secret-123", "adult": True}).json()
    server.accounts.db.execute("UPDATE accounts SET level = 3 WHERE id = ?", (data["account"]["id"],))
    code = client.post("/api/rooms", json={}).json()["code"]
    with client.websocket_connect("/ws") as ana, client.websocket_connect("/ws") as ben:
        ana.send_json({"code": code, "session": data["token"]})
        ana.receive_json()
        assert ana.receive_json()["special_emotes"] == ["rocket", "handshake", "ice"]
        ben.send_json({"code": code, "name": "Ben", "adult": True})
        ben.receive_json()
        assert ben.receive_json()["special_emotes"] == []
        ben.send_json({"type": "emote", "emote": "ice"})
        while (message := ben.receive_json())["type"] != "error":
            pass
        assert "niveau solide" in message["message"]
        ana.send_json({"type": "emote", "emote": "ice"})
        while (message := ben.receive_json())["type"] != "emote":
            pass
        assert message["emote"] == "ice" and message["special"] is True


def test_a_guest_changes_the_frame_from_the_table(client):
    code = client.post("/api/rooms", json={}).json()["code"]
    with client.websocket_connect("/ws") as ben:
        ben.send_json({"code": code, "name": "Ben", "adult": True})
        ben.receive_json()
        assert "frame" not in ben.receive_json()["table"]["players"][0]
        ben.send_json({"type": "frame", "frame": 1})
        assert ben.receive_json()["table"]["players"][0]["frame"] == 1
        ben.send_json({"type": "frame", "frame": 3})  # halo du maître : à gagner, ignoré
        assert "frame" not in ben.receive_json()["table"]["players"][0]


# ---------- Les personnages tout faits ----------


def test_a_character_is_a_valid_avatar():
    assert cosmetics.check_avatar("c-0") == "c-0"
    assert cosmetics.check_avatar("c-07") == "c-7"  # réécrit proprement
    assert cosmetics.parse_avatar("c-3") == {"character": 3}
    assert cosmetics.guest_avatar("c-10") == "c-10"


@pytest.mark.parametrize("code", ["c-", "c-99", f"c-{len(cosmetics.CHARACTERS)}", "c--1", "c-²", "c-1a", "C-1", "c-1-2", "c-001"])
def test_an_unknown_character_is_refused(code):
    assert cosmetics.parse_avatar(code) is None
    with pytest.raises(ValueError, match="n'existe pas"):
        cosmetics.check_avatar(code)


def test_odd_digits_are_refused_without_a_crash():
    # « ² » passe str.isdigit() mais pas int() : jamais d'erreur technique.
    with pytest.raises(ValueError, match="n'existe pas"):
        cosmetics.check_avatar("2-3-1-1-0-0-1-²-4")


def test_some_characters_are_earned():
    with pytest.raises(ValueError, match="niveau solide"):
        cosmetics.check_avatar("c-1", level=2)
    assert cosmetics.check_avatar("c-1", level=3) == "c-1"
    assert cosmetics.check_avatar("c-21", level=5) == "c-21"
    assert cosmetics.check_avatar("c-9", titles={"boussole"}) == "c-9"
    assert cosmetics.guest_avatar("c-21") is None


def test_earned_characters_are_in_the_catalog():
    items = [item for item in cosmetics.catalog(level=3)["avatar"] if item["trait"] == "character"]
    assert {item["value"]: item["open"] for item in items} == {1: True, 9: False, 21: False}


def test_an_account_can_pick_a_character(store):
    account, _, _ = store.signup("Ana", "secret-123", True)
    assert store.set_avatar(account["id"], "c-5") == "c-5"
    with pytest.raises(AccountError):
        store.set_avatar(account["id"], "c-21")
