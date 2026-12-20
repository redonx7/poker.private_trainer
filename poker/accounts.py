"""Les comptes : un pseudo, un mot de passe et un code de secours, sans e-mail.

Choix, faciles à changer :
- aucune adresse e-mail : on garde le moins de données personnelles possible.
  Un code de secours, montré une seule fois à l'inscription, permet de changer
  un mot de passe oublié ;
- les mots de passe et les codes de secours sont gardés hachés avec scrypt, les
  jetons de session aussi (sha256) : une copie de la base ne suffit pas à se connecter ;
- SQLite, dans un seul fichier (POKER_DB, data/poker.db par défaut) : le serveur
  tourne en un seul processus, une base séparée ne servirait à rien pour l'instant ;
- on garde le bilan de chaque partie terminée, pour les statistiques ;
- chacun peut supprimer son compte : tout ce qui le concerne est effacé ;
- la même base garde les tournois et leurs inscrits, les niveaux et les surnoms
  (leurs règles sont dans poker/levels.py) : tout l'accès à la base est ici.
"""

import hashlib
import hmac
import os
import secrets
import sqlite3
import threading
import unicodedata
from datetime import datetime, timedelta, timezone
from pathlib import Path

from . import cosmetics, levels
from .room import CODE_LETTERS, clean_name

DB_PATH = os.environ.get("POKER_DB", "data/poker.db")
TAKEN = "Ce pseudo est déjà pris."
MIN_NAME = 3
MIN_PASSWORD = 8
MAX_PASSWORD = 128
SESSION_DAYS = 90  # une session sans visite pendant 90 jours expire
SEEN_EVERY = timedelta(hours=12)  # la date de dernière visite n'est pas réécrite à chaque requête
RECENT_GAMES = 20  # parties montrées sur la page du compte
# Hachage des secrets : environ 16 Mo et quelques dizaines de millisecondes par essai.
SCRYPT_N, SCRYPT_R, SCRYPT_P = 2**14, 8, 1

SCHEMA = """
CREATE TABLE IF NOT EXISTS accounts (
    id INTEGER PRIMARY KEY,
    name TEXT NOT NULL,
    name_key TEXT NOT NULL UNIQUE,
    password TEXT NOT NULL,
    recovery TEXT NOT NULL,
    created TEXT NOT NULL,
    title TEXT,
    level INTEGER NOT NULL DEFAULT 0,
    avatar TEXT,
    skins TEXT
);
CREATE TABLE IF NOT EXISTS sessions (
    token TEXT PRIMARY KEY,
    account INTEGER NOT NULL REFERENCES accounts(id) ON DELETE CASCADE,
    created TEXT NOT NULL,
    seen TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS games (
    id INTEGER PRIMARY KEY,
    account INTEGER NOT NULL REFERENCES accounts(id) ON DELETE CASCADE,
    played TEXT NOT NULL,
    game TEXT NOT NULL,
    mode TEXT NOT NULL,
    hands INTEGER NOT NULL,
    net INTEGER NOT NULL,
    place INTEGER,
    players INTEGER NOT NULL,
    accuracy INTEGER,
    important INTEGER,
    well_played INTEGER,
    opponent TEXT
);
CREATE INDEX IF NOT EXISTS games_by_account ON games (account, played);
CREATE INDEX IF NOT EXISTS sessions_by_account ON sessions (account);
CREATE TABLE IF NOT EXISTS tournaments (
    id INTEGER PRIMARY KEY,
    starts TEXT NOT NULL UNIQUE,
    state TEXT NOT NULL DEFAULT 'open',
    seats INTEGER NOT NULL,
    entrants INTEGER NOT NULL DEFAULT 0,
    humans INTEGER NOT NULL DEFAULT 0,
    finished TEXT,
    winner TEXT
);
CREATE TABLE IF NOT EXISTS entries (
    tournament INTEGER NOT NULL REFERENCES tournaments(id) ON DELETE CASCADE,
    account INTEGER NOT NULL REFERENCES accounts(id) ON DELETE CASCADE,
    registered TEXT NOT NULL,
    place INTEGER,
    PRIMARY KEY (tournament, account)
);
CREATE INDEX IF NOT EXISTS entries_by_account ON entries (account);
CREATE TABLE IF NOT EXISTS photos (
    account INTEGER PRIMARY KEY REFERENCES accounts(id) ON DELETE CASCADE,
    key TEXT NOT NULL UNIQUE,
    kind TEXT NOT NULL,
    data BLOB NOT NULL,
    updated TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS titles (
    account INTEGER NOT NULL REFERENCES accounts(id) ON DELETE CASCADE,
    title TEXT NOT NULL,
    earned TEXT NOT NULL,
    PRIMARY KEY (account, title)
);
"""
# Les colonnes ajoutées depuis la première version : une base plus ancienne les reçoit à l'ouverture.
ADDED_COLUMNS = {
    "accounts": {"title": "TEXT", "level": "INTEGER NOT NULL DEFAULT 0", "avatar": "TEXT", "skins": "TEXT"},
    "games": {"important": "INTEGER", "well_played": "INTEGER", "opponent": "TEXT"},
}
TOURNAMENT_FIELDS = {"state", "entrants", "humans", "finished", "winner"}


def photo_url(key: str) -> str:
    return f"/photos/{key}"


class AccountError(Exception):
    """Une demande refusée. Le message peut être montré au joueur."""


def upgrade(db: sqlite3.Connection):
    """Met une base au dernier schéma : les tables qui manquent, puis les colonnes ajoutées depuis."""
    db.executescript(SCHEMA)
    for table, columns in ADDED_COLUMNS.items():
        have = {row[1] for row in db.execute(f"PRAGMA table_info({table})")}
        for name, kind in columns.items():
            if name not in have:
                db.execute(f"ALTER TABLE {table} ADD COLUMN {name} {kind}")


def now() -> datetime:
    return datetime.now(timezone.utc)


def stamp(moment: datetime) -> str:
    """Une heure UTC au format fixe : deux heures se comparent comme deux textes."""
    return moment.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def parse_stamp(text: str) -> datetime:
    return datetime.strptime(text, "%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=timezone.utc)


def name_key(name: str) -> str:
    """La forme qui rend deux pseudos identiques : « Ana » et « ANA » sont le même compte."""
    return unicodedata.normalize("NFKC", name).casefold()


def hash_secret(secret: str) -> str:
    salt = secrets.token_bytes(16)
    digest = hashlib.scrypt(secret.encode(), salt=salt, n=SCRYPT_N, r=SCRYPT_R, p=SCRYPT_P,
                            maxmem=64 * 1024 * 1024, dklen=32)
    return f"scrypt${SCRYPT_N}${SCRYPT_R}${SCRYPT_P}${salt.hex()}${digest.hex()}"


def check_secret(secret: str, stored: str) -> bool:
    _, n, r, p, salt, digest = stored.split("$")
    test = hashlib.scrypt(secret.encode(), salt=bytes.fromhex(salt), n=int(n), r=int(r), p=int(p),
                          maxmem=64 * 1024 * 1024, dklen=len(digest) // 2)
    return hmac.compare_digest(test.hex(), digest)


# Un faux hachage : un pseudo inconnu prend autant de temps à vérifier qu'un vrai.
DUMMY = hash_secret(secrets.token_hex(8))


def new_recovery() -> str:
    """16 caractères faciles à recopier, par groupes de 4 : ABCD-EFGH-JKMN-PQRS."""
    letters = "".join(secrets.choice(CODE_LETTERS) for _ in range(16))
    return "-".join(letters[i:i + 4] for i in range(0, 16, 4))


def clean_recovery(code: str) -> str:
    return "".join(char for char in str(code).upper() if char.isalnum())


def _session_key(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()


def _check_password(password) -> str:
    if not isinstance(password, str) or not MIN_PASSWORD <= len(password) <= MAX_PASSWORD:
        raise AccountError(f"Le mot de passe doit faire au moins {MIN_PASSWORD} caractères.")
    return password


def _check_name(name) -> str:
    name = clean_name(name if isinstance(name, str) else "")
    if len(name) < MIN_NAME:
        raise AccountError(f"Le pseudo doit faire au moins {MIN_NAME} caractères.")
    key = name_key(name)
    if key == "bot" or key.startswith("bot "):
        raise AccountError("Les pseudos « Bot … » sont réservés aux bots.")
    return name


class Accounts:
    """La base des comptes. Une seule connexion, protégée par un verrou : appelée depuis des threads."""

    def __init__(self, path: str | Path = ":memory:"):
        if str(path) != ":memory:":
            Path(path).parent.mkdir(parents=True, exist_ok=True)
        self.lock = threading.Lock()
        self.db = sqlite3.connect(str(path), check_same_thread=False, isolation_level=None)
        self.db.row_factory = sqlite3.Row
        self.db.execute("PRAGMA foreign_keys = ON")
        self.db.execute("PRAGMA journal_mode = WAL")
        upgrade(self.db)

    def close(self):
        with self.lock:
            self.db.close()

    # ---------- Connexion ----------

    def signup(self, name, password, adult) -> tuple[dict, str, str]:
        """Crée le compte. Rend le compte, un jeton de session et le code de secours."""
        if adult is not True:
            raise AccountError("L'app est réservée aux adultes.")
        name = _check_name(name)
        password = _check_password(password)
        if self._row_by_name(name) is not None:
            raise AccountError(TAKEN)  # avant le hachage, qui coûte cher
        recovery = new_recovery()
        hashed, hashed_recovery = hash_secret(password), hash_secret(clean_recovery(recovery))
        with self.lock:
            try:
                cursor = self.db.execute(
                    "INSERT INTO accounts (name, name_key, password, recovery, created) VALUES (?, ?, ?, ?, ?)",
                    (name, name_key(name), hashed, hashed_recovery, now().isoformat()),
                )
            except sqlite3.IntegrityError:  # pris entre-temps
                raise AccountError(TAKEN) from None
            account = self._account(cursor.lastrowid)
            token = self._open_session(account["id"])
        return account, token, recovery

    def login(self, name, password) -> tuple[dict, str]:
        row = self._row_by_name(name)
        valid = check_secret(str(password)[:MAX_PASSWORD], row["password"] if row else DUMMY)
        if not row or not valid:
            raise AccountError("Pseudo ou mot de passe incorrect.")
        with self.lock:
            return self._account(row["id"]), self._open_session(row["id"])

    def recover(self, name, recovery, password) -> tuple[dict, str, str]:
        """Change un mot de passe oublié grâce au code de secours, qui est alors remplacé."""
        password = _check_password(password)
        row = self._row_by_name(name)
        valid = check_secret(clean_recovery(recovery)[:40], row["recovery"] if row else DUMMY)
        if not row or not valid:
            raise AccountError("Pseudo ou code de secours incorrect.")
        fresh = new_recovery()
        hashed, hashed_recovery = hash_secret(password), hash_secret(clean_recovery(fresh))
        with self.lock:
            self.db.execute("UPDATE accounts SET password = ?, recovery = ? WHERE id = ?",
                            (hashed, hashed_recovery, row["id"]))
            # Les anciennes sessions ne servent plus : quelqu'un a peut-être le mot de passe.
            self.db.execute("DELETE FROM sessions WHERE account = ?", (row["id"],))
            return self._account(row["id"]), self._open_session(row["id"]), fresh

    def session(self, token) -> dict | None:
        """Le compte connecté avec ce jeton, ou None."""
        if not isinstance(token, str) or not 20 <= len(token) <= 100:
            return None
        key = _session_key(token)
        with self.lock:
            row = self.db.execute("SELECT account, seen FROM sessions WHERE token = ?", (key,)).fetchone()
            if row is None:
                return None
            seen = datetime.fromisoformat(row["seen"])
            if now() - seen > timedelta(days=SESSION_DAYS):
                self.db.execute("DELETE FROM sessions WHERE token = ?", (key,))
                return None
            if now() - seen > SEEN_EVERY:
                self.db.execute("UPDATE sessions SET seen = ? WHERE token = ?", (now().isoformat(), key))
            return self._account(row["account"])

    def logout(self, token):
        if isinstance(token, str):
            with self.lock:
                self.db.execute("DELETE FROM sessions WHERE token = ?", (_session_key(token),))

    def delete(self, account_id: int, password) -> None:
        """Supprime le compte et tout ce qui le concerne, après avoir vérifié le mot de passe."""
        with self.lock:
            row = self.db.execute("SELECT password FROM accounts WHERE id = ?", (account_id,)).fetchone()
        if row is None or not check_secret(str(password)[:MAX_PASSWORD], row["password"]):
            raise AccountError("Mot de passe incorrect.")
        with self.lock:
            self.db.execute("DELETE FROM accounts WHERE id = ?", (account_id,))  # sessions et parties suivent

    def prune(self):
        """Efface les sessions expirées."""
        limit = (now() - timedelta(days=SESSION_DAYS)).isoformat()
        with self.lock:
            self.db.execute("DELETE FROM sessions WHERE seen < ?", (limit,))

    # ---------- Parties ----------

    def record_game(self, account_id: int, game: dict) -> dict:
        """Garde le bilan d'une partie terminée : jeu, mode, mains, gain, place, précision.

        Rend ce que la partie fait gagner : {"titles": [surnoms nouveaux], "level": nouveau niveau ou None}.
        """
        with self.lock:
            cursor = self.db.execute(
                "INSERT INTO games (account, played, game, mode, hands, net, place, players, accuracy,"
                " important, well_played, opponent)"
                " SELECT ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ? WHERE EXISTS (SELECT 1 FROM accounts WHERE id = ?)",
                (account_id, now().isoformat(), game["game"], game["mode"], game["hands"], game["net"],
                 game.get("place"), game["players"], game.get("accuracy"), game.get("important"),
                 game.get("well_played"), game.get("opponent"), account_id),
            )
            if not cursor.rowcount:
                return {"titles": [], "level": None}  # compte supprimé entre-temps
            return self._award(account_id, game)

    def profile(self, account_id: int) -> dict | None:
        """Le compte, ses statistiques et ses dernières parties."""
        with self.lock:
            account = self._account(account_id)
            if account is None:
                return None
            totals = self.db.execute(
                "SELECT COUNT(*) AS games, COALESCE(SUM(hands), 0) AS hands,"
                # Le bilan des jetons ne compte que les parties libres : ailleurs, c'est la place qui compte.
                " SUM(mode = 'free') AS free, COALESCE(SUM(CASE WHEN mode = 'free' THEN net END), 0) AS net,"
                " SUM(mode = 'sng') AS sng, SUM(mode = 'sng' AND place = 1) AS sng_wins,"
                " SUM(mode = 'tournament') AS tournaments, MIN(CASE WHEN mode = 'tournament' THEN place END) AS best,"
                " ROUND(AVG(accuracy)) AS accuracy, COUNT(accuracy) AS reviewed"
                " FROM games WHERE account = ?",
                (account_id,),
            ).fetchone()
            recent = self.db.execute(
                "SELECT played, game, mode, hands, net, place, players, accuracy FROM games"
                " WHERE account = ? ORDER BY played DESC, id DESC LIMIT ?",
                (account_id, RECENT_GAMES),
            ).fetchall()
            standing = self._standing(account_id)
            earned = {line["title"]: line["earned"] for line in self.db.execute(
                "SELECT title, earned FROM titles WHERE account = ?", (account_id,))}
            beaten = self._beaten(account_id)
        stats = {key: totals[key] or 0 for key in totals.keys()}
        stats["accuracy"] = int(totals["accuracy"]) if totals["accuracy"] is not None else None
        stats["best"] = totals["best"]  # meilleure place en tournoi, ou None
        level = {
            "index": account["level"],
            "precision": standing["precision"],
            "sample": standing["sample"],
            "hands": standing["holdem_hands"],
            "ladder": levels.ladder(),
        }
        titles = [{"key": key, "name": name, "how": how, "earned": earned.get(key)} for key, name, how in levels.TITLES]
        return {"account": account, "stats": stats, "games": [dict(row) for row in recent], "level": level,
                "titles": titles, "rewards": cosmetics.catalog(account["level"], set(earned)), "beaten": beaten}

    # ---------- Niveaux et surnoms ----------

    def set_title(self, account_id: int, key: str | None):
        """Le surnom porté : un de ceux qu'il a gagnés, ou aucun."""
        with self.lock:
            if key is not None and not self.db.execute(
                    "SELECT 1 FROM titles WHERE account = ? AND title = ?", (account_id, key)).fetchone():
                raise AccountError("Ce surnom n'est pas encore gagné.")
            self.db.execute("UPDATE accounts SET title = ? WHERE id = ?", (key, account_id))

    # ---------- Apparence ----------

    def set_avatar(self, account_id: int, code) -> str:
        """L'avatar dessiné du compte. Ses traits à gagner doivent l'avoir été."""
        with self.lock:
            account = self._account(account_id)
            if account is None:
                raise AccountError("Ce compte n'existe plus.")
            try:
                code = cosmetics.check_avatar(code, account["level"], self._titles(account_id))
            except ValueError as error:
                raise AccountError(str(error)) from None
            self.db.execute("UPDATE accounts SET avatar = ? WHERE id = ?", (code, account_id))
        return code

    def set_skins(self, account_id: int, code) -> str:
        """Les skins du compte : tapis, cartes et cadre. Ceux à gagner doivent l'avoir été."""
        with self.lock:
            account = self._account(account_id)
            if account is None:
                raise AccountError("Ce compte n'existe plus.")
            try:
                code = cosmetics.check_skins(code, account["level"], self._titles(account_id))
            except ValueError as error:
                raise AccountError(str(error)) from None
            self.db.execute("UPDATE accounts SET skins = ? WHERE id = ?", (code, account_id))
        return code

    def set_photo(self, account_id: int, data: bytes) -> str:
        """La photo du compte, déjà réduite par le téléphone. Rend son adresse, qui change à chaque photo."""
        kind = cosmetics.photo_kind(data)
        if kind is None:
            raise AccountError("Cette image n'est pas une photo JPEG, PNG ou WebP.")
        if len(data) > cosmetics.PHOTO_MAX:
            raise AccountError("Photo trop lourde.")
        key = secrets.token_urlsafe(18)
        with self.lock:
            if self._account(account_id) is None:
                raise AccountError("Ce compte n'existe plus.")
            self.db.execute(
                "INSERT INTO photos (account, key, kind, data, updated) VALUES (?, ?, ?, ?, ?)"
                " ON CONFLICT(account) DO UPDATE SET key = excluded.key, kind = excluded.kind,"
                " data = excluded.data, updated = excluded.updated",
                (account_id, key, kind, data, now().isoformat()))
        return photo_url(key)

    def remove_photo(self, account_id: int):
        with self.lock:
            self.db.execute("DELETE FROM photos WHERE account = ?", (account_id,))

    def photo(self, key) -> tuple[str, bytes] | None:
        """(type, octets) de la photo à cette adresse, ou None."""
        if not isinstance(key, str) or len(key) > 40:
            return None
        with self.lock:
            row = self.db.execute("SELECT kind, data FROM photos WHERE key = ?", (key,)).fetchone()
        return (row["kind"], bytes(row["data"])) if row else None

    def rewards(self, account_id: int) -> tuple[int, set]:
        """Le niveau et les surnoms gagnés : ce qui ouvre les récompenses."""
        with self.lock:
            account = self._account(account_id)
            return (account["level"] if account else 0), self._titles(account_id)

    def beaten(self, account_id: int) -> list[str]:
        """Les adversaires de l'entraîneur battus au moins une fois en défi."""
        with self.lock:
            return self._beaten(account_id)

    def _beaten(self, account_id: int) -> list[str]:
        return sorted(row[0] for row in self.db.execute(
            "SELECT DISTINCT opponent FROM games WHERE account = ? AND opponent IS NOT NULL AND place = 1",
            (account_id,)))

    def _titles(self, account_id: int) -> set:
        return {row[0] for row in self.db.execute("SELECT title FROM titles WHERE account = ?", (account_id,))}

    def _standing(self, account_id: int) -> dict:
        """Ce dont les niveaux et les surnoms ont besoin, tiré du bilan des parties."""
        row = self.db.execute(
            "SELECT COALESCE(SUM(hands), 0) AS hands,"
            " COALESCE(SUM(CASE WHEN game = 'holdem' THEN hands END), 0) AS holdem_hands,"
            " COALESCE(SUM(mode = 'tournament' AND place <= 3), 0) AS podiums"
            " FROM games WHERE account = ?",
            (account_id,),
        ).fetchone()
        kinds = {line[0] for line in self.db.execute(
            "SELECT DISTINCT game FROM games WHERE account = ?", (account_id,))}
        recent = self.db.execute(
            "SELECT important, well_played FROM games WHERE account = ? AND game = 'holdem' AND important > 0"
            " ORDER BY id DESC LIMIT ?",
            (account_id, levels.SAMPLE),
        ).fetchall()
        accuracy, sample = levels.precision((line["important"], line["well_played"]) for line in recent)
        steady = [round(100 * line["well_played"] / line["important"]) for line in recent
                  if line["important"] >= levels.STEADY_DECISIONS][:levels.STEADY_GAMES]
        return {**dict(row), "kinds": kinds, "precision": accuracy, "sample": sample, "steady": steady}

    def _award(self, account_id: int, game: dict) -> dict:
        """Les surnoms et le niveau que la dernière partie fait gagner : gardés, et rendus s'ils sont nouveaux."""
        standing = self._standing(account_id)
        have = {line[0] for line in self.db.execute("SELECT title FROM titles WHERE account = ?", (account_id,))}
        new = sorted(levels.earned(game, standing) - have, key=[key for key, _, _ in levels.TITLES].index)
        moment = now().isoformat()
        self.db.executemany("INSERT INTO titles (account, title, earned) VALUES (?, ?, ?)",
                            [(account_id, key, moment) for key in new])
        level = levels.level_for(standing["precision"], standing["holdem_hands"])
        current = self.db.execute("SELECT level FROM accounts WHERE id = ?", (account_id,)).fetchone()["level"]
        if level > current:  # un niveau atteint reste acquis
            self.db.execute("UPDATE accounts SET level = ? WHERE id = ?", (level, account_id))
        return {"titles": new, "level": level if level > current else None}

    # ---------- Tournois ----------

    def plan_tournament(self, starts: datetime, seats: int):
        """Prévoit un tournoi à cette heure, s'il ne l'est pas déjà."""
        with self.lock:
            self.db.execute("INSERT OR IGNORE INTO tournaments (starts, seats) VALUES (?, ?)", (stamp(starts), seats))

    def tournaments(self, since: datetime, until: datetime) -> list[dict]:
        """Les tournois qui commencent dans cet intervalle, avec leur nombre d'inscrits."""
        with self.lock:
            rows = self.db.execute(
                "SELECT t.*, (SELECT COUNT(*) FROM entries WHERE tournament = t.id) AS registered"
                " FROM tournaments t WHERE starts >= ? AND starts < ? ORDER BY starts",
                (stamp(since), stamp(until)),
            ).fetchall()
        return [dict(row) for row in rows]

    def tournament(self, tournament_id: int) -> dict | None:
        with self.lock:
            row = self.db.execute(
                "SELECT t.*, (SELECT COUNT(*) FROM entries WHERE tournament = t.id) AS registered"
                " FROM tournaments t WHERE id = ?",
                (tournament_id,),
            ).fetchone()
        return dict(row) if row else None

    def due_tournaments(self, moment: datetime) -> list[dict]:
        """Les tournois encore ouverts dont l'heure de départ est passée."""
        with self.lock:
            rows = self.db.execute("SELECT * FROM tournaments WHERE state = 'open' AND starts <= ? ORDER BY starts",
                                   (stamp(moment),)).fetchall()
        return [dict(row) for row in rows]

    def set_tournament(self, tournament_id: int, **fields):
        if not fields or not set(fields) <= TOURNAMENT_FIELDS:
            raise ValueError(f"Champs de tournoi inconnus : {sorted(set(fields) - TOURNAMENT_FIELDS)}")
        columns = ", ".join(f"{key} = ?" for key in fields)
        with self.lock:
            self.db.execute(f"UPDATE tournaments SET {columns} WHERE id = ?", (*fields.values(), tournament_id))

    def stop_running(self, keep=()):
        """Un redémarrage perd les tournois en cours : ils sont notés annulés."""
        keep = sorted(keep)
        marks = ", ".join("?" for _ in keep)
        with self.lock:
            self.db.execute(f"UPDATE tournaments SET state = 'cancelled' WHERE state = 'running'"
                            f" AND id NOT IN ({marks})", keep)

    def tournament_filled(self) -> bool:
        """Un tournoi s'est-il déjà rempli sans bots ?"""
        with self.lock:
            return self.db.execute("SELECT 1 FROM tournaments WHERE humans >= seats LIMIT 1").fetchone() is not None

    def register(self, tournament_id: int, account_id: int):
        with self.lock:
            row = self.db.execute(
                "SELECT state, starts, seats, (SELECT COUNT(*) FROM entries WHERE tournament = t.id) AS registered"
                " FROM tournaments t WHERE id = ?",
                (tournament_id,),
            ).fetchone()
            if row is None:
                raise AccountError("Ce tournoi n'existe pas.")
            if row["state"] != "open" or row["starts"] <= stamp(now()):
                raise AccountError("Les inscriptions sont fermées.")
            if self._registered(tournament_id, account_id):
                return
            if row["registered"] >= row["seats"]:
                raise AccountError("Le tournoi est complet.")
            self.db.execute("INSERT INTO entries (tournament, account, registered) VALUES (?, ?, ?)",
                            (tournament_id, account_id, now().isoformat()))

    def unregister(self, tournament_id: int, account_id: int):
        with self.lock:
            row = self.db.execute("SELECT state FROM tournaments WHERE id = ?", (tournament_id,)).fetchone()
            if row is None or row["state"] != "open":
                raise AccountError("Le tournoi a déjà commencé.")
            self.db.execute("DELETE FROM entries WHERE tournament = ? AND account = ?", (tournament_id, account_id))

    def registered(self, tournament_id: int, account_id: int) -> bool:
        with self.lock:
            return self._registered(tournament_id, account_id)

    def entries(self, tournament_id: int) -> list[dict]:
        """Les inscrits, dans l'ordre d'inscription, avec leur place une fois éliminés."""
        with self.lock:
            rows = self.db.execute(
                "SELECT e.account, a.name, a.title, e.place FROM entries e JOIN accounts a ON a.id = e.account"
                " WHERE e.tournament = ? ORDER BY e.registered, e.account",
                (tournament_id,),
            ).fetchall()
        return [dict(row) for row in rows]

    def set_place(self, tournament_id: int, account_id: int, place: int):
        with self.lock:
            self.db.execute("UPDATE entries SET place = ? WHERE tournament = ? AND account = ?",
                            (place, tournament_id, account_id))

    # ---------- Interne ----------

    def _registered(self, tournament_id: int, account_id: int) -> bool:
        return self.db.execute("SELECT 1 FROM entries WHERE tournament = ? AND account = ?",
                               (tournament_id, account_id)).fetchone() is not None

    def _row_by_name(self, name):
        key = name_key(clean_name(name if isinstance(name, str) else ""))
        with self.lock:
            return self.db.execute("SELECT id, password, recovery FROM accounts WHERE name_key = ?", (key,)).fetchone()

    def _account(self, account_id) -> dict | None:
        row = self.db.execute(
            "SELECT a.id, a.name, a.created, a.title, a.level, a.avatar, a.skins, p.key AS photo"
            " FROM accounts a LEFT JOIN photos p ON p.account = a.id WHERE a.id = ?",
            (account_id,)).fetchone()
        if row is None:
            return None
        account = dict(row)
        account["photo"] = photo_url(account["photo"]) if account["photo"] else None
        account["skins"] = account["skins"] or cosmetics.NO_SKINS
        return account

    def _open_session(self, account_id: int) -> str:
        token = secrets.token_urlsafe(32)
        stamp = now().isoformat()
        self.db.execute("INSERT INTO sessions (token, account, created, seen) VALUES (?, ?, ?, ?)",
                        (_session_key(token), account_id, stamp, stamp))
        return token
