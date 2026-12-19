"""Tournois : horaires, tables, éliminations, équilibre des tables, fin et calendrier."""

import asyncio
import random
from datetime import datetime, timedelta, timezone

import pytest
from fastapi.testclient import TestClient

from poker import accounts as accounts_module
from poker import server
from poker.accounts import Accounts, parse_stamp
from poker.tournament import (SEATS, STACK, Calendar, Tournament, TournamentRoom, label, next_start)

UTC = timezone.utc
EVENING = datetime(2026, 12, 19, 20, 30, tzinfo=UTC)  # 21 h 30 à Paris, en hiver


@pytest.fixture(autouse=True)
def fast_hash(monkeypatch):
    monkeypatch.setattr(accounts_module, "SCRYPT_N", 2**8)  # le vrai coût ralentirait les tests


def make(players, speed=1, seed=3):
    rooms = {}

    def new_room(tournament, number):
        room = TournamentRoom(f"TABLE{number}", tournament, number, speed)
        rooms[room.code] = room
        return room

    tournament = Tournament(1, EVENING, players, new_room, speed=speed, rng=random.Random(seed))
    out = []
    tournament.on_out = lambda _, entry: out.append((entry.name, entry.place))
    return tournament, out


def finish_hand(room):
    """Tout le monde se couche ou checke : la main se termine, sans timer."""
    table = room.table
    while table.hand_running:
        legal = table.legal_actions(table.turn)
        table.act(table.turn, "check" if legal["check"] else "fold")


def bust(tournament, room, count):
    """Les count premiers bots en course de cette table perdent leurs jetons."""
    names = []
    for pid in [pid for pid in room.seated() if tournament.entries[pid].bot][:count]:
        room.table.players[pid].stack = 0
        names.append(tournament.entries[pid].name)
    return names


def total_chips(tournament):
    return sum(tournament.chips(entry) for entry in tournament.alive())


# ---------- Horaires ----------


def test_one_tournament_a_day_at_half_past_nine_in_paris():
    morning = datetime(2026, 12, 19, 9, 0, tzinfo=UTC)
    assert next_start(morning, busy=False) == EVENING
    assert next_start(EVENING, busy=False) == EVENING + timedelta(days=1)  # celui de l'heure est parti
    summer = datetime(2026, 7, 1, 9, 0, tzinfo=UTC)
    assert next_start(summer, busy=False) == datetime(2026, 7, 1, 19, 30, tzinfo=UTC)  # heure d'été
    assert label(EVENING) == "Tournoi de 21 h 30"


def test_three_a_day_once_one_filled_without_bots():
    noon = datetime(2026, 12, 19, 11, 0, tzinfo=UTC)  # midi à Paris
    assert label(next_start(noon, busy=True)) == "Tournoi de 13 h"
    afternoon = datetime(2026, 12, 19, 13, 0, tzinfo=UTC)
    assert label(next_start(afternoon, busy=True)) == "Tournoi de 18 h"
    night = datetime(2026, 12, 19, 22, 0, tzinfo=UTC)
    assert next_start(night, busy=True) == datetime(2026, 12, 20, 12, 0, tzinfo=UTC)


# ---------- Tables ----------


def test_bots_fill_the_seats_and_tables_of_six_start_together():
    tournament, _ = make([(7, "Ana"), (8, "Ben")])
    tournament.start()
    assert len(tournament.entries) == SEATS and len(tournament.rooms) == 3
    assert [len(room.members) for room in tournament.rooms] == [6, 6, 6]
    names = [entry.name for entry in tournament.entries.values()]
    assert len(set(names)) == SEATS
    assert sum(not entry.bot for entry in tournament.entries.values()) == 2
    for room in tournament.rooms:
        assert room.table.hand_running and room.clock is tournament.clock
        for member in room.members.values():
            assert member.away is (not member.bot)  # absent tant qu'il n'a pas ouvert sa table
    assert total_chips(tournament) == SEATS * STACK


def test_players_out_get_their_place_and_watch_their_table():
    tournament, out = make([(7, "Ana")])
    tournament.start()
    room = tournament.rooms[0]
    finish_hand(room)
    names = bust(tournament, room, 2)
    tournament.hand_over(room)
    assert sorted(place for _, place in out) == [17, 18]
    assert {name for name, _ in out} == set(names)
    assert len(tournament.alive()) == 16
    # À la main suivante, ils quittent la table ; un humain la regarde.
    gone = [pid for pid in room.members if tournament.entries[pid].place]
    room._start_hand()
    assert not any(pid in room.table.players for pid in gone)


def test_tables_balance_then_the_extra_one_breaks():
    tournament, _ = make([(7, "Ana")], seed=5)
    tournament.start()
    first, second, third = tournament.rooms
    for room in tournament.rooms:
        finish_hand(room)
    bust(tournament, first, 2)
    tournament.hand_over(first)
    # 4, 6, 6 : la table 2 envoie un joueur à la table 1 avant sa main.
    second._start_hand()
    assert [len(room.seated()) for room in tournament.rooms] == [5, 5, 6]
    finish_hand(second)
    # 12 joueurs tiennent sur 2 tables : la moins remplie est cassée quand elle est entre deux mains.
    bust(tournament, second, 2)
    tournament.hand_over(second)
    bust(tournament, third, 2)
    finish_hand(third)
    tournament.hand_over(third)
    assert len(tournament.alive()) == 12
    second._start_hand()
    assert second.retired and not second.seated()
    assert sorted(len(room.seated()) for room in tournament.tables()) == [6, 6]


def test_the_next_big_blind_is_the_one_who_moves():
    tournament, _ = make([], seed=2)
    tournament.start()
    room = tournament.rooms[0]
    finish_hand(room)
    table = room.table
    order = [p.pid for p in table._ordered(table.button + 1)]
    assert room.next_big_blind() == order[2]


def test_who_just_arrived_leaves_only_if_nobody_else_can():
    tournament, _ = make([], seed=2)
    tournament.start()
    room = tournament.rooms[0]
    finish_hand(room)
    table = room.table
    order = [p.pid for p in table._ordered(table.button + 1)]
    assert room.next_big_blind(spare=[order[2]]) == order[3]
    assert room.next_big_blind(spare=order) == order[2]  # personne d'autre : il repart quand même


def test_a_moved_player_plays_a_hand_before_moving_again():
    tournament, _ = make([(7, "Ana")], seed=5)
    tournament.start()
    first, second, third = tournament.rooms
    for room in tournament.rooms:
        finish_hand(room)
    bust(tournament, first, 2)
    tournament.hand_over(first)
    second._start_hand()  # 4, 6, 6 : la table 2 envoie un joueur à la table 1
    newcomer = next(entry for entry in tournament.alive() if entry.new_here)
    assert newcomer.room is first
    finish_hand(second)
    bust(tournament, second, 2)
    tournament.hand_over(second)  # 5, 3, 6 : la table 1 doit en renvoyer un
    seats = sorted(p.seat for p in first.table.players.values())
    mine = seats.index(first.table.players[newcomer.pid].seat)
    first.table.button = seats[(mine - 3) % len(seats)]  # il serait la prochaine grosse blind
    first._start_hand()
    assert newcomer.room is first, "il vient d'arriver : un autre part à sa place"
    assert [len(room.seated()) for room in tournament.rooms] == [4, 4, 6]
    assert not newcomer.new_here  # il joue cette main : la prochaine fois, il peut partir


def test_knockouts_count_as_soon_as_they_happen():
    tournament, _ = make([(7, "Ana")], seed=5)
    tournament.start()
    entry = tournament.entry_of(7)
    entry.knockouts = 1  # à une table quittée
    entry.room.table.players[entry.pid].knockouts = 2  # à sa table, avant de la quitter
    assert tournament.counts(entry) == (entry.wins, 3)


def test_leaving_the_table_is_abandoning():
    tournament, out = make([(7, "Ana")])
    tournament.start()
    entry = tournament.entry_of(7)
    room = entry.room
    member = room.members[entry.pid]
    room.leave(member)
    assert out[0] == ("Ana", 18) and entry.place == 18
    assert entry.pid not in room.members
    # Plus aucun humain : les bots sont classés selon leurs jetons, le tournoi est fini.
    assert tournament.state == "finished" and tournament.by_chips
    assert sorted(e.place for e in tournament.entries.values()) == list(range(1, SEATS + 1))


def test_a_whole_tournament_plays_out_to_one_winner():
    async def run():
        players = [(index, f"Joueur {index}") for index in range(1, SEATS + 1)]
        tournament, out = make(players, speed=0.001, seed=11)
        finished = []
        tournament.on_finish = finished.append
        tournament.start()
        for room in tournament.rooms:
            for member in room.members.values():
                member.bot = True  # des « humains » joués par le serveur
        seen_tables = {len(tournament.tables())}
        for _ in range(1200):
            if tournament.state == "finished":
                break
            seen_tables.add(len(tournament.tables()))
            await asyncio.sleep(0.01)
        assert tournament.state == "finished", f"{len(tournament.alive())} encore en course"
        assert finished == [tournament]
        places = sorted(place for _, place in out)
        assert places == list(range(1, SEATS + 1))  # chacun a sa place, une seule fois
        winner = next(e for e in tournament.entries.values() if e.place == 1)
        assert winner.chips == SEATS * STACK  # aucun jeton perdu en route
        assert seen_tables >= {3, 1}
        final = tournament.tables()
        assert len(final) == 1
        for _ in range(200):
            if final[0].state == "ended":
                break
            await asyncio.sleep(0.01)
        assert final[0].summary["ranking"][0]["name"] == winner.name
        assert final[0].summary["by_chips"] is False  # joué jusqu'au bout
        for room in tournament.rooms:
            room.close()

    asyncio.run(run())


# ---------- Calendrier ----------


def upcoming():
    """Le prochain vrai tournoi : s'inscrire n'est possible qu'avant son heure."""
    return next_start(datetime.now(UTC), busy=False)


@pytest.fixture
def store():
    database = Accounts(":memory:")
    yield database
    database.close()


def test_the_calendar_plans_starts_and_cancels(store):
    rooms, results = {}, []
    calendar = Calendar(lambda: store, rooms, lambda account, result: results.append((account, result)))
    soon = upcoming()
    calendar.tick(soon - timedelta(hours=3))
    planned = store.tournaments(soon - timedelta(days=1), soon + timedelta(hours=1))
    assert [parse_stamp(row["starts"]) for row in planned] == [soon]
    tid = planned[0]["id"]
    ana = store.signup("Ana", "secret-123", True)[0]
    store.register(tid, ana["id"])
    assert calendar.overview(ana["id"], soon - timedelta(hours=3))[0]["mine"] is True
    calendar.tick(soon + timedelta(seconds=3))
    assert store.tournament(tid)["state"] == "running" and store.tournament(tid)["humans"] == 1
    tournament = calendar.live[tid]
    assert len(rooms) == 3 and all(isinstance(room, TournamentRoom) for room in rooms.values())
    item = calendar.overview(ana["id"], soon + timedelta(seconds=3))[0]
    assert item["table"] == tournament.entry_of(ana["id"]).room.code and item["alive"] == SEATS
    with pytest.raises(accounts_module.AccountError):
        store.unregister(tid, ana["id"])
    # Ana abandonne : sa place est gardée sur son compte, et le tournoi se finit entre bots.
    entry = tournament.entry_of(ana["id"])
    entry.room.leave(entry.room.members[entry.pid])
    assert results[0][0] == ana["id"] and results[0][1]["mode"] == "tournament" and results[0][1]["place"] == 18
    assert store.tournament(tid)["state"] == "finished" and store.tournament(tid)["winner"]
    assert store.entries(tid)[0]["place"] == 18
    # Le lendemain : personne n'est inscrit, il est annulé.
    tomorrow = next_start(soon, busy=False)
    calendar.tick(tomorrow + timedelta(seconds=3))
    later = store.tournaments(soon + timedelta(hours=1), tomorrow + timedelta(days=1, hours=2))
    assert [row["state"] for row in later] == ["cancelled", "open"]
    for room in rooms.values():
        room.close()


def test_a_restart_loses_running_tournaments(store):
    calendar = Calendar(lambda: store, {}, lambda *_: None)
    calendar.tick(EVENING - timedelta(hours=1))
    tid = store.tournaments(EVENING - timedelta(days=1), EVENING + timedelta(days=1))[0]["id"]
    store.set_tournament(tid, state="running")
    Calendar(lambda: store, {}, lambda *_: None).tick(EVENING + timedelta(minutes=30))
    assert store.tournament(tid)["state"] == "cancelled"


def test_too_late_after_a_long_stop_it_is_cancelled(store):
    calendar = Calendar(lambda: store, {}, lambda *_: None)
    soon = upcoming()
    calendar.tick(soon - timedelta(hours=1))
    tid = store.tournaments(soon - timedelta(days=1), soon + timedelta(hours=1))[0]["id"]
    ana = store.signup("Ana", "secret-123", True)[0]
    store.register(tid, ana["id"])
    calendar.tick(soon + timedelta(minutes=30))
    assert store.tournament(tid)["state"] == "cancelled" and not calendar.live


# ---------- Serveur ----------


@pytest.fixture
def client():
    server.rooms.clear()
    server.calendar.live.clear()
    for window in (server.SIGNUPS, server.LOGINS, server.NAME_TRIES, server.REGISTRATIONS):
        window.reset()
    server.sockets_per_ip.clear()
    server.accounts = Accounts(":memory:")
    with TestClient(server.app) as test_client:
        yield test_client
    for room in server.rooms.values():
        room.close()
    server.rooms.clear()
    server.calendar.live.clear()
    server.accounts = None


def test_register_then_play_at_the_table_given_by_the_tournament(client):
    signup = client.post("/api/account/signup", json={"name": "Ana", "password": "secret-123", "adult": True}).json()
    auth = {"Authorization": f"Bearer {signup['token']}"}
    soon = upcoming()
    server.calendar.tick(soon - timedelta(hours=2))
    tid = server.store().tournaments(soon - timedelta(days=1), soon + timedelta(hours=1))[0]["id"]
    assert client.post(f"/api/tournaments/{tid}/register").status_code == 401
    detail = client.post(f"/api/tournaments/{tid}/register", headers=auth).json()
    assert detail["mine"] is True and detail["players"] == [{"name": "Ana", "title": None}]
    assert client.post(f"/api/tournaments/{tid}/unregister", headers=auth).json()["mine"] is False
    client.post(f"/api/tournaments/{tid}/register", headers=auth)
    server.calendar.tick(soon + timedelta(seconds=2))
    detail = client.get(f"/api/tournaments/{tid}", headers=auth).json()
    assert detail["state"] == "running" and detail["table"] and len(detail["tables"]) == 3
    with client.websocket_connect("/ws") as ws:
        ws.send_json({"code": detail["table"], "session": signup["token"]})
        assert ws.receive_json()["type"] == "welcome"
        state = ws.receive_json()
        me = next(p for p in state["table"]["players"] if p["pid"] == state["me"])
        assert me["name"] == "Ana" and not state["spectator"]
        assert state["tournament"]["label"] == label(soon) and state["tournament"]["alive"] == SEATS
        ws.send_json({"type": "start"})
        replies = [ws.receive_json() for _ in range(1)]
        while replies[-1]["type"] == "state" and len(replies) < 20:  # un bot a peut-être joué entre-temps
            replies.append(ws.receive_json())
        assert replies[-1] == {"type": "error", "message": "Pas pendant un tournoi."}
    assert client.get("/api/tournaments/999").status_code == 404
