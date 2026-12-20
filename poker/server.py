"""Le serveur web : il sert l'interface et relaie les messages des joueurs."""

import asyncio
import json
import logging
import socket
import time
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from contextlib import asynccontextmanager
from datetime import datetime, timezone
from pathlib import Path

from fastapi import FastAPI, HTTPException, Request, WebSocket, WebSocketDisconnect
from fastapi.exceptions import RequestValidationError
from fastapi.responses import FileResponse, JSONResponse, Response
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel

from . import cosmetics, levels, personas, trainer
from .accounts import DB_PATH, AccountError, Accounts, name_key, stamp
from .engine import PokerError
from .limits import Bucket, Window
from .room import Room, check_settings, new_code
from .tournament import Calendar, TournamentRoom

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
SIGNUPS = Window(5, 60 * 60)  # comptes créés par heure
LOGINS = Window(20, 10 * 60)  # essais de connexion toutes les 10 minutes
NAME_TRIES = Window(10, 10 * 60)  # essais ratés sur un même pseudo, d'où qu'ils viennent
RECOVERIES = Window(10, 60 * 60)  # essais de code de secours par heure
MAX_BODY = 8192  # octets : les demandes envoyées au serveur sont toutes petites
# Les hachages de mots de passe passent par 2 fils à eux : une rafale d'essais attend son
# tour sans prendre les fils dont le reste du serveur a besoin.
HASHING = ThreadPoolExecutor(max_workers=2, thread_name_prefix="hachage")
REGISTRATIONS = Window(60, 10 * 60)  # inscriptions et désinscriptions aux tournois
TOURNAMENT_TICK = 5  # secondes entre deux passages du calendrier des tournois
PHOTOS = Window(20, 60 * 60)  # photos envoyées par compte et par heure
# Un défi de l'entraîneur : un sit and go en tête-à-tête, 1 500 jetons, blinds Turbo.
CHALLENGE_SETTINGS = {"mode": "sng", "stack": 1500, "level_time": 5}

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
accounts: Accounts | None = None  # ouverte au premier besoin (les tests en mettent une en mémoire)
last_prune = 0.0


def store() -> Accounts:
    global accounts
    if accounts is None:
        accounts = Accounts(DB_PATH)
    return accounts


def record_result(account: int, result: dict):
    """Appelé par une table à la fin d'une partie, pour chaque joueur qui a un compte."""
    award = store().record_game(account, result)
    if award["titles"] or award["level"] is not None:
        announce(account, award)


def account_members(account: int):
    """Les places de ce compte aux tables ouvertes : (table, membre)."""
    for room in rooms.values():
        for member in (*room.members.values(), *room.spectators.values()):
            if member.account == account:
                yield room, member


def announce(account: int, award: dict):
    """Prévient le joueur de ce qu'il vient de gagner, à la table où il se trouve."""
    level = levels.level_name(award["level"])
    message = {"type": "award", "level": level, "titles": [levels.title_name(key) for key in award["titles"]]}
    try:
        loop = asyncio.get_running_loop()
    except RuntimeError:
        loop = None  # hors du serveur : rien à envoyer
    for room, member in account_members(account):
        if level:
            member.level = level
        best = max(member.rewards[0], award["level"] if award["level"] is not None else 0)
        member.rewards = (best, member.rewards[1] | set(award["titles"]))
        if member.socket is not None and loop is not None:
            background(loop.create_task(room.send(member, message)))


notices = set()  # les messages en cours d'envoi, gardés jusqu'au bout


def background(task: asyncio.Task):
    notices.add(task)
    task.add_done_callback(notices.discard)


# Les tournois : leurs tables sont dans rooms, comme les autres (voir poker/tournament.py).
calendar = Calendar(lambda: store(), rooms, lambda account, result: record_result(account, result))


def client_ip(connection) -> str:
    """L'adresse du joueur. Derrière Caddy, uvicorn la lit dans X-Forwarded-For."""
    return connection.client.host if connection.client else "?"


def clean_rooms():
    now = time.monotonic()
    for code, room in list(rooms.items()):
        if room.empty_since is None or isinstance(room, TournamentRoom):
            continue  # le calendrier ferme lui-même les tables des tournois
        humans = any(not member.bot for member in room.members.values())
        if now - room.empty_since > (ROOM_LIFETIME if humans else UNUSED_ROOM_LIFETIME):
            room.close()
            del rooms[code]
    for window in (CREATIONS, WRONG_CODES, EXERCISES, SIGNUPS, LOGINS, NAME_TRIES, RECOVERIES, REGISTRATIONS):
        window.prune()
    global last_prune
    if accounts is not None and now - last_prune > 60 * 60:
        last_prune = now
        accounts.prune()  # les sessions expirées


async def clean_forever():
    while True:
        await asyncio.sleep(60)
        clean_rooms()


async def tournaments_forever():
    while True:
        await asyncio.sleep(TOURNAMENT_TICK)
        try:
            calendar.tick()
        except Exception:
            logging.exception("Le calendrier des tournois a eu un problème")


@asynccontextmanager
async def lifespan(_app):
    tasks = [asyncio.create_task(clean_forever()), asyncio.create_task(tournaments_forever())]
    yield
    for task in tasks:
        task.cancel()
    for room in rooms.values():
        room.close()  # les bilans des parties en cours sont gardés avant l'arrêt
    rooms.clear()
    if accounts is not None:
        accounts.close()


app = FastAPI(lifespan=lifespan, docs_url=None, redoc_url=None, openapi_url=None)


@app.exception_handler(RequestValidationError)
async def invalid_request(request: Request, error: RequestValidationError):
    """Une demande mal formée : un refus simple, sans renvoyer ce qui a été reçu.

    Le gestionnaire de FastAPI recopie la demande dans sa réponse et tombe en panne
    sur des octets qui ne sont pas du texte.
    """
    return JSONResponse({"detail": "Demande invalide."}, status_code=422)


@app.middleware("http")
async def security_headers(request: Request, call_next):
    length = request.headers.get("content-length", "0")
    limit = cosmetics.PHOTO_MAX if request.url.path == "/api/account/photo" else MAX_BODY
    if not length.isdigit() or int(length) > limit:
        return JSONResponse({"detail": "Demande trop grosse."}, status_code=413, headers=SECURITY_HEADERS)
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
    room = Room(code, settings)
    room.on_result = record_result
    rooms[code] = room
    return {"code": code}


class Challenge(BaseModel):
    persona: str = ""


@app.get("/api/personas")
async def personas_list(request: Request):
    """Les adversaires de l'entraîneur, et ceux que le compte connecté a déjà battus."""
    account = await maybe_signed_in(request)
    beaten = await asyncio.to_thread(store().beaten, account["id"]) if account else []
    return {"personas": personas.listing(), "beaten": beaten}


@app.post("/api/challenge")
async def challenge(data: Challenge, request: Request):
    """Un défi de l'entraîneur : une table en tête-à-tête contre ce personnage, en sit and go."""
    persona = personas.BY_KEY.get(data.persona)
    if persona is None:
        raise HTTPException(400, "Cet adversaire n'existe pas.")
    ip = client_ip(request)
    if CREATIONS.full(ip):
        raise HTTPException(429, "Tu as créé beaucoup de tables. Réessaie dans quelques minutes.")
    if len(rooms) >= MAX_ROOMS:
        raise HTTPException(503, "Trop de tables ouvertes, réessaie plus tard.")
    CREATIONS.add(ip)
    code = new_code()
    while code in rooms:
        code = new_code()
    room = Room(code, CHALLENGE_SETTINGS, challenge=persona.key)
    room.add_bot(persona.key)
    room.on_result = record_result
    rooms[code] = room
    return {"code": code}


@app.get("/api/lan")
async def lan(request: Request):
    # Seulement pour l'ordinateur qui fait tourner le serveur, pour son lien d'invitation.
    if client_ip(request) not in ("127.0.0.1", "::1"):
        return {"address": None}
    return {"address": lan_address()}


# ---------- Comptes ----------


class Credentials(BaseModel):
    name: str = ""
    password: str = ""


class Signup(Credentials):
    adult: bool = False


class Recover(BaseModel):
    name: str = ""
    recovery: str = ""
    password: str = ""


class Password(BaseModel):
    password: str = ""


class Title(BaseModel):
    title: str | None = None


class Avatar(BaseModel):
    avatar: str = ""


class Skins(BaseModel):
    skins: str = ""


def bearer(request: Request) -> str | None:
    header = request.headers.get("authorization", "")
    return header[7:].strip() if header[:7].lower() == "bearer " else None


async def signed_in(request: Request) -> dict:
    account = await asyncio.to_thread(store().session, bearer(request))
    if account is None:
        raise HTTPException(401, "Connecte-toi d'abord.")
    return account


async def hashing(function, *args):
    """Le hachage des mots de passe prend du temps : hors de la boucle des tables."""
    return await asyncio.get_running_loop().run_in_executor(HASHING, function, *args)


async def account_call(function, *args):
    try:
        return await hashing(function, *args)
    except AccountError as error:
        raise HTTPException(400, str(error)) from None


@app.post("/api/account/signup")
async def signup(data: Signup, request: Request):
    ip = client_ip(request)
    if SIGNUPS.full(ip):
        raise HTTPException(429, "Beaucoup de comptes créés depuis ici. Réessaie plus tard.")
    account, token, recovery = await account_call(store().signup, data.name, data.password, data.adult)
    SIGNUPS.add(ip)
    return {"account": account, "token": token, "recovery": recovery}


@app.post("/api/account/login")
async def login(data: Credentials, request: Request):
    ip, key = client_ip(request), name_key(data.name[:40])
    if LOGINS.full(ip) or NAME_TRIES.full(key):
        raise HTTPException(429, "Trop d'essais. Réessaie dans quelques minutes.")
    LOGINS.add(ip)
    try:
        account, token = await hashing(store().login, data.name, data.password)
    except AccountError as error:
        NAME_TRIES.add(key)
        raise HTTPException(400, str(error)) from None
    return {"account": account, "token": token}


@app.post("/api/account/recover")
async def recover(data: Recover, request: Request):
    ip, key = client_ip(request), name_key(data.name[:40])
    if RECOVERIES.full(ip) or NAME_TRIES.full(key):
        raise HTTPException(429, "Trop d'essais. Réessaie plus tard.")
    RECOVERIES.add(ip)
    try:
        account, token, recovery = await hashing(store().recover, data.name, data.recovery, data.password)
    except AccountError as error:
        NAME_TRIES.add(key)
        raise HTTPException(400, str(error)) from None
    return {"account": account, "token": token, "recovery": recovery}


@app.post("/api/account/logout")
async def logout(request: Request):
    await asyncio.to_thread(store().logout, bearer(request))
    return {}


@app.get("/api/account")
async def profile(request: Request):
    account = await signed_in(request)
    return await asyncio.to_thread(store().profile, account["id"])


@app.post("/api/account/delete")
async def delete_account(data: Password, request: Request):
    account = await signed_in(request)
    ip = client_ip(request)
    if LOGINS.full(ip):
        raise HTTPException(429, "Trop d'essais. Réessaie dans quelques minutes.")
    LOGINS.add(ip)
    await account_call(store().delete, account["id"], data.password)
    # Les tables en cours oublient ce compte : la partie ne sera pas gardée.
    for room in rooms.values():
        for member in room.members.values():
            if member.account == account["id"]:
                member.account = None
    calendar.forget(account["id"])
    return {}


@app.post("/api/account/title")
async def choose_title(data: Title, request: Request):
    """Le surnom porté, parmi ceux gagnés, ou aucun."""
    account = await signed_in(request)
    if data.title is not None and levels.title_name(data.title) is None:
        raise HTTPException(400, "Ce surnom n'existe pas.")
    try:
        await asyncio.to_thread(store().set_title, account["id"], data.title)
    except AccountError as error:
        raise HTTPException(400, str(error)) from None
    for room, member in account_members(account["id"]):
        member.title = levels.title_name(data.title)
        background(asyncio.create_task(room.update()))  # les autres le voient tout de suite
    return {"title": data.title}


@app.post("/api/account/avatar")
async def choose_avatar(data: Avatar, request: Request):
    """L'avatar dessiné du compte, vu à toutes ses tables."""
    account = await signed_in(request)
    try:
        code = await asyncio.to_thread(store().set_avatar, account["id"], data.avatar)
    except AccountError as error:
        raise HTTPException(400, str(error)) from None
    for room, member in account_members(account["id"]):
        member.avatar = code
        background(asyncio.create_task(room.update()))
    return {"avatar": code}


@app.post("/api/account/skins")
async def choose_skins(data: Skins, request: Request):
    """Le tapis, les cartes et le cadre d'avatar du compte."""
    account = await signed_in(request)
    try:
        code = await asyncio.to_thread(store().set_skins, account["id"], data.skins)
    except AccountError as error:
        raise HTTPException(400, str(error)) from None
    for room, member in account_members(account["id"]):
        member.frame = cosmetics.frame_of(code)
        background(asyncio.create_task(room.update()))
    return {"skins": code}


@app.post("/api/account/photo")
async def upload_photo(request: Request):
    """La photo de profil, envoyée telle quelle (déjà réduite par le téléphone)."""
    account = await signed_in(request)
    if PHOTOS.full(account["id"]):
        raise HTTPException(429, "Beaucoup de photos envoyées. Réessaie plus tard.")
    PHOTOS.add(account["id"])
    # Lu par morceaux, avec une limite : un envoi sans taille annoncée ne remplit pas la mémoire.
    data = b""
    async for chunk in request.stream():
        data += chunk
        if len(data) > cosmetics.PHOTO_MAX:
            raise HTTPException(413, "Photo trop lourde.")
    try:
        url = await asyncio.to_thread(store().set_photo, account["id"], data)
    except AccountError as error:
        raise HTTPException(400, str(error)) from None
    for room, member in account_members(account["id"]):
        member.photo = url
        background(asyncio.create_task(room.update()))
    return {"photo": url}


@app.post("/api/account/photo/remove")
async def remove_photo(request: Request):
    account = await signed_in(request)
    await asyncio.to_thread(store().remove_photo, account["id"])
    for room, member in account_members(account["id"]):
        member.photo = None
        background(asyncio.create_task(room.update()))
    return {"photo": None}


@app.get("/photos/{key}")
async def photo(key: str):
    """Une photo de profil. Son adresse change à chaque nouvelle photo : elle peut rester en cache."""
    found = await asyncio.to_thread(store().photo, key)
    if found is None:
        raise HTTPException(404, "Pas de photo ici.")
    kind, data = found
    return Response(data, media_type=cosmetics.PHOTO_TYPES[kind], headers={
        "Cache-Control": "public, max-age=31536000, immutable",
        "Content-Security-Policy": "default-src 'none'; sandbox",
        "Content-Disposition": "inline",
    })


@app.get("/api/rewards")
async def rewards(request: Request):
    """Ce qui se gagne en jouant, et ce que le compte connecté a déjà gagné."""
    account = await maybe_signed_in(request)
    level, titles = await asyncio.to_thread(store().rewards, account["id"]) if account else (0, set())
    return cosmetics.catalog(level, titles)


# ---------- Tournois ----------


async def maybe_signed_in(request: Request) -> dict | None:
    token = bearer(request)
    return await asyncio.to_thread(store().session, token) if token else None


@app.get("/api/tournaments")
async def tournaments_list(request: Request):
    account = await maybe_signed_in(request)
    return {"tournaments": calendar.overview(account and account["id"]), "now": stamp(datetime.now(timezone.utc))}


@app.get("/api/tournaments/{tid}")
async def tournament_detail(tid: int, request: Request):
    account = await maybe_signed_in(request)
    item = calendar.detail(tid, account and account["id"])
    if item is None:
        raise HTTPException(404, "Ce tournoi n'existe pas.")
    return {**item, "now": stamp(datetime.now(timezone.utc))}


async def registration(tid: int, request: Request, change) -> dict:
    account = await signed_in(request)
    ip = client_ip(request)
    if REGISTRATIONS.full(ip):
        raise HTTPException(429, "Trop de demandes. Réessaie dans quelques minutes.")
    REGISTRATIONS.add(ip)
    try:
        change(tid, account["id"])
    except AccountError as error:
        raise HTTPException(400, str(error)) from None
    return {**calendar.detail(tid, account["id"]), "now": stamp(datetime.now(timezone.utc))}


@app.post("/api/tournaments/{tid}/register")
async def tournament_register(tid: int, request: Request):
    return await registration(tid, request, store().register)


@app.post("/api/tournaments/{tid}/unregister")
async def tournament_unregister(tid: int, request: Request):
    return await registration(tid, request, store().unregister)


# ---------- Entraîneur ----------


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
            account = None
            if hello.get("session"):
                account = await asyncio.to_thread(store().session, hello["session"])
            member = room.find_by_token(hello.get("token"))
            if member is None and account and isinstance(room, TournamentRoom):
                member = room.find_by_account(account["id"])  # sa place dans le tournoi
            if member is None:
                if account is None and not hello.get("name"):
                    await ws.send_json({"type": "need_name"})
                    await ws.close()
                    return
                # Avec un compte, l'âge a été déclaré à l'inscription et le pseudo est celui du compte.
                if account is None and hello.get("adult") is not True:
                    raise PokerError("L'app est réservée aux adultes.")
                member = room.join(account["name"] if account else hello["name"])
            if account and member.account is None and not member.bot:
                member.account = account["id"]
            if account and member.account == account["id"]:
                member.title = levels.title_name(account["title"])
                member.level = levels.level_name(account["level"])
                member.avatar = account["avatar"]
                member.photo = account["photo"]
                member.frame = cosmetics.frame_of(account["skins"])
                level, titles = await asyncio.to_thread(store().rewards, account["id"])
                member.rewards = (level, frozenset(titles))
            elif member.account is None and not member.bot:
                if "avatar" in hello:
                    member.avatar = cosmetics.guest_avatar(hello["avatar"])
                member.frame = cosmetics.guest_frame(hello.get("frame"))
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
                if not room.has(member):
                    await ws.close(4002)  # tournoi : il a changé de table
                    return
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


@app.get("/compte")
async def account_page():
    return FileResponse(STATIC / "index.html", headers={"Cache-Control": "no-cache"})


@app.get("/tournoi/{tid}")
async def tournament_page(tid: str):
    return FileResponse(STATIC / "index.html", headers={"Cache-Control": "no-cache"})


app.mount("/static", StaticFiles(directory=STATIC), name="static")
