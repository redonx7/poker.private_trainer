# Poker entre amis

> Nom provisoire. Application de poker privée et gratuite, avec une review de chaque partie inspirée des échecs en ligne.

**Statut : V1 terminée, V2 commencée**, sur la branche locale `v1`. La V2 a pour l'instant l'entraîneur, la review détaillée, Blind Bluff, le 2 contre 2, les comptes, les tournois, les niveaux et les surnoms ; la V3 n'est pas commencée.

## Lancer le jeu

Il faut Python 3.10 ou plus récent. Dans un terminal, depuis ce dossier :

```
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
python run.py
```

Sous Windows, remplace les deux premières lignes par `py -m venv .venv` et `.venv\Scripts\activate`.

Ouvre `http://localhost:8000`, crée une table et partage le lien. Les téléphones doivent être sur le même Wi-Fi que l'ordinateur. S'ils n'arrivent pas à se connecter, autorise Python dans le pare-feu. Sous Linux avec ufw (Omarchy, Ubuntu…), ouvre le port à ton réseau local seulement : `sudo ufw allow from 192.168.1.0/24 to any port 8000 proto tcp` (ton réseau est donné par `ip -4 addr`). Un Wi-Fi invité ou d'école isole souvent les appareils entre eux : utilise alors celui de la box.

**Essayer tout seul :** crée une table, puis touche « Ajouter un bot » dans le salon. Pendant la partie, l'hôte peut aussi en ajouter ou en retirer depuis le Menu. Chaque bot a un style (solide, prudent, agressif ou curieux) : il ouvre selon sa place, joue tapis ou couche quand il lui reste peu de jetons et estime ses chances sans jamais voir les cartes des autres. En partie libre, les bots reprennent des jetons gratuits quand ils n'en ont plus. Ils ne jouent jamais sans au moins un humain présent.

**S'entraîner :** depuis l'accueil, « S'entraîner seul » propose des exercices courts : ouvrir ou se coucher, tapis ou couche, payer un tapis, tirage contre un tapis et compter les outs. Chaque réponse est notée avec les règles de la review, et la progression reste sur l'appareil.

**Blind Bluff :** dans le salon, choisis le jeu « Blind Bluff » (de 2 à 6 joueurs). Ses règles sont plus bas.

**Poker indien :** dans le salon, choisis le jeu « Poker indien » (de 2 à 8 joueurs). Ses règles sont plus bas.

**En équipes :** dans le salon, choisis le jeu « En équipes », puis 2 contre 2, 2v2v2 ou 2v2v2v2 ; forme les équipes avec « Changer d'équipe » et complète avec des bots s'il manque du monde. Ses règles sont plus bas.

**Comptes :** facultatifs, depuis « Se connecter ou créer un compte » en bas de l'accueil. Un pseudo et un mot de passe suffisent, sans adresse e-mail. Un code de secours, montré une seule fois à l'inscription, permet de changer un mot de passe oublié. Connecté, ton pseudo te suit sur tous tes appareils et ta page garde le bilan de tes parties : jetons gagnés ou perdus en partie libre, sit and go gagnés, places en tournoi. Elle montre aussi ton niveau, tiré de la précision de la review, et tes surnoms, gagnés en jouant. Une partie quittée en cours de route compte aussi. Tu peux supprimer ton compte depuis cette page : tout est effacé. La base est un seul fichier, `data/poker.db` (la variable `POKER_DB` en choisit un autre).

**Tournois :** l'accueil montre le prochain, chaque soir à 21 h 30 (heure de Paris). Il faut un compte pour s'inscrire, jusqu'à l'heure du départ. Au départ, des bots prennent les places libres, puis chacun est envoyé à sa table. Sur la page du tournoi, tout le monde peut suivre le classement et regarder une table. Ses règles sont plus bas. Pour en essayer un sans attendre le soir, choisis l'heure du départ : `POKER_TOURNOIS=14:05 python run.py` (ou `14:05,14:30` pour deux).

**Mettre le jeu en ligne :** suis [DEPLOIEMENT.md](DEPLOIEMENT.md) (Docker, HTTPS automatique avec Caddy).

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
| `poker/engine.py` | Règles du Hold'em : mises, tapis, pots secondaires, ante. Les autres jeux en héritent |
| `poker/blindbluff.py` | Blind Bluff : qui voit quelle carte, valeur des mains à deux cartes |
| `poker/indian.py` | Poker indien : une carte sur le front, vue de tous sauf de soi |
| `poker/duo.py` | 2 contre 2 : chaque équipe est un joueur à 4 cartes pour le moteur |
| `poker/structure.py` | Blinds qui montent : niveaux et vitesses |
| `poker/room.py` | Table privée : joueurs, spectateurs, minuteur, sit and go, revanche, équipes et conseils du 2 contre 2 |
| `poker/preflop.py` | Classement des 169 mains de départ, fourchettes, calcul des chances |
| `poker/odds.py` | Chances de gagner de chaque main pendant un tapis, carte après carte |
| `poker/personas.py` | Adversaires de l'entraîneur : personnages, styles de jeu, répliques et réactions |
| `poker/cosmetics.py` | Avatars dessinés, skins et photos : bornes, éléments à gagner, formats d'image acceptés |
| `poker/review.py` | Review : rejoue chaque main et note les cas clairs. Tous les seuils sont en haut du fichier |
| `poker/trainer.py` | Entraîneur : situations tirées au hasard, notées par la review |
| `poker/bots.py` | Stratégie et styles des bots ajoutés depuis l'interface |
| `poker/accounts.py` | Comptes : inscription, connexion, code de secours, sessions, bilan des parties, inscriptions aux tournois |
| `poker/tournament.py` | Tournois : horaires, tables de 6, équilibrage, éliminations, classement |
| `poker/levels.py` | Niveaux et surnoms : seuils, conditions, ce qu'une partie montre d'un joueur |
| `poker/backup.py` | Sauvegarde et restauration de la base des comptes, sans arrêter le jeu |
| `poker/limits.py` | Compteurs des freins contre les abus |
| `poker/server.py` | Serveur web, messages, comptes, freins contre les abus, en-têtes de sécurité |
| `static/` | Interface (HTML, CSS, JavaScript) |
| `tests/` | Tests du moteur, du serveur, de la review, de l'entraîneur, des bots, de Blind Bluff, du poker indien, du jeu en équipes, des comptes, des sauvegardes, des tournois, des niveaux et des surnoms, des chances pendant un tapis, des avatars, des skins et des photos, des adversaires de l'entraîneur, des noms globaux de l'interface, des messages absurdes ou malveillants |
| `bots.py` | Bots externes, pour tester le réseau |
| `Dockerfile`, `docker-compose.yml`, `deploy/` | Mise en ligne, voir [DEPLOIEMENT.md](DEPLOIEMENT.md) |

Commence par lire `cards.py`, puis `engine.py`.

## Limites de la V1

- Les tables sont gardées en mémoire : elles disparaissent si le serveur s'arrête, et une heure après le départ du dernier joueur (10 minutes s'il ne restait que des bots).
- Le serveur doit tourner en un seul processus.
- Les comptes sont facultatifs. Sans compte, un joueur est reconnu par son navigateur, le temps de la partie.
- La progression de l'entraîneur reste sur l'appareil, même avec un compte.
- L'âge est déclaré par le joueur, sans vérification.
- La limite de temps réglable et le choix des notifications ne sont pas faits. La pause est proposée après 2 heures.
- Un tournoi en cours est perdu si le serveur s'arrête : au redémarrage, il est annulé, sans classement.
- La review ne note pas encore les tournois.
- La review ne note que les cas clairs. Les chances de gagner sont estimées par tirages au hasard, contre les mains que l'adversaire a probablement : ce sont des estimations.
- En Wi-Fi local, la connexion n'est pas chiffrée. Sur Internet, passe par [DEPLOIEMENT.md](DEPLOIEMENT.md), qui active le HTTPS.

## Le projet

- Texas Hold'em No Limit, de 2 à 9 joueurs, Blind Bluff, de 2 à 6, le poker indien, de 2 à 8, et le jeu en équipes : 2 contre 2, 2v2v2 ou 2v2v2v2
- Tables privées, avec un code ou un lien d'invitation
- Jetons fictifs uniquement, aucune mise réelle
- Review après la partie : elle note la décision, jamais le résultat

## Les modes de jeu

| Mode | Joueurs | Principe | Version |
| --- | --- | --- | --- |
| Partie libre | 2 à 9 | Recharge gratuite de jetons, fin décidée par l'hôte, blinds fixes ou qui montent | V0, blinds qui montent en V1 |
| Sit and go | 2 à 9 | Départ quand la table est pleine ou lancé par l'hôte, blinds qui montent (Hyper 3 min, Turbo 5 min, Normal 10 min par niveau), pas de recharge | V1 |
| En équipes | 4, 6 ou 8 | 2 contre 2, 2v2v2 ou 2v2v2v2 : cartes de l'allié visibles, tapis commun, 3 cartes communes retournées une par une | V2, 3 cartes et 3-4 équipes en V3 |
| Blind Bluff (nom provisoire) | 2 à 6 | Deux cartes : une que tu es seul à voir, une que tous voient sauf toi | V2 |
| Poker indien | 2 à 8 | Une carte sur le front : tu vois celle des autres, jamais la tienne ; la plus haute gagne | V3 |
| Tournois | 18, tables de 6 | Gratuits, sans lot, avec un compte. Un par jour à 21 h 30, puis 3 (13 h, 18 h et 21 h 30) une fois le premier rempli sans bots | V2 |

### Blind Bluff

Ces règles sont des choix, faciles à changer dans `poker/blindbluff.py` :

- Chaque joueur reçoit deux cartes. Celle de gauche, il est seul à la voir. Celle de droite, la carte « front », tous les joueurs de la main la voient, sauf lui.
- Pas de cartes communes : un seul tour de mise, en No Limit, avec les mêmes blinds, modes et réglages que le Hold'em.
- Une paire bat une carte haute, et la plus haute paire gagne. Sans paire, la plus haute carte décide, puis la deuxième. Les couleurs et les suites ne comptent pas. En cas d'égalité, le pot est partagé.
- Les spectateurs ne voient aucune carte avant l'abattage : sinon, un joueur pourrait regarder sa propre carte front depuis un autre appareil. Un joueur arrivé pendant une main voit les cartes front à partir de la main suivante.
- À la fin de la main, chacun découvre sa carte front. Les cartes gardées par les joueurs couchés restent cachées.
- Les bots jouent avec les seules cartes qu'ils ont le droit de voir.
- La review ne note pas Blind Bluff : ses repères viennent du Hold'em.

### Poker indien

Ces règles sont des choix, faciles à changer dans `poker/indian.py` :

- Chaque joueur reçoit une seule carte, « sur le front » : tous les joueurs de la main la voient, sauf lui.
- Pas de cartes communes : un seul tour de mise, puis l'abattage. La plus haute carte gagne, l'As en tête ; les couleurs ne comptent pas et deux cartes de même valeur partagent le pot.
- Les spectateurs et les joueurs hors du coup ne voient aucune carte avant la fin : sinon, un joueur pourrait regarder sa propre carte depuis un autre appareil.
- À la fin de la main, chacun découvre sa carte, même couché.
- Les bots ne connaissent jamais leur propre carte : ils jugent d'après la plus haute carte qu'ils voient en face.
- La review ne note pas le poker indien.

### En équipes : 2 contre 2, 2v2v2 et 2v2v2v2

Ces règles sont des choix, faciles à changer dans `poker/duo.py` et `poker/room.py` :

- Deux, trois ou quatre équipes de deux (4, 6 ou 8 joueurs), les alliés assis face à face. Chacun reçoit 2 cartes et voit celles de son allié ; les adversaires et les spectateurs ne voient rien avant l'abattage.
- Le tableau n'a que 3 cartes, retournées une par une : un tour de mise avant la première carte, puis un après chacune, soit 4 tours de mise.
- L'équipe a un tapis commun. Sa main, ce sont les 5 meilleures cartes parmi ses 4 cartes et les 3 du tableau.
- À chaque main, un seul allié décide pour l'équipe. Entre deux humains, la décision passe de l'un à l'autre à chaque main. Un bot ne décide que si aucun humain de son équipe n'est là, et celui qui arrive pendant une main attend la suivante.
- L'autre allié peut conseiller : se coucher, checker, suivre ou relancer. Seule son équipe voit le conseil. Un bot allié donne son avis de lui-même.
- Toutes les équipes doivent être complètes pour commencer. « Changer d'équipe » passe à l'équipe suivante qui a de la place, ou prend la place d'un bot. En partie libre, si quelqu'un part, son allié continue seul avec les 4 cartes, et un nouveau venu peut reprendre la place libre. En sit and go, une équipe abandonne quand ses deux joueurs sont partis. À la revanche, un bot remplace celui qui est parti.
- La review ne note pas le jeu en équipes : ses repères viennent du Hold'em à 2 cartes.

### Tournois

Ces règles sont des choix, faciles à changer en haut de `poker/tournament.py` :

- 18 places, gratuites et sans lot. On s'inscrit avec un compte jusqu'à l'heure du départ, et on peut annuler avant. Sans aucun inscrit, le tournoi est annulé.
- Un tournoi par jour à 21 h 30, heure de Paris. Dès qu'un tournoi s'est rempli sans bots, il y en a trois : 13 h, 18 h et 21 h 30.
- Au départ, des bots prennent les places libres. Tout le monde est réparti au hasard sur 3 tables de 6, avec 1 500 jetons.
- Une seule horloge pour toutes les tables : niveaux de 5 minutes, sur la structure du sit and go Turbo (ante payé par la grosse blind à partir du niveau 7).
- Absent au départ ou déconnecté, ta place t'attend : tes mains sont passées (check quand c'est gratuit, sinon couché) jusqu'à ton retour.
- Quitter sa table, c'est abandonner : tu prends la place du moment.
- Sans jetons, tu es éliminé. Sortis pendant la même main, le plus gros tapis de départ finit devant. Tu peux regarder la suite depuis ta table ; si elle est cassée, tu reviens à la page du tournoi.
- Avant chaque main, une table qui a 2 joueurs de plus qu'une autre lui envoie celui qui paierait la prochaine grosse blind. Un joueur qui vient d'arriver joue au moins une main avant de repartir, sauf s'il n'y a personne d'autre. Quand les joueurs tiennent sur une table de moins, la moins remplie est cassée.
- Quand il ne reste que des bots en course, le tournoi s'arrête : ils sont classés selon leurs jetons.
- Ta place compte dans le bilan de ton compte. La review ne note pas encore les tournois.

### Niveaux et surnoms

Il faut un compte. Ces règles sont des choix, faciles à changer dans `poker/levels.py` :

- Le niveau suit la précision de la review au Texas Hold'em : la part des décisions importantes bien jouées, sur les 100 dernières environ. Le 2 contre 2, Blind Bluff et les tournois n'y comptent pas.
- Six niveaux, chacun avec une précision et un nombre de mains de Texas Hold'em : débutant (au départ), initié (40 %, 100 mains), régulier (60 %, 300 mains), solide (75 %, 600 mains), expert (85 %, 1 000 mains) et maître (95 %, 2 000 mains). La précision se mesure dès 20 décisions importantes.
- Repères mesurés sur des milliers de mains : les bots les plus sûrs font 93 à 94 % de précision, les plus prudents 65 %, les plus curieux 54 %, des coups joués au hasard 5 %. Le niveau maître demande de faire mieux que les meilleurs bots.
- Un niveau atteint reste acquis, même après une mauvaise série : rien ne se perd en arrêtant de jouer.
- On écrit « niveau expert » : l'adjectif va avec le niveau, pas avec la personne.
- 13 surnoms se gagnent en jouant, jamais en boutique : la Comète, la Couronne, la Sentinelle, le Phénix, la Tempête, l'Éclair, la Boussole, le Métronome, le Pilier, le Caméléon, le Tandem, le Sphinx et le Culot. La page du compte dit comment gagner chacun.
- Un surnom gagné reste acquis. On en porte un au plus, choisi sur la page de son compte. Les autres voient le surnom porté et le niveau au salon et sur la fiche du joueur à la table (touche un joueur pour l'ouvrir), et le surnom dans les inscriptions d'un tournoi. Le niveau débutant, celui de tout nouveau compte, n'est pas montré au salon.
- Un nouveau niveau ou un nouveau surnom est annoncé à la fin de la partie.
- Les parties jouées avant les niveaux comptent pour les mains, pas pour la précision : le détail de leur review n'a pas été gardé.

### Chances pendant un tapis

Comme à la télé : quand plus personne ne peut miser, les mains encore en jeu se retournent, puis chacune affiche ses chances de gagner. Le pourcentage change à chaque carte du tableau qui se pose. Les règles sont dans `poker/odds.py` :

- Le calcul n'utilise que les cartes montrées : les mains retournées et le tableau. Les cartes des joueurs couchés restent inconnues, sinon les chances trahiraient ce qu'ils avaient jeté.
- Une égalité compte pour une part de chacun. Avec des pots secondaires, c'est la chance d'avoir la meilleure main.
- À partir du flop, le calcul est exact. Avant, il se fait par tirages au hasard : à 0,3 % près avant le flop. Un tirage ne prouve pas qu'une main est morte : il affiche « < 1 % », jamais 0.
- Le calcul se fait à côté de la table, sans la ralentir : le résultat part tout de suite, les chances le suivent.
- En 2 contre 2, les deux alliés affichent les chances de leur équipe. Blind Bluff n'a pas de tableau, donc pas de chances.
- Qui gagne avec 25 % ou moins au moment du tapis a droit à un « Retournement » sous le résultat.

### Adversaires de l'entraîneur

Comme les bots à personnalité des sites d'échecs, mais sans le nom d'un vrai joueur : utiliser le nom d'un joueur réel sans son accord n'est pas permis. Les 8 personnages sont inventés ; leur jeu reprend un style réel. Règles dans `poker/personas.py` :

| Personnage | Niveau | Style réel |
| --- | --- | --- |
| Gaston | débutant | La « calling station » : il paie tout |
| Mamie Rose | initié | Le « roc » : seulement les très bonnes mains |
| Tonton Jo | régulier | « Push or fold » : tapis ou couche |
| Kiki | régulier | Le maniaque : relance et bluffe sans arrêt |
| Le Professeur | solide | Serré et agressif, comme dans les livres |
| Nora | expert | La piégeuse : elle cache ses grosses mains |
| Le Baron | expert | Large et agressif, la pression à chaque coup |
| Iris | maître | Équilibrée : valeur et bluff mélangés |

- On les défie depuis l'entraînement : un sit and go en tête-à-tête, 1 500 jetons, blinds Turbo. La table démarre dès qu'on s'assoit, et la review note la partie comme les autres.
- Chaque fiche donne une petite bio, le style réel dont il s'inspire et un conseil pour gagner.
- Ils parlent un peu : bonjour au début, une réplique après un gros coup gagné ou perdu, suivie de leur réaction fétiche (le Baron sort sa 👑, Iris son ⚡), le mot de la fin sur le résumé.
- Les personnages battus sont cochés : avec un compte, la victoire est gardée dans le bilan ; sans compte, sur l'appareil.
- L'hôte d'une table peut aussi en asseoir un (message `add_bot` avec `persona`).
- Leur difficulté a été mesurée en tête-à-tête contre cinq styles de bots, 2 000 mains chacun : Gaston perd environ 100 grosses blinds pour 100 mains, les autres gagnent de 5 à 55. Pour un humain, le niveau dit surtout ce qu'il faut savoir pour les battre.

### Avatars

- Chacun compose son visage : peau, coiffure, couleur des cheveux, yeux, bouche, barbe, lunettes, chapeau, fond. Il est dessiné par l'interface (`static/avatars.js`) : aucune image n'est chargée.
- Sans compte, l'avatar reste sur l'appareil et part avec le pseudo en rejoignant une table. Avec un compte, il suit le compte.
- Quatre éléments se gagnent en jouant : les cheveux bleus (niveau régulier), le haut-de-forme (niveau solide), le monocle (niveau expert) et la couronne (surnom la Couronne). Le serveur vérifie qu'ils ont été gagnés.
- Ou bien on choisit un personnage tout fait, rangé par catégorie : Guerriers, Pirates, Polar et Fantastique (22 personnages). Ce sont des personnages inventés, dans l'ambiance de grands univers, jamais des copies. Trois se gagnent : Aura dorée (niveau solide), Barbe-Grise (surnom la Boussole) et le Dragon (niveau maître).
- Chaque bot a son personnage, toujours le même pour un même nom.
- À la table, chacun est assis : le dossier d'un fauteuil derrière l'avatar, et les mains posées sur le bord de la table, de la couleur du visage dessiné.

### Photos de profil

- Avec un compte, on peut mettre une photo à la place de l'avatar, depuis la page du compte.
- Le téléphone la recadre en carré et la réduit à 160 pixels avant de l'envoyer : quelques kilo-octets suffisent.
- Le serveur refuse tout ce qui n'est pas un vrai JPEG, PNG ou WebP (il lit les premiers octets, pas le nom du fichier), et tout fichier de plus de 64 Ko. Les photos sont servies avec une politique de sécurité qui interdit tout script.
- Chaque nouvelle photo a une nouvelle adresse : l'ancienne ne s'affiche plus nulle part. Retirer la photo ou supprimer le compte l'efface de la base.
- Le menu permet de ne plus voir les photos des autres joueurs : leur avatar dessiné s'affiche à la place. On peut aussi masquer la photo d'une seule personne depuis sa fiche.

### Skins

- La fenêtre « Apparence » (accueil, compte ou menu de la table) change le tapis, le dos des cartes, leurs faces et le cadre de l'avatar. Toute la page sert d'aperçu tant qu'on n'a pas enregistré.
- Le tapis et les cartes ne changent que sa propre table. Le cadre se voit de tous les joueurs.
- Libres dès le départ : 4 tapis, 3 dos, 2 faces, 2 cadres. Les autres se gagnent, jamais en boutique :

| Skin | Ce qu'il faut |
| --- | --- |
| Tapis Lagon | niveau initié |
| Dos Soleil, cartes Ivoire | niveau régulier |
| Tapis Velours, cadre Or | niveau solide |
| Cartes de Nuit | niveau expert |
| Tapis Cuir et or, Halo du maître (animé) | niveau maître |
| Tapis Aurore (animé) | surnom la Comète |
| Tapis Braise (animé) | surnom le Phénix |
| Dos Rose des vents | surnom la Boussole |
| Dos Couronne | surnom la Couronne |
| Dos Constellation | surnom la Sentinelle |
| Cadre Éclair (animé) | surnom l'Éclair |
| Cadre Orage (animé) | surnom la Tempête |
| Cadre Lauriers | surnom le Pilier |

- Avec un compte, le serveur vérifie que chaque skin a été gagné. Sans compte, les choix restent sur l'appareil et seul un cadre libre part à la table.
- Tout est dessiné en CSS (`static/skins.js` pose les classes) : aucune image à télécharger. Les animations s'arrêtent si le téléphone demande moins de mouvement.

### Réactions spéciales et célébrations

- 20 réactions de base, libres pour tous (👏 😂 😮 😬 🔥 🤔 😎 🍀 💰 😭 😤 😴 😐 🙏 💀 👀 💪 🥳 🤡 🫡). En plus, 8 réactions spéciales se gagnent : 🚀 Décollage (niveau initié), 🤝 Bien joué (régulier), 🧊 Sang-froid (solide), 🎩 Chapeau bas (maître), 👑 Royal (la Couronne), ⚡ Éclair (l'Éclair), 🌪️ Tempête (la Tempête), 🌅 Renaissance (le Phénix). Le serveur refuse celles qui n'ont pas été gagnées.
- Une réaction spéciale jaillit de l'avatar et traverse la table : les fusées décollent, la tempête tourbillonne, les autres éclatent en gerbe.
- Les gros pots se fêtent, et plus fort quand ils grossissent : une gerbe de jetons à partir de 30 grosses blinds, plus dense à 60, et « Pot géant ! » à 120.
- Un niveau ou un surnom gagné ouvre une fenêtre de fête, avec la liste de ce qu'il débloque : éléments d'avatar, skins et réactions.
- Tout s'arrête si le téléphone demande moins de mouvement.

## Roadmap

Durées estimées pour une personne seule, à temps partiel.

| Version | Contenu | Durée |
| --- | --- | --- |
| V0 : prototype | Moteur, table privée, bouton Revanche, résumé de soirée | 6 à 8 semaines |
| V1 : MVP | Sit and go, mode spectateur, emotes, review des cas clairs, moment clé | 8 à 10 semaines |
| V2 : coach et compétition | Comptes, entraîneur, review détaillée, niveaux et surnoms, 2 contre 2, Blind Bluff, tournois, saisons | 17 à 24 semaines |
| V3 : fun et revenus | Skins, emotes spéciales, animations évolutives, vocal, abonnement, stores | 6 à 9 semaines |

Les soirées de test ne sont plus un préalable : la V1 a été faite sans les attendre.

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

- [ ] Mise en ligne en HTTPS : tout est prêt, voir [DEPLOIEMENT.md](DEPLOIEMENT.md)
- [ ] 3 soirées de jeu avec 2 groupes différents (plus un préalable)

### Tâches de la V1

**Jeu**

- [x] Sit and go : départ quand la table est pleine, places et classement, pas de recharge
- [x] Blinds qui montent sur 24 niveaux, 3 vitesses, ante payé par la grosse blind à partir du niveau 7
- [x] Blinds qui montent en option dans la partie libre
- [x] Réserve de temps : 30 secondes, +5 toutes les 10 mains, 60 au plus
- [x] Mode spectateur, avec une place libre à prendre en partie libre
- [x] Réactions rapides, avec un réglage pour masquer celles des autres
- [x] Bots crédibles, avec 4 styles

**Interface**

- [x] Nouvelle table : jetons, animations de distribution et de pot, sons
- [x] Boutons de mise : en BB avant le flop, ¼ ⅓ ½ ⅔ ¾ du pot après, multiples face à une mise
- [x] Pré-actions : choisir son coup avant son tour

**Review**

- [x] Cas clairs : ouvertures selon la place, tapis ou couche, très bonnes mains, tapis à payer, tirages
- [x] Meilleur coup, erreur à travailler et moment clé, après la partie

**En ligne**

- [x] Freins contre les abus : créations de tables, codes faux et connexions par adresse, messages par connexion
- [x] En-têtes de sécurité, taille des messages limitée
- [x] Image Docker, Caddy pour le HTTPS et guide de mise en ligne

### Tâches de la V2

Sans abonnement pour l'instant.

- [x] Entraîneur : 5 thèmes, notés par la review, progression gardée sur l'appareil
- [x] Review détaillée : précision, bilan par type de décision, mains notées rejouées, lien vers l'entraîneur
- [x] Historique des mains en français
- [x] Comptes : pseudo et mot de passe sans e-mail, code de secours, bilan des parties, suppression, sauvegardes
- [x] Niveaux et surnoms : 6 niveaux tirés de la précision de la review, 13 surnoms gagnés en jouant, un surnom porté visible aux tables
- [x] 2 contre 2 : équipes face à face, tapis commun, un allié décide, l'autre conseille
- [x] Blind Bluff : de 2 à 6 joueurs, un seul tour de mise, bots compris
- [x] Tournois : un par jour, tables de 6 équilibrées, inscription avec un compte, page de suivi, place gardée dans le bilan
- [ ] Saisons

### Tâches de la V3

Sans abonnement, sans stores et sans vocal : sur téléphone, le micro ne marche qu'en HTTPS.

- [x] Chances pendant un tapis : le pourcentage de chaque main, carte après carte
- [x] Adversaires à personnalité dans l'entraîneur : 8 personnages inventés, chacun avec un style de jeu réel
- [x] Avatars dessinés, avec des éléments gagnés en jouant
- [x] Photos de profil, masquables
- [x] Skins : tapis, dos et faces des cartes, cadres d'avatar ; certains libres, les plus beaux gagnés en jouant
- [x] Réactions spéciales gagnées en jouant, gros pots et montées de niveau fêtés

## Technique

| Partie | Choix |
| --- | --- |
| Serveur | Python, FastAPI, WebSockets |
| Interface | HTML, CSS, JavaScript, pensée d'abord pour le mobile |
| Données | Tables en mémoire. Comptes dans SQLite, un seul fichier sauvegardé à chaud (voir [DEPLOIEMENT.md](DEPLOIEMENT.md)). PostgreSQL ne servirait qu'avec plusieurs serveurs : tout l'accès à la base est dans `poker/accounts.py`, pour changer facilement |
| Mise en ligne | Docker, Caddy (certificat HTTPS automatique) |

### Principes à respecter

1. **Le serveur décide de tout.** Il mélange, distribue et valide chaque action.
2. **Aucune carte interdite ne quitte le serveur.** Chaque joueur reçoit seulement ce qu'il a le droit de voir :

| Mode | Cartes envoyées au joueur avant l'abattage |
| --- | --- |
| Texas Hold'em | Les siennes et les cartes communes |
| 2 contre 2 | Les siennes, celles de son allié et les cartes communes |
| Blind Bluff | Sa carte privée et les cartes « front » des autres, jamais la sienne |
| Poker indien | La carte de chacun des autres, jamais la sienne avant la fin de la main |
| Spectateur | Les cartes communes, s'il y en a |

3. **Le moteur ne dépend pas du réseau.** Il se teste seul, sans serveur ni interface.
4. **Chaque action est enregistrée**, car la review en a besoin.

## La review

La review apparaît après la partie et n'utilise pas les cartes adverses. Les notes sont des estimations : Brillant, Meilleur, Très bon / Bon, Imprécision, Erreur, Gaffe.

En V1, seuls les cas clairs sont notés :

- l'ouverture quand personne n'est encore entré, selon la place ;
- tapis ou couche avec moins de 12 grosses blinds ;
- les très bonnes mains face à une relance ;
- payer ou non un tapis, selon la cote et les mains que l'adversaire a probablement ;
- les tirages au flop et à la turn, selon les outs et la cote ;
- se coucher alors que le check était gratuit.

Les autres décisions ne sont pas notées. La review montre d'abord le meilleur coup, puis une seule erreur à travailler, et le moment clé : la main qui a le plus fait bouger ton tapis. Chaque joueur reçoit seulement la sienne.

En V2, la review devient détaillée :

- une précision : la part des décisions importantes bien jouées (les abandons évidents ne comptent pas) ;
- un bilan par type de décision : ouvertures, tapis ou couche, face à une relance, tapis à payer, tirages, checks gratuits ;
- un bouton vers l'exercice de l'entraîneur qui travaille le point le plus faible ;
- les mains notées rejouées action par action, avec ce que le joueur voyait : ses cartes, le tableau et les mains montrées à l'abattage. Ce détail n'est envoyé que lorsque le joueur l'ouvre.

Les niveaux (débutant, initié, régulier, solide, expert, maître) viennent de la précision de la review : voir « Niveaux et surnoms ». Mesurée sur les bots, elle sépare nettement les styles de jeu. Le 2 contre 2 et Blind Bluff n'y comptent pas.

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

Les règles sur les récompenses et l'abonnement, et la page de confidentialité des comptes, restent à faire valider par un avocat avant l'ouverture au public.
