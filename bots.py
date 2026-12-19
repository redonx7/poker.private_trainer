"""Des bots très simples pour essayer une table tout seul.

Usage : python bots.py CODE [nombre] [adresse]
Exemple : python bots.py K7MPQ2 3
"""

import asyncio
import json
import random
import sys

import websockets

NAMES = ["Bot Ada", "Bot Max", "Bot Zoé", "Bot Léo", "Bot Inès", "Bot Tom", "Bot Lou", "Bot Sam"]


def choose(actions):
    luck = random.random()
    if "raise" in actions and luck < 0.12:
        low, high = actions["raise"]["min"], actions["raise"]["max"]
        return "raise", min(high, low * random.choice([1, 1, 2, 3]))
    if actions["check"]:
        return "check", 0
    return ("call", 0) if luck < 0.75 else ("fold", 0)


async def bot(name, code, url, delay):
    async with websockets.connect(url) as ws:
        await ws.send(json.dumps({"code": code, "name": name, "adult": True}))
        played = None
        async for text in ws:
            data = json.loads(text)
            if data["type"] == "fatal":
                print(f"{name} : {data['message']}")
                return
            if data["type"] != "state" or data["state"] != "playing":
                continue
            table = data["table"]
            me = next(p for p in table["players"] if p["pid"] == data["me"])
            if table["actions"] and played != data["turn_id"]:
                played = data["turn_id"]
                await asyncio.sleep(random.uniform(0.5, 1.5) * delay)
                action, amount = choose(table["actions"])
                message = {"type": "action", "action": action, "amount": amount}
                await ws.send(json.dumps({**message, "turn_id": played}))
            elif me["stack"] == 0 and table["phase"] == "showdown":
                await ws.send(json.dumps({"type": "recharge"}))


async def main():
    if len(sys.argv) < 2:
        print(__doc__)
        return
    code = sys.argv[1].upper()
    count = min(int(sys.argv[2]) if len(sys.argv) > 2 else 3, len(NAMES))
    address = sys.argv[3] if len(sys.argv) > 3 else "http://localhost:8000"
    url = address.rstrip("/").replace("http", "ws", 1) + "/ws"
    delay = float(sys.argv[4]) if len(sys.argv) > 4 else 1
    print(f"{count} bots rejoignent la table {code}. Ctrl + C pour les arrêter.")
    await asyncio.gather(*(bot(name, code, url, delay) for name in NAMES[:count]))


if __name__ == "__main__":
    try:
        asyncio.run(main())
    except KeyboardInterrupt:
        pass
