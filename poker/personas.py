"""Les adversaires de l'entraîneur : des personnages inventés, chacun avec un vrai style de jeu.

Comme les bots à personnalité des sites d'échecs, mais sans emprunter le nom
d'un joueur réel : chaque personnage est inventé. Son jeu, lui, reprend un
style que tout joueur de poker croise un jour : celui qui paie tout, la
joueuse très serrée, le maniaque qui relance tout, le joueur « tapis ou
couche », le joueur serré et agressif, la piégeuse, le joueur large et
agressif, la joueuse équilibrée.

Les réglages de jeu (style) sont ceux de poker/bots.py :
- loose : largeur des mains jouées (1 = normal) ;
- aggression : goût pour miser et relancer plutôt que suivre ;
- bluff : fréquence des bluffs ;
- call : marge demandée pour suivre (négative = suit plus volontiers) ;
- respect : poids donné à une mise adverse après le flop (0 = aucun) ;
- trap : envie de checker ou de suivre une grosse main pour piéger ;
- shove : envie de tout pousser avant le flop au lieu de relancer (1 = toujours) ;
- call_cost : prix maximal, en grosses blinds, pour payer une relance avant le flop ;
- sizing : taille des mises, comparée à la normale.

Les répliques sont dites de temps en temps, après un gros pot gagné ou perdu,
au début et à la fin de la partie.
"""

from dataclasses import dataclass, field

from . import levels


@dataclass(frozen=True)
class Persona:
    key: str
    name: str
    level: int  # rang dans levels.LEVELS : la difficulté annoncée
    avatar: str  # code d'avatar dessiné (voir poker/cosmetics.py)
    label: str  # le style en quelques mots
    archetype: str  # le style réel dont il s'inspire
    bio: str
    tip: str  # comment le battre
    style: dict
    lines: dict = field(default_factory=dict)
    emotes: dict = field(default_factory=dict)  # sa réaction après un gros pot gagné (« win ») ou perdu (« lose »)

    def public(self) -> dict:
        """Ce que l'interface montre du personnage."""
        return {
            "key": self.key, "name": self.name, "level": levels.level_name(self.level), "rank": self.level,
            "avatar": self.avatar, "label": self.label, "archetype": self.archetype,
            "bio": self.bio, "tip": self.tip,
        }


PERSONAS = [
    Persona(
        key="gaston",
        emotes={"win": "laugh", "lose": "ouch"},
        name="Gaston",
        level=0,
        avatar="1-1-6-2-1-2-0-1-4",
        label="Paie tout",
        archetype="la « calling station », qui suit au lieu de se coucher",
        bio="Gaston joue pour le plaisir de voir les cartes. Il ne se couche presque jamais : "
            "qui sait, la river peut tout changer.",
        tip="Ne le bluffe pas : il paiera. Mise gros quand ta main est bonne : il paiera aussi.",
        style={"loose": 1.8, "aggression": 0.15, "bluff": 0.02, "call": -0.25, "respect": 0.0, "call_cost": 15},
        lines={
            "hello": ["Allez, on va voir des flops !", "Bonjour bonjour ! Moi, je paie pour voir.",
                      "Je sens que c'est mon jour."],
            "win_big": ["Vous voyez, il fallait payer !", "La river, ma grande amie.",
                        "Hé hé, j'ai bien fait de rester."],
            "lose_big": ["Bah, j'aurais payé quand même.", "Il fallait bien que je voie !",
                         "La prochaine sera la bonne."],
            "victory": ["Comme quoi, payer, ça paie !"],
            "defeat": ["Bien joué ! Je paierai encore la prochaine fois."],
        },
    ),
    Persona(
        key="rose",
        emotes={"win": "cool", "lose": "handshake"},
        name="Mamie Rose",
        level=1,
        avatar="0-6-5-1-5-0-1-0-2",
        label="Très prudente",
        archetype="le « roc », qui ne joue que les très bonnes mains",
        bio="Rose a appris le poker à son club du jeudi. Elle attend les As avec une patience d'ange, "
            "et quand elle relance, elle les a souvent.",
        tip="Vole ses blinds : elle se couche souvent. Mais quand elle relance fort, couche tes mains moyennes.",
        style={"loose": 0.5, "aggression": 0.45, "bluff": 0.0, "call": 0.12, "respect": 2.5, "call_cost": 3},
        lines={
            "hello": ["Bonjour, mon petit. Je vais prendre mon temps.", "J'ai apporté mon tricot, ça peut être long."],
            "win_big": ["Il ne faut jamais se presser.", "J'ai attendu ce moment toute la soirée.",
                        "La patience, toujours la patience."],
            "lose_big": ["Oh ! Ça ne m'arrive pas souvent.", "La chance tourne, aujourd'hui.",
                         "Je retourne à mon tricot."],
            "victory": ["Merci pour la partie, mon petit. Reviens quand tu veux."],
            "defeat": ["Bravo ! Tu m'as eue à l'usure."],
        },
    ),
    Persona(
        key="jo",
        emotes={"win": "fire", "lose": "ouch"},
        name="Tonton Jo",
        level=2,
        avatar="3-0-0-2-1-1-0-3-0",
        label="Tapis ou couche",
        archetype="le joueur « push or fold », qui met tout son tapis ou se couche",
        bio="Ancien croupier, Tonton Jo ne connaît qu'une stratégie : tapis ou couche. "
            "Ça marche plus souvent qu'on ne le croit.",
        tip="Il pousse souvent : paie ses tapis avec les mains assez fortes, comme les paires moyennes "
            "ou un As avec une bonne carte. Le thème « Payer un tapis » de l'entraîneur t'y prépare.",
        style={"loose": 1.15, "aggression": 0.9, "bluff": 0.05, "call": 0.0, "shove": 1.0},
        lines={
            "hello": ["Tapis ou couche, il n'y a pas d'autre poker.", "Ancien croupier : je connais la musique."],
            "win_big": ["Tapis, et au revoir !", "Ça passe toujours, le tapis.", "Simple, efficace."],
            "lose_big": ["Ça arrive, ça arrive.", "Pas grave : on recommence. Tapis !",
                         "Le tapis, c'est la vie. Parfois."],
            "victory": ["Je l'avais dit : tapis ou couche !"],
            "defeat": ["Bien payé. Tu as compris la leçon de Tonton."],
        },
    ),
    Persona(
        key="kiki",
        emotes={"win": "laugh", "lose": "wow"},
        name="Kiki",
        level=2,
        avatar="2-9-7-4-1-0-3-0-6",
        label="Agressive à l'extrême",
        archetype="le « maniaque », qui relance et bluffe sans arrêt",
        bio="Kiki ne supporte pas de s'ennuyer. Relance, surrelance, tapis : avec elle, "
            "chaque main devient une histoire.",
        tip="Laisse-la bluffer : joue des mains solides et paie-la avec une bonne paire. "
            "Ne cherche pas à la bluffer, elle relance.",
        style={"loose": 1.7, "aggression": 0.95, "bluff": 0.35, "call": -0.05, "respect": 0.3,
               "shove": 0.1, "sizing": 1.35},
        lines={
            "hello": ["On va s'amuser ! Enfin, moi.", "J'espère que tu aimes l'action !",
                      "Relance ! Ah, on n'a pas commencé ?"],
            "win_big": ["Boum ! Qui veut encore jouer ?", "Je relance, donc je suis.", "Trop facile !"],
            "lose_big": ["Ouch. Bon, je relance la prochaine !", "De la chance. Enfin, peut-être.",
                         "Grr, revanche tout de suite !"],
            "victory": ["L'attaque, c'est la meilleure défense !"],
            "defeat": ["Pfff, tu es trop sage pour moi. Revanche ?"],
        },
    ),
    Persona(
        key="professeur",
        emotes={"win": "think", "lose": "handshake"},
        name="Le Professeur",
        level=3,
        avatar="1-2-6-5-2-1-2-0-1",
        label="Serré et agressif",
        archetype="le joueur « TAG », serré et agressif, qui joue comme dans les livres",
        bio="Il a lu tous les livres et applique la théorie à la lettre : peu de mains, mais jouées fort. "
            "Sa faiblesse : il est prévisible.",
        tip="Quand il paie ou relance après le flop, il a quelque chose : respecte-le. "
            "Profite de ses nombreux couchers avant le flop.",
        style={"loose": 0.95, "aggression": 0.75, "bluff": 0.06, "call": 0.0},
        lines={
            "hello": ["Bonjour. Révisons les fondamentaux.", "Peu de mains, mais jouées fort : voilà le programme."],
            "win_big": ["Conforme à la théorie.", "Une décision correcte, rien de plus.",
                        "Les mathématiques ne mentent pas."],
            "lose_big": ["Variance. Statistiquement attendu.", "La décision était bonne, le résultat non.",
                         "Je note ce cas dans mon carnet."],
            "victory": ["Leçon terminée. Relisez vos mains."],
            "defeat": ["Excellent travail. Je vous mets une bonne note."],
        },
    ),
    Persona(
        key="nora",
        emotes={"win": "cool", "lose": "think"},
        name="Nora",
        level=4,
        avatar="4-4-0-5-3-0-0-0-5",
        label="Piégeuse",
        archetype="la joueuse qui « slowplay » : elle cache ses grosses mains pour relancer plus tard",
        bio="Nora parle peu et sourit en coin. Elle adore checker ses meilleures mains pour te laisser "
            "miser… avant de relancer.",
        tip="Méfie-toi quand elle checke puis se réveille : c'est souvent une grosse main. "
            "Mise toi-même tes bonnes mains : elle ne le fera pas pour toi.",
        style={"loose": 1.1, "aggression": 0.7, "bluff": 0.1, "call": -0.02, "trap": 0.6},
        lines={
            "hello": ["…", "On verra bien.", "Bonne chance. Il en faudra."],
            "win_big": ["Tu as mordu à l'hameçon.", "Check… puis relance. Classique.",
                        "Merci d'avoir misé pour moi."],
            "lose_big": ["Joli coup.", "Hm. Bien vu.", "Cette fois, oui."],
            "victory": ["Le piège s'est refermé."],
            "defeat": ["Tu as évité mes pièges. Respect."],
        },
    ),
    Persona(
        key="baron",
        emotes={"win": "crown", "lose": "wow"},
        name="Le Baron",
        level=4,
        avatar="2-1-0-1-3-2-4-4-3",
        label="Large et agressif",
        archetype="le joueur « LAG », large et agressif, qui met la pression à chaque coup",
        bio="Le Baron joue beaucoup de mains et ne laisse jamais un pot sans combat. "
            "Il mise, relance, et met la pression à chaque carte.",
        tip="Il entre avec trop de mains : surrelance-le avec tes bonnes mains, et paie-le plus volontiers "
            "après le flop.",
        style={"loose": 1.55, "aggression": 0.95, "bluff": 0.25, "call": -0.04, "sizing": 1.25},
        lines={
            "hello": ["Mes hommages. Que le spectacle commence !", "Un pot sans combat ne vaut rien, voyons."],
            "win_big": ["Magnifique, n'est-ce pas ?", "La fortune sourit aux audacieux.", "Je prends, je prends."],
            "lose_big": ["Une broutille.", "Diantre ! Bien joué.", "Ce n'est que partie remise."],
            "victory": ["Ce fut un plaisir. Pour moi surtout."],
            "defeat": ["Chapeau bas. Et venant de moi, ce n'est pas rien."],
        },
    ),
    Persona(
        key="iris",
        emotes={"win": "bolt", "lose": "clap"},
        name="Iris",
        level=5,
        avatar="0-5-3-5-5-0-0-0-7",
        label="Équilibrée",
        archetype="la joueuse « équilibrée », qui mélange valeur et bluff pour rester illisible",
        bio="Iris ne laisse rien au hasard. Elle mélange ses bonnes mains et ses bluffs dans les bonnes "
            "proportions : impossible de savoir ce qu'elle a.",
        tip="Pas de faiblesse évidente : joue des mains solides, profite de ta place, "
            "et garde tes bluffs pour les bons moments.",
        style={"loose": 1.4, "aggression": 0.92, "bluff": 0.17, "call": -0.02, "trap": 0.1, "sizing": 1.15},
        lines={
            "hello": ["Bonne partie.", "On commence ?"],
            "win_big": ["Calculé.", "Ce n'était pas de la chance.", "Une main de plus."],
            "lose_big": ["Bien joué.", "Intéressant.", "Je note."],
            "victory": ["Merci pour la partie. Tu progresses."],
            "defeat": ["Superbe partie. Victoire méritée."],
        },
    ),
]

BY_KEY = {persona.key: persona for persona in PERSONAS}
BY_NAME = {persona.name: persona for persona in PERSONAS}


def listing() -> list[dict]:
    return [persona.public() for persona in PERSONAS]
