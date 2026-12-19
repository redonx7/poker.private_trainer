"""Tests de la review : chaque cas clair, et la règle d'or (jamais les cartes adverses)."""

import copy
import random

from poker import bots as strategy
from poker.engine import Table
from poker.preflop import PERCENTILE, draw_equity, equity_vs_range, hand_class, parse_range, share, top
from poker.review import judge, key_moment, outs, review_player, spots

NO_RESULT = {"showdown": False, "pot": 0, "winners": [], "hands": {}, "best": {}, "runout_from": None}


def record(players, actions, button, board=(), blinds=(10, 20), hand=1, result=None):
    """Une main écrite à la main : players = [(pid, siège, tapis, cartes)], actions = [(rue, pid, action, montant)]."""
    return {
        "hand": hand,
        "button": button,
        "blinds": list(blinds),
        "ante": 0,
        "players": {pid: {"name": pid, "seat": seat, "stack": stack, "cards": cards.split()}
                    for pid, seat, stack, cards in players},
        "actions": [{"street": s, "player": p, "action": a, "amount": m} for s, p, a, m in actions],
        "board": board.split() if isinstance(board, str) else list(board),
        "result": result or NO_RESULT,
    }


def nine(hero_cards, hero_seat=2, stack=2000):
    """9 joueurs aux sièges 0 à 8, bouton au siège 8 : A petite blind, B grosse blind, C parle en premier."""
    names = "ABCDEFGHI"
    filler = ["2c 7d", "3c 8d", "4c 9d", "5c Td", "2h 7s", "3h 8s", "4h 9s", "5h Ts", "6c Jd"]
    return [(names[s], s, stack, hero_cards if s == hero_seat else filler[s]) for s in range(9)]


def blinds():
    return [("preflop", "A", "small_blind", 10), ("preflop", "B", "big_blind", 20)]


def only(rec, hero):
    rated = [judge(spot) for spot in spots(rec, hero)]
    return [r for r in rated if r]


# ---------- Les mains de départ ----------


def test_ranges_and_classes():
    assert hand_class(["Kd", "As"]) == "AKo" and hand_class(["9h", "Th"]) == "T9s" and hand_class(["7c", "7d"]) == "77"
    assert parse_range("QQ+ AKs") == {"QQ", "KK", "AA", "AKs"}
    assert parse_range("K9s-K7s") == {"K9s", "K8s", "K7s"}
    assert parse_range("A2s+") == {f"A{r}s" for r in "23456789TJQK"}
    assert share(parse_range("22+")) == 5.9 and share(top(100)) == 100
    assert PERCENTILE["AA"] < PERCENTILE["AKs"] < PERCENTILE["72o"] < PERCENTILE["32o"] == 100


def test_equity_estimates():
    rng = random.Random(1)
    assert 0.79 < equity_vs_range(["As", "Ad"], {"KK"}, samples=3000, rng=rng) < 0.85
    assert 0.40 < equity_vs_range(["Ah", "Kh"], {"QQ"}, samples=3000, rng=rng) < 0.52
    assert round(draw_equity(9, 47, 2), 3) == 0.35  # couleur au flop, deux cartes à venir
    assert round(draw_equity(9, 46, 1), 3) == 0.196


def test_outs_count_only_the_players_own_draws():
    assert outs(["9h", "8h"], ["Th", "7c", "2h"]) == 15  # couleur + quinte par les deux bouts
    assert outs(["Ah", "Kh"], ["Qh", "7h", "2c"]) == 9
    assert outs(["9c", "8d"], ["Jh", "7c", "2s"]) == 4  # quinte ventrale
    assert outs(["2c", "3d"], ["Kh", "Qh", "Jh", "Th"]) == 0  # quinte et couleur du tableau : pour tout le monde


# ---------- Les cas clairs ----------


def test_folding_when_checking_is_free_is_a_blunder():
    rec = record(
        nine("Kc 7d", hero_seat=1),
        blinds() + [("preflop", p, "fold", 0) for p in "CDEFGHI"] + [("preflop", "A", "call", 10), ("preflop", "B", "fold", 0)],
        button="I",
    )
    [verdict] = only(rec, "B")
    assert verdict["rating"] == "blunder" and "gratuit" in verdict["advice"]


def test_first_in_decisions_by_position():
    fold_aces = record(nine("As Ad"), blinds() + [("preflop", "C", "fold", 0)], button="I")
    assert only(fold_aces, "C")[0]["rating"] == "blunder"
    open_trash = record(nine("7c 2d"), blinds() + [("preflop", "C", "raise", 60)], button="I")
    assert only(open_trash, "C")[0]["rating"] == "mistake"
    open_good = record(nine("Ah Qd"), blinds() + [("preflop", "C", "raise", 60)], button="I")
    assert only(open_good, "C")[0]["rating"] == "best"
    fold_trash = record(nine("8c 3d"), blinds() + [("preflop", "C", "fold", 0)], button="I")
    assert only(fold_trash, "C")[0]["rating"] == "good"
    limp = record(nine("Ah Qd"), blinds() + [("preflop", "C", "call", 20)], button="I")
    assert only(limp, "C")[0]["rating"] == "inaccuracy"
    # Au bouton, la même main faible s'ouvre.
    button = record(nine("Kc 8d", hero_seat=8), blinds() + [("preflop", p, "fold", 0) for p in "CDEFGH"]
                    + [("preflop", "I", "raise", 60)], button="I")
    assert only(button, "I")[0]["rating"] == "best"


def test_short_stack_push_or_fold():
    players = nine("Ac 9d", hero_seat=8)
    players[8] = ("I", 8, 200, "Ac 9d")  # 10 BB
    folds = [("preflop", p, "fold", 0) for p in "CDEFGH"]
    shove = record(players, blinds() + folds + [("preflop", "I", "raise", 200)], button="I")
    assert only(shove, "I")[0]["rating"] == "best"
    fold = record(players, blinds() + folds + [("preflop", "I", "fold", 0)], button="I")
    assert only(fold, "I")[0]["rating"] == "mistake"
    small = copy.deepcopy(players)
    small[8] = ("I", 8, 140, "Ac 9d")  # 7 BB
    min_raise = record(small, blinds() + folds + [("preflop", "I", "raise", 40)], button="I")
    assert only(min_raise, "I")[0]["rating"] == "inaccuracy"


def all_in_call(hero_cards, shover_stack=200):
    players = nine(hero_cards, hero_seat=1)
    players[8] = ("I", 8, shover_stack, "Kc Kd")
    return record(
        players,
        blinds() + [("preflop", p, "fold", 0) for p in "CDEFGH"]
        + [("preflop", "I", "raise", shover_stack), ("preflop", "A", "fold", 0), ("preflop", "B", "call", shover_stack - 20)],
        button="I",
        result={"showdown": True, "pot": 2 * shover_stack + 10, "winners": [{"pid": "B", "name": "B", "amount": 2 * shover_stack + 10, "hand": "Paire d'As"}],
                "hands": {"B": "Paire d'As", "I": "Paire de Rois"}, "best": {}, "runout_from": 0},
    )


def test_calling_a_short_all_in_with_the_right_price():
    [verdict] = only(all_in_call("Ac 5d", shover_stack=100), "B")
    assert verdict["rating"] == "brilliant", verdict  # A5o hors des 15 % meilleures, mais la cote suffit
    [verdict] = only(all_in_call("Ac 5d", shover_stack=100), "B")
    assert "Il te fallait 38 %" in verdict["text"]
    [verdict] = only(all_in_call("Qh Qd"), "B")
    assert verdict["rating"] == "best"
    # Contre un tapis profond, 7-2 dépareillé n'a pas la cote.
    [verdict] = only(all_in_call("7c 2d", shover_stack=1600), "B")
    assert verdict["rating"] in ("mistake", "blunder")


def heads_up_flop(hero_action, amount=60, villain_stack=2000):
    """H ouvre au bouton, V paie ; au flop, V mise et H a un gros tirage (15 cartes)."""
    players = [("H", 0, 2000, "9h 8h"), ("V", 1, villain_stack, "Ac Kd")]
    return record(
        players,
        [("preflop", "H", "small_blind", 10), ("preflop", "V", "big_blind", 20), ("preflop", "H", "raise", 60),
         ("preflop", "V", "call", 40), ("flop", "V", "bet", amount),
         ("flop", "H", hero_action, amount if hero_action == "call" else 0)],
        button="H",
        board="Th 7c 2h 3s 4d",
    )


def test_draws_and_pot_odds():
    opening, verdict = only(heads_up_flop("fold"), "H")  # 60 à payer pour un pot de 180 : il faut 25 %, le tirage en a 32
    assert opening["rating"] == "best"  # 9-8 assortis s'ouvrent au bouton en tête à tête
    assert verdict["rating"] == "mistake" and "15 cartes" in verdict["text"]
    _, verdict = only(heads_up_flop("call"), "H")
    assert verdict["rating"] == "best"
    # Tapis au flop : plus de mise possible, deux cartes à venir.
    _, verdict = only(heads_up_flop("call", amount=140, villain_stack=200), "H")
    assert verdict["rating"] == "brilliant" and "d’ici la river" in verdict["text"]


def test_best_move_mistake_and_key_moment():
    hands = [record(nine("As Ad"), blinds() + [("preflop", "C", "fold", 0)], button="I", hand=1),
             {**all_in_call("Ac 5d", shover_stack=100), "hand": 2}]
    hands[1]["players"]["B"]["cards"] = ["Ac", "5d"]
    report = review_player(hands, "B")
    assert report["best"]["rating"] == "brilliant" and report["best"]["hand"] == 2
    assert report["mistake"] is None  # B ne s'est jamais trompé
    report = review_player(hands, "C")
    assert report["mistake"]["rating"] == "blunder" and report["mistake"]["hand"] == 1
    moment = key_moment(hands, "B")
    assert moment["hand"] == 2 and moment["net"] == 110 and "gagnes" in moment["text"]


def test_each_rating_says_what_kind_of_decision_it_was():
    assert only(record(nine("As Ad"), blinds() + [("preflop", "C", "fold", 0)], button="I"), "C")[0]["kind"] == "ouverture"
    players = nine("Ac 9d", hero_seat=8)
    players[8] = ("I", 8, 200, "Ac 9d")
    shove = record(players, blinds() + [("preflop", p, "fold", 0) for p in "CDEFGH"] + [("preflop", "I", "raise", 200)],
                   button="I")
    assert only(shove, "I")[0]["kind"] == "tapis"
    assert only(all_in_call("Ac 5d", shover_stack=100), "B")[0]["kind"] == "payer"
    check_fold = record(
        nine("Kc 7d", hero_seat=1),
        blinds() + [("preflop", p, "fold", 0) for p in "CDEFGHI"] + [("preflop", "A", "call", 10), ("preflop", "B", "fold", 0)],
        button="I",
    )
    assert only(check_fold, "B")[0]["kind"] == "check"
    facing = record(nine("As Ad", hero_seat=3), blinds() + [("preflop", "C", "raise", 60), ("preflop", "D", "fold", 0)],
                    button="I")
    assert only(facing, "D")[0]["kind"] == "relance"


def test_accuracy_and_the_point_to_work_on():
    hands = [
        record(nine("As Ad"), blinds() + [("preflop", "C", "fold", 0)], button="I", hand=1),  # gaffe
        record(nine("Ah Qd"), blinds() + [("preflop", "C", "raise", 60)], button="I", hand=2),  # meilleur
        record(nine("8c 3d"), blinds() + [("preflop", "C", "fold", 0)], button="I", hand=3),  # bon, évident
    ]
    report = review_player(hands, "C")
    assert report["rated"] == 3 and report["important"] == 2 and report["accuracy"] == 50
    assert report["kinds"] == [{"kind": "ouverture", "label": "Ouvertures", "theme": "ouverture", "good": 2, "bad": 1}]
    assert report["weakest"]["theme"] == "ouverture"
    assert [d["hand"] for d in report["details"]] == [1, 2, 3] and set(report["hands"]) == {"1", "2", "3"}
    clean = review_player(hands[1:], "C")
    assert clean["accuracy"] == 100 and clean["weakest"] is None


# ---------- Avec le vrai moteur ----------


def play_hands(count=60, players=5, seed=3):
    rng = random.Random(seed)
    table = Table(start_stack=1000, rng=rng)
    for i in range(players):
        table.add_player(f"p{i}", f"P{i}")
    for _ in range(count):
        for p in table.players.values():
            if p.stack == 0:
                table.recharge(p.pid)
        table.start_hand()
        while table.hand_running:
            action, amount = strategy.choose(table, table.turn, rng)
            table.act(table.turn, action, amount)
    return table.records


def test_replay_matches_the_engine():
    """La review rejoue chaque main : le pot et les tapis doivent être ceux du moteur."""
    records = play_hands()
    checked = 0
    for rec in records:
        for hero in rec["players"]:
            for spot in spots(rec, hero):
                before = rec["actions"][spot.index - 1]
                assert spot.pot == before["pot"]
                after = rec["actions"][spot.index]
                added = {"call": spot.amount, "bet": spot.amount - spot.bet, "raise": spot.amount - spot.bet}.get(spot.action, 0)
                assert spot.stack - added == after["stack"]
                checked += 1
    assert checked > 200


def test_review_never_reads_the_opponents_cards():
    records = play_hands(count=80)
    for hero in ["p0", "p3"]:
        report = review_player(records, hero)
        blind = copy.deepcopy(records)
        for rec in blind:
            for pid, info in rec["players"].items():
                if pid != hero:
                    info["cards"] = ["??", "??"]
        judged = {key: value for key, value in report.items() if key != "hands"}
        assert {key: value for key, value in review_player(blind, hero).items() if key != "hands"} == judged
        assert report["decisions"] > 0 and sum(report["counts"].values()) == report["rated"]


def test_hand_replays_show_only_what_the_table_showed():
    records = play_hands(count=80)
    by_hand = {rec["hand"]: rec for rec in records}
    report = review_player(records, "p1")
    assert report["hands"]
    for number, view in report["hands"].items():
        rec = by_hand[int(number)]
        assert view["cards"] == rec["players"]["p1"]["cards"]
        showdown = rec["result"]["showdown"]
        assert set(view["shown"]) <= (set(rec["result"]["hands"]) if showdown else set())
        assert "p1" not in view["shown"] and len(view["actions"]) == len(rec["actions"])
