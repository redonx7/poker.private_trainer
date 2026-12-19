"""Les bots : toujours des choix permis, un jeu crédible, et jamais les cartes des autres."""

import copy
import random

import pytest

from poker import bots
from poker.cards import Card
from poker.engine import Table
from poker.review import _positions


@pytest.fixture(autouse=True)
def fewer_samples(monkeypatch):
    # Moins de tirages : les tests vont plus vite, les décisions restent sensées.
    monkeypatch.setattr(bots, "SAMPLES", 60)
    monkeypatch.setattr(bots, "ALL_IN_SAMPLES", 200)


def deal(players=6, hero_name="Bot Ada", seed=1, **options):
    """Une table de bots, une main distribuée. Le joueur p0 s'appelle hero_name."""
    table = Table(rng=random.Random(seed), **options)
    for i in range(players):
        table.add_player(f"p{i}", hero_name if i == 0 else bots.BOT_NAMES[i])
    table.start_hand()
    return table


def give(table, pid, cards, stack=None):
    """Donne ses cartes (et son tapis de départ) à un joueur, avant qu'il agisse."""
    table.players[pid].cards = [Card.from_code(code) for code in cards]
    info = table.records[-1]["players"][pid]
    info["cards"] = list(cards)
    if stack is not None:
        table.players[pid].stack += stack - info["stack"]
        info["stack"] = stack


def place(table, name):
    _, names = _positions(table.records[-1])
    return next(pid for pid, position in names.items() if position == name)


def fold_until(table, pid):
    while table.turn != pid:
        table.act(table.turn, "fold")


def play(table, rng):
    while table.hand_running:
        table.act(table.turn, *bots.choose(table, table.turn, rng))


@pytest.mark.parametrize(
    "players, stack, blinds, ante",
    [(6, 1000, (10, 20), 0), (9, 600, (25, 50), 50), (2, 1500, (10, 20), 0), (4, 150, (10, 20), 20)],
)
def test_bots_only_make_allowed_choices(players, stack, blinds, ante):
    rng = random.Random(players)
    table = Table(start_stack=stack, small_blind=blinds[0], big_blind=blinds[1], ante=ante, rng=rng)
    for i in range(players):
        table.add_player(f"p{i}", bots.BOT_NAMES[i])
    for _ in range(80):
        for p in table.players.values():
            if p.stack == 0:
                table.recharge(p.pid)
        table.start_hand()
        while table.hand_running:
            pid = table.turn
            legal = table.legal_actions(pid)
            action, amount = bots.choose(table, pid, rng)
            if action == "fold":
                assert not legal["check"], "jeter sa main alors que le check est gratuit"
            if action == "raise":
                assert legal["raise"]["min"] <= amount <= legal["raise"]["max"]
            table.act(pid, action, amount)


def test_bots_never_look_at_the_other_cards():
    """Même hasard, cartes des autres changées : la décision ne bouge pas."""
    rng = random.Random(5)
    table = Table(rng=rng)
    for i in range(5):
        table.add_player(f"p{i}", bots.BOT_NAMES[i])
    checked = 0
    for _ in range(25):
        table.start_hand()
        while table.hand_running:
            pid = table.turn
            hidden = copy.deepcopy(table)
            for other, info in hidden.records[-1]["players"].items():
                if other != pid:
                    info["cards"] = ["??", "??"]
                    hidden.players[other].cards = []
            seed = rng.random()
            assert bots.choose(hidden, pid, random.Random(seed)) == bots.choose(table, pid, random.Random(seed))
            table.act(pid, *bots.choose(table, pid, random.Random(seed)))
            checked += 1
    assert checked > 100


def test_first_in_opens_good_hands_and_folds_bad_ones():
    table = deal()
    first = table.turn
    give(table, first, ["Ah", "Ad"])
    assert bots.choose(table, first, random.Random(1)) == ("raise", 50)  # 2,5 BB

    table = deal()
    give(table, table.turn, ["7c", "2d"])
    assert bots.choose(table, table.turn, random.Random(1)) == ("fold", 0)


def test_short_stack_goes_all_in_or_folds():
    table = deal()
    button = place(table, "BTN")
    give(table, button, ["As", "5d"], stack=160)  # 8 BB
    fold_until(table, button)
    assert bots.choose(table, button, random.Random(1)) == ("raise", 160)

    table = deal()
    button = place(table, "BTN")
    give(table, button, ["8c", "3d"], stack=160)
    fold_until(table, button)
    assert bots.choose(table, button, random.Random(1)) == ("fold", 0)


def test_big_blind_checks_rather_than_folds():
    table = deal()
    big = place(table, "BB")
    give(table, big, ["7c", "2d"])
    while table.turn != big:
        table.act(table.turn, "call")
    assert bots.choose(table, big, random.Random(1)) == ("check", 0)


def test_calls_an_all_in_with_the_right_price():
    for cards, expected in ((["Ac", "Ad"], "call"), (["7c", "2d"], "fold")):
        table = deal()
        table.act(table.turn, "raise", 1000)  # tapis de 50 BB
        big = place(table, "BB")
        give(table, big, cards)
        fold_until(table, big)
        assert bots.choose(table, big, random.Random(1))[0] == expected

    # La petite blind pousse ses 10 BB : As-5 paie, la cote est bonne.
    table = deal(players=2)
    small, big = table.turn, next(pid for pid in table.players if pid != table.turn)
    give(table, small, ["Kc", "Qd"], stack=200)
    table.act(small, "raise", 200)
    give(table, big, ["As", "5d"])
    assert bots.choose(table, big, random.Random(1)) == ("call", 0)


def test_bets_a_strong_flop_and_folds_air_on_the_river():
    bets = 0
    for seed in range(30):
        table = deal(players=2, seed=seed)
        small = table.turn
        big = next(pid for pid in table.players if pid != small)
        table.act(small, "call")
        table.act(big, "check")
        table.board = [Card.from_code(code) for code in ("As", "7c", "2d")]
        give(table, big, ["Ah", "Ad"])
        bets += bots.choose(table, big, random.Random(seed))[0] == "raise"
    assert bets >= 20  # brelan d'as : il mise presque toujours

    table = deal(players=2)
    small = table.turn
    big = next(pid for pid in table.players if pid != small)
    table.act(small, "call")
    table.act(big, "check")
    for _ in range(2):  # flop et turn : check, check
        table.act(big, "check")
        table.act(small, "check")
    table.board = [Card.from_code(code) for code in ("Ah", "Kd", "8s", "4c", "3h")]
    give(table, big, ["7c", "2d"])
    table.act(big, "check")
    table.act(small, "raise", 40)
    assert bots.choose(table, big, random.Random(1)) == ("fold", 0)


def test_each_bot_has_a_style():
    assert {bots.style_label(name) for name in bots.BOT_NAMES} == {"solide", "prudent", "agressif", "curieux"}
    assert bots.style_label("Quelqu'un") == "solide"


def test_the_styles_play_differently():
    """Sur beaucoup de mains, le bot agressif relance plus que le prudent."""
    raises = {}
    for name in ("Bot Max", "Bot Zoé"):
        rng = random.Random(9)
        table = Table(rng=rng)
        for i in range(6):
            table.add_player(f"p{i}", name)
        count = total = 0
        for _ in range(60):
            for p in table.players.values():
                if p.stack == 0:
                    table.recharge(p.pid)
            table.start_hand()
            while table.hand_running:
                action, amount = bots.choose(table, table.turn, rng)
                count += action == "raise"
                total += 1
                table.act(table.turn, action, amount)
        raises[name] = count / total
    assert raises["Bot Max"] > raises["Bot Zoé"] * 1.3
