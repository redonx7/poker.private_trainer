"""Des messages absurdes ou malveillants : la table répond par un refus, jamais par une panne."""

import asyncio
import itertools

import pytest

from poker.engine import PokerError
from poker.room import Room

TYPES = ["action", "emote", "settings", "add_bot", "remove_bot", "team", "vote", "date", "advice", "sit", "back",
         "start", "rematch", "recharge", "end", "review_details", "frame", "inconnu", None, 3, [], {}]
KEYS = ["action", "amount", "emote", "frame", "game", "mode", "stack", "turn_time", "rising", "level_time", "teams", "pid", "persona",
        "when", "yes", "advice", "turn_id"]
WEIRD = [None, 0, -1, 10**30, 1.5, float("nan"), True, "", "x" * 300, [], {}, ["clap"], {"a": 1}, "\u0000", "crown",
         "raise", "fold", "holdem", "duo", "indian", 3, 4, 5]


class Socket:
    async def send_json(self, data):
        pass

    async def close(self, code=1000):
        pass


async def bombard(game: str, playing: bool, mode: str = "free", challenge: str | None = None):
    room = Room("FUZZAB", {"game": game, "mode": mode}, speed=0.001, challenge=challenge)
    host = room.join("Ana")
    guest = room.join("Ben")
    for member in (host, guest):
        await room.connect(member, Socket())
    while len(room.members) < room.max_players and len(room.members) < 4:
        room.add_bot()
    spectator = room.join("Cléo")  # la table est pleine en défi : elle regarde
    await room.connect(spectator, Socket())
    if playing and room.state == "lobby":  # un sit and go plein démarre tout seul
        await room.handle(host, {"type": "start"})
    for member, kind, key, value in itertools.product((host, guest, spectator), TYPES, KEYS, WEIRD):
        message = {"type": kind, key: value}
        if kind == "action":
            message.setdefault("turn_id", room.turn_id)
        try:
            await room.handle(member, message)
        except PokerError:
            pass
    room.close()


@pytest.mark.parametrize("game", ["holdem", "blind_bluff", "duo", "indian"])
@pytest.mark.parametrize("mode", ["free", "sng"])
@pytest.mark.parametrize("playing", [False, True])
def test_absurd_messages_are_refused_without_breaking_the_table(game, mode, playing):
    asyncio.run(bombard(game, playing, mode))


def test_a_challenge_resists_too():
    asyncio.run(bombard("holdem", True, "sng", challenge="kiki"))


def test_a_body_that_is_not_text_gets_a_clean_refusal():
    from fastapi.testclient import TestClient

    from poker import server
    from poker.accounts import Accounts

    server.accounts = Accounts(":memory:")
    try:
        with TestClient(server.app, raise_server_exceptions=False) as client:
            for path in ("/api/rooms", "/api/account/signup", "/api/challenge"):
                response = client.post(path, content=b"\xff\xfe pas du JSON")
                assert response.status_code == 422 and response.json() == {"detail": "Demande invalide."}
    finally:
        server.accounts = None
