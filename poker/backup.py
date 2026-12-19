"""Sauvegarder et restaurer la base des comptes, sans arrêter le jeu.

  python -m poker.backup > sauvegarde.db             écrit une copie de la base
  python -m poker.backup --restore < sauvegarde.db   remplace la base par une copie

Avec Docker, les commandes sont dans DEPLOIEMENT.md. La copie passe par l'API de
sauvegarde de SQLite : elle reste juste même si une partie se termine pendant ce temps.

Les sessions ne sont jamais copiées, et une restauration les efface : chacun se
reconnecte. Sinon, une session fermée depuis la sauvegarde (après un code de secours,
par exemple) redeviendrait valable.
"""

import argparse
import sqlite3
import sys
import tempfile
from pathlib import Path

from .accounts import DB_PATH, upgrade

TABLES = {"accounts", "sessions", "games"}


class BackupError(Exception):
    """Une sauvegarde ou une restauration impossible, avec un message à montrer."""


def dump(path=DB_PATH) -> bytes:
    """Une copie de la base, sans les sessions, sous forme d'octets."""
    if not Path(path).is_file():
        raise BackupError(f"Aucune base à l'emplacement {path}.")
    with tempfile.TemporaryDirectory() as folder:
        copy = Path(folder) / "copie.db"
        source = sqlite3.connect(path)
        target = sqlite3.connect(copy, isolation_level=None)
        try:
            source.backup(target)
            target.execute("DELETE FROM sessions")
            target.execute("PRAGMA journal_mode = DELETE")  # un seul fichier, sans journal à part
            target.execute("VACUUM")  # rien d'effacé ne reste dans le fichier
        finally:
            target.close()
            source.close()
        return copy.read_bytes()


def restore(data: bytes, path=DB_PATH):
    """Remplace le contenu de la base par une copie faite avec dump()."""
    with tempfile.TemporaryDirectory() as folder:
        copy = Path(folder) / "copie.db"
        copy.write_bytes(data)
        source = sqlite3.connect(copy)
        try:
            _check(source)
            Path(path).parent.mkdir(parents=True, exist_ok=True)
            target = sqlite3.connect(path, isolation_level=None)
            try:
                source.backup(target)
                upgrade(target)  # une sauvegarde plus ancienne reçoit les tables et colonnes ajoutées depuis
                target.execute("DELETE FROM sessions")
            finally:
                target.close()
        finally:
            source.close()


def _check(db: sqlite3.Connection):
    """Refuse tout fichier qui n'est pas une base du jeu en bon état."""
    try:
        healthy = db.execute("PRAGMA integrity_check").fetchone()[0] == "ok"
        tables = {row[0] for row in db.execute("SELECT name FROM sqlite_master WHERE type = 'table'")}
    except sqlite3.DatabaseError:
        healthy, tables = False, set()
    if not healthy or not TABLES <= tables:
        raise BackupError("Ce fichier n'est pas une sauvegarde du jeu. La base n'a pas changé.")


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(prog="python -m poker.backup",
                                     description="Sauvegarde ou restaure la base des comptes.")
    parser.add_argument("--restore", action="store_true",
                        help="lit une sauvegarde sur l'entrée et remplace la base")
    parser.add_argument("--db", default=DB_PATH, help=f"la base (par défaut {DB_PATH})")
    args = parser.parse_args(argv)
    try:
        if args.restore:
            restore(sys.stdin.buffer.read(), args.db)
            print("Base restaurée. Chacun doit se reconnecter.", file=sys.stderr)
            return 0
        if sys.stdout.isatty():
            raise BackupError("Envoie la copie dans un fichier : python -m poker.backup > sauvegarde.db")
        sys.stdout.buffer.write(dump(args.db))
        sys.stdout.buffer.flush()
    except BackupError as error:
        print(error, file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
