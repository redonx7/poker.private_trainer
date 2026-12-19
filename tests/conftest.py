"""Réglages communs aux tests."""

import os

# Aucun test n'écrit dans data/poker.db : la base par défaut est en mémoire.
os.environ["POKER_DB"] = ":memory:"
