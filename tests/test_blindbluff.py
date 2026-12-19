"""Blind Bluff : la règle des cartes cachées, les mains à deux cartes, les bots et la salle."""

import asyncio
import copy
import json
import random

import pytest

from poker import bots
from poker.blindbluff import BlindBluffTable, describe_two, two_card_score
from poker.cards import Card
from poker.engine import PokerError
from poker.room import Room


def cards(text):
    return [Card.from_code(code) for code in text.split()]


def table(players=4, seed=1):
    game = BlindBluffTable(rng=random.Random(seed))
    for i in range(players):
        game.add_player(f"p{i}", f"P{i}")
    return game


def codes(game, pid):
    return [card.code for card in game.players[pid].cards]


def test_two_card_hands():
    assert two_card_score(cards("2c 2d")) > two_card_score(cards("As Kd"))
    assert two_card_score(cards("As Kd")) > two_card_score(cards("Ah Qd"))
    assert two_card_score(cards("As Kd")) == two_card_score(cards("Ac Kh"))  # les couleurs ne comptent pas
    assert describe_two(two_card_score(cards("9c 9d"))) == "Paire de 9"
    assert describe_two(two_card_score(cards("Kd As"))) == "As-Roi"


def test_seven_players_do_not_fit():
    game = table(6)
    with pytest.raises(PokerError):
        game.add_player("p6", "P6")


def test_each_player_sees_only_what_the_rule_allows():
    game = table(4)
    game.start_hand()
    game.add_player("late", "Late")  # arrivé pendant la main : il n'est pas servi
    for viewer in ("p0", "p1", "p2", "p3"):
        seen = {p["pid"]: p["cards"] for p in game.view(viewer)["players"]}
        for pid in ("p0", "p1", "p2", "p3"):
            private, front = codes(game, pid)
            if pid == viewer:
                assert seen[pid] == [private, None]
            else:
                assert seen[pid] == [None, front]
        # Aucune carte interdite ne quitte le serveur, ni dans l'historique ni ailleurs.
        text = json.dumps(game.view(viewer))
        assert f'"{codes(game, viewer)[1]}"' not in text
        for pid in ("p0", "p1", "p2", "p3"):
            if pid != viewer:
                assert f'"{codes(game, pid)[0]}"' not in text
    for outsider in ("late", "spectateur"):
        text = json.dumps(game.view(outsider))
        assert all(f'"{code}"' not in text for pid in ("p0", "p1", "p2", "p3") for code in codes(game, pid))


def test_at_the_end_the_live_hands_are_shown_and_folded_privates_stay_hidden():
    game = table(3, seed=4)
    game.start_hand()
    first = game.turn
    game.act(first, "fold")
    while game.hand_running:
        legal = game.legal_actions(game.turn)
        game.act(game.turn, "call" if legal["call"] else "check")
    assert game.phase == "showdown" and game.board == [] and game.result["showdown"]
    for viewer in game.players:
        seen = {p["pid"]: p["cards"] for p in game.view(viewer)["players"]}
        for pid in game.players:
            private, front = codes(game, pid)
            if pid == first:
                assert seen[pid] == ([private, front] if viewer == first else [None, front])
            else:
                assert seen[pid] == [private, front]
    history = game.history("p0")[0]["players"]
    assert history[first]["cards"] == (codes(game, first) if first == "p0" else [None, codes(game, first)[1]])


def test_history_hides_your_own_front_card_while_the_hand_runs():
    game = table(3)
    game.start_hand()
    for viewer in game.players:
        entry = game.history(viewer)[0]
        assert entry["running"]
        assert entry["players"][viewer]["cards"] == [codes(game, viewer)[0], None]


def test_chips_are_kept_over_many_hands():
    rng = random.Random(9)
    game = BlindBluffTable(rng=rng)
    for i in range(6):
        game.add_player(f"p{i}", f"P{i}")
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
        assert game.board == [] and game.records[-1]["variant"] == "blind_bluff"


def test_bots_play_legally_without_peeking():
    rng = random.Random(2)
    game = BlindBluffTable(rng=rng)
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
            # Change ce que le bot ne doit pas voir : sa carte front et les cartes privées des autres.
            used = {card.code for p in game.players.values() for card in p.cards}
            spare = iter(code for code in (Card(rank, suit).code for rank in range(2, 15) for suit in "cdhs")
                         if code not in used)
            hidden.players[pid].cards[1] = Card.from_code(next(spare))
            for other in hidden.players.values():
                if other.pid != pid and other.cards:
                    other.cards[0] = Card.from_code(next(spare))
            seed = rng.random()
            choice = bots.choose(game, pid, random.Random(seed))
            assert bots.choose(hidden, pid, random.Random(seed)) == choice
            game.act(pid, *choice)
            checked += 1
    assert checked > 60


def test_room_switches_games_and_skips_the_review():
    async def run():
        room = Room("ABCDEF", speed=0.01)
        host = room.join("Hôte")
        for _ in range(6):
            room.add_bot()
        with pytest.raises(PokerError):
            await room.handle(host, {"type": "settings", "game": "blind_bluff"})  # 7 joueurs
        room.remove_bot(None)
        await room.handle(host, {"type": "settings", "game": "blind_bluff"})
        assert isinstance(room.table, BlindBluffTable) and room.max_players == 6
        assert len(room.table.players) == 6 and room.view(host)["max_players"] == 6
        with pytest.raises(PokerError):
            room.add_bot()  # la table de Blind Bluff est pleine
        room.state = "ended"
        room._start_reviews()
        assert room.reviews == {} and room.view(host)["review"] is None
        room.close()

    asyncio.run(run())
