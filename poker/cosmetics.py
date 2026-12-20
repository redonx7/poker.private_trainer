"""L'apparence : avatars dessinés, skins de la table et ce qui se gagne pour les décorer.

Tout ce qui se gagne se gagne en jouant, jamais en boutique : un niveau
atteint ou un surnom gagné (voir poker/levels.py). Le reste est libre dès
le départ, avec ou sans compte.

Les avatars sont dessinés par l'interface (static/avatars.js) à partir d'un
code de 9 nombres : « 2-3-1-1-0-0-0-0-4 ». Le serveur vérifie seulement que
chaque nombre existe et que les traits à gagner l'ont été.

Un avatar peut aussi être un personnage tout fait, rangé par catégorie :
« c-12 » est le personnage n° 12 de CHARACTERS. Ce sont des personnages
inventés, dans l'ambiance de grands univers, jamais des copies.

Les skins suivent le même principe, avec un code de 4 nombres : le tapis, le
dos des cartes, leurs faces et le cadre de l'avatar. Seul le cadre se voit
des autres joueurs ; le reste ne change que sa propre table.
"""

import zlib

from . import levels

# Le nombre de choix de chaque trait, dans l'ordre du code (le même que static/avatars.js).
AVATAR_TRAITS = (
    ("skin", 6), ("hair", 10), ("hair_color", 8), ("eyes", 6), ("mouth", 6),
    ("beard", 4), ("glasses", 5), ("hat", 7), ("bg", 8),
)

# Les traits à gagner : un niveau (son rang dans levels.LEVELS) ou un surnom.
LOCKED_TRAITS = {
    ("hair_color", 7): {"level": 2},  # cheveux bleus : niveau régulier
    ("hat", 4): {"level": 3},  # haut-de-forme : niveau solide
    ("glasses", 4): {"level": 4},  # monocle : niveau expert
    ("hat", 6): {"title": "couronne"},  # couronne : surnom la Couronne
}


# Les personnages tout faits, dans l'ordre de static/avatars.js : (catégorie, nom).
CHARACTERS = (
    ("guerriers", "Kenta"), ("guerriers", "Aura dorée"), ("guerriers", "Le Moine"),
    ("guerriers", "Le Prince"), ("guerriers", "Le Sage vert"),
    ("pirates", "Capitaine Paille"), ("pirates", "Le Sabreur"), ("pirates", "La Navigatrice"),
    ("pirates", "Le Cuistot"), ("pirates", "Barbe-Grise"),
    ("polar", "Le Chimiste"), ("polar", "La Combinaison"), ("polar", "Le Petit"),
    ("polar", "L'Avocat"), ("polar", "Le Patron"), ("polar", "Le Nettoyeur"),
    ("fantastique", "Le Vampire"), ("fantastique", "Le Robot"), ("fantastique", "L'Alien"),
    ("fantastique", "Le Sorcier"), ("fantastique", "Le Ninja"), ("fantastique", "Le Dragon"),
)
CHARACTER_PREFIX = "c-"

LOCKED_CHARACTERS = {
    1: {"level": 3},  # Aura dorée : niveau solide
    9: {"title": "boussole"},  # Barbe-Grise : surnom la Boussole
    21: {"level": 5},  # le Dragon : niveau maître
}


# Les skins : le nombre de choix de chaque famille, dans l'ordre du code (le même que static/skins.js).
SKIN_TRAITS = (("felt", 9), ("back", 7), ("deck", 4), ("frame", 7))
NO_SKINS = "0-0-0-0"

LOCKED_SKINS = {
    ("felt", 4): {"level": 1},  # tapis lagon : niveau initié
    ("felt", 5): {"level": 3},  # tapis velours : niveau solide
    ("felt", 6): {"level": 5},  # tapis cuir et or : niveau maître
    ("felt", 7): {"title": "comete"},  # tapis aurore : surnom la Comète
    ("felt", 8): {"title": "phenix"},  # tapis braise : surnom le Phénix
    ("back", 3): {"level": 2},  # dos soleil : niveau régulier
    ("back", 4): {"title": "boussole"},  # dos rose des vents : surnom la Boussole
    ("back", 5): {"title": "couronne"},  # dos couronne : surnom la Couronne
    ("back", 6): {"title": "sentinelle"},  # dos constellation : surnom la Sentinelle
    ("deck", 2): {"level": 2},  # cartes ivoire : niveau régulier
    ("deck", 3): {"level": 4},  # cartes de nuit : niveau expert
    ("frame", 2): {"level": 3},  # cadre or : niveau solide
    ("frame", 3): {"level": 5},  # halo du maître : niveau maître
    ("frame", 4): {"title": "eclair"},  # cadre éclair : surnom l'Éclair
    ("frame", 5): {"title": "tempete"},  # cadre orage : surnom la Tempête
    ("frame", 6): {"title": "pilier"},  # lauriers : surnom le Pilier
}

# Les réactions spéciales, en plus des 8 de base (poker/room.py) : elles traversent la table.
SPECIAL_EMOTES = {
    "rocket": {"level": 1},  # 🚀 Décollage : niveau initié
    "handshake": {"level": 2},  # 🤝 Bien joué : niveau régulier
    "ice": {"level": 3},  # 🧊 Sang-froid : niveau solide
    "hat": {"level": 5},  # 🎩 Chapeau bas : niveau maître
    "crown": {"title": "couronne"},  # 👑 Royal : surnom la Couronne
    "bolt": {"title": "eclair"},  # ⚡ Éclair : surnom l'Éclair
    "storm": {"title": "tempete"},  # 🌪️ Tempête : surnom la Tempête
    "sunrise": {"title": "phenix"},  # 🌅 Renaissance : surnom le Phénix
}

# Les photos de profil : le téléphone les réduit à 160 pixels avant l'envoi.
PHOTO_MAX = 64 * 1024  # octets
PHOTO_TYPES = {"jpeg": "image/jpeg", "png": "image/png", "webp": "image/webp"}


def photo_kind(data: bytes) -> str | None:
    """Le type d'une image d'après ses premiers octets, jamais d'après ce que dit l'envoi.

    Seuls JPEG, PNG et WebP passent : pas de SVG, qui peut contenir du code.
    """
    if data[:3] == b"\xff\xd8\xff":
        return "jpeg"
    if data[:8] == b"\x89PNG\r\n\x1a\n":
        return "png"
    if data[:4] == b"RIFF" and data[8:12] == b"WEBP":
        return "webp"
    return None


def unlocked(rule: dict | None, level: int = 0, titles=()) -> bool:
    """Un niveau atteint ou un surnom gagné ouvre la récompense ; sans règle, elle est libre."""
    if rule is None:
        return True
    if "level" in rule and level >= rule["level"]:
        return True
    return "title" in rule and rule["title"] in titles


def requirement(rule: dict) -> str:
    """« niveau solide » ou « surnom la Couronne »."""
    if "level" in rule:
        return f"niveau {levels.level_name(rule['level'])}"
    return f"surnom {levels.title_name(rule['title'])}"


def _parse(code, traits) -> dict | None:
    """Les nombres d'un code « 2-3-1… », ou None s'il est mal écrit ou hors des bornes."""
    if not isinstance(code, str) or len(code) > 40:
        return None
    parts = code.split("-")
    if len(parts) != len(traits) or not all(part.isascii() and part.isdigit() and len(part) <= 2 for part in parts):
        return None
    values = {}
    for (key, count), part in zip(traits, parts):
        if int(part) >= count:
            return None
        values[key] = int(part)
    return values


def _check(values, locks, level, titles) -> None:
    for key, value in values.items():
        rule = locks.get((key, value))
        if not unlocked(rule, level, titles):
            raise ValueError(f"Pas encore gagné : il faut le {requirement(rule)}.")


def parse_character(code) -> int | None:
    """Le numéro d'un personnage « c-12 », ou None si ce n'en est pas un."""
    if not isinstance(code, str) or not code.startswith(CHARACTER_PREFIX):
        return None
    number = code[len(CHARACTER_PREFIX):]
    if not (number.isascii() and number.isdigit()) or len(number) > 2 or int(number) >= len(CHARACTERS):
        return None
    return int(number)


def parse_avatar(code) -> dict | None:
    """Les traits d'un code d'avatar, ou None s'il est mal écrit ou hors des bornes.

    Un personnage donne {"character": n}.
    """
    character = parse_character(code)
    if character is not None:
        return {"character": character}
    return _parse(code, AVATAR_TRAITS)


def check_avatar(code, level: int = 0, titles=()) -> str:
    """Le code de l'avatar, vérifié et réécrit proprement. ValueError avec un message sinon."""
    character = parse_character(code)
    if character is not None:
        rule = LOCKED_CHARACTERS.get(character)
        if not unlocked(rule, level, titles):
            raise ValueError(f"Pas encore gagné : il faut le {requirement(rule)}.")
        return f"{CHARACTER_PREFIX}{character}"
    traits = _parse(code, AVATAR_TRAITS)
    if traits is None:
        raise ValueError("Cet avatar n'existe pas.")
    _check(traits, LOCKED_TRAITS, level, titles)
    return "-".join(str(traits[key]) for key, _ in AVATAR_TRAITS)


def guest_avatar(code) -> str | None:
    """L'avatar d'un joueur sans compte : seulement des traits libres, sinon aucun."""
    try:
        return check_avatar(code)
    except ValueError:
        return None


def bot_character(name: str) -> str:
    """Le personnage d'un bot : toujours le même pour un même nom, et jamais un personnage à gagner."""
    from .bots import BOT_NAMES  # ici : bots.py n'a pas à dépendre de l'apparence

    free = [number for number in range(len(CHARACTERS)) if number not in LOCKED_CHARACTERS]
    # Les noms de la liste ont chacun le leur ; « Bot Ada 2 » (tournoi) garde celui de Bot Ada.
    base = name.rsplit(" ", 1)[0] if name.rsplit(" ", 1)[-1].isdigit() else name
    index = BOT_NAMES.index(base) if base in BOT_NAMES else zlib.crc32(name.encode())
    return f"{CHARACTER_PREFIX}{free[index % len(free)]}"


def check_skins(code, level: int = 0, titles=()) -> str:
    """Le code des skins, vérifié et réécrit proprement. ValueError avec un message sinon."""
    values = _parse(code, SKIN_TRAITS)
    if values is None:
        raise ValueError("Ces skins n'existent pas.")
    _check(values, LOCKED_SKINS, level, titles)
    return "-".join(str(values[key]) for key, _ in SKIN_TRAITS)


def frame_of(code) -> int:
    """Le cadre d'avatar d'un code de skins, 0 sans cadre ou si le code est faux."""
    values = _parse(code, SKIN_TRAITS)
    return values["frame"] if values else 0


def guest_frame(value) -> int:
    """Le cadre d'un joueur sans compte : seulement un cadre libre, sinon aucun."""
    if type(value) is not int or not 0 <= value < dict(SKIN_TRAITS)["frame"]:
        return 0
    return value if ("frame", value) not in LOCKED_SKINS else 0


def special_emotes(level: int = 0, titles=()) -> list[str]:
    """Les réactions spéciales gagnées, dans l'ordre de SPECIAL_EMOTES."""
    return [key for key, rule in SPECIAL_EMOTES.items() if unlocked(rule, level, titles)]


def catalog(level: int = 0, titles=()) -> dict:
    """Ce qui se gagne, avec ce qu'il faut pour l'avoir et si c'est déjà gagné."""
    return {
        "avatar": [
            {"trait": key, "value": value, "need": requirement(rule), "open": unlocked(rule, level, titles)}
            for (key, value), rule in LOCKED_TRAITS.items()
        ] + [
            {"trait": "character", "value": number, "need": requirement(rule), "open": unlocked(rule, level, titles)}
            for number, rule in LOCKED_CHARACTERS.items()
        ],
        "skins": [
            {"trait": key, "value": value, "need": requirement(rule), "open": unlocked(rule, level, titles)}
            for (key, value), rule in LOCKED_SKINS.items()
        ],
        "emotes": [
            {"emote": key, "need": requirement(rule), "open": unlocked(rule, level, titles)}
            for key, rule in SPECIAL_EMOTES.items()
        ],
    }
