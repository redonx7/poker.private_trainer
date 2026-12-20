"""L'apparence : avatars dessinés et ce qui se gagne pour les décorer.

Tout ce qui se gagne se gagne en jouant, jamais en boutique : un niveau
atteint ou un surnom gagné (voir poker/levels.py). Le reste est libre dès
le départ, avec ou sans compte.

Les avatars sont dessinés par l'interface (static/avatars.js) à partir d'un
code de 9 nombres : « 2-3-1-1-0-0-0-0-4 ». Le serveur vérifie seulement que
chaque nombre existe et que les traits à gagner l'ont été.
"""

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


def parse_avatar(code) -> dict | None:
    """Les traits d'un code d'avatar, ou None s'il est mal écrit ou hors des bornes."""
    if not isinstance(code, str) or len(code) > 40:
        return None
    parts = code.split("-")
    if len(parts) != len(AVATAR_TRAITS) or not all(part.isdigit() and len(part) <= 2 for part in parts):
        return None
    traits = {}
    for (key, count), part in zip(AVATAR_TRAITS, parts):
        if int(part) >= count:
            return None
        traits[key] = int(part)
    return traits


def check_avatar(code, level: int = 0, titles=()) -> str:
    """Le code de l'avatar, vérifié et réécrit proprement. ValueError avec un message sinon."""
    traits = parse_avatar(code)
    if traits is None:
        raise ValueError("Cet avatar n'existe pas.")
    for key, value in traits.items():
        rule = LOCKED_TRAITS.get((key, value))
        if not unlocked(rule, level, titles):
            raise ValueError(f"Pas encore gagné : il faut le {requirement(rule)}.")
    return "-".join(str(traits[key]) for key, _ in AVATAR_TRAITS)


def guest_avatar(code) -> str | None:
    """L'avatar d'un joueur sans compte : seulement des traits libres, sinon aucun."""
    try:
        return check_avatar(code)
    except ValueError:
        return None


def catalog(level: int = 0, titles=()) -> dict:
    """Ce qui se gagne, avec ce qu'il faut pour l'avoir et si c'est déjà gagné."""
    return {
        "avatar": [
            {"trait": key, "value": value, "need": requirement(rule), "open": unlocked(rule, level, titles)}
            for (key, value), rule in LOCKED_TRAITS.items()
        ],
    }
