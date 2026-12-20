"""Tests du moteur. À lancer avec : python -m pytest"""

import random

import pytest

from itertools import combinations

from poker.cards import Card, Deck, best_five, best_hand, describe, hand_name, score_five
from poker.engine import PokerError, Table


def cards(text):
    return [Card.from_code(code) for code in text.split()]


def make_table(stacks, hands=None, board="", button=0, ante=0):
    """Une table avec des tapis et des cartes choisis. Joueurs : a, b, c..."""
    table = Table(rng=random.Random(1), ante=ante)
    table.button = button - 1
    for index, stack in enumerate(stacks):
        pid = "abcdefghi"[index]
        table.add_player(pid, pid.upper()).stack = stack
    table.start_hand()
    if hands:
        for pid, hand in hands.items():
            table.players[pid].cards = cards(hand)
        table.deck.cards = cards(board)
    return table


def stacks(table):
    return {pid: p.stack for pid, p in table.players.items()}


# ---------- Cartes et mains ----------


def test_deck_has_52_different_cards():
    assert len(set(Deck().cards)) == 52


@pytest.mark.parametrize(
    "hand, name",
    [
        ("As Ks Qs Js Ts 2d 3c", "Quinte flush royale"),
        ("5h 4h 3h 2h Ah Kd Kc", "Quinte flush"),
        ("9s 9h 9d 9c 2d 2c 2h", "Carré"),
        ("9s 9h 9d 2c 2d Kc Kh", "Full"),
        ("2s 7s 9s Js Ks Kd Kc", "Couleur"),
        ("Ah 2c 3d 4s 5h Kd Kc", "Quinte"),
        ("9s 9h 9d 2c 4d Jc Kh", "Brelan"),
        ("9s 9h 4d 4c 2d 2c Kh", "Double paire"),
        ("9s 9h 4d 3c 2d Jc Kh", "Paire"),
        ("9s 8h 4d 3c 2d Jc Kh", "Carte haute"),
        ("Qs Kh Ad 2c 3d 9c 8h", "Carte haute"),  # pas de quinte Q-K-A-2-3
    ],
)
def test_hand_names(hand, name):
    assert hand_name(best_hand(cards(hand))) == name


def test_fast_evaluation_matches_every_combination():
    rng = random.Random(7)
    deck = Deck(rng).cards
    for _ in range(20_000):
        hand = rng.sample(deck, rng.choice([5, 6, 7]))
        assert best_hand(hand) == max(score_five(five) for five in combinations(hand, 5))


@pytest.mark.parametrize(
    "hand, name",
    [
        ("As Ks Qs Js Ts", "Quinte flush royale"),
        ("9h 8h 7h 6h 5h", "Quinte flush au 9"),
        ("As Ah Ad Ac Kd", "Carré d'As"),
        ("Ks Kh Kd 7c 7d", "Full aux Rois par les 7"),
        ("Qs 9s 7s 4s 2s", "Couleur à la Dame"),
        ("5h 4d 3c 2s Ah", "Quinte au 5"),
        ("Js Jh Jd 4c 2d", "Brelan de Valets"),
        ("As Ad Ts Tc 2h", "Double paire, As et 10"),
        ("Qh Qd 9c 5s 2d", "Paire de Dames"),
        ("Ad Jc 8s 5h 3c", "Hauteur As"),
    ],
)
def test_detailed_names(hand, name):
    assert describe(best_hand(cards(hand))) == name


def test_best_five_cards():
    five = best_five(cards("As Ah 9d 9c 2s 7h Kd"))
    assert sorted(c.code for c in five) == sorted(["As", "Ah", "9d", "9c", "Kd"])


def test_kickers_decide():
    assert best_hand(cards("As Ah Kd 7c 5d")) > best_hand(cards("Ac Ad Qd Jc Td"))
    assert best_hand(cards("2s 3h 4d 5c 6d")) > best_hand(cards("As 2h 3d 4c 5d"))
    assert best_hand(cards("3s 3h 3d 2c 2d")) > best_hand(cards("2s 2h 2d Ac Ad"))


# ---------- Blinds et ordre de parole ----------


def test_heads_up_button_pays_small_blind_and_speaks_first_preflop():
    table = make_table([1000, 1000])
    assert (table.players["a"].bet, table.players["b"].bet) == (10, 20)
    assert table.turn == "a"
    table.act("a", "call")
    assert table.turn == "b"  # la grosse blind a encore la parole
    table.act("b", "check")
    assert table.phase == "flop" and table.turn == "b"


def test_three_players_order():
    table = make_table([1000, 1000, 1000])
    assert (table.players["b"].bet, table.players["c"].bet) == (10, 20)
    assert table.turn == "a"
    table.act("a", "call")
    table.act("b", "call")
    table.act("c", "check")
    assert table.phase == "flop" and table.turn == "b"


def test_button_moves():
    table = make_table([1000, 1000, 1000])
    for expected in [1, 2, 0]:
        while table.hand_running:
            table.act(table.turn, "fold")
        table.start_hand()
        assert table.button == expected


# ---------- Mises ----------


def test_minimum_raise():
    table = make_table([1000, 1000, 1000])
    assert table.legal_actions("a")["raise"] == {"min": 40, "max": 1000}
    table.act("a", "raise", 100)  # relance de 80
    assert table.legal_actions("b")["raise"]["min"] == 180
    with pytest.raises(PokerError):
        table.act("b", "raise", 150)


@pytest.mark.parametrize("amount", [-50, 0, 1001, 50.5, "100", None, True])
def test_bad_raises_are_refused(amount):
    table = make_table([1000, 1000, 1000])
    with pytest.raises(PokerError):
        table.act("a", "raise", amount)
    assert table.players["a"].stack == 1000


def test_cannot_play_out_of_turn_or_check_a_bet():
    table = make_table([1000, 1000, 1000])
    with pytest.raises(PokerError):
        table.act("b", "fold")
    with pytest.raises(PokerError):
        table.act("a", "check")


def test_short_all_in_does_not_reopen_raises():
    table = make_table([1000, 130, 1000])
    table.act("a", "raise", 100)
    table.act("b", "raise", 130)  # tapis : +30, moins que la relance minimum
    assert "raise" in table.legal_actions("c")  # c n'a pas encore parlé
    table.act("c", "call")
    actions = table.legal_actions("a")
    assert actions["call"] == 30 and "raise" not in actions


def test_everyone_folds():
    table = make_table([1000, 1000, 1000])
    table.act("a", "fold")
    table.act("b", "fold")
    assert table.phase == "showdown"
    assert stacks(table) == {"a": 1000, "b": 990, "c": 1010}
    assert table.result["pot"] == 20  # les 10 non suivis sont rendus
    assert table.view("a")["players"][2]["cards"] is None  # main non montrée


# ---------- Tapis et pots secondaires ----------


def test_side_pots():
    table = make_table(
        [100, 300, 1000],
        {"a": "As Ah", "b": "Ks Kh", "c": "Qs Qh"},
        "2c 3d 7h 8s Jc",
    )
    table.act("a", "raise", 100)
    table.act("b", "raise", 300)
    table.act("c", "call")
    # a gagne 3 x 100, b gagne 2 x 200, c garde ses 700
    assert stacks(table) == {"a": 300, "b": 400, "c": 700}
    assert len(table.board) == 5


def test_uncalled_bet_is_returned():
    table = make_table([1000, 200], {"a": "2s 3h", "b": "As Ah"}, "Kc Kd 7h 8s Jc")
    table.act("a", "raise", 1000)
    table.act("b", "call")
    assert stacks(table) == {"a": 800, "b": 400}


def test_folded_chips_stay_in_the_pot():
    table = make_table(
        [1000, 1000, 1000],
        {"a": "As Ah", "b": "Ks Kh", "c": "Qs Qh"},
        "2c 3d 7h 8s Jc",
    )
    table.act("a", "raise", 100)
    table.act("b", "call")
    table.act("c", "call")
    table.act("b", "raise", 200)
    table.act("c", "fold")
    table.act("a", "raise", 900)
    table.act("b", "call")
    assert stacks(table) == {"a": 2100, "b": 0, "c": 900}
    assert table.players["a"].knockouts == 1


def test_split_pot_gives_odd_chip_after_button():
    table = make_table(
        [1000, 1000, 1000],
        {"a": "As 2h", "b": "Ad 2c", "c": "3s 4h"},
        "Ks Qd Jh Tc 9s",
    )
    table.act("a", "raise", 101)
    table.act("b", "call")
    table.act("c", "call")
    table.act("b", "check")
    table.act("c", "fold")
    table.act("a", "check")
    while table.hand_running:
        table.act(table.turn, "check")
    # 303 à partager : b est le premier après le bouton, il reçoit 152
    assert stacks(table) == {"a": 1050, "b": 1051, "c": 899}


def test_big_blind_shorter_than_small_blind():
    table = make_table([1000, 5], {"a": "As Ah", "b": "2s 7h"}, "Kc Kd 8h 8s Jc")
    # Distribué avant le choix des cartes : la main se joue toute seule.
    assert table.phase == "showdown"
    assert sum(stacks(table).values()) == 1005


def test_call_is_limited_to_what_the_all_in_player_has():
    table = make_table([1000, 15])
    assert table.legal_actions("a")["call"] == 5
    assert "raise" not in table.legal_actions("a")


# ---------- Ante et changement de blinds ----------


def test_big_blind_ante_is_dead_money():
    table = make_table([1000, 1000, 1000], ante=20)
    big = table.players["c"]
    assert (big.bet, big.dead, big.stack) == (20, 20, 960)
    assert table.pot == 50
    assert table.legal_actions("a")["call"] == 20  # l'ante ne compte pas dans la mise
    table.act("a", "fold")
    table.act("b", "fold")
    # La grosse blind récupère sa blind et son ante, et gagne la petite blind.
    assert stacks(table) == {"a": 1000, "b": 990, "c": 1010}
    assert table.result["pot"] == 40


def test_short_big_blind_pays_the_blind_before_the_ante():
    table = make_table([1000, 1000, 30], ante=20)
    big = table.players["c"]
    assert (big.bet, big.dead, big.stack) == (20, 10, 0)


def test_ante_goes_to_the_main_pot():
    table = make_table(
        [1000, 1000, 100],
        {"a": "Ks Kh", "b": "Qs Qh", "c": "As Ah"},
        "2c 3d 7h 8s Jc",
        ante=20,
    )
    table.act("a", "raise", 500)
    table.act("b", "call")
    table.act("c", "call")  # tapis : 20 de blind plus 60
    while table.hand_running:
        table.act(table.turn, "check")
    # c gagne le pot principal : 3 x 80 + l'ante. a gagne le reste.
    assert stacks(table) == {"a": 1000 - 500 + 2 * 420, "b": 500, "c": 260}


def test_blinds_change_only_between_hands():
    table = make_table([1000, 1000])
    with pytest.raises(PokerError):
        table.set_blinds(50, 100)
    table.act("a", "fold")
    table.set_blinds(50, 100, 100)
    table.start_hand()
    assert table.legal_actions(table.turn)["call"] == 50
    assert table.view("a")["blinds"] == [50, 100] and table.view("a")["ante"] == 100


# ---------- Départs et recharges ----------


def test_leaving_on_your_turn_folds():
    table = make_table([1000, 1000, 1000])
    table.remove_player("a")
    assert table.turn == "b"
    table.act("b", "fold")
    table.start_hand()
    assert "a" not in table.players


def test_big_bettor_leaves_out_of_turn():
    table = make_table([1000, 1000, 1000])
    table.act("a", "raise", 500)
    table.act("b", "fold")
    table.remove_player("a")
    assert table.phase == "showdown"
    assert table.players["c"].stack == 1030  # 20 + 10 + les 20 suivis de a


def test_recharge_only_without_chips():
    table = make_table([1000, 1000])
    with pytest.raises(PokerError):
        table.recharge("a")
    table.act("a", "fold")
    table.players["a"].stack = 0
    table.recharge("a")
    assert table.players["a"].stack == 1000
    assert table.players["a"].recharges == 1
    table.players["a"].stack = 0
    table.recharge("a", 2500)  # avec des blinds qui montent, la recharge suit
    assert table.players["a"].stack == 2500


def test_players_who_left_stay_in_the_summary():
    table = Table(rng=random.Random(1))
    for pid in "abcd":
        table.add_player(pid, pid.upper())
    table.start_hand()
    table.remove_player("b")  # pendant la main
    while table.hand_running:
        table.act(table.turn, "fold")
    table.remove_player("c")  # entre deux mains
    table.start_hand()
    lines = {line["name"]: line for line in table.summary()["ranking"]}
    assert set(lines) == {"A", "B", "C", "D"}
    assert lines["B"]["left"] and lines["C"]["left"] and not lines["A"]["left"]
    assert sum(line["net"] for line in lines.values()) == -table.pot  # blinds au milieu


# ---------- Secret des cartes ----------


def test_view_hides_other_cards():
    table = make_table([1000, 1000, 1000])
    for viewer in ["a", "b", "c", "inconnu"]:
        for p in table.view(viewer)["players"]:
            assert (p["cards"] is not None) == (p["pid"] == viewer)


def test_folded_cards_stay_hidden_at_showdown():
    table = make_table([1000, 1000, 1000])
    table.act("a", "fold")
    table.act("b", "call")
    table.act("c", "check")
    while table.hand_running:
        table.act(table.turn, "check")
    seen = {p["pid"]: p["cards"] is not None for p in table.view("b")["players"]}
    assert seen == {"a": False, "b": True, "c": True}


# ---------- Historique ----------


def test_history_hides_cards_like_the_table():
    table = make_table([1000, 1000, 1000])
    running = table.view("a")["history"][0]
    assert running["running"] and running["result"] is None
    assert {pid: p["cards"] is not None for pid, p in running["players"].items()} == {
        "a": True, "b": False, "c": False,
    }

    table.act("a", "fold")
    table.act("b", "call")
    table.act("c", "check")
    while table.hand_running:
        table.act(table.turn, "check")
    table.start_hand()
    history = table.view("b")["history"]
    assert [entry["hand"] for entry in history] == [2, 1]
    done = history[1]
    assert not done["running"] and len(done["board"]) == 5
    # Les cartes montrées à l'abattage, jamais celles d'un joueur couché.
    assert {pid: p["cards"] is not None for pid, p in done["players"].items()} == {
        "a": False, "b": True, "c": True,
    }
    assert [a["action"] for a in done["actions"][:5]] == [
        "small_blind", "big_blind", "fold", "call", "check",
    ]
    assert done["players"]["a"]["name"] == "A"


def test_history_marks_all_ins_and_actions_are_in_english():
    table = make_table([1000, 300])
    table.act("a", "raise", 300)
    assert table.players["a"].last == "Raise"
    table.act("b", "call")
    assert table.players["b"].last == "All-in"
    actions = table.view("a")["history"][0]["actions"]
    assert [a["all_in"] for a in actions] == [False, False, False, True]


# ---------- Simulation ----------


def test_ten_thousand_random_hands_keep_every_chip():
    rng = random.Random(42)
    table, counter = None, 0
    hands = 0
    while hands < 10_000:
        if table is None or hands % 200 == 0:
            table = Table(rng=rng)
            for _ in range(rng.randint(2, 9)):
                counter += 1
                table.add_player(str(counter), f"J{counter}").stack = rng.randint(1, 3000)
        for p in table.players.values():
            if p.stack == 0:
                table.recharge(p.pid)
        if hands % 50 == 0:  # des blinds qui montent, avec ou sans ante
            big = rng.choice([20, 40, 100, 200, 600])
            table.set_blinds(big // 2, big, rng.choice([0, big]))
        expected = sum(p.stack for p in table.players.values() if not p.left)
        table.start_hand()
        steps = 0
        while table.hand_running:
            steps += 1
            assert steps < 500
            chips = sum(p.stack + p.total + p.dead for p in table.players.values())
            assert chips == expected
            assert all(p.stack >= 0 for p in table.players.values())
            present = [p for p in table.players.values() if not p.left]
            if len(present) > 2 and rng.random() < 0.005:
                table.remove_player(rng.choice(present).pid)
                continue
            legal = table.legal_actions(table.turn)
            choices = ["fold", "check" if legal["check"] else "call"] + ["call"] * 2
            choices = [c for c in choices if c != "call" or legal["call"]]
            if "raise" in legal:
                choices += ["raise"] * 2
            action, amount = rng.choice(choices), 0
            if action == "raise":
                low, high = legal["raise"]["min"], legal["raise"]["max"]
                amount = rng.choice([low, high, rng.randint(low, high)])
            table.act(table.turn, action, amount)
        assert sum(p.stack for p in table.players.values()) == expected
        hands += 1


def test_all_in_remembers_when_the_board_ran_out():
    table = make_table([1000, 1000])
    table.act("a", "raise", 1000)
    table.act("b", "call")
    assert table.result["showdown"] and table.result["runout_from"] == 0
    assert len(table.board) == 5

    table = make_table([1000, 1000])
    table.act("a", "call")
    table.act("b", "check")
    assert table.phase == "flop"
    first = table.turn
    table.act(first, "raise", table.legal_actions(first)["raise"]["max"])
    table.act(table.turn, "call")
    assert table.result["runout_from"] == 3


def test_no_runout_when_players_check_to_the_end():
    table = make_table([1000, 1000])
    table.act("a", "call")
    while table.hand_running:
        table.act(table.turn, "check")
    assert table.result["runout_from"] is None


@pytest.mark.parametrize("count", [5, 6, 7, 8, 9])
def test_the_fast_evaluator_agrees_with_trying_every_five_cards(count):
    # 8 et 9 cartes : une équipe du 2 contre 2 (4 cartes) avec le tableau.
    rng = random.Random(count)
    deck = [Card(rank, suit) for rank in range(2, 15) for suit in "cdhs"]
    for _ in range(3000):
        cards = rng.sample(deck, count)
        assert best_hand(cards) == max(score_five(five) for five in combinations(cards, 5))


@pytest.mark.parametrize("cards, expected", [
    # Deux brelans et une paire plus haute : le full prend la paire la plus haute.
    ("7c 7d 7h 4c 4d 4h Qd Qh Ks", (6, (7, 12))),
    ("3c 6c 6d 6h Jc Jd Js Qc Qh", (6, (11, 12))),
    ("9c 9d 9h 9s 8c 8d 8h 8s Ah", (7, (9, 14))),
    ("5h 4h 3h 2h Ah Kh 9c", (8, (5,))),
])
def test_rare_hands_of_two_against_two(cards, expected):
    assert best_hand([Card.from_code(code) for code in cards.split()]) == expected
