# Image du jeu. Elle tourne derrière Caddy (voir docker-compose.yml et DEPLOIEMENT.md).
FROM python:3.13-slim

ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1
WORKDIR /app

COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

COPY poker ./poker
COPY static ./static

# Le jeu n'a besoin d'aucun droit particulier. Il n'écrit que dans /app/data, la base
# des comptes, gardée dans un volume (voir docker-compose.yml).
RUN useradd --system --uid 10001 poker && mkdir -p /app/data && chown poker /app/data
ENV POKER_DB=/app/data/poker.db
USER poker

EXPOSE 8000
HEALTHCHECK --interval=30s --timeout=5s --retries=3 \
  CMD python -c "import urllib.request; urllib.request.urlopen('http://127.0.0.1:8000/', timeout=4)"

# Un seul processus : les tables sont gardées en mémoire, les comptes dans SQLite.
# --proxy-headers : l'adresse du joueur vient de Caddy (X-Forwarded-For). On peut faire
# confiance à tout le monde ici, car le port 8000 n'est joignable que par Caddy.
CMD ["uvicorn", "poker.server:app", "--host", "0.0.0.0", "--port", "8000", \
     "--proxy-headers", "--forwarded-allow-ips", "*", \
     "--ws-max-size", "4096", "--no-server-header", "--log-level", "warning"]
