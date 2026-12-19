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
- chacun peut supprimer son compte : tout ce qui le concerne est effacé.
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
    created TEXT NOT NULL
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
    accuracy INTEGER
);
CREATE INDEX IF NOT EXISTS games_by_account ON games (account, played);
CREATE INDEX IF NOT EXISTS sessions_by_account ON sessions (account);
"""


class AccountError(Exception):
    """Une demande refusée. Le message peut être montré au joueur."""


def now() -> datetime:
    return datetime.now(timezone.utc)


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
        self.db.executescript(SCHEMA)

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

    def record_game(self, account_id: int, game: dict):
        """Garde le bilan d'une partie terminée : jeu, mode, mains, gain, place, précision."""
        with self.lock:
            self.db.execute(
                "INSERT INTO games (account, played, game, mode, hands, net, place, players, accuracy)"
                " SELECT ?, ?, ?, ?, ?, ?, ?, ?, ? WHERE EXISTS (SELECT 1 FROM accounts WHERE id = ?)",
                (account_id, now().isoformat(), game["game"], game["mode"], game["hands"], game["net"],
                 game.get("place"), game["players"], game.get("accuracy"), account_id),
            )

    def profile(self, account_id: int) -> dict | None:
        """Le compte, ses statistiques et ses dernières parties."""
        with self.lock:
            account = self._account(account_id)
            if account is None:
                return None
            totals = self.db.execute(
                "SELECT COUNT(*) AS games, COALESCE(SUM(hands), 0) AS hands, COALESCE(SUM(net), 0) AS net,"
                " SUM(mode = 'sng') AS sng, SUM(mode = 'sng' AND place = 1) AS sng_wins,"
                " ROUND(AVG(accuracy)) AS accuracy, COUNT(accuracy) AS reviewed"
                " FROM games WHERE account = ?",
                (account_id,),
            ).fetchone()
            recent = self.db.execute(
                "SELECT played, game, mode, hands, net, place, players, accuracy FROM games"
                " WHERE account = ? ORDER BY played DESC, id DESC LIMIT ?",
                (account_id, RECENT_GAMES),
            ).fetchall()
        stats = {key: totals[key] or 0 for key in totals.keys()}
        stats["accuracy"] = int(totals["accuracy"]) if totals["accuracy"] is not None else None
        return {"account": account, "stats": stats, "games": [dict(row) for row in recent]}

    # ---------- Interne ----------

    def _row_by_name(self, name):
        key = name_key(clean_name(name if isinstance(name, str) else ""))
        with self.lock:
            return self.db.execute("SELECT id, password, recovery FROM accounts WHERE name_key = ?", (key,)).fetchone()

    def _account(self, account_id) -> dict | None:
        row = self.db.execute("SELECT id, name, created FROM accounts WHERE id = ?", (account_id,)).fetchone()
        return dict(row) if row else None

    def _open_session(self, account_id: int) -> str:
        token = secrets.token_urlsafe(32)
        stamp = now().isoformat()
        self.db.execute("INSERT INTO sessions (token, account, created, seen) VALUES (?, ?, ?, ?)",
                        (_session_key(token), account_id, stamp, stamp))
        return token
