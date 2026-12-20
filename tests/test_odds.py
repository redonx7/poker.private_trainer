"""Chances de gagner pendant un tapis : le calcul, puis la salle qui les envoie."""

import asyncio
import random

from poker import odds
from poker.cards import Card
from poker.room import Room


def cards(text):
    return [Card.from_code(code) for code in text.split()]


ACES_KINGS = {"a": cards("As Ah"), "b": cards("Kd Kc")}


def test_on_the_flop_and_the_turn_the_count_is_exact():
    assert odds.chances(ACES_KINGS, cards("2c 7d 9h")) == {"a": 91.6, "b": 8.4}
    # Au turn, les Rois n'ont plus que 2 cartes sur 44 pour gagner.
    assert odds.chances(ACES_KINGS, cards("2c 7d 9h 3s")) == {"a": 95.5, "b": 4.5}


def test_on_the_river_the_winner_has_everything_and_a_tie_is_shared():
    assert odds.chances(ACES_KINGS, cards("2c 7d 9h 3s Ks")) == {"a": 0.0, "b": 100.0}
    same = {"a": cards("2c 3d"), "b": cards("2h 3s")}
    assert odds.chances(same, cards("Ts Js Qd Kh Ac")) == {"a": 50.0, "b": 50.0}


def test_before_the_flop_the_draws_are_close_to_the_real_odds():
    found = odds.chances(ACES_KINGS, [], rng=random.Random(1))
    # 81,2 % sur tous les tableaux : les Rois ont deux couleurs que les As ne bloquent pas.
    assert 80.5 <= found["a"] <= 82
    assert abs(found["a"] + found["b"] - 100) < 0.2
    three = odds.chances({**ACES_KINGS, "c": cards("8s 9s")}, [], rng=random.Random(1))
    assert abs(sum(three.values()) - 100) < 0.3
    assert three["a"] > three["c"] > three["b"] * 0.9


def test_random_draws_never_claim_a_hand_is_dead():
    # Carré d'As contre 2-3 dépareillés : le 2-3 ne peut plus gagner, mais
    # les tirages ne le prouvent pas : ils restent sous 1 %, sans dire 0.
    found = odds.chances({"a": cards("Ad Ac"), "b": cards("2c 3d")}, cards("As Ah"))
    assert found == {"a": 99.9, "b": 0.1}


def test_the_runout_gives_one_line_per_board_card_and_is_the_same_for_everyone():
    board = cards("2c 7d 9h 3s Ks")
    lines = odds.runout(ACES_KINGS, board, 3)
    assert lines[:3] == [None, None, None]
    assert lines[3] == {"a": 91.6, "b": 8.4}
    assert lines[5] == {"a": 0.0, "b": 100.0}
    preflop = odds.runout(ACES_KINGS, board, 0)
    assert all(line is not None for line in preflop)
    assert preflop == odds.runout(ACES_KINGS, board, 0)  # même main, mêmes chiffres


def test_four_cards_of_a_team_count_together():
    # L'As d'un allié et le 2-3 de l'autre font la quinte avec le 4 et le 5 du tableau.
    team = {"a": cards("As Ah 2d 3d"), "b": cards("Kd Kc Qh Jh")}
    assert odds.chances(team, cards("4c 5h 9c 7s 2s")) == {"a": 100.0, "b": 0.0}


class Socket:
    def __init__(self):
        self.sent = []

    async def send_json(self, data):
        self.sent.append(data)

    async def close(self, code=1000):
        pass


async def all_in(room, members):
    """Chacun met tout son tapis avant le flop."""
    while room.table.hand_running:
        pid = room.table.turn
        member = next(m for m in members if m.pid == pid)
        legal = room.table.legal_actions(pid)
        if "raise" in legal:
            action = {"action": "raise", "amount": legal["raise"]["max"]}
        else:
            action = {"action": "call"}
        await room.handle(member, {"type": "action", **action, "turn_id": room.turn_id})


async def odds_sent(socket, tries=400):
    for _ in range(tries):
        for message in reversed(socket.sent):
            result = message.get("table", {}).get("result") if message.get("type") == "state" else None
            if result and result.get("odds"):
                return result
        await asyncio.sleep(0.02)
    raise AssertionError("les chances ne sont jamais arrivées")


def test_after_an_all_in_the_odds_follow_the_result():
    async def run():
        room = Room("ODDSTS", speed=1)  # assez lent pour que la main suivante attende
        members = []
        for name in ("Ana", "Ben", "Cléo"):
            member = room.join(name)
            await room.connect(member, Socket())
            members.append(member)
        await room.handle(members[0], {"type": "start"})
        await all_in(room, members)
        result = room.table.result
        assert result["runout_from"] == 0
        sent = await odds_sent(members[0].socket)
        live = {p.pid for p in room.table.players.values() if p.live}
        assert len(sent["odds"]) == 6 and all(set(line) == live for line in sent["odds"])
        winners = {w["pid"] for w in result["winners"]}
        assert all(sent["odds"][5][pid] > 0 for pid in winners)
        # Le calcul ne se fait qu'une fois par main.
        task = room._odds_task
        await room.update()
        assert room._odds_task is task
        room.close()

    asyncio.run(run())


def test_without_an_all_in_there_are_no_odds():
    async def run():
        room = Room("ODDSTS", speed=1)
        members = []
        for name in ("Ana", "Ben"):
            member = room.join(name)
            await room.connect(member, Socket())
            members.append(member)
        await room.handle(members[0], {"type": "start"})
        while room.table.hand_running:
            pid = room.table.turn
            member = next(m for m in members if m.pid == pid)
            legal = room.table.legal_actions(pid)
            action = "call" if legal["call"] else "check"
            await room.handle(member, {"type": "action", "action": action, "turn_id": room.turn_id})
        assert room.table.result["runout_from"] is None
        assert room._odds_task is None
        room.close()

    asyncio.run(run())


def test_in_two_against_two_both_allies_get_the_odds_of_their_team():
    async def run():
        room = Room("DUOODS", settings={"game": "duo"}, speed=1)
        people = []
        for name in ("Ana", "Ben", "Cléo", "Dan"):
            member = room.join(name)
            await room.connect(member, Socket())
            people.append(member)
        await room.handle(people[0], {"type": "start"})
        while room.table.hand_running:
            team = room.table.turn
            legal = room.table.legal_actions(team)
            action = {"action": "raise", "amount": legal["raise"]["max"]} if "raise" in legal else {"action": "call"}
            await room.handle(room._captain(team), {"type": "action", **action, "turn_id": room.turn_id})
        sent = await odds_sent(people[0].socket)
        assert all(set(line) == {m.pid for m in people} for line in sent["odds"])
        for line in sent["odds"]:
            assert line[people[0].pid] == line[people[2].pid]  # Ana et Cléo sont alliées
        room.close()

    asyncio.run(run())
