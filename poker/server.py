"""Le serveur web : il sert l'interface et relaie les messages des joueurs."""

import asyncio
import json
import socket
import time
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI, HTTPException, WebSocket, WebSocketDisconnect
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel

from .engine import PokerError
from .room import Room, check_settings, new_code

STATIC = Path(__file__).parent.parent / "static"
MAX_ROOMS = 500
ROOM_LIFETIME = 60 * 60  # une table vide est effacée après 1 heure
MAX_MESSAGE = 2000  # caractères

rooms: dict[str, Room] = {}


def clean_rooms():
    now = time.monotonic()
    for code, room in list(rooms.items()):
        if room.empty_since is not None and now - room.empty_since > ROOM_LIFETIME:
            room.close()
            del rooms[code]


async def clean_forever():
    while True:
        await asyncio.sleep(60)
        clean_rooms()


@asynccontextmanager
async def lifespan(_app):
    cleaner = asyncio.create_task(clean_forever())
    yield
    cleaner.cancel()


app = FastAPI(lifespan=lifespan, docs_url=None, redoc_url=None, openapi_url=None)


class NewRoom(BaseModel):
    mode: str = "free"
    stack: int = 1000
    turn_time: int = 30
    rising: bool = False
    level_time: int = 5


def lan_address() -> str | None:
    """L'adresse de cet ordinateur sur le Wi-Fi (aucune donnée n'est envoyée)."""
    with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as probe:
        try:
            probe.connect(("10.255.255.255", 1))
            return probe.getsockname()[0]
        except OSError:
            return None


@app.post("/api/rooms")
async def create_room(options: NewRoom):
    try:
        settings = check_settings(options.model_dump())
    except PokerError:
        raise HTTPException(400, "Réglages inconnus.") from None
    if len(rooms) >= MAX_ROOMS:
        raise HTTPException(503, "Trop de tables ouvertes, réessaie plus tard.")
    code = new_code()
    while code in rooms:
        code = new_code()
    rooms[code] = Room(code, settings)
    return {"code": code}


@app.get("/api/lan")
async def lan():
    return {"address": lan_address()}


async def read_message(ws: WebSocket) -> dict:
    text = await ws.receive_text()
    if len(text) > MAX_MESSAGE:
        raise PokerError("Message trop long.")
    try:
        message = json.loads(text)
    except ValueError:
        raise PokerError("Message illisible.") from None
    if not isinstance(message, dict):
        raise PokerError("Message illisible.")
    return message


@app.websocket("/ws")
async def play(ws: WebSocket):
    await ws.accept()
    room = member = None
    try:
        # 1. Le premier message dit quelle table rejoindre.
        try:
            hello = await asyncio.wait_for(read_message(ws), timeout=10)
            room = rooms.get(str(hello.get("code", "")).upper())
            if room is None:
                raise PokerError("Cette table n'existe pas ou n'existe plus.")
            member = room.find_by_token(hello.get("token"))
            if member is None:
                if not hello.get("name"):
                    await ws.send_json({"type": "need_name"})
                    await ws.close()
                    return
                if hello.get("adult") is not True:
                    raise PokerError("L'app est réservée aux adultes.")
                member = room.join(hello["name"])
        except (PokerError, asyncio.TimeoutError) as error:
            text = str(error) or "Connexion trop lente."
            await ws.send_json({"type": "fatal", "message": text})
            await ws.close()
            return

        await ws.send_json({"type": "welcome", "token": member.token})
        await room.connect(member, ws)

        # 2. Ensuite, chaque message est une action.
        while True:
            try:
                message = await read_message(ws)
                if message.get("type") == "leave":
                    room.leave(member)
                    await ws.close()
                    await room.update()
                    return
                await room.handle(member, message)
            except PokerError as error:
                await ws.send_json({"type": "error", "message": str(error)})
    except (WebSocketDisconnect, RuntimeError):
        pass
    finally:
        if room and member and member.pid in room.members:
            await room.disconnect(member, ws)


@app.get("/")
async def index():
    return FileResponse(STATIC / "index.html", headers={"Cache-Control": "no-cache"})


@app.get("/t/{code}")
async def invitation(code: str):
    return FileResponse(STATIC / "index.html", headers={"Cache-Control": "no-cache"})


app.mount("/static", StaticFiles(directory=STATIC), name="static")
