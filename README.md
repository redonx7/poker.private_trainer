# Poker entre amis

> Nom provisoire. Application de poker privée et gratuite, avec une review de chaque partie inspirée des échecs en ligne.

**Statut : V0 jouable.** La V1, la V2 et la V3 décrites plus bas ne sont pas encore codées.

## Lancer le jeu

Il faut Python 3.10 ou plus récent. Dans un terminal, depuis ce dossier :

```
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
python run.py
```

Sous Windows, remplace les deux premières lignes par `py -m venv .venv` et `.venv\Scripts\activate`.

Ouvre `http://localhost:8000`, crée une table et partage le lien. Les téléphones doivent être sur le même Wi-Fi que l'ordinateur. S'ils n'arrivent pas à se connecter, autorise Python dans le pare-feu.

**Essayer tout seul :** crée une table, puis touche « Ajouter un bot » dans le salon. Pendant la partie, l'hôte peut aussi en ajouter ou en retirer depuis le Menu. Les bots jouent une stratégie simple, voient seulement leurs propres cartes et reprennent des jetons gratuits quand ils n'en ont plus. Ils ne jouent jamais sans au moins un humain présent.

Pour tester le réseau avec de vrais clients, `bots.py` connecte des bots externes depuis un deuxième terminal (avec `.venv` activé) :

```
python bots.py CODE 3
```

**Lancer les tests :**

```
pip install -r requirements-dev.txt
python -m pytest
```

## Le code

| Fichier | Rôle |
| --- | --- |
| `poker/cards.py` | Cartes, paquet, comparaison des mains |
| `poker/engine.py` | Règles du Hold'em : mises, tapis, pots secondaires |
| `poker/room.py` | Table privée : joueurs, minuteur, reconnexion, revanche |
| `poker/bots.py` | Stratégie des bots ajoutés depuis l'interface |
| `poker/server.py` | Serveur web et messages |
| `static/` | Interface (HTML, CSS, JavaScript) |
| `tests/` | Tests du moteur et du serveur |
| `bots.py` | Bots externes, pour tester le réseau |

Commence par lire `cards.py`, puis `engine.py`.

## Limites de la V0

- Les tables sont gardées en mémoire : elles disparaissent si le serveur s'arrête, et une heure après le départ du dernier joueur.
- Le serveur doit tourner en un seul processus.
- L'âge est déclaré par le joueur, sans vérification.
- Les blinds restent à 10 / 20. Les blinds qui montent arrivent avec le sit and go.
- La limite de temps réglable et le choix des notifications ne sont pas faits. La pause est proposée après 2 heures.
- Un joueur qui quitte la table n'apparaît pas dans le résumé.
- En Wi-Fi local, la connexion n'est pas chiffrée. Utilise HTTPS dès que le jeu est accessible sur Internet.

## Le projet

- Texas Hold'em No Limit, de 2 à 9 joueurs
- Tables privées, avec un code ou un lien d'invitation
- Jetons fictifs uniquement, aucune mise réelle
- Review après la partie : elle note la décision, jamais le résultat

## Les modes de jeu

| Mode | Joueurs | Principe | Version |
| --- | --- | --- | --- |
| Partie libre | 2 à 9 | Recharge gratuite de jetons, fin décidée par l'hôte | V0 |
| Sit and go | 2 à 9 | Départ quand la table est pleine ou lancé par l'hôte, blinds qui montent, 20 à 30 minutes | V1 |
| 2 contre 2 | 4 | Cartes de l'allié visibles, tapis commun, 5 meilleures cartes parmi 9 | V2 |
| Blind Bluff (nom provisoire) | 2 à 6 | Deux cartes : une que tu es seul à voir, une que tous voient sauf toi | V2 |
| Tournois | Plusieurs tables | Un par jour à 21 h 30, puis 3 (13 h, 18 h et 21 h 30) une fois le premier rempli sans bots | V2 |

## Roadmap

Durées estimées pour une personne seule, à temps partiel.

| Version | Contenu | Durée |
| --- | --- | --- |
| V0 : prototype | Moteur, table privée, bouton Revanche, résumé de soirée | 6 à 8 semaines |
| V1 : MVP | Sit and go, mode spectateur, emotes, review des cas clairs, moment clé | 8 à 10 semaines |
| V2 : coach et compétition | Comptes, entraîneur, review détaillée, niveaux et surnoms, 2 contre 2, Blind Bluff, tournois, saisons | 17 à 24 semaines |
| V3 : fun et revenus | Skins, emotes spéciales, animations évolutives, vocal, abonnement, stores | 6 à 9 semaines |

La V1 démarre si au moins 1 groupe de test sur 2 relance une partie de la V0 dans les 7 jours.

### Tâches de la V0

**Cadrage**

- [x] Fixer les blinds, les jetons de départ et le temps par tour
- [x] Dessiner les écrans : accueil, salon, table, résumé de soirée

**Moteur**

- [x] Cartes, paquet et mélange sécurisé
- [x] Comparaison de deux mains
- [x] Tours de mise et relances No Limit
- [x] Tapis et pots secondaires
- [x] Enregistrement de chaque action
- [x] Simulation de 10 000 mains avec un total de jetons constant

**Serveur et interface**

- [x] Table privée avec code et lien d'invitation
- [x] Minuteur et reconnexion
- [x] Partie libre avec recharge gratuite
- [x] Table, cartes, mises et boutons d'action sur mobile
- [x] Résumé de soirée à partager
- [x] Bouton Revanche et choix de la prochaine date avec le groupe

**Test**

- [ ] Mise en ligne en HTTPS
- [ ] 3 soirées de jeu avec 2 groupes différents

## Technique

| Partie | Choix |
| --- | --- |
| Serveur | Python, FastAPI, WebSockets |
| Interface | HTML, CSS, JavaScript, pensée d'abord pour le mobile |
| Données | En mémoire, puis PostgreSQL à partir des comptes (V2) |

### Principes à respecter

1. **Le serveur décide de tout.** Il mélange, distribue et valide chaque action.
2. **Aucune carte interdite ne quitte le serveur.** Chaque joueur reçoit seulement ce qu'il a le droit de voir :

| Mode | Cartes envoyées au joueur avant l'abattage |
| --- | --- |
| Texas Hold'em | Les siennes et les cartes communes |
| 2 contre 2 | Les siennes, celles de son allié et les cartes communes |
| Blind Bluff | Sa carte privée et les cartes « front » des autres, jamais la sienne |
| Spectateur | Les cartes communes, s'il y en a |

3. **Le moteur ne dépend pas du réseau.** Il se teste seul, sans serveur ni interface.
4. **Chaque action est enregistrée**, car la review en a besoin.

## La review

La review apparaît après la partie et n'utilise pas les cartes adverses. Les notes sont des estimations : Brillant, Meilleur, Très bon / Bon, Imprécision, Erreur, Gaffe.

En V1, seuls les cas clairs sont notés : mains de départ, tapis et cote du pot. Les autres décisions affichent « non noté ». La review montre d'abord le meilleur coup, puis une seule erreur à travailler.

Les niveaux (Débutant, Initié, Régulier, Solide, Expert, Maître) attendent que la review soit jugée fiable. Le 2 contre 2 et Blind Bluff n'y comptent pas.

## Règles du projet

- Aucune mise réelle, ni en euros ni en crypto
- Jetons impossibles à retirer ou à revendre
- Tournois gratuits, ouverts à tous et sans lot de valeur
- Récompenses exclusives, jamais vendues en boutique
- Règlements d'argent entre joueurs interdits par les conditions d'utilisation
- App réservée aux adultes, avec âge déclaré dès la V0
- Pas de vente de jetons, de coffre aléatoire ni de série quotidienne à perdre
- Limite de temps réglable, pause proposée après 2 heures et notifications au choix
- Visuels originaux, sans élément repris d'une autre application ou d'un anime

Les règles sur les récompenses et l'abonnement restent à faire valider par un avocat avant l'ouverture au public.
