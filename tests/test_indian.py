"""Poker indien : chacun voit la carte des autres, jamais la sienne ; la plus haute gagne."""

import asyncio
import copy
import json
import random

import pytest

from poker import bots
from poker.cards import Card
from poker.engine import PokerError
from poker.indian import IndianTable
from poker.room import Room

DECK = [Card(rank, suit).code for rank in range(2, 15) for suit in "cdhs"]


class Socket:
    async def send_json(self, data):
        pass

    async def close(self, code=1000):
        pass


def table(players=4, seed=1):
    game = IndianTable(rng=random.Random(seed))
    for i in range(players):
        game.add_player(f"p{i}", f"P{i}")
    return game


def code(game, pid):
    return game.players[pid].cards[0].code


def play_out(game):
    while game.hand_running:
        legal = game.legal_actions(game.turn)
        game.act(game.turn, "call" if legal["call"] else "check")


def test_one_card_each_and_nine_players_do_not_fit():
    game = table(8)
    with pytest.raises(PokerError):
        game.add_player("p8", "P8")
    game.start_hand()
    assert all(len(p.cards) == 1 for p in game.players.values())
    assert IndianTable.board_size() == 0


def test_each_player_sees_every_card_but_their_own():
    game = table(4)
    game.start_hand()
    game.add_player("late", "Late")  # arrivé pendant la main : il n'est pas servi
    for viewer in ("p0", "p1", "p2", "p3"):
        seen = {p["pid"]: p["cards"] for p in game.view(viewer)["players"]}
        for pid in ("p0", "p1", "p2", "p3"):
            assert seen[pid] == ([None] if pid == viewer else [code(game, pid)])
        # Sa propre carte ne quitte jamais le serveur pendant la main, même dans l'historique.
        assert f'"{code(game, viewer)}"' not in json.dumps(game.view(viewer))
        assert f'"{code(game, viewer)}"' not in json.dumps(game.history(viewer))
    for outsider in ("late", "spectateur"):
        text = json.dumps(game.view(outsider)) + json.dumps(game.history(outsider))
        assert all(f'"{code(game, pid)}"' not in text for pid in ("p0", "p1", "p2", "p3"))


def test_the_highest_card_wins_and_equal_cards_split():
    game = table(3)
    game.start_hand()
    for pid, card in zip(("p0", "p1", "p2"), ("Kd", "As", "7c")):
        game.players[pid].cards = [Card.from_code(card)]
    play_out(game)
    winners = game.result["winners"]
    assert [w["pid"] for w in winners] == ["p1"] and game.result["hands"]["p1"] == "As"

    game.start_hand()
    for pid, card in zip(("p0", "p1", "p2"), ("Qd", "Qs", "3c")):
        game.players[pid].cards = [Card.from_code(card)]
    play_out(game)
    assert sorted(w["pid"] for w in game.result["winners"]) == ["p0", "p1"]


def test_at_the_end_everyone_discovers_their_own_card():
    game = table(3, seed=4)
    game.start_hand()
    first = game.turn
    game.act(first, "fold")
    play_out(game)
    assert game.phase == "showdown" and game.result["showdown"]
    for viewer in game.players:
        seen = {p["pid"]: p["cards"] for p in game.view(viewer)["players"]}
        assert seen[viewer] == [code(game, viewer)]  # même couché, on découvre sa carte
        assert seen[first] == [code(game, first)]  # les autres l'avaient vue pendant la main
    assert game.history(first)[0]["players"][first]["cards"] == [code(game, first)]


def test_chips_are_kept_over_many_hands():
    rng = random.Random(9)
    game = table(8, seed=9)
    for _ in range(1500):
        for p in game.players.values():
            if p.stack == 0:
                game.recharge(p.pid)
        total = sum(p.stack for p in game.players.values())
        game.start_hand()
        while game.hand_running:
            legal = game.legal_actions(game.turn)
            options = ["fold", "call" if legal["call"] else "check"]
            if "raise" in legal:
                options.append("raise")
            action = rng.choice(options)
            amount = rng.randint(legal["raise"]["min"], legal["raise"]["max"]) if action == "raise" else 0
            game.act(game.turn, action, amount)
        assert sum(p.stack for p in game.players.values()) == total
        assert game.board == [] and game.records[-1]["variant"] == "indian"


def test_bots_play_legally_without_peeking_at_their_own_card():
    rng = random.Random(2)
    game = IndianTable(rng=rng)
    for i in range(5):
        game.add_player(f"p{i}", bots.BOT_NAMES[i])
    checked = 0
    for _ in range(40):
        for p in game.players.values():
            if p.stack == 0:
                game.recharge(p.pid)
        game.start_hand()
        while game.hand_running:
            pid = game.turn
            hidden = copy.deepcopy(game)
            used = {p.cards[0].code for p in game.players.values() if p.cards}
            spare = next(c for c in DECK if c not in used)
            hidden.players[pid].cards = [Card.from_code(spare)]  # sa carte change : il ne doit rien voir
            seed = rng.random()
            choice = bots.choose(game, pid, random.Random(seed))
            assert bots.choose(hidden, pid, random.Random(seed)) == choice
            game.act(pid, *choice)
            checked += 1
    assert checked > 60


def test_bots_bet_more_when_the_others_show_low_cards():
    game = table(2, seed=3)
    raises = {"low": 0, "high": 0}
    for _ in range(200):
        for p in game.players.values():
            p.stack = 1000
        game.start_hand()
        pid = game.turn
        other = next(p for p in game.players if p != pid)
        for face, key in (("2c", "low"), ("Ac", "high")):
            game.players[other].cards = [Card.from_code(face)]
            game.players[pid].cards = [Card.from_code("7d")]
            action, _ = bots.choose(game, pid, random.Random(_ + len(key)), name="Bot Max")
            raises[key] += action == "raise"
        game.act(pid, "fold")
    assert raises["low"] > raises["high"]


def test_room_plays_indian_poker_to_the_end():
    async def run():
        room = Room("INDIAN", settings={"game": "indian", "mode": "sng"}, speed=0.01)
        host = room.join("Hôte")
        await room.connect(host, Socket())
        while len(room.members) < room.max_players:
            room.add_bot()
        assert room.max_players == 8 and isinstance(room.table, IndianTable)
        with pytest.raises(PokerError):
            room.add_bot()
        await room.handle(host, {"type": "start"})
        for _ in range(6000):
            if room.state != "playing":
                break
            if room.table.hand_running and room.table.turn == host.pid:
                legal = room.table.legal_actions(host.pid)
                action = "call" if legal["call"] else "check"
                await room.handle(host, {"type": "action", "action": action, "turn_id": room.turn_id})
            await asyncio.sleep(0.005)
        assert room.state == "ended"
        assert sorted(place["place"] for place in room.places.values()) == list(range(1, 9))
        room._start_reviews()
        assert room.reviews == {}  # la review ne note que le Texas Hold'em
        room.close()

    asyncio.run(run())


def test_blind_bluff_bots_can_reraise_heads_up():
    # Le même plafond qu'au poker indien : à deux, une très bonne main relance.
    from poker.blindbluff import BlindBluffTable

    game = BlindBluffTable(rng=random.Random(1))
    game.add_player("p0", "P0")
    game.add_player("p1", "P1")
    game.start_hand()
    pid = game.turn
    other = next(p for p in game.players if p != pid)
    game.players[pid].cards = [Card.from_code("As"), Card.from_code("Ad")]
    game.players[other].cards = [Card.from_code("2c"), Card.from_code("3d")]
    actions = {bots.choose(game, pid, random.Random(seed), name="Bot Max")[0] for seed in range(100)}
    assert "raise" in actions
