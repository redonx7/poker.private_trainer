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
   rsync -av --exclude .git --exclude .venv --exclude __pycache__ --exclude data ./ moi@serveur:poker/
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
| Sauvegarder les comptes | `docker compose exec -T app python -m poker.backup > sauvegarde.db` |
| Tout arrêter | `docker compose down` |

**Une mise à jour efface les tables en cours**, car elles sont gardées en mémoire. Un tournoi en cours est annulé, sans classement. Fais-la quand personne ne joue, et pas autour de 21 h 30, l'heure du tournoi. Les comptes et les inscriptions aux tournois, eux, sont gardés.

**N'ajoute jamais `-v` à `docker compose down`** : cette option efface les volumes, donc tous les comptes.

## Les comptes et leurs sauvegardes

Les comptes, le bilan des parties et les tournois (horaires, inscriptions, places) sont dans une base SQLite, un seul fichier rangé dans le volume Docker `poker_data`. Elle survit aux mises à jour et aux redémarrages, mais pas à une panne du disque : sauvegarde-la.

**Sauvegarder**, sans arrêter le jeu, depuis le dossier `poker` :

```
docker compose exec -T app python -m poker.backup > sauvegarde.db
```

Pour une sauvegarde chaque nuit, crée le dossier `sauvegardes`, puis ajoute cette ligne avec `crontab -e`. Elle garde un mois de copies ; les `%` doivent rester précédés d'un `\` :

```
0 4 * * * cd ~/poker && docker compose exec -T app python -m poker.backup > sauvegardes/$(date +\%F).db && find sauvegardes -name '*.db' -mtime +30 -delete
```

Une copie qui reste sur le serveur ne protège pas d'une panne du serveur. Récupère-les de temps en temps sur ton ordinateur :

```
rsync -av moi@serveur:poker/sauvegardes/ ./sauvegardes-poker/
```

Les copies ne contiennent aucune session, et les mots de passe et codes de secours n'y sont que hachés. Elles contiennent les pseudos et le bilan des parties : garde-les pour toi.

**Restaurer**, si la base est perdue ou abîmée :

```
docker compose exec -T app python -m poker.backup --restore < sauvegarde.db
```

Le jeu continue de tourner pendant la restauration. Un fichier qui n'est pas une sauvegarde du jeu est refusé, et la base reste alors telle quelle. Après une restauration, tout le monde doit se reconnecter, et ce qui a changé depuis la sauvegarde est perdu : comptes créés, parties jouées, mots de passe changés.

## Si ça ne marche pas

- **Le site ne répond pas :** vérifie le DNS (`ping`), les ports 80 et 443, puis `docker compose logs caddy`.
- **Caddy n'obtient pas de certificat :** le domaine doit pointer vers ce serveur et le port 80 doit être ouvert. Caddy réessaie tout seul.
- **La table se déconnecte sans arrêt :** un autre proxy devant Caddy (Cloudflare, par exemple) doit laisser passer les WebSockets. Caddy doit aussi lui faire confiance (`trusted_proxies`), sinon tous les joueurs semblent venir de la même adresse et les freins anti-abus les bloquent ensemble.

## À savoir

- **Un seul processus.** Ne lance pas le jeu avec plusieurs workers : chaque processus aurait ses propres tables.
- **Ne publie jamais le port 8000.** Le jeu fait confiance à l'adresse IP que Caddy lui transmet. S'il était joignable directement, n'importe qui pourrait se faire passer pour une autre adresse et contourner les freins anti-abus.
- **Les freins anti-abus** sont réglés en haut de `poker/server.py`. Par adresse IP : 10 tables créées et 20 codes faux toutes les 10 minutes, 20 connexions ouvertes en même temps et 5 messages par seconde par connexion. Pour les comptes : 5 inscriptions par heure, 20 essais de connexion toutes les 10 minutes et 10 essais de code de secours par heure. Pour les tournois : 60 inscriptions ou annulations toutes les 10 minutes. Un même pseudo n'accepte que 10 essais ratés toutes les 10 minutes, d'où qu'ils viennent.
- **Aucun journal d'accès** n'est gardé : ni Caddy ni le jeu n'enregistrent les adresses des joueurs.
- **Ce que garde un compte :** le pseudo, le mot de passe et le code de secours hachés avec scrypt, la date de création, les sessions ouvertes, le bilan de chaque partie terminée, les inscriptions aux tournois avec la place obtenue, le niveau et les surnoms gagnés. Aucune adresse e-mail. Chacun peut supprimer son compte depuis sa page, et tout est alors effacé.
- **Avant d'ouvrir le site au public**, ajoute une courte page de confidentialité qui dit ce qui est gardé, pourquoi et comment le supprimer. Fais-la relire : les comptes sont des données personnelles, même sans e-mail.
- **Pour jouer en Wi-Fi local**, rien ne change : `python run.py` suffit, sans Docker.
