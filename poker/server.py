"""Le serveur web : il sert l'interface et relaie les messages des joueurs."""

import asyncio
import json
import socket
import time
from collections import Counter
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI, HTTPException, Request, WebSocket, WebSocketDisconnect
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel

from . import trainer
from .engine import PokerError
from .limits import Bucket, Window
from .room import Room, check_settings, new_code

STATIC = Path(__file__).parent.parent / "static"
MAX_ROOMS = 500
ROOM_LIFETIME = 60 * 60  # une table vide est effacée après 1 heure
UNUSED_ROOM_LIFETIME = 10 * 60  # 10 minutes s'il n'y reste aucun humain
MAX_MESSAGE = 2000  # caractères ; le serveur refuse aussi les trames de plus de 4 Ko

# Les freins contre les abus, par adresse IP.
CREATIONS = Window(10, 10 * 60)  # 10 tables créées toutes les 10 minutes
WRONG_CODES = Window(20, 10 * 60)  # 20 codes faux toutes les 10 minutes
MAX_SOCKETS_PER_IP = 20  # connexions ouvertes en même temps
MESSAGE_RATE, MESSAGE_BURST = 5, 20  # messages par seconde en moyenne, et d'un coup
EXERCISES = Window(300, 10 * 60)  # exercices de l'entraîneur toutes les 10 minutes

# Défense en profondeur : la page ne charge que ses propres fichiers.
SECURITY_HEADERS = {
    "Content-Security-Policy": (
        "default-src 'self'; img-src 'self' data:; style-src 'self' 'unsafe-inline'; "
        "connect-src 'self'; frame-ancestors 'none'; base-uri 'none'; form-action 'self'"
    ),
    "X-Content-Type-Options": "nosniff",
    "X-Frame-Options": "DENY",
    "Referrer-Policy": "no-referrer",
}

rooms: dict[str, Room] = {}
sockets_per_ip: Counter = Counter()


def client_ip(connection) -> str:
    """L'adresse du joueur. Derrière Caddy, uvicorn la lit dans X-Forwarded-For."""
    return connection.client.host if connection.client else "?"


def clean_rooms():
    now = time.monotonic()
    for code, room in list(rooms.items()):
        if room.empty_since is None:
            continue
        humans = any(not member.bot for member in room.members.values())
        if now - room.empty_since > (ROOM_LIFETIME if humans else UNUSED_ROOM_LIFETIME):
            room.close()
            del rooms[code]
    CREATIONS.prune()
    WRONG_CODES.prune()
    EXERCISES.prune()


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


@app.middleware("http")
async def security_headers(request: Request, call_next):
    response = await call_next(request)
    for key, value in SECURITY_HEADERS.items():
        response.headers.setdefault(key, value)
    return response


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
async def create_room(options: NewRoom, request: Request):
    try:
        settings = check_settings(options.model_dump())
    except PokerError:
        raise HTTPException(400, "Réglages inconnus.") from None
    ip = client_ip(request)
    if CREATIONS.full(ip):
        raise HTTPException(429, "Tu as créé beaucoup de tables. Réessaie dans quelques minutes.")
    if len(rooms) >= MAX_ROOMS:
        raise HTTPException(503, "Trop de tables ouvertes, réessaie plus tard.")
    CREATIONS.add(ip)
    code = new_code()
    while code in rooms:
        code = new_code()
    rooms[code] = Room(code, settings)
    return {"code": code}


@app.get("/api/lan")
async def lan(request: Request):
    # Seulement pour l'ordinateur qui fait tourner le serveur, pour son lien d'invitation.
    if client_ip(request) not in ("127.0.0.1", "::1"):
        return {"address": None}
    return {"address": lan_address()}


@app.get("/api/train")
async def train_themes():
    return {"themes": trainer.themes()}


@app.get("/api/train/{theme}")
async def train(theme: str, request: Request):
    if theme not in trainer.THEMES and theme != trainer.MIX:
        raise HTTPException(404, "Ce thème n'existe pas.")
    ip = client_ip(request)
    if EXERCISES.full(ip):
        raise HTTPException(429, "Beaucoup d'exercices d'un coup : fais une petite pause.")
    EXERCISES.add(ip)
    # Le calcul des chances prend quelques dizaines de millisecondes : hors de la boucle des tables.
    return await asyncio.to_thread(trainer.exercise, theme)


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
    ip = client_ip(ws)
    if sockets_per_ip[ip] >= MAX_SOCKETS_PER_IP:
        await ws.close(1008)  # refusée avant même l'ouverture
        return
    sockets_per_ip[ip] += 1
    try:
        await serve(ws, ip)
    finally:
        sockets_per_ip[ip] -= 1
        if sockets_per_ip[ip] <= 0:
            del sockets_per_ip[ip]


async def serve(ws: WebSocket, ip: str):
    await ws.accept()
    room = member = None
    try:
        # 1. Le premier message dit quelle table rejoindre.
        try:
            if WRONG_CODES.full(ip):
                raise PokerError("Trop de codes faux. Réessaie dans quelques minutes.")
            hello = await asyncio.wait_for(read_message(ws), timeout=10)
            room = rooms.get(str(hello.get("code", "")).upper())
            if room is None:
                WRONG_CODES.add(ip)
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
        bucket = Bucket(MESSAGE_RATE, MESSAGE_BURST)
        while True:
            try:
                message = await read_message(ws)
                if not bucket.allow():
                    await ws.close(1008)  # bien plus de messages qu'un joueur n'en envoie
                    return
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
        if room and member and room.has(member):
            await room.disconnect(member, ws)


@app.get("/")
async def index():
    return FileResponse(STATIC / "index.html", headers={"Cache-Control": "no-cache"})


@app.get("/t/{code}")
async def invitation(code: str):
    return FileResponse(STATIC / "index.html", headers={"Cache-Control": "no-cache"})


@app.get("/entrainement")
async def training_page():
    return FileResponse(STATIC / "index.html", headers={"Cache-Control": "no-cache"})


app.mount("/static", StaticFiles(directory=STATIC), name="static")
