"""L'entraîneur : des cas clairs, notés exactement comme la review."""

import json
import random

import pytest
from fastapi.testclient import TestClient

from poker import server, trainer
from poker.limits import Window
from poker.preflop import DECK, PERCENTILE, hand_class
from poker.review import OPEN_RANGES, out_cards


def many(theme, count=30):
    rng = random.Random(len(theme))
    return [trainer.exercise(theme, rng) for _ in range(count)]


@pytest.mark.parametrize("theme", list(trainer.THEMES))
def test_every_exercise_is_a_clear_case(theme):
    for exercise in many(theme):
        assert exercise["theme"] == theme
        json.dumps(exercise)  # tout part tel quel au navigateur
        cards = exercise["cards"] + exercise["board"]
        assert all(code in DECK for code in cards) and len(set(cards)) == len(cards)
        assert len(exercise["cards"]) == 2 and len(exercise["board"]) in (0, 3, 4)
        ratings = {option["key"]: option["verdict"]["rating"] for option in exercise["options"]}
        assert len(ratings) >= 2
        good = [key for key, rating in ratings.items() if rating in trainer.GOOD]
        assert good == [exercise["best"]]
        assert all(rating in trainer.BAD for key, rating in ratings.items() if key != exercise["best"])
        for option in exercise["options"]:
            assert option["label"] and option["verdict"]["title"] and option["verdict"]["text"]


def test_openings_follow_the_review_ranges():
    for exercise in many("ouverture", 60):
        in_range = hand_class(exercise["cards"]) in OPEN_RANGES[exercise["position"]]
        assert (exercise["best"] == "raise") == in_range
        assert exercise["range"]["hands"]


def test_short_stacks_follow_the_push_ranges():
    for exercise in many("tapis", 60):
        hand = hand_class(exercise["cards"])
        pushes = set(exercise["range"]["hands"])
        assert (exercise["best"] == "shove") == (hand in pushes)
        assert PERCENTILE[hand] <= 100


@pytest.mark.parametrize("theme", ["payer", "tirage"])
def test_calls_follow_the_price(theme):
    for exercise in many(theme, 20):
        facts = exercise["facts"]
        assert (exercise["best"] == "call") == (facts["equity"] >= facts["needed"])
        if theme == "tirage":
            assert exercise["outs"] == out_cards(exercise["cards"], exercise["board"])


def test_outs_quiz_counts_the_right_cards():
    for exercise in many("outs", 40):
        assert exercise["best"] == str(len(exercise["outs"]))
        assert len(exercise["options"]) == 4
        numbers = [int(option["key"]) for option in exercise["options"]]
        assert numbers == sorted(set(numbers)) and min(numbers) > 0


def test_outs_are_described_in_words():
    assert trainer.describe_outs(["Ah", "Kh"], ["Qh", "7h", "2c"], out_cards(["Ah", "Kh"], ["Qh", "7h", "2c"])) == (
        "9 cœurs pour la couleur"
    )
    hole, board = ["9c", "8d"], ["7h", "6s", "2c"]
    assert trainer.describe_outs(hole, board, out_cards(hole, board)) == "8 cartes pour la quinte (les 10 et les 5)"


def test_mixed_themes():
    rng = random.Random(4)
    seen = {trainer.exercise(trainer.MIX, rng)["theme"] for _ in range(40)}
    assert seen == set(trainer.THEMES)


@pytest.fixture
def client():
    server.EXERCISES.reset()
    with TestClient(server.app) as test_client:
        yield test_client


def test_trainer_api(client, monkeypatch):
    themes = client.get("/api/train").json()["themes"]
    assert [theme["key"] for theme in themes] == list(trainer.THEMES)
    exercise = client.get("/api/train/ouverture").json()
    assert exercise["theme"] == "ouverture" and exercise["options"]
    assert client.get("/api/train/melange").status_code == 200
    assert client.get("/api/train/inconnu").status_code == 404
    page = client.get("/entrainement")
    assert page.status_code == 200 and "text/html" in page.headers["content-type"]

    monkeypatch.setattr(server, "EXERCISES", Window(2, 600))
    assert client.get("/api/train/outs").status_code == 200
    assert client.get("/api/train/outs").status_code == 200
    assert client.get("/api/train/outs").status_code == 429
