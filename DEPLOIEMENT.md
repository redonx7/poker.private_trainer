# Mettre le jeu en ligne

Le jeu tourne dans Docker, derrière [Caddy](https://caddyserver.com), qui obtient et renouvelle tout seul le certificat HTTPS. Compte une demi-heure la première fois.

## Ce qu'il te faut

- **Un petit serveur Linux** (un VPS) avec une adresse IP publique. 1 processeur et 1 Go de mémoire suffisent pour plusieurs tables.
- **Un nom de domaine**, ou un sous-domaine, par exemple `poker.exemple.fr`.
- **Docker et Docker Compose** sur le serveur. Suis la page officielle « Install Docker Engine » pour ta distribution.

## Les étapes

1. **Fais pointer le domaine vers le serveur.** Chez ton registrar, crée un enregistrement `A` : `poker.exemple.fr` → l'adresse IP du serveur (et un `AAAA` si le serveur a une adresse IPv6). Attends que `ping poker.exemple.fr` réponde avec la bonne adresse.

2. **Ouvre les ports 80 et 443** dans le pare-feu du serveur et, s'il y en a un, dans celui de l'hébergeur. Avec `ufw` :

   ```
   sudo ufw allow 80,443/tcp
   sudo ufw allow 443/udp
   ```

3. **Copie le code sur le serveur**, depuis le dossier du projet sur ton ordinateur :

   ```
   rsync -av --exclude .git --exclude .venv --exclude __pycache__ ./ moi@serveur:poker/
   ```

4. **Indique ton domaine**, sur le serveur :

   ```
   cd poker
   cp .env.example .env
   nano .env        # DOMAIN=poker.exemple.fr
   ```

5. **Lance le jeu** :

   ```
   docker compose up -d --build
   ```

   Ouvre `https://poker.exemple.fr`. Le premier chargement peut prendre quelques secondes, le temps que Caddy obtienne le certificat.

## Au quotidien

| Pour | Commande, dans le dossier `poker` |
| --- | --- |
| Voir si tout tourne | `docker compose ps` |
| Lire les journaux | `docker compose logs -f` |
| Mettre à jour après avoir recopié le code | `docker compose up -d --build` |
| Tout arrêter | `docker compose down` |

**Une mise à jour efface les tables en cours**, car elles sont gardées en mémoire. Fais-la quand personne ne joue.

## Si ça ne marche pas

- **Le site ne répond pas :** vérifie le DNS (`ping`), les ports 80 et 443, puis `docker compose logs caddy`.
- **Caddy n'obtient pas de certificat :** le domaine doit pointer vers ce serveur et le port 80 doit être ouvert. Caddy réessaie tout seul.
- **La table se déconnecte sans arrêt :** un autre proxy devant Caddy (Cloudflare, par exemple) doit laisser passer les WebSockets. Caddy doit aussi lui faire confiance (`trusted_proxies`), sinon tous les joueurs semblent venir de la même adresse et les freins anti-abus les bloquent ensemble.

## À savoir

- **Un seul processus.** Ne lance pas le jeu avec plusieurs workers : chaque processus aurait ses propres tables.
- **Ne publie jamais le port 8000.** Le jeu fait confiance à l'adresse IP que Caddy lui transmet. S'il était joignable directement, n'importe qui pourrait se faire passer pour une autre adresse et contourner les freins anti-abus.
- **Les freins anti-abus** sont réglés en haut de `poker/server.py` : 10 tables créées par adresse IP toutes les 10 minutes, 20 codes faux, 20 connexions ouvertes en même temps et 5 messages par seconde par connexion.
- **Aucun journal d'accès** n'est gardé : ni Caddy ni le jeu n'enregistrent les adresses des joueurs.
- **Pour jouer en Wi-Fi local**, rien ne change : `python run.py` suffit, sans Docker.
