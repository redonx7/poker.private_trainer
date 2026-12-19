"""2 contre 2 : main à 9 cartes, cartes de l'allié, capitaine, conseils et salle."""

import asyncio
import copy
import itertools
import json
import random

import pytest

from poker import bots
from poker.cards import Card, best_hand, score_five
from poker.duo import TEAMS, DuoTable
from poker.engine import PokerError
from poker.room import Room

DECK = [Card(rank, suit) for rank in range(2, 15) for suit in "cdhs"]


def cards(text):
    return [Card.from_code(code) for code in text.split()]


def codes(game, team):
    return [card.code for card in game.players[team].cards]


class Socket:
    """Une connexion factice qui garde tout ce qu'elle reçoit."""

    def __init__(self):
        self.sent = []

    async def send_json(self, data):
        self.sent.append(data)

    async def close(self, code=1000):
        pass

    def events(self, kind):
        return [message for message in self.sent if message.get("type") == kind]


async def duo_room(names=("Ana", "Ben", "Cléo", "Dan"), bots_count=0, speed=0.05, mode="free"):
    """Une salle de 2 contre 2 : Ana et Cléo contre Ben et Dan, dans l'ordre d'arrivée."""
    room = Room("DUOTST", settings={"game": "duo", "mode": mode}, speed=speed)
    people = []
    for name in names:
        member = room.join(name)
        await room.connect(member, Socket())
        people.append(member)
    for _ in range(bots_count):
        people.append(room.add_bot())
    return room, people


def test_best_hand_reads_nine_cards():
    rng = random.Random(3)
    for _ in range(400):
        hand = rng.sample(DECK, 9)
        assert best_hand(hand) == max(score_five(five) for five in itertools.combinations(hand, 5))


def test_the_team_hand_uses_the_cards_of_both_allies():
    game = DuoTable(rng=random.Random(1))
    for team in TEAMS:
        game.add_player(team, team)
    with pytest.raises(PokerError):
        game.add_player("x", "X")  # deux équipes, pas une de plus
    game.start_hand()
    team = game.players["team-a"]
    assert all(len(p.cards) == 4 for p in game.players.values())
    # La couleur n'existe qu'avec le 9 de cœur de l'allié.
    team.cards = cards("Ah 2c 9h 3d")
    game.board = cards("Kh 7h 4h Qs 5c")
    assert game._score(team)[0] == 5
    assert best_hand(cards("Ah 2c") + game.board)[0] < 5


def test_chips_are_kept_over_many_hands():
    rng = random.Random(5)
    game = DuoTable(rng=rng)
    for team in TEAMS:
        game.add_player(team, team)
    for _ in range(800):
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
    assert game.records[-1]["variant"] == "duo" and len(game.records[-1]["players"]["team-a"]["cards"]) == 4


def test_bots_play_legally_without_peeking():
    rng = random.Random(4)
    game = DuoTable(rng=rng)
    for team in TEAMS:
        game.add_player(team, team)
    checked = 0
    for _ in range(30):
        for p in game.players.values():
            if p.stack == 0:
                game.recharge(p.pid)
        game.start_hand()
        while game.hand_running:
            pid = game.turn
            other = next(team for team in TEAMS if team != pid)
            # Les cartes adverses changent : le bot ne doit pas s'en apercevoir.
            hidden = copy.deepcopy(game)
            used = {card.code for p in game.players.values() for card in p.cards} | {c.code for c in game.board}
            spare = [card for card in DECK if card.code not in used]
            hidden.players[other].cards = spare[:4]
            seed = rng.random()
            choice = bots.choose(game, pid, random.Random(seed), name="Bot Ada")
            assert bots.choose(hidden, pid, random.Random(seed), name="Bot Ada") == choice
            game.act(pid, *choice)
            checked += 1
    assert checked > 40


def test_lobby_makes_two_teams_and_needs_four_players():
    async def run():
        room, (ana, ben, cleo) = await duo_room(("Ana", "Ben", "Cléo"))
        assert room.teams == {"team-a": [ana.pid, cleo.pid], "team-b": [ben.pid]}
        assert room.table.players["team-a"].name == "Ana et Cléo"
        with pytest.raises(PokerError):
            await room.handle(ana, {"type": "start"})  # il manque un joueur
        with pytest.raises(PokerError):
            await room.handle(ben, {"type": "team"})  # l'équipe 1 est complète, sans bot à remplacer
        bot = room.add_bot()
        assert room.teams["team-b"] == [ben.pid, bot.pid]
        await room.handle(cleo, {"type": "team"})  # Cléo prend la place du bot, qui change de camp
        assert room.teams == {"team-a": [ana.pid, bot.pid], "team-b": [ben.pid, cleo.pid]}
        view = room.view(ana)
        seats = {p["pid"]: p["seat"] for p in view["table"]["players"]}
        assert seats == {ana.pid: 0, ben.pid: 1, bot.pid: 2, cleo.pid: 3}  # les alliés face à face
        assert view["team"] == "team-a" and view["max_players"] == 4
        assert room.join("Eve").spectator  # la table est complète
        with pytest.raises(PokerError):
            room.add_bot()
        await room.handle(ana, {"type": "start"})
        assert room.state == "playing"
        with pytest.raises(PokerError):
            await room.handle(ana, {"type": "team"})  # les équipes se choisissent avant
        room.close()

    asyncio.run(run())


def test_allies_see_each_other_and_nothing_else_leaks():
    async def run():
        room, (ana, ben, cleo, dan) = await duo_room()
        watcher = room.join("Eve")
        await room.connect(watcher, Socket())
        await room.handle(ana, {"type": "start"})
        hidden = {team: codes(room.table, team) for team in TEAMS}
        for member in (ana, ben, cleo, dan):
            team = room._team_of(member.pid)
            other = next(t for t in TEAMS if t != team)
            view = room.view(member)
            seen = {p["pid"]: p["cards"] for p in view["table"]["players"]}
            first, second = room.teams[team]
            assert seen[first] == hidden[team][:2] and seen[second] == hidden[team][2:]
            assert all(seen[pid] is None for pid in room.teams[other])
            text = json.dumps(view)
            assert all(f'"{code}"' not in text for code in hidden[other])
        text = json.dumps(room.view(watcher))
        assert all(f'"{code}"' not in text for team in TEAMS for code in hidden[team])
        room.close()

    asyncio.run(run())


def test_one_ally_decides_and_the_other_advises():
    async def run():
        room, (ana, ben, cleo, dan) = await duo_room()
        await room.handle(ana, {"type": "start"})
        team = room.table.turn
        captain = room._captain(team)
        ally = next(room.members[pid] for pid in room.teams[team] if pid != captain.pid)
        view = room.view(ally)["table"]
        assert view["turn"] == captain.pid and view["actions"] == {}
        assert view["advice"] == ["fold", "call", "raise"]
        assert room.view(captain)["table"]["actions"]["fold"]
        with pytest.raises(PokerError):
            await room.handle(ally, {"type": "action", "action": "call", "turn_id": room.turn_id})
        with pytest.raises(PokerError):
            await room.handle(ally, {"type": "advice", "advice": "tapis"})
        await room.handle(ally, {"type": "advice", "advice": "call"})
        heard = {m.pid for m in room.members.values() if m.socket.events("advice")}
        assert heard == set(room.teams[team])  # les adversaires ne voient pas le conseil
        assert room.members[captain.pid].socket.events("advice")[0]["advice"] == "call"
        with pytest.raises(PokerError):
            await room.handle(captain, {"type": "advice", "advice": "call"})  # il décide, il ne conseille pas
        legal = room.table.legal_actions(team)
        await room.handle(captain, {"type": "action", "action": "call" if legal["call"] else "check", "turn_id": room.turn_id})
        assert room.table.turn != team
        with pytest.raises(PokerError):
            await room.handle(ally, {"type": "advice", "advice": "call"})  # ce n'est plus leur tour
        room.close()

    asyncio.run(run())


def test_the_decision_passes_between_humans_and_bots_only_fill_in():
    async def run():
        room, (ana, ben, cleo, dan) = await duo_room()
        deciders = set()
        for hand in range(1, 5):
            room.table.hand_no = hand
            deciders.add(room._captain("team-a").name)
        assert deciders == {"Ana", "Cléo"}
        cleo.away = True  # absente : Ana décide à chaque main
        for hand in range(1, 5):
            room.table.hand_no = hand
            assert room._captain("team-a") is ana
        room.close()

        room, (ana, ben, bot_a, bot_b) = await duo_room(("Ana", "Ben"), bots_count=2)
        assert room.teams["team-a"] == [ana.pid, bot_a.pid]
        for hand in range(1, 5):
            room.table.hand_no = hand
            assert room._captain("team-a") is ana  # un humain plutôt qu'un bot
        ana.away = True
        assert room._captain("team-a") is bot_a  # le bot prend le relais
        room.close()

    asyncio.run(run())


def test_a_bot_ally_gives_its_advice_to_its_team_only():
    async def run():
        room, (ana, ben, *_) = await duo_room(("Ana", "Ben"), bots_count=2, speed=0.01)
        await room.handle(ana, {"type": "start"})
        for _ in range(300):
            if ana.socket.events("advice"):
                break
            await asyncio.sleep(0.01)
        advice = ana.socket.events("advice")[0]
        assert advice["pid"] in room.teams["team-a"] and room.members[advice["pid"]].bot
        assert advice["advice"] in ("fold", "check", "call", "raise")
        assert all(event["pid"] in room.teams["team-b"] for event in ben.socket.events("advice"))
        room.close()

    asyncio.run(run())


def test_the_pot_goes_to_the_team_and_both_allies_show_the_hand():
    async def run():
        room, (ana, ben, cleo, dan) = await duo_room()
        await room.handle(ana, {"type": "start"})
        while room.table.hand_running:
            team = room.table.turn
            legal = room.table.legal_actions(team)
            action = "call" if legal["call"] else "check"
            await room.handle(room._captain(team), {"type": "action", "action": action, "turn_id": room.turn_id})
        result = room.view(ana)["table"]["result"]
        assert result["showdown"]
        for winner in result["winners"]:
            assert winner["team"] in TEAMS and winner["pid"] == room._captain(winner["team"]).pid
        assert set(result["hands"]) == {ana.pid, ben.pid, cleo.pid, dan.pid}
        room.close()

    asyncio.run(run())


def test_an_ally_who_leaves_hands_the_four_cards_to_the_other():
    async def run():
        room, (ana, ben, cleo, dan) = await duo_room()
        await room.handle(ana, {"type": "start"})
        room.leave(cleo)
        await room.update()
        assert room.table.players["team-a"].name == "Ana"
        mine = next(p for p in room.view(ana)["table"]["players"] if p["pid"] == ana.pid)
        assert mine["cards"] == codes(room.table, "team-a") and room._captain("team-a") is ana
        # Un nouveau venu rejoint l'équipe, mais ne décide qu'à partir de la main suivante.
        eve = room.join("Eve")
        await room.connect(eve, Socket())
        assert not eve.spectator and room.teams["team-a"] == [ana.pid, eve.pid]
        assert room._captain("team-a") is ana
        room.close()

    asyncio.run(run())


def test_rematch_replaces_the_absent_with_a_bot_and_skips_the_review():
    async def run():
        room, (ana, ben, cleo, dan) = await duo_room()
        await room.handle(ana, {"type": "start"})
        room.state = "ended"
        room._start_reviews()
        assert room.reviews == {} and room.view(ana)["review"] is None
        dan.socket = None
        await room.handle(ana, {"type": "rematch"})
        assert room.state == "playing" and dan.pid not in room.members
        assert room.teams["team-a"] == [ana.pid, cleo.pid]
        ben_team = room.teams["team-b"]
        assert ben_team[0] == ben.pid and room.members[ben_team[1]].bot
        room.close()

    asyncio.run(run())


def test_in_a_sit_and_go_a_team_abandons_when_both_allies_leave():
    async def run():
        room, (ana, ben, cleo, dan) = await duo_room(mode="sng")
        assert room.state == "playing"  # complet : le sit and go démarre seul
        room.leave(cleo)
        assert "team-a" not in room.places  # Ana continue seule
        room.leave(ana)
        assert room.places["team-a"]["place"] == 2 and room._decided()
        room.close()

    asyncio.run(run())


def test_switching_games_keeps_the_table_consistent():
    async def run():
        room = Room("SWITCH", speed=0.05)
        host = room.join("Hôte")
        for _ in range(4):
            room.add_bot()
        with pytest.raises(PokerError):
            await room.handle(host, {"type": "settings", "game": "duo"})  # 5 joueurs
        room.remove_bot(None)
        await room.handle(host, {"type": "settings", "game": "duo"})
        assert isinstance(room.table, DuoTable) and sorted(room.table.players) == list(TEAMS)
        assert sum(len(pids) for pids in room.teams.values()) == 4
        await room.handle(host, {"type": "settings", "game": "holdem"})
        assert room.teams == {} and len(room.table.players) == 4
        room.state = "ended"
        with pytest.raises(PokerError):
            await room.handle(host, {"type": "settings", "game": "duo"})  # seulement dans le salon
        room.close()

    asyncio.run(run())
