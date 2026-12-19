"""Des freins contre les abus : trop de tables, de codes faux ou de messages."""

import time
from collections import deque


class Window:
    """Compte les événements récents de chaque adresse sur une durée glissante."""

    def __init__(self, limit: int, seconds: float):
        self.limit = limit
        self.seconds = seconds
        self.events: dict[str, deque] = {}

    def _recent(self, key: str) -> deque:
        now = time.monotonic()
        events = self.events.setdefault(key, deque())
        while events and now - events[0] > self.seconds:
            events.popleft()
        return events

    def full(self, key: str) -> bool:
        return len(self._recent(key)) >= self.limit

    def add(self, key: str):
        self._recent(key).append(time.monotonic())

    def prune(self):
        """Oublie les adresses sans événement récent, pour ne pas grossir sans fin."""
        for key in list(self.events):
            if not self._recent(key):
                del self.events[key]

    def reset(self):
        self.events.clear()


class Bucket:
    """Un seau de jetons : `rate` messages par seconde en moyenne, `burst` d'un coup."""

    def __init__(self, rate: float, burst: int):
        self.rate = rate
        self.burst = burst
        self.tokens = float(burst)
        self.stamp = time.monotonic()

    def allow(self) -> bool:
        now = time.monotonic()
        self.tokens = min(self.burst, self.tokens + (now - self.stamp) * self.rate)
        self.stamp = now
        if self.tokens < 1:
            return False
        self.tokens -= 1
        return True
