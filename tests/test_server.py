"""Tests du serveur : de vrais messages, comme ceux des téléphones."""

import asyncio
import contextlib

import pytest
from fastapi import WebSocketDisconnect
from fastapi.testclient import TestClient

from poker import server
from poker.accounts import Accounts
from poker.engine import PokerError
from poker.room import EMOTE_GAP, Room, clean_name


@pytest.fixture
def client():
    server.rooms.clear()
    server.CREATIONS.reset()
    server.WRONG_CODES.reset()
    server.EXERCISES.reset()
    server.sockets_per_ip.clear()
    server.accounts = Accounts(":memory:")  # jamais le fichier de la vraie base
    with TestClient(server.app) as test_client:
        yield test_client
    server.accounts = None


def read_until(ws, wanted):
    """Lit les messages jusqu'à celui qui remplit la condition."""
    for _ in range(50):
        data = ws.receive_json()
        if wanted(data):
            return data
    raise AssertionError("message jamais reçu")


def join(ws, code, name):
    ws.send_json({"code": code, "name": name, "adult": True})
    token = ws.receive_json()["token"]
    return token, read_until(ws, lambda d: d["type"] == "state")


def test_full_game_rematch_and_reconnection(client):
    code = client.post("/api/rooms", json={}).json()["code"]
    with client.websocket_connect("/ws") as a, client.websocket_connect("/ws") as b:
        _, state = join(a, code, "Ana")
        assert state["host"] == state["me"]
        token, _ = join(b, code.lower(), "ana")
        b.send_json({"type": "start"})
        assert "hôte" in read_until(b, lambda d: d["type"] == "error")["message"]

        a.send_json({"type": "start"})
        playing = lambda d: d["type"] == "state" and d["state"] == "playing"  # noqa: E731
        sa, sb = read_until(a, playing), read_until(b, playing)
        assert [p["name"] for p in sa["table"]["players"]] == ["Ana", "ana 2"]
        for state in (sa, sb):
            for p in state["table"]["players"]:
                assert (p["cards"] is not None) == (p["pid"] == state["me"])

        # Un clic en retard est refusé.
        a.send_json({"type": "action", "action": "fold", "turn_id": "0-0"})
        assert "tard" in read_until(a, lambda d: d["type"] == "error")["message"]

        a.send_json({"type": "end"})
        a.send_json({"type": "action", "action": "fold", "turn_id": sa["turn_id"]})
        ended = lambda d: d["type"] == "state" and d["state"] == "ended"  # noqa: E731
        summary = read_until(a, ended)["summary"]
        assert [line["net"] for line in summary["ranking"]] == [10, -10]

        a.send_json({"type": "date", "when": "2027-01-08T21:00"})
        b.send_json({"type": "vote", "yes": True})
        read_until(a, lambda d: d["type"] == "state" and d["next_date"] and len(d["next_date"]["yes"]) == 2)
        a.send_json({"type": "rematch"})
        fresh = read_until(a, playing)
        assert sum(p["stack"] + p["bet"] for p in fresh["table"]["players"]) == 2000

        # La même personne revient avec son secret : elle retrouve sa place.
        with client.websocket_connect("/ws") as again:
            again.send_json({"code": code, "token": token})
            assert again.receive_json()["token"] == token
            assert read_until(again, playing)["me"] == sb["me"]


def test_refusals(client):
    code = client.post("/api/rooms", json={}).json()["code"]
    assert client.post("/api/rooms", json={"stack": 7}).status_code == 400
    for hello, expected in [
        ({"code": "XXXXXX", "name": "A", "adult": True}, "fatal"),
        ({"code": code, "name": "A"}, "fatal"),  # âge non confirmé
        ({"code": code, "token": "faux"}, "need_name"),
        ({"code": code, "token": "é", "name": "  ", "adult": True}, "fatal"),
    ]:
        with client.websocket_connect("/ws") as ws:
            ws.send_json(hello)
            assert ws.receive_json()["type"] == expected


def test_bad_messages_do_not_break_the_table(client):
    code = client.post("/api/rooms", json={}).json()["code"]
    with client.websocket_connect("/ws") as ws:
        join(ws, code, "Ana")
        for text in ["pas du json", "[]", '{"type": "nimporte"}', '{"type": "vote"}', "x" * 3000,
                     '{"type": "date", "when": 12}', '{"type": "action", "action": {}}']:
            ws.send_text(text)
            assert read_until(ws, lambda d: True)["type"] == "error"


class FakeSocket:
    def __init__(self):
        self.last = None

    async def send_json(self, data):
        self.last = data

    async def close(self, code=1000):
        pass


def play(scenario):
    """Crée une table à 3 joueurs avec des délais 100 fois plus courts."""

    async def run():
        room = Room("ABCDEF", speed=0.01)
        members = []
        for name in ["A", "B", "C"]:
            member = room.join(name)
            await room.connect(member, FakeSocket())
            members.append(member)
        await room.handle(members[0], {"type": "start"})
        await scenario(room, members)
        room.close()

    asyncio.run(run())


def test_slow_player_is_folded_then_marked_away():
    async def scenario(room, members):
        assert room.table.turn == members[0].pid
        await asyncio.sleep(0.36)  # 30 s de réflexion dépassées : la réserve prend le relais
        assert not room.table.players[members[0].pid].folded
        assert room.view(members[0])["banking"]
        await asyncio.sleep(0.32)  # les 30 s de réserve aussi
        assert room.table.players[members[0].pid].folded
        assert members[0].bank == 0 and not members[0].away
        for _ in range(100):
            if any(m.away for m in members):
                break
            await asyncio.sleep(0.05)
        away = next(m for m in members if m.away)
        await room.handle(away, {"type": "back"})
        assert not away.away

    play(scenario)


def test_disconnected_player_is_folded_and_host_changes():
    async def scenario(room, members):
        await room.disconnect(members[0], members[0].socket)
        await asyncio.sleep(0.18)
        assert room.table.players[members[0].pid].folded
        await asyncio.sleep(0.25)
        assert room.host == members[1].pid

    play(scenario)


def test_reconnecting_does_not_give_more_time():
    async def scenario(room, members):
        before = room._deadline
        await room.connect(members[0], FakeSocket())
        assert room._deadline <= before
        await room.disconnect(members[0], members[0].socket)
        await room.connect(members[0], FakeSocket())
        assert room._deadline <= before

    play(scenario)


def test_player_leaves_during_the_hand():
    async def scenario(room, members):
        room.leave(members[0])
        await room.update()
        assert room.host == members[1].pid
        assert len(members[1].socket.last["table"]["players"]) == 2
        with pytest.raises(PokerError):
            await room.handle(members[1], {"type": "rematch"})

    play(scenario)


# ---------- Bots ----------


def test_bots_play_with_one_human():
    async def run():
        room = Room("ABCDEF", speed=0.01)
        host = room.join("Moi")
        await room.connect(host, FakeSocket())
        guest = room.join("Ami")
        await room.connect(guest, FakeSocket())
        with pytest.raises(PokerError):
            await room.handle(guest, {"type": "add_bot"})  # seul l'hôte peut
        await room.handle(host, {"type": "add_bot"})
        await room.handle(host, {"type": "add_bot"})
        await room.handle(host, {"type": "remove_bot"})  # le dernier arrivé part
        room.leave(guest)
        bots = [m for m in room.members.values() if m.bot]
        assert [b.name for b in bots] == ["Bot Ada"]
        players = host.socket.last["table"]["players"]
        assert [p["bot"] for p in players] == [False, False, True]  # avant le départ de l'ami
        assert players[2]["style"] == "solide" and "style" not in players[0]
        await room.update()
        assert [p["online"] for p in host.socket.last["table"]["players"]] == [True, True]

        await room.handle(host, {"type": "start"})
        # L'humain joue check ou call, le bot joue seul : les mains avancent.
        for _ in range(400):
            if room.table.hand_no >= 3:
                break
            legal = room.table.legal_actions(host.pid)
            if legal:
                action = "check" if legal["check"] else "call"
                await room.handle(host, {"type": "action", "action": action, "turn_id": room.turn_id})
            await asyncio.sleep(0.01)
        assert room.table.hand_no >= 3
        assert not host.away
        total = sum(p.stack for p in room.table.players.values()) + room.table.pot
        recharges = sum(p.recharges for p in room.table.players.values())
        assert total == 1000 * (2 + recharges)

        # Sans humain présent, les bots ne continuent pas tout seuls.
        await room.disconnect(host, host.socket)
        assert room._present_with_chips() == 0
        with pytest.raises(PokerError):
            room.remove_bot("inconnu")
        room.close()

    asyncio.run(run())


# ---------- Réglages, blinds qui montent et sit and go ----------


def test_host_changes_settings_in_the_lobby(client):
    assert client.post("/api/rooms", json={"mode": "poker"}).status_code == 400
    assert client.post("/api/rooms", json={"level_time": 7}).status_code == 400
    code = client.post("/api/rooms", json={"mode": "sng", "stack": 1500}).json()["code"]
    with client.websocket_connect("/ws") as a, client.websocket_connect("/ws") as b:
        _, state = join(a, code, "Ana")
        assert state["settings"]["mode"] == "sng" and state["level"]["blinds"] == [10, 20]
        assert state["table"]["players"][0]["stack"] == 1500
        join(b, code, "Bob")
        b.send_json({"type": "settings", "stack": 2000})
        assert "hôte" in read_until(b, lambda d: d["type"] == "error")["message"]
        for wrong in [{"stack": 7}, {"rising": 1}, {"couleur": "rouge"}]:
            a.send_json({"type": "settings", **wrong})
            assert read_until(a, lambda d: d["type"] == "error")
        a.send_json({"type": "settings", "mode": "free", "stack": 5000, "rising": True, "level_time": 3})
        state = read_until(a, lambda d: d["type"] == "state" and d["settings"]["stack"] == 5000)
        assert state["settings"]["mode"] == "free" and state["level"]["minutes"] == 3
        assert all(p["stack"] == 5000 for p in state["table"]["players"])


def test_rising_blinds_in_free_play():
    async def run():
        room = Room("ABCDEF", {"rising": True, "level_time": 3})
        a, b = room.join("A"), room.join("B")
        await room.connect(a, FakeSocket())
        await room.connect(b, FakeSocket())
        await room.handle(a, {"type": "start"})
        assert room.table.big_blind == 20 and a.socket.last["level"]["number"] == 1
        room.clock.elapsed += 6.5 * 60  # deux niveaux de 3 minutes passent
        turn = room.members[room.table.turn]
        await room.handle(turn, {"type": "action", "action": "fold", "turn_id": room.turn_id})
        assert a.socket.last["level"]["number"] == 3
        room._start_hand()
        assert (room.table.small_blind, room.table.big_blind) == (25, 50)
        # Une recharge ou un nouveau venu reçoit toujours 50 grosses blinds.
        assert room._fresh_stack() == 2500
        late = room.join("Retard")
        assert room.table.players[late.pid].stack == 2500
        room.close()

    asyncio.run(run())


def test_sit_and_go_starts_when_the_table_is_full():
    async def run():
        room = Room("ABCDEF", {"mode": "sng"})
        host = room.join("Hôte")
        await room.connect(host, FakeSocket())
        for _ in range(7):
            await room.handle(host, {"type": "add_bot"})
        assert room.state == "lobby"
        await room.handle(host, {"type": "add_bot"})  # 9e joueur
        assert room.state == "playing"
        late = room.join("Retard")  # trop tard pour s'asseoir : il regarde
        assert late.spectator and late.pid not in room.table.players
        with pytest.raises(PokerError):
            room.sit(late)
        room.close()

    asyncio.run(run())


def test_sit_and_go_is_played_to_the_end():
    async def run():
        room = Room("ABCDEF", {"mode": "sng"}, speed=0.01)
        members = []
        for name in ["A", "B", "C"]:
            member = room.join(name)
            await room.connect(member, FakeSocket())
            members.append(member)
        await room.handle(members[0], {"type": "start"})
        with pytest.raises(PokerError):
            await room.handle(members[0], {"type": "recharge"})
        # Tout le monde part à tapis jusqu'à ce qu'il ne reste qu'un joueur.
        for _ in range(3000):
            if room.state == "ended":
                break
            table = room.table
            if table.hand_running:
                legal = table.legal_actions(table.turn)
                if "raise" in legal:
                    move = {"action": "raise", "amount": legal["raise"]["max"]}
                else:
                    move = {"action": "call" if legal["call"] else "check"}
                member = room.members[table.turn]
                await room.handle(member, {"type": "action", **move, "turn_id": room.turn_id})
            else:
                await asyncio.sleep(0.01)
        assert room.state == "ended"
        ranking = room.summary["ranking"]
        assert [line["place"] for line in ranking] == [1, 2, 3]
        winner = next(p for p in room.table.players.values() if p.name == ranking[0]["name"])
        assert winner.stack == 3000
        assert room.summary["mode"] == "sng"
        room.close()

    asyncio.run(run())


def test_sit_and_go_ends_when_no_human_is_left():
    async def run():
        room = Room("ABCDEF", {"mode": "sng"}, speed=0.01)
        human = room.join("Moi")
        await room.connect(human, FakeSocket())
        await room.handle(human, {"type": "add_bot"})
        await room.handle(human, {"type": "add_bot"})
        quitter = room.join("Parti")
        await room.connect(quitter, FakeSocket())
        await room.handle(human, {"type": "start"})
        room.leave(quitter)  # abandonner donne la place actuelle
        assert room.places[quitter.pid]["place"] == 4
        while room.table.hand_running:
            legal = room.table.legal_actions(room.table.turn)
            room.table.act(room.table.turn, "check" if legal["check"] else "fold")
        bots = [p for p in room.table.players.values() if p.pid != human.pid]
        bots[0].stack += room.table.players[human.pid].stack
        room.table.players[human.pid].stack = 0
        await room.update()
        assert room.places[human.pid]["place"] == 3
        for _ in range(100):
            if room.state == "ended":
                break
            await asyncio.sleep(0.01)
        ranking = room.summary["ranking"]
        assert [line["name"] for line in ranking] == [bots[0].name, bots[1].name, "Moi", "Parti"]
        room.close()

    asyncio.run(run())


def test_time_bank_is_only_used_after_the_normal_time():
    async def scenario(room, members):
        first = members[0]
        await asyncio.sleep(0.40)  # 30 s de temps normal, puis 10 s de réserve
        await room.handle(first, {"type": "action", "action": "fold", "turn_id": room.turn_id})
        assert 15 < first.bank < 25
        assert not first.away and first.timeouts == 0

    play(scenario)


def test_room_creation_is_limited_per_address(client):
    for _ in range(server.CREATIONS.limit):
        assert client.post("/api/rooms", json={}).status_code == 200
    refused = client.post("/api/rooms", json={})
    assert refused.status_code == 429 and "minutes" in refused.json()["detail"]


def test_wrong_codes_are_limited_per_address(client):
    code = client.post("/api/rooms", json={}).json()["code"]
    for _ in range(server.WRONG_CODES.limit):
        with client.websocket_connect("/ws") as ws:
            ws.send_json({"code": "ZZZZZZ", "name": "A", "adult": True})
            assert ws.receive_json()["type"] == "fatal"
    # Même le bon code est refusé un moment : deviner un code ne paie plus.
    with client.websocket_connect("/ws") as ws:
        message = ws.receive_json()
        assert message["type"] == "fatal" and "codes faux" in message["message"]
    with client.websocket_connect("/ws") as ws:
        ws.send_json({"code": code, "name": "A", "adult": True})
        assert ws.receive_json()["type"] == "fatal"


def test_message_flood_closes_the_connection(client):
    code = client.post("/api/rooms", json={}).json()["code"]
    with client.websocket_connect("/ws") as ws:
        join(ws, code, "Ana")
        for _ in range(server.MESSAGE_BURST * 2):
            ws.send_json({"type": "vote"})
        with pytest.raises(WebSocketDisconnect) as closed:
            for _ in range(500):
                ws.receive_json()
        assert closed.value.code == 1008


def test_too_many_connections_from_one_address(client):
    with contextlib.ExitStack() as stack:
        for _ in range(server.MAX_SOCKETS_PER_IP):
            stack.enter_context(client.websocket_connect("/ws"))
        with pytest.raises(WebSocketDisconnect):
            with client.websocket_connect("/ws"):
                pass
    assert not server.sockets_per_ip


def test_unused_rooms_are_cleaned_sooner(client):
    used = client.post("/api/rooms", json={}).json()["code"]
    unused = client.post("/api/rooms", json={}).json()["code"]
    server.rooms[used].join("Ana")
    for room in server.rooms.values():
        room.empty_since -= server.UNUSED_ROOM_LIFETIME + 1
    server.clean_rooms()
    assert used in server.rooms and unused not in server.rooms


def test_security_headers_and_private_lan_address(client):
    page = client.get("/")
    assert "frame-ancestors 'none'" in page.headers["content-security-policy"]
    assert page.headers["x-content-type-options"] == "nosniff"
    assert client.get("/api/lan").json() == {"address": None}  # pas depuis cet ordinateur


def test_names_are_cleaned():
    assert clean_name("  Ana\u202e\u200b   Lou ") == "Ana Lou"
    assert clean_name("e\u0301\u0301\u0301\u0301") == "é\u0301"
    assert clean_name("\x00\x07") == ""
    assert clean_name("Léa 🃏") == "Léa 🃏"


def test_spectators_see_only_what_is_public():
    async def run():
        room = Room("ABCDEF", {"mode": "sng"}, speed=0.01)
        a, b = room.join("A"), room.join("B")
        for member in (a, b):
            await room.connect(member, FakeSocket())
        await room.handle(a, {"type": "start"})
        fan = room.join("Fan")
        socket = FakeSocket()
        await room.connect(fan, socket)
        assert fan.spectator and room.find_by_token(fan.token) is fan
        view = socket.last
        assert view["spectator"] and not view["can_sit"] and view["spectators"] == 1
        assert view["table"]["actions"] == {} and view["table"]["my_hand"] == ""
        assert all(p["cards"] is None for p in view["table"]["players"])
        assert all(p["cards"] is None for hand in view["table"]["history"] for p in hand["players"].values())
        for message in ({"type": "action", "action": "fold", "turn_id": room.turn_id}, {"type": "emote", "emote": "clap"}):
            with pytest.raises(PokerError):
                await room.handle(fan, message)
        # À l'abattage, il voit les cartes montrées, comme les joueurs.
        for _ in range(50):
            if room.table.phase == "showdown":
                break
            legal = room.table.legal_actions(room.table.turn)
            player = room.members[room.table.turn]
            await room.handle(player, {"type": "action", "action": "check" if legal["check"] else "call", "turn_id": room.turn_id})
        shown = [p for p in socket.last["table"]["players"] if p["cards"]]
        assert len(shown) == 2
        room.leave(fan)
        assert not room.spectators
        room.close()

    asyncio.run(run())


def test_a_spectator_takes_a_free_seat():
    async def run():
        room = Room("ABCDEF")
        host = room.join("Hôte")
        await room.connect(host, FakeSocket())
        for _ in range(8):
            await room.handle(host, {"type": "add_bot"})
        fan = room.join("hôte")  # table pleine : il regarde, avec un autre pseudo
        await room.connect(fan, FakeSocket())
        assert fan.spectator and fan.name == "hôte 2"
        with pytest.raises(PokerError):
            await room.handle(fan, {"type": "sit"})
        with pytest.raises(PokerError):
            await room.handle(host, {"type": "add_bot"})
        await room.handle(host, {"type": "remove_bot"})
        assert room.view(fan)["can_sit"]
        await room.handle(fan, {"type": "sit"})
        assert not fan.spectator and fan.pid in room.table.players and not room.spectators
        assert room.table.players[fan.pid].stack == 1000
        room.close()

    asyncio.run(run())


def test_emotes_reach_everyone_but_not_too_often():
    async def run():
        room = Room("ABCDEF", speed=0.01)
        a, b = room.join("A"), room.join("B")
        sockets = [FakeSocket(), FakeSocket()]
        for member, socket in zip((a, b), sockets):
            await room.connect(member, socket)
        await room.handle(a, {"type": "emote", "emote": "clap"})
        assert sockets[1].last == {"type": "emote", "pid": a.pid, "emote": "clap", "special": False}
        with pytest.raises(PokerError):
            await room.handle(a, {"type": "emote", "emote": "laugh"})  # trop tôt
        with pytest.raises(PokerError):
            await room.handle(b, {"type": "emote", "emote": "<script>"})
        await asyncio.sleep(EMOTE_GAP * room.speed)
        await room.handle(a, {"type": "emote", "emote": "laugh"})
        assert sockets[0].last["emote"] == "laugh"
        room.close()

    asyncio.run(run())


def test_spectator_through_the_server(client):
    code = client.post("/api/rooms", json={"mode": "sng"}).json()["code"]
    with client.websocket_connect("/ws") as a, client.websocket_connect("/ws") as b:
        join(a, code, "Ana")
        join(b, code, "Bob")
        a.send_json({"type": "start"})
        read_until(a, lambda d: d["type"] == "state" and d["state"] == "playing")
        with client.websocket_connect("/ws") as fan:
            token, state = join(fan, code, "Fan")
            assert state["spectator"] and not any(p["cards"] for p in state["table"]["players"])
        # Il revient avec son secret : toujours spectateur.
        with client.websocket_connect("/ws") as fan:
            fan.send_json({"code": code, "token": token})
            assert fan.receive_json()["token"] == token
            assert read_until(fan, lambda d: d["type"] == "state")["spectator"]


def test_each_player_gets_a_private_review_at_the_end():
    async def run():
        room = Room("ABCDEF", speed=0.01)
        a, b = room.join("A"), room.join("B")
        sockets = [FakeSocket(), FakeSocket()]
        for member, socket in zip((a, b), sockets):
            await room.connect(member, socket)
        await room.handle(a, {"type": "add_bot"})
        await room.handle(a, {"type": "start"})
        fan_socket = FakeSocket()
        for _ in range(3):  # quelques mains, puis l'hôte arrête
            hand = room.table.hand_no
            for _ in range(200):
                if room.table.hand_no != hand or room.state != "playing":
                    break
                turn = room.table.turn
                if turn in (a.pid, b.pid):
                    legal = room.table.legal_actions(turn)
                    await room.handle(room.members[turn], {"type": "action", "turn_id": room.turn_id,
                                                           "action": "check" if legal["check"] else "call"})
                else:
                    await asyncio.sleep(0.02)
        await room.handle(a, {"type": "end"})
        for _ in range(300):
            if room.state == "ended":
                break
            turn = room.table.turn
            if turn in (a.pid, b.pid):
                legal = room.table.legal_actions(turn)
                await room.handle(room.members[turn], {"type": "action", "turn_id": room.turn_id,
                                                       "action": "check" if legal["check"] else "call"})
            else:
                await asyncio.sleep(0.02)
        assert room.state == "ended"
        fan = room.join("Fan")
        await room.connect(fan, fan_socket)
        for _ in range(200):
            if not room.reviewing:
                break
            await asyncio.sleep(0.01)
        mine, theirs = room.view(a)["review"], room.view(b)["review"]
        assert mine and theirs and mine is not theirs
        assert mine["decisions"] > 0 and set(mine["counts"]) >= {"best", "blunder"}
        bot = next(pid for pid, m in room.members.items() if m.bot)
        assert bot not in room.reviews and room.view(fan)["review"] is None
        assert sockets[0].last["review"] == mine  # envoyée dès qu'elle est prête
        assert "details" not in mine and "hands" not in mine  # le détail ne part qu'à la demande

        await room.handle(a, {"type": "review_details"})
        detail = sockets[0].last
        assert detail["type"] == "review_details" and len(detail["details"]) == mine["detail_count"]
        for view in detail["hands"].values():
            # Ses cartes, et celles des autres seulement si elles ont été montrées.
            assert a.pid not in view["shown"]
            assert set(view["shown"]) <= set(view["hands"])
        with pytest.raises(PokerError):
            await room.handle(fan, {"type": "review_details"})
        room.close()

    asyncio.run(run())
