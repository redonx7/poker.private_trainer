// Les avatars dessinés : un visage composé de quelques traits, dessiné en SVG.
//
// Un avatar s'écrit comme 9 nombres séparés par des tirets, dans l'ordre de
// TRAITS : « 2-3-1-1-0-0-0-0-4 ». Le serveur vérifie les mêmes bornes
// (poker/cosmetics.py). Tout est dessiné ici : aucune image n'est chargée.

const Avatars = (() => {
  const NS = "http://www.w3.org/2000/svg";

  // Le nom de chaque trait, et le nom de chacun de ses choix, pour l'éditeur.
  const TRAITS = [
    ["skin", "Peau", ["Très claire", "Claire", "Mate", "Hâlée", "Brune", "Foncée"]],
    ["hair", "Coiffure", ["Rasée", "Courte", "Raie", "Bouclée", "Longue", "Carré", "Chignon", "Queue-de-cheval", "Afro", "Crête"]],
    ["hair_color", "Cheveux", ["Noirs", "Bruns", "Châtains", "Roux", "Blonds", "Platine", "Gris", "Bleus"]],
    ["eyes", "Yeux", ["Points", "Ronds", "Rieurs", "Endormis", "Clin d'œil", "Concentrés"]],
    ["mouth", "Bouche", ["Sourire", "Rire", "Neutre", "En coin", "Surprise", "Calme"]],
    ["beard", "Barbe", ["Aucune", "Barbe", "Moustache", "Bouc"]],
    ["glasses", "Lunettes", ["Aucune", "Rondes", "Carrées", "Soleil", "Monocle"]],
    ["hat", "Chapeau", ["Aucun", "Casquette", "Bonnet", "Visière", "Haut-de-forme", "Bandeau", "Couronne"]],
    ["bg", "Fond", ["Sarcelle", "Indigo", "Prune", "Rouille", "Mousse", "Ardoise", "Bordeaux", "Océan"]],
  ];

  const SKINS = ["#f6d5bd", "#eebf98", "#d7a074", "#b9794e", "#8b5a3a", "#5d3b29"];
  const HAIRS = ["#211b18", "#4a2f22", "#7b4b2a", "#a9482a", "#d9b46a", "#ebe3d2", "#9b9b9b", "#4d7fd4"];
  // Le fond, puis le haut du vêtement, un peu plus sombre.
  const BACKS = [
    ["#2f6167", "#1d3f43"], ["#3e4b7c", "#283257"], ["#6a3e6f", "#47284b"], ["#8b4c3a", "#5e3226"],
    ["#4f6c3b", "#344a26"], ["#4b5661", "#313a42"], ["#7b2f40", "#53202b"], ["#2f5b88", "#1e3e5f"],
  ];
  const INK = "#211b18";
  const LIPS = "#6b2c25";

  function el(tag, attributes = {}) {
    const node = document.createElementNS(NS, tag);
    for (const [key, value] of Object.entries(attributes)) node.setAttribute(key, value);
    return node;
  }
  const path = (d, fill, extra = {}) => el("path", { d, fill, ...extra });
  const line = (d, stroke, width = 1.4) => el("path", { d, fill: "none", stroke, "stroke-width": width, "stroke-linecap": "round", "stroke-linejoin": "round" });

  // Assombrit ou éclaircit une couleur « #rrggbb » (amount de -1 à 1).
  function shade(color, amount) {
    const value = parseInt(color.slice(1), 16);
    const channel = (shift) => {
      const c = (value >> shift) & 255;
      return Math.round(amount < 0 ? c * (1 + amount) : c + (255 - c) * amount);
    };
    return `rgb(${channel(16)} ${channel(8)} ${channel(0)})`;
  }

  function parse(code) {
    const parts = String(code || "").split("-").map(Number);
    if (parts.length !== TRAITS.length) return null;
    const traits = {};
    TRAITS.forEach(([key, , names], index) => {
      const value = parts[index];
      traits[key] = Number.isInteger(value) && value >= 0 && value < names.length ? value : 0;
    });
    return traits;
  }

  const format = (traits) => TRAITS.map(([key]) => traits[key] || 0).join("-");

  function random(allowed = () => true) {
    const traits = {};
    for (const [key, , names] of TRAITS) {
      const choices = names.map((_, value) => value).filter((value) => allowed(key, value));
      traits[key] = choices[Math.floor(Math.random() * choices.length)] ?? 0;
    }
    // Pas trop d'accessoires d'un coup : souvent ni lunettes ni chapeau.
    if (Math.random() < 0.6) traits.glasses = 0;
    if (Math.random() < 0.6) traits.hat = 0;
    if (Math.random() < 0.6) traits.beard = 0;
    return format(traits);
  }

  // ---------- Les cheveux : une partie derrière la tête, une partie devant ----------

  function hairBack(style, color) {
    switch (style) {
      case 4: // longs
        return [path("M16.5 30 C15.5 13 23.5 10 32 10 C40.5 10 48.5 13 47.5 30 L48.5 52 C44.5 54.5 40 52.5 39 48 L25 48 C24 52.5 19.5 54.5 15.5 52 Z", color)];
      case 5: // carré
        return [path("M16 31 C15 13.5 23 10 32 10 C41 10 49 13.5 48 31 L47.6 42.5 C43.5 44 41 42 41 38.5 L23 38.5 C23 42 20.5 44 16.4 42.5 Z", color)];
      case 7: // queue-de-cheval
        return [path("M42 20 C50 21 53 30 51 40 C50 45 47 48 44.5 48 C47 42 47.5 33 41 27 Z", color)];
      case 8: // afro
        return [el("circle", { cx: 32, cy: 24.5, r: 19.5, fill: color })];
      default:
        return [];
    }
  }

  function hairFront(style, color) {
    const dark = shade(color, -0.25);
    switch (style) {
      case 1: // courts
        return [path("M18.6 27.5 C18 16.5 24 13 32 13 C40 13 46 16.5 45.4 27.5 C44 21.5 39.5 19 32 19.4 C24.5 19 20 21.5 18.6 27.5 Z", color)];
      case 2: // raie sur le côté
        return [
          path("M18.4 29 C17.4 15.5 25 12.4 33 12.7 C41.5 13 46.8 18 45.6 29 C43.6 21.5 37.5 18.6 29.5 21.4 C25.5 22.8 21 25 18.4 29 Z", color),
          line("M28.5 13.6 C28 16 28.6 18.5 30 21", dark, 0.9),
        ];
      case 3: { // bouclés
        const curls = [[19.5, 24], [20.5, 19], [24, 15.5], [28.5, 13.5], [33, 13], [37.5, 14], [41.5, 16.5], [44, 20.5], [44.8, 25]];
        return curls.map(([cx, cy]) => el("circle", { cx, cy, r: 3.6, fill: color }));
      }
      case 4: // longs : une frange sur le front
        return [path("M19 27 C19 17 25 13.5 32 13.5 C39 13.5 45 17 45 27 C42 20.5 36.5 18.6 31 19.6 C26 20.4 21.5 22.5 19 27 Z", color)];
      case 5: // carré : une frange droite
        return [path("M18.8 25.5 C19.5 16 25 12.8 32 12.8 C39 12.8 44.5 16 45.2 25.5 L45.2 26 L18.8 26 Z", color)];
      case 6: // chignon
        return [
          el("circle", { cx: 32, cy: 10.5, r: 5.4, fill: color }),
          path("M18.6 27 C18 16.5 24 13.2 32 13.2 C40 13.2 46 16.5 45.4 27 C43.5 21 39 19 32 19.3 C25 19 20.5 21 18.6 27 Z", color),
        ];
      case 7: // queue-de-cheval : coiffés en arrière
        return [path("M18.6 27 C18 16 24.5 12.6 32 12.6 C39.5 12.6 46 16 45.4 27 C44 20 39 17.6 32 17.8 C25 17.6 20 20 18.6 27 Z", color)];
      case 8: // afro : le dessus devant le front
        return [path("M18.2 27 C17 13 24 9.5 32 9.5 C40 9.5 47 13 45.8 27 C44 20.5 39 18.2 32 18.4 C25 18.2 20 20.5 18.2 27 Z", color)];
      case 9: // crête
        return [
          path("M27 20 L26 9 L29.5 13.5 L32 6.5 L34.5 13.5 L38 9 L37 20 Z", color),
          path("M18.8 27 C19.5 22 23 20.5 27 20.5 L37 20.5 C41 20.5 44.5 22 45.2 27 C42 23.5 22 23.5 18.8 27 Z", dark),
        ];
      default:
        return [];
    }
  }

  // ---------- Le visage ----------

  function eyes(style, brow) {
    const parts = [];
    const brows = style === 5
      ? [line("M23.2 25 L29.6 26.6", brow, 1.5), line("M40.8 25 L34.4 26.6", brow, 1.5)]
      : [line("M23.4 25.8 Q26.5 24.1 29.6 25.6", brow, 1.4), line("M40.6 25.8 Q37.5 24.1 34.4 25.6", brow, 1.4)];
    parts.push(...brows);
    for (const [x, side] of [[26.5, "left"], [37.5, "right"]]) {
      const shut = style === 2 || (style === 4 && side === "right");
      if (shut) parts.push(line(`M${x - 2.4} 30.6 Q${x} 28.2 ${x + 2.4} 30.6`, INK, 1.4));
      else if (style === 1) {
        parts.push(el("ellipse", { cx: x, cy: 30, rx: 2.9, ry: 2.5, fill: "#fbf8f2" }));
        parts.push(el("circle", { cx: x + 0.3, cy: 30.2, r: 1.65, fill: INK }));
        parts.push(el("circle", { cx: x + 0.9, cy: 29.5, r: 0.55, fill: "#fff" }));
      } else if (style === 3) {
        parts.push(path(`M${x - 2.5} 29.8 Q${x} 32.4 ${x + 2.5} 29.8 Z`, INK));
        parts.push(line(`M${x - 2.7} 29.6 L${x + 2.7} 29.6`, INK, 1.1));
      } else if (style === 5) {
        parts.push(el("ellipse", { cx: x, cy: 30.2, rx: 2.2, ry: 1.25, fill: INK }));
      } else {
        parts.push(el("circle", { cx: x, cy: 30, r: 1.8, fill: INK }));
      }
    }
    return parts;
  }

  function mouth(style) {
    switch (style) {
      case 1: // rire
        return [path("M27 37.2 Q32 44 37 37.2 Z", "#5a211d"), path("M28.2 37.6 L35.8 37.6 L35.2 39 L28.8 39 Z", "#fbf8f2")];
      case 2: // neutre
        return [line("M29 39 L35 39", LIPS, 1.5)];
      case 3: // en coin
        return [line("M28.6 39.2 Q32.6 40.2 36.2 37", LIPS, 1.5)];
      case 4: // surprise
        return [el("ellipse", { cx: 32, cy: 39.2, rx: 1.9, ry: 2.3, fill: "#5a211d" })];
      case 5: // calme
        return [line("M30 38.6 Q32 40 34 38.6", LIPS, 1.4)];
      default: // sourire
        return [line("M28 38 Q32 41.8 36 38", LIPS, 1.6)];
    }
  }

  function beard(style, color) {
    switch (style) {
      case 1:
        return [path("M19.4 32 C19.6 44 25 49 32 49 C39 49 44.4 44 44.6 32 C43.2 38.6 40 41.2 36.4 41 C35 39.2 29 39.2 27.6 41 C24 41.2 20.8 38.6 19.4 32 Z", color)];
      case 2:
        return [path("M26.6 37 Q29.4 34.6 32 36.2 Q34.6 34.6 37.4 37 Q34.6 38.4 32 37.4 Q29.4 38.4 26.6 37 Z", color)];
      case 3:
        return [path("M29.6 41.2 Q32 47 34.4 41.2 Q32 42.4 29.6 41.2 Z", color)];
      default:
        return [];
    }
  }

  function glasses(style) {
    const frame = "#2a2624";
    switch (style) {
      case 1:
        return [
          el("circle", { cx: 26.5, cy: 30, r: 4, fill: "rgb(255 255 255 / .14)", stroke: frame, "stroke-width": 1.2 }),
          el("circle", { cx: 37.5, cy: 30, r: 4, fill: "rgb(255 255 255 / .14)", stroke: frame, "stroke-width": 1.2 }),
          line("M30.5 29.6 Q32 28.6 33.5 29.6", frame, 1.1),
        ];
      case 2:
        return [
          el("rect", { x: 22, y: 26.8, width: 9, height: 6.6, rx: 1.4, fill: "rgb(255 255 255 / .14)", stroke: frame, "stroke-width": 1.2 }),
          el("rect", { x: 33, y: 26.8, width: 9, height: 6.6, rx: 1.4, fill: "rgb(255 255 255 / .14)", stroke: frame, "stroke-width": 1.2 }),
          line("M31 29.4 L33 29.4", frame, 1.1),
        ];
      case 3:
        return [
          path("M21.6 27.2 L31 27.2 L30.4 31.4 C30 33.6 28.4 34.4 26.4 34.4 C23.6 34.4 22 32.8 21.8 30.6 Z", "#16181b"),
          path("M42.4 27.2 L33 27.2 L33.6 31.4 C34 33.6 35.6 34.4 37.6 34.4 C40.4 34.4 42 32.8 42.2 30.6 Z", "#16181b"),
          line("M31 28 L33 28", "#16181b", 1.4),
          line("M23.4 28.8 L26 28.8", "rgb(255 255 255 / .35)", 0.9),
          line("M35 28.8 L37.6 28.8", "rgb(255 255 255 / .35)", 0.9),
        ];
      case 4: // monocle doré, avec sa chaînette
        return [
          el("circle", { cx: 37.5, cy: 30, r: 4.1, fill: "rgb(255 255 255 / .16)", stroke: "#d9a441", "stroke-width": 1.3 }),
          line("M41 32.4 Q43.5 40 41.5 47", "#d9a441", 0.8),
        ];
      default:
        return [];
    }
  }

  function hat(style, back) {
    switch (style) {
      case 1: { // casquette : rouge sur un fond bleu, bleue sinon
        const color = ["#3e4b7c", "#2f5b88"].includes(back) ? "#c9483f" : "#3c78c3";
        return [
          path("M18.2 24.5 C18.2 11.5 45.8 11.5 45.8 24.5 Z", color),
          path("M30 23.4 Q44 20.8 54 25 Q44 26.6 30 25.4 Z", shade(color, -0.3)),
          el("circle", { cx: 32, cy: 12.6, r: 1.3, fill: shade(color, -0.3) }),
        ];
      }
      case 2: { // bonnet
        const color = "#c9483f";
        return [
          path("M18.4 25 C18.4 10.5 45.6 10.5 45.6 25 Z", color),
          el("rect", { x: 17.6, y: 21, width: 28.8, height: 5.6, rx: 2.4, fill: shade(color, -0.22) }),
          el("circle", { cx: 32, cy: 9.4, r: 3.4, fill: "#f0eee8" }),
        ];
      }
      case 3: // visière de croupier, verte et translucide
        return [
          path("M18.4 21.6 Q32 17.4 45.6 21.6 L45.6 23.8 Q32 19.8 18.4 23.8 Z", "#1f6b46"),
          path("M19.6 22.8 Q32 19 44.4 22.8 L48.5 28.4 Q32 22.8 15.5 28.4 Z", "rgb(46 170 104 / .72)"),
        ];
      case 4: // haut-de-forme
        return [
          el("rect", { x: 23, y: 5.5, width: 18, height: 13, rx: 1.6, fill: "#1b1d21" }),
          el("rect", { x: 23, y: 13.6, width: 18, height: 3, fill: "#a3343c" }),
          el("ellipse", { cx: 32, cy: 18.6, rx: 15.5, ry: 2.9, fill: "#24272c" }),
        ];
      case 5: // bandeau
        return [path("M18.6 22.2 Q32 17.2 45.4 22.2 L45.4 25.6 Q32 20.6 18.6 25.6 Z", "#d8573f")];
      case 6: // couronne
        return [
          path("M21.5 18.6 L21 7.5 L26.6 12.6 L32 4.8 L37.4 12.6 L43 7.5 L42.5 18.6 Z", "#e2aa45"),
          el("rect", { x: 21.3, y: 16.2, width: 21.4, height: 3.4, rx: 1, fill: "#c88f2c" }),
          el("circle", { cx: 32, cy: 12.4, r: 1.6, fill: "#c0302b" }),
          el("circle", { cx: 26.4, cy: 15, r: 1.1, fill: "#2f6fbe" }),
          el("circle", { cx: 37.6, cy: 15, r: 1.1, fill: "#2f8a58" }),
        ];
      default:
        return [];
    }
  }

  // ---------- Les personnages tout faits, rangés par catégorie ----------
  //
  // Des personnages inventés, dans l'ambiance de grands univers : jamais des
  // copies. Leur code est « c-N » ; la liste et ses verrous sont aussi dans
  // poker/cosmetics.py (CHARACTERS, LOCKED_CHARACTERS).

  const CATEGORIES = [
    ["guerriers", "Guerriers"],
    ["pirates", "Pirates"],
    ["polar", "Polar"],
    ["fantastique", "Fantastique"],
  ];

  // Le buste commun : épaules, cou, oreilles et visage.
  function bust(skin, shirt, { ears = true, neck = true } = {}) {
    const parts = [path("M9 64 C10.5 51.5 20 46.5 32 46.5 C44 46.5 53.5 51.5 55 64 Z", shirt)];
    if (neck) parts.push(el("rect", { x: 27, y: 38, width: 10, height: 11, rx: 4, fill: shade(skin, -0.12) }));
    if (ears) {
      parts.push(el("circle", { cx: 19, cy: 31, r: 3.1, fill: shade(skin, -0.06) }));
      parts.push(el("circle", { cx: 45, cy: 31, r: 3.1, fill: shade(skin, -0.06) }));
    }
    parts.push(el("ellipse", { cx: 32, cy: 30, rx: 13.2, ry: 15.2, fill: skin }));
    return parts;
  }
  const nose = (skin) => [line("M31.2 32.4 Q30.2 35 32.2 35.6", shade(skin, -0.28), 1.1)];
  const face = (skin, eyeStyle, mouthStyle, brow = INK) => [...eyes(eyeStyle, brow), ...nose(skin), ...mouth(mouthStyle)];
  const bg = (color) => [el("rect", { width: 64, height: 64, fill: color })];
  // Un col en V d'une autre couleur, sur le buste.
  const vneck = (color) => [path("M24 47.5 L32 58 L40 47.5 L37 46.6 L32 53 L27 46.6 Z", color)];
  // Une veste ouverte sur une chemise, avec ou sans cravate.
  const suit = (jacket, shirt, tie) => [
    path("M9 64 C10.5 51.5 20 46.5 32 46.5 C44 46.5 53.5 51.5 55 64 Z", jacket),
    path("M26 46.8 L32 64 L38 46.8 Z", shirt),
    path("M26 46.8 L31 60 L27 52 L23.5 50 Z", shade(jacket, -0.25)),
    path("M38 46.8 L33 60 L37 52 L40.5 50 Z", shade(jacket, -0.25)),
    ...(tie ? [path("M30.6 48.5 L33.4 48.5 L34.2 58 L32 61 L29.8 58 Z", tie)] : []),
  ];
  // Des cheveux en pointes, façon manga de combat.
  const spikes = (color) => [
    path("M18.5 31 L12 23 L18.6 21.6 L12.6 12 L21.5 15 L21 4.5 L27.6 11 L32.5 1.5 L36 10.5 L43.5 4 L42.5 14.5 L51.5 12 L46 21.5 L52.5 23.5 L45.5 31 C45 22 40 19 32 19.6 C24 19 19 22 18.5 31 Z", color),
    path("M20.6 25.6 L23.5 17.4 L25.8 23 L28.6 15.8 L31 22.2 L34 15.8 L36.4 22.4 L39.6 17.2 L43.4 25.6 C39.5 20.6 25 20.6 20.6 25.6 Z", shade(color, -0.12)),
  ];

  const CHARACTERS = [
    // --- Guerriers ---
    { name: "Kenta", category: "guerriers", skin: SKINS[1], draw() {
      const skin = SKINS[1];
      return [...bg("#3e4b7c"), ...bust(skin, "#e8762b"), ...vneck("#2b4fa0"), ...spikes("#1d1a1a"), ...face(skin, 5, 0)];
    } },
    { name: "Aura dorée", category: "guerriers", skin: SKINS[1], draw() {
      const skin = SKINS[1];
      const flames = [
        path("M6 64 L8 40 L12 48 L13 30 L18 38 L20 20 L25 28 L32 8 L39 28 L44 20 L46 38 L51 30 L52 48 L56 40 L58 64 Z", "rgb(255 214 64 / .55)"),
        path("M12 64 L14 46 L18 52 L20 36 L25 42 L32 22 L39 42 L44 36 L46 52 L50 46 L52 64 Z", "rgb(255 244 170 / .6)"),
      ];
      return [...bg("#2a2440"), ...flames, ...bust(skin, "#e8762b"), ...vneck("#2b4fa0"), ...spikes("#f7d448"),
        ...eyes(5, "#c79a1c"), el("circle", { cx: 26.5, cy: 30.2, r: 0.9, fill: "#3fd0c9" }), el("circle", { cx: 37.5, cy: 30.2, r: 0.9, fill: "#3fd0c9" }),
        ...nose(skin), ...mouth(3)];
    } },
    { name: "Le Moine", category: "guerriers", skin: SKINS[0], draw() {
      const skin = SKINS[0];
      const dots = [[28, 17.5], [32, 16.8], [36, 17.5], [28.4, 20.8], [32, 20.2], [35.6, 20.8]]
        .map(([cx, cy]) => el("circle", { cx, cy, r: 0.9, fill: "#7b5a48" }));
      return [...bg("#4f6c3b"), ...bust(skin, "#e8762b"), ...vneck("#2b4fa0"), ...dots, ...face(skin, 1, 0, "#7b5a48")];
    } },
    { name: "Le Prince", category: "guerriers", skin: SKINS[1], draw() {
      const skin = SKINS[1];
      return [...bg("#6a3e6f"),
        path("M9 64 C10.5 51.5 20 46.5 32 46.5 C44 46.5 53.5 51.5 55 64 Z", "#2c4fa6"),
        path("M14 64 C15 55 22 51 32 51 C42 51 49 55 50 64 Z", "#f1efe8"),
        path("M12 54 Q16 48 22 48.5 L20 55 Z", "#e0b84a"), path("M52 54 Q48 48 42 48.5 L44 55 Z", "#e0b84a"),
        ...bust(skin, "#2c4fa6").slice(1),
        path("M19 29 C17.5 20 19.5 13 22.5 6 L26 13 L28 2.5 L32 11 L36 2.5 L38 13 L41.5 6 C44.5 13 46.5 20 45 29 C43.5 22.5 39 20.5 36 21.2 L32 15.5 L28 21.2 C25 20.5 20.5 22.5 19 29 Z", "#1d1a1a"),
        ...face(skin, 5, 3)];
    } },
    { name: "Le Sage vert", category: "guerriers", skin: "#7cbf5a", draw() {
      const skin = "#7cbf5a";
      return [...bg("#47284b"),
        line("M27 17 Q24 9 21.5 6.5", skin, 1.6), line("M37 17 Q40 9 42.5 6.5", skin, 1.6),
        el("circle", { cx: 21.5, cy: 6.5, r: 1.4, fill: skin }), el("circle", { cx: 42.5, cy: 6.5, r: 1.4, fill: skin }),
        path("M9 64 C10.5 51.5 20 46.5 32 46.5 C44 46.5 53.5 51.5 55 64 Z", "#5a3a8a"),
        path("M12 52 L26 47 L24 56 Z", "#f1efe8"), path("M52 52 L38 47 L40 56 Z", "#f1efe8"),
        el("rect", { x: 27, y: 38, width: 10, height: 11, rx: 4, fill: shade(skin, -0.12) }),
        path("M19.5 29 L11 22 L19.5 35 Z", shade(skin, -0.06)), path("M44.5 29 L53 22 L44.5 35 Z", shade(skin, -0.06)),
        el("ellipse", { cx: 32, cy: 30, rx: 13.2, ry: 15.2, fill: skin }),
        line("M27 21 Q32 23 37 21", shade(skin, -0.3), 1.1),
        ...face(skin, 5, 2, "#2c4d1e")];
    } },
    // --- Pirates ---
    { name: "Capitaine Paille", category: "pirates", skin: SKINS[1], draw() {
      const skin = SKINS[1];
      return [...bg("#2f5b88"),
        path("M9 64 C10.5 51.5 20 46.5 32 46.5 C44 46.5 53.5 51.5 55 64 Z", "#c8312f"),
        path("M25 46.8 L32 64 L39 46.8 Z", skin),
        ...bust(skin, "#c8312f").slice(1),
        path("M19 27 L20.5 18.5 L23.6 22.4 L25.6 17 L28.8 21.4 L32 16.4 L35.2 21.4 L38.4 17 L40.4 22.4 L43.5 18.5 L45 27 C42 21.5 22 21.5 19 27 Z", "#1d1a1a"),
        ...face(skin, 1, 1),
        line("M24.4 34.4 L28.4 33.6", "#8a3a2a", 0.9), line("M25.4 33.4 L25.8 35", "#8a3a2a", 0.7), line("M27.2 33.1 L27.5 34.7", "#8a3a2a", 0.7),
        el("ellipse", { cx: 32, cy: 18, rx: 21, ry: 4.2, fill: "#e6c36a" }),
        path("M20.5 18 C20.5 7 43.5 7 43.5 18 Z", "#edcf7c"),
        el("rect", { x: 20.6, y: 14.6, width: 22.8, height: 3.2, fill: "#c8312f" }),
        line("M14 18.6 Q32 23 50 18.6", "#c9a24f", 0.7)];
    } },
    { name: "Le Sabreur", category: "pirates", skin: SKINS[2], draw() {
      const skin = SKINS[2];
      return [...bg("#1d3f43"), ...bust(skin, "#ecebe4"),
        path("M9 64 C12 57 18 54 24 53 L22 64 Z", "#2f6b3a"),
        ...hairFront(1, "#4f9a54"),
        line("M23.4 25.4 Q26.5 24.2 29.6 25.6", "#2f6b3a", 1.5), line("M40.6 25.4 Q37.5 24.2 34.4 25.6", "#2f6b3a", 1.5),
        line("M24.1 30.6 Q26.5 29.6 28.9 30.6", INK, 1.4),
        el("ellipse", { cx: 37.5, cy: 30.2, rx: 2.2, ry: 1.3, fill: INK }),
        line("M26.5 23.5 L26.3 35.5", "#8a3a2a", 1),
        ...nose(skin), ...mouth(3),
        el("circle", { cx: 17.4, cy: 32.2, r: 1, fill: "none", stroke: "#e0b84a", "stroke-width": 0.8 }),
        el("circle", { cx: 17.6, cy: 34.6, r: 1, fill: "none", stroke: "#e0b84a", "stroke-width": 0.8 }),
        el("circle", { cx: 18, cy: 37, r: 1, fill: "none", stroke: "#e0b84a", "stroke-width": 0.8 })];
    } },
    { name: "La Navigatrice", category: "pirates", skin: SKINS[1], draw() {
      const skin = SKINS[1];
      const stripes = [52, 56, 60].map((y) => line(`M12 ${y} L52 ${y}`, "#f1efe8", 1.6));
      return [...bg("#5e3226"), ...hairBack(4, "#ee7a2e"),
        path("M9 64 C10.5 51.5 20 46.5 32 46.5 C44 46.5 53.5 51.5 55 64 Z", "#2f5b88"), ...stripes,
        ...bust(skin, "#2f5b88").slice(1), ...hairFront(4, "#ee7a2e"), ...face(skin, 1, 0, "#a9482a")];
    } },
    { name: "Le Cuistot", category: "pirates", skin: SKINS[0], draw() {
      const skin = SKINS[0];
      return [...bg("#313a42"), ...suit("#1b1d21", "#f1efe8", "#1b1d21"), ...bust(skin, "#1b1d21").slice(1),
        path("M18.4 30 C17 16 24 12.4 32 12.4 C40 12.4 46.5 16 45.6 27 C43.5 21 39 19 35 19.6 C31 20.6 30 28 31 34 C27 31 22 30 18.4 30 Z", "#e6cf7a"),
        line("M34.4 25.6 Q37.5 23.4 40.6 25.6 Q41.4 27.4 39.6 27", "#b89a3e", 1.3),
        el("circle", { cx: 37.5, cy: 30, r: 1.8, fill: INK }),
        ...nose(skin), ...mouth(3),
        el("rect", { x: 36, y: 37.4, width: 6.5, height: 1.4, rx: 0.5, fill: "#f1efe8" }),
        el("rect", { x: 41.6, y: 37.4, width: 1.2, height: 1.4, fill: "#e8762b" }),
        line("M43.5 36.5 Q45 34 43.8 31.5 Q42.8 29.5 44.4 27.5", "rgb(255 255 255 / .45)", 0.8)];
    } },
    { name: "Barbe-Grise", category: "pirates", skin: SKINS[2], draw() {
      const skin = SKINS[2];
      return [...bg("#53202b"), ...bust(skin, "#8a1c2a"),
        path("M24 46.8 L32 56 L40 46.8 Z", "#e9e2cf"),
        ...face(skin, 5, 2, "#7d7d7d"), ...beard(1, "#a9a9a9"), ...beard(2, "#a9a9a9"),
        el("ellipse", { cx: 26.5, cy: 30.2, rx: 3.6, ry: 3.2, fill: "#141414" }),
        line("M19 25 L30 31 L45 23", "#141414", 0.9),
        path("M13 19 Q32 9 51 19 Q46 21 42 19.5 Q32 24 22 19.5 Q18 21 13 19 Z", "#1b1d21"),
        path("M20 19 C21 9 43 9 44 19 Q32 15.5 20 19 Z", "#24272c"),
        el("circle", { cx: 32, cy: 14.6, r: 2.2, fill: "#f1efe8" }),
        line("M30 17.8 L34 17.8", "#f1efe8", 0.9)];
    } },
    // --- Polar ---
    { name: "Le Chimiste", category: "polar", skin: SKINS[0], draw() {
      const skin = SKINS[0];
      return [...bg("#4f6c3b"), ...suit("#2b2b2e", "#5d7a4f", null), ...bust(skin, "#2b2b2e").slice(1),
        ...face(skin, 5, 2, "#6b5a4a"), ...beard(2, "#6b5a4a"), ...beard(3, "#6b5a4a"),
        path("M28.6 40.6 Q32 42.4 35.4 40.6 L35 43 Q32 45 29 43 Z", "#6b5a4a"),
        ...glasses(2),
        el("ellipse", { cx: 32, cy: 18.4, rx: 17.5, ry: 3.2, fill: "#141414" }),
        path("M21.5 18 L22.6 9 Q32 6.6 41.4 9 L42.5 18 Z", "#1b1b1b"),
        el("rect", { x: 21.8, y: 14.4, width: 20.4, height: 2.6, fill: "#3a3a3a" })];
    } },
    { name: "La Combinaison", category: "polar", skin: SKINS[1], draw() {
      const skin = SKINS[1];
      return [...bg("#313a42"),
        path("M9 64 C10.5 51.5 20 46.5 32 46.5 C44 46.5 53.5 51.5 55 64 Z", "#f2c230"),
        line("M32 50 L32 64", "#c99a1e", 1.2),
        path("M15 34 C14 14 22 9 32 9 C42 9 50 14 49 34 C49 44 42 50 32 50 C22 50 15 44 15 34 Z", "#f2c230"),
        el("ellipse", { cx: 32, cy: 31, rx: 11.6, ry: 13, fill: skin }),
        el("rect", { x: 21.5, y: 25.6, width: 21, height: 8.4, rx: 4, fill: "rgb(200 230 240 / .55)", stroke: "#2a2624", "stroke-width": 1.3 }),
        el("circle", { cx: 27, cy: 29.8, r: 1.6, fill: INK }), el("circle", { cx: 37, cy: 29.8, r: 1.6, fill: INK }),
        path("M23 36 Q32 33 41 36 L39.5 43 Q32 47 24.5 43 Z", "#2e3236"),
        el("circle", { cx: 24.6, cy: 42, r: 3.4, fill: "#454a50" }), el("circle", { cx: 39.4, cy: 42, r: 3.4, fill: "#454a50" }),
        el("circle", { cx: 24.6, cy: 42, r: 1.5, fill: "#2a2d31" }), el("circle", { cx: 39.4, cy: 42, r: 1.5, fill: "#2a2d31" })];
    } },
    { name: "Le Petit", category: "polar", skin: SKINS[1], draw() {
      const skin = SKINS[1];
      return [...bg("#6a3e6f"),
        path("M9 64 C10.5 51.5 20 46.5 32 46.5 C44 46.5 53.5 51.5 55 64 Z", "#b23a34"),
        path("M18 50 Q32 58 46 50 L44 47 Q32 53 20 47 Z", shade("#b23a34", -0.25)),
        line("M28 53 L27.5 60", "#f1efe8", 0.9), line("M36 53 L36.5 60", "#f1efe8", 0.9),
        ...bust(skin, "#b23a34").slice(1),
        ...face(skin, 3, 3, "#4a2f22"),
        path("M24 39 Q32 49 40 39 Q37 45 32 45.5 Q27 45 24 39 Z", "rgb(74 47 34 / .45)"),
        path("M18.2 25 C18.2 10.5 45.8 10.5 45.8 25 Z", "#3a3d42"),
        el("rect", { x: 17.4, y: 21.4, width: 29.2, height: 5.2, rx: 2.4, fill: "#2b2e32" })];
    } },
    { name: "L'Avocat", category: "polar", skin: SKINS[1], draw() {
      const skin = SKINS[1];
      return [...bg("#7b2f40"), ...suit("#6b4fb0", "#f2c230", "#c8312f"), ...bust(skin, "#6b4fb0").slice(1),
        ...hairFront(2, "#4a2f22"), ...face(skin, 2, 1, "#4a2f22")];
    } },
    { name: "Le Patron", category: "polar", skin: SKINS[5], draw() {
      const skin = SKINS[5];
      return [...bg("#2f6167"), ...suit("#20324a", "#f1efe8", "#7b2f40"), ...bust(skin, "#20324a").slice(1),
        path("M18.8 26.5 C18.4 17.5 24 14.4 32 14.4 C40 14.4 45.6 17.5 45.2 26.5 C44 22 40 19.6 32 19.8 C24 19.6 20 22 18.8 26.5 Z", "#1d1a1a"),
        ...face(skin, 5, 5, "#1d1a1a"), ...glasses(2)];
    } },
    { name: "Le Nettoyeur", category: "polar", skin: SKINS[1], draw() {
      const skin = SKINS[1];
      return [...bg("#4b5661"), ...suit("#6f747a", "#dcd8cc", null), ...bust(skin, "#6f747a").slice(1),
        path("M19 29 C18.5 24 19.5 22 21 21 L21.2 28 Z", "#c9c9c9"), path("M45 29 C45.5 24 44.5 22 43 21 L42.8 28 Z", "#c9c9c9"),
        line("M24 20 Q32 18.6 40 20", shade(skin, -0.18), 0.9),
        ...face(skin, 5, 2, "#bdbdbd"),
        path("M25.6 37.6 Q29 34.4 32 36 Q35 34.4 38.4 37.6 Q35 39.2 32 38 Q29 39.2 25.6 37.6 Z", "#e6e6e6")];
    } },
    // --- Fantastique ---
    { name: "Le Vampire", category: "fantastique", skin: "#e4e0ec", draw() {
      const skin = "#e4e0ec";
      return [...bg("#2a2440"),
        path("M6 64 L9 36 L20 45 L32 49 L44 45 L55 36 L58 64 Z", "#8a1c2a"),
        path("M9 64 C10.5 51.5 20 46.5 32 46.5 C44 46.5 53.5 51.5 55 64 Z", "#16161a"),
        path("M27 46.8 L32 56 L37 46.8 Z", "#f1efe8"),
        ...bust(skin, "#16161a").slice(1),
        path("M18.6 27 C18 15 24 12.5 32 12.5 C40 12.5 46 15 45.4 27 C44 20 40 17.5 35.4 18 L32 23.4 L28.6 18 C24 17.5 20 20 18.6 27 Z", "#141218"),
        line("M23.2 25 L29.6 26.6", "#141218", 1.5), line("M40.8 25 L34.4 26.6", "#141218", 1.5),
        el("ellipse", { cx: 26.5, cy: 30.2, rx: 2.2, ry: 1.4, fill: "#c0202e" }), el("ellipse", { cx: 37.5, cy: 30.2, rx: 2.2, ry: 1.4, fill: "#c0202e" }),
        ...nose(skin), line("M28.4 38.6 Q32 40 35.6 38.6", "#5a1a22", 1.4),
        path("M29.4 38.9 L30.2 41.6 L31 39.2 Z", "#fff"), path("M33 39.2 L33.8 41.6 L34.6 38.9 Z", "#fff")];
    } },
    { name: "Le Robot", category: "fantastique", skin: "#a9b4bf", draw() {
      const metal = "#a9b4bf";
      return [...bg("#1e3e5f"),
        path("M9 64 C10.5 51.5 20 46.5 32 46.5 C44 46.5 53.5 51.5 55 64 Z", "#6c7884"),
        el("rect", { x: 27, y: 40, width: 10, height: 9, fill: "#56616c" }),
        line("M32 14 L32 7", "#56616c", 1.4), el("circle", { cx: 32, cy: 6.5, r: 2, fill: "#e5483c" }),
        el("rect", { x: 15, y: 26, width: 4, height: 9, rx: 1.5, fill: "#56616c" }), el("rect", { x: 45, y: 26, width: 4, height: 9, rx: 1.5, fill: "#56616c" }),
        el("rect", { x: 18, y: 14, width: 28, height: 29, rx: 6, fill: metal }),
        el("rect", { x: 21, y: 24, width: 22, height: 9, rx: 3, fill: "#1b2430" }),
        el("rect", { x: 23.5, y: 26.4, width: 6, height: 4, rx: 1.5, fill: "#5ee3ff" }), el("rect", { x: 34.5, y: 26.4, width: 6, height: 4, rx: 1.5, fill: "#5ee3ff" }),
        ...[25, 29, 33, 37].map((x) => line(`M${x + 1} 36 L${x + 1} 40`, "#56616c", 1.2)),
        el("circle", { cx: 21.5, cy: 17.5, r: 0.9, fill: "#56616c" }), el("circle", { cx: 42.5, cy: 17.5, r: 0.9, fill: "#56616c" })];
    } },
    { name: "L'Alien", category: "fantastique", skin: "#8fd16a", draw() {
      const skin = "#8fd16a";
      return [...bg("#283257"),
        path("M9 64 C10.5 51.5 20 46.5 32 46.5 C44 46.5 53.5 51.5 55 64 Z", "#b9c2cc"),
        el("rect", { x: 29, y: 38, width: 6, height: 11, rx: 3, fill: shade(skin, -0.12) }),
        path("M14.5 26 C14.5 13 22 8 32 8 C42 8 49.5 13 49.5 26 C49.5 36 40 46 32 46 C24 46 14.5 36 14.5 26 Z", skin),
        path("M20 27 Q24 22 29.6 28.4 Q27 33.6 22.4 32 Q19.6 30.6 20 27 Z", "#141414"),
        path("M44 27 Q40 22 34.4 28.4 Q37 33.6 41.6 32 Q44.4 30.6 44 27 Z", "#141414"),
        el("circle", { cx: 23.6, cy: 27.4, r: 0.9, fill: "#fff" }), el("circle", { cx: 40.4, cy: 27.4, r: 0.9, fill: "#fff" }),
        line("M30 40 Q32 41 34 40", shade(skin, -0.45), 1.1)];
    } },
    { name: "Le Sorcier", category: "fantastique", skin: SKINS[0], draw() {
      const skin = SKINS[0];
      const hat = "#2f3f8a";
      return [...bg("#3e4b7c"), ...bust(skin, "#36479a"),
        ...face(skin, 3, 5, "#e8e8e8"),
        path("M19.5 33 C19 47 25 58 32 61 C39 58 45 47 44.5 33 C42 40 38 42 36 41.5 C35 39.6 29 39.6 28 41.5 C26 42 22 40 19.5 33 Z", "#ecebe6"),
        path("M27 37.4 Q29.6 35.2 32 36.6 Q34.4 35.2 37 37.4 Q34.4 38.4 32 37.6 Q29.6 38.4 27 37.4 Z", "#dcdbd5"),
        path("M21.5 20 L29 6 Q33 2 41 4.5 Q35 7 38 20 Z", hat),
        el("ellipse", { cx: 31, cy: 20.2, rx: 17, ry: 3.2, fill: shade(hat, -0.2) }),
        path("M28.5 13 L29.2 14.6 L31 14.8 L29.6 15.8 L30 17.6 L28.5 16.6 L27 17.6 L27.4 15.8 L26 14.8 L27.8 14.6 Z", "#f0c64a"),
        el("circle", { cx: 34, cy: 10.5, r: 0.9, fill: "#f0c64a" })];
    } },
    { name: "Le Ninja", category: "fantastique", skin: SKINS[2], draw() {
      const skin = SKINS[2];
      const cloth = "#23262d";
      return [...bg("#5e3226"),
        path("M9 64 C10.5 51.5 20 46.5 32 46.5 C44 46.5 53.5 51.5 55 64 Z", cloth),
        el("rect", { x: 27, y: 38, width: 10, height: 11, rx: 4, fill: cloth }),
        el("ellipse", { cx: 32, cy: 30, rx: 14, ry: 16, fill: cloth }),
        el("rect", { x: 20, y: 26.4, width: 24, height: 7.4, rx: 3.6, fill: skin }),
        line("M23.2 26.2 L29.6 27.8", INK, 1.5), line("M40.8 26.2 L34.4 27.8", INK, 1.5),
        el("ellipse", { cx: 26.5, cy: 30.4, rx: 2.2, ry: 1.3, fill: INK }), el("ellipse", { cx: 37.5, cy: 30.4, rx: 2.2, ry: 1.3, fill: INK }),
        path("M18 21 Q32 16.4 46 21 L46 24.4 Q32 19.8 18 24.4 Z", "#c8312f"),
        path("M45.5 21.5 L54 17 L52 22 L55 26 L45.8 24 Z", "#a82724"),
        line("M26 40 Q32 43 38 40", "#30343c", 0.8)];
    } },
    { name: "Le Dragon", category: "fantastique", skin: "#d8573f", draw() {
      const scale = "#d8573f";
      const dark = shade(scale, -0.3);
      return [...bg("#1d3f43"),
        path("M9 64 C10.5 51.5 20 46.5 32 46.5 C44 46.5 53.5 51.5 55 64 Z", dark),
        path("M22 52 L26 47 L30 52 L34 47 L38 52 L42 47", "none", { stroke: "#f2c230", "stroke-width": 1.2, fill: "none" }),
        el("rect", { x: 25, y: 36, width: 14, height: 14, rx: 5, fill: scale }),
        path("M20 20 Q12 12 13 4 Q18 12 24 16 Z", "#efe3c4"), path("M44 20 Q52 12 51 4 Q46 12 40 16 Z", "#efe3c4"),
        path("M17 32 C16 18 23 12 32 12 C41 12 48 18 47 32 L45 33 C45 39 40 45 32 45 C24 45 19 39 19 33 Z", scale),
        path("M14 24 L18.5 26 L15 29 L19 30.5", "none", { stroke: dark, "stroke-width": 1.2, fill: "none" }),
        path("M50 24 L45.5 26 L49 29 L45 30.5", "none", { stroke: dark, "stroke-width": 1.2, fill: "none" }),
        el("ellipse", { cx: 32, cy: 38, rx: 10, ry: 6.6, fill: shade(scale, 0.18) }),
        el("ellipse", { cx: 29, cy: 35.6, rx: 1, ry: 0.7, fill: dark }), el("ellipse", { cx: 35, cy: 35.6, rx: 1, ry: 0.7, fill: dark }),
        line("M25.5 41 Q32 43.4 38.5 41", dark, 1.2),
        path("M22.4 26.6 Q26 24.2 29.6 27 Q26 29.6 22.4 26.6 Z", "#f7d448"), path("M41.6 26.6 Q38 24.2 34.4 27 Q38 29.6 41.6 26.6 Z", "#f7d448"),
        el("ellipse", { cx: 26, cy: 26.9, rx: 0.6, ry: 1.6, fill: INK }), el("ellipse", { cx: 38, cy: 26.9, rx: 0.6, ry: 1.6, fill: INK }),
        line("M22 23 L29.6 24.8", dark, 1.4), line("M42 23 L34.4 24.8", dark, 1.4)];
    } },
  ];

  const characterOf = (code) => {
    const match = /^c-(\d{1,2})$/.exec(String(code || ""));
    return match && CHARACTERS[Number(match[1])] ? Number(match[1]) : null;
  };

  // La couleur des mains posées sur la table : la peau du visage ou du personnage.
  function skinOf(code) {
    const number = characterOf(code);
    if (number !== null) return CHARACTERS[number].skin;
    const traits = parse(code);
    return traits ? SKINS[traits.skin] : null;
  }

  // Le dessin complet. Un code illisible donne un visage simple, jamais une erreur.
  function draw(code, label = "") {
    const number = characterOf(code);
    if (number !== null) {
      const root = el("svg", { viewBox: "4 4 56 56", class: "face", role: label ? "img" : "presentation" });
      if (label) root.setAttribute("aria-label", label);
      else root.setAttribute("aria-hidden", "true");
      CHARACTERS[number].draw().forEach((part) => root.append(part));
      return root;
    }
    const t = parse(code) || parse("1-1-1-0-0-0-0-0-0");
    const skin = SKINS[t.skin];
    const hairColor = HAIRS[t.hair_color];
    const [back, shirt] = BACKS[t.bg];
    const root = el("svg", { viewBox: "4 4 56 56", class: "face", role: label ? "img" : "presentation" });
    if (label) root.setAttribute("aria-label", label);
    else root.setAttribute("aria-hidden", "true");
    const add = (parts) => parts.forEach((part) => root.append(part));

    add([el("rect", { width: 64, height: 64, fill: back })]);
    add(hairBack(t.hair, hairColor));
    add([
      path("M9 64 C10.5 51.5 20 46.5 32 46.5 C44 46.5 53.5 51.5 55 64 Z", shirt),
      el("rect", { x: 27, y: 38, width: 10, height: 11, rx: 4, fill: shade(skin, -0.12) }),
      path("M26 47 Q32 52.5 38 47 L37.5 46.5 Q32 50 26.5 46.5 Z", shade(shirt, 0.18)),
      el("circle", { cx: 19, cy: 31, r: 3.1, fill: shade(skin, -0.06) }),
      el("circle", { cx: 45, cy: 31, r: 3.1, fill: shade(skin, -0.06) }),
      el("ellipse", { cx: 32, cy: 30, rx: 13.2, ry: 15.2, fill: skin }),
    ]);
    add(hairFront(t.hair, hairColor));
    add(eyes(t.eyes, t.hair ? shade(hairColor, -0.15) : shade(skin, -0.55)));
    add([line("M31.2 32.4 Q30.2 35 32.2 35.6", shade(skin, -0.28), 1.1)]);
    add(beard(t.beard, hairColor));
    add(mouth(t.mouth));
    add(glasses(t.glasses));
    add(hat(t.hat, back));
    return root;
  }

  return { TRAITS, CATEGORIES, CHARACTERS, characterOf, skinOf, parse, format, random, draw };
})();
