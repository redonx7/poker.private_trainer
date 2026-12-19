"""Sauvegarde et restauration de la base des comptes, pendant que le jeu tourne."""

import io
import sqlite3

import pytest

from poker import accounts as accounts_module
from poker import backup
from poker.accounts import AccountError, Accounts

GAME = {"game": "holdem", "mode": "sng", "hands": 30, "net": 900, "place": 1, "players": 6, "accuracy": 75}


@pytest.fixture(autouse=True)
def fast_hash(monkeypatch):
    monkeypatch.setattr(accounts_module, "SCRYPT_N", 2**8)  # le vrai coût ralentirait les tests


@pytest.fixture
def live(tmp_path):
    """Une base ouverte comme sur le serveur, avec Ana et une partie."""
    database = Accounts(tmp_path / "data" / "poker.db")
    account, token, _ = database.signup("Ana", "secret-123", True)
    database.record_game(account["id"], GAME)
    yield database, tmp_path / "data" / "poker.db", token
    database.close()


def test_a_copy_holds_the_accounts_and_games_but_no_session(live, tmp_path):
    database, path, token = live
    data = backup.dump(path)
    assert data.startswith(b"SQLite format 3\x00")
    copy = tmp_path / "copie.db"
    copy.write_bytes(data)
    db = sqlite3.connect(copy)
    assert db.execute("SELECT name FROM accounts").fetchall() == [("Ana",)]
    assert db.execute("SELECT net, place FROM games").fetchall() == [(900, 1)]
    assert db.execute("SELECT count(*) FROM sessions").fetchone() == (0,)
    db.close()
    assert database.session(token)["name"] == "Ana"  # la base d'origine n'a pas bougé


def test_a_restore_replaces_the_base_while_it_is_open(live, tmp_path):
    _, path, _ = live
    data = backup.dump(path)
    other = Accounts(tmp_path / "autre.db")
    _, ben_token, _ = other.signup("Ben", "secret-456", True)
    backup.restore(data, tmp_path / "autre.db")
    # La connexion déjà ouverte, celle du serveur, voit la base restaurée.
    with pytest.raises(AccountError):
        other.login("Ben", "secret-456")
    account, _ = other.login("Ana", "secret-123")
    assert other.profile(account["id"])["stats"]["sng_wins"] == 1  # sa partie est revenue avec la base
    assert other.session(ben_token) is None  # les sessions sont effacées : chacun se reconnecte
    other.close()


def test_a_restore_refuses_a_file_that_is_not_a_backup(live, tmp_path):
    database, path, token = live
    for junk in (b"", b"pas une base", sqlite_without_accounts(tmp_path)):
        with pytest.raises(backup.BackupError):
            backup.restore(junk, path)
    assert database.session(token)["name"] == "Ana"


def sqlite_without_accounts(tmp_path) -> bytes:
    other = tmp_path / "autre-jeu.db"
    db = sqlite3.connect(other)
    db.execute("CREATE TABLE notes (texte TEXT)")
    db.commit()
    db.close()
    return other.read_bytes()


def test_the_command_line_writes_then_restores(live, tmp_path, capsysbinary, monkeypatch):
    _, path, _ = live
    assert backup.main(["--db", str(path)]) == 0
    data = capsysbinary.readouterr().out
    assert data.startswith(b"SQLite format 3\x00")
    fresh = tmp_path / "neuf" / "poker.db"
    monkeypatch.setattr("sys.stdin", io.TextIOWrapper(io.BytesIO(data)))
    assert backup.main(["--restore", "--db", str(fresh)]) == 0
    restored = Accounts(fresh)
    assert restored.login("Ana", "secret-123")[0]["name"] == "Ana"
    restored.close()


def test_the_command_line_explains_a_missing_base(tmp_path, capsys):
    assert backup.main(["--db", str(tmp_path / "absente.db")]) == 1
    assert "Aucune base" in capsys.readouterr().err
    assert not (tmp_path / "absente.db").exists()


def test_an_older_backup_gets_the_tables_added_since(live, tmp_path):
    database, path, _ = live
    old = tmp_path / "ancienne.db"
    db = sqlite3.connect(old)
    db.executescript("""
        CREATE TABLE accounts (id INTEGER PRIMARY KEY, name TEXT NOT NULL, name_key TEXT NOT NULL UNIQUE,
            password TEXT NOT NULL, recovery TEXT NOT NULL, created TEXT NOT NULL);
        CREATE TABLE sessions (token TEXT PRIMARY KEY, account INTEGER NOT NULL, created TEXT NOT NULL,
            seen TEXT NOT NULL);
        CREATE TABLE games (id INTEGER PRIMARY KEY, account INTEGER NOT NULL, played TEXT NOT NULL,
            game TEXT NOT NULL, mode TEXT NOT NULL, hands INTEGER NOT NULL, net INTEGER NOT NULL,
            place INTEGER, players INTEGER NOT NULL, accuracy INTEGER);
    """)
    db.close()
    backup.restore(old.read_bytes(), path)
    assert database.tournament_filled() is False  # la table des tournois existe à nouveau
    columns = {row[1] for row in database.db.execute("PRAGMA table_info(accounts)")}
    assert {"title", "level"} <= columns  # et les colonnes des niveaux et surnoms aussi
