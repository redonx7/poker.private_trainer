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

  // Le dessin complet. Un code illisible donne un visage simple, jamais une erreur.
  function draw(code, label = "") {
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

  return { TRAITS, parse, format, random, draw };
})();
