// L'interface. Elle affiche l'état envoyé par le serveur et lui renvoie les
// actions du joueur. Aucune règle du poker n'est décidée ici.
"use strict";

const app = document.getElementById("app");
const SUITS = { c: "♣", d: "♦", h: "♥", s: "♠" };
const SUIT_NAMES = { c: "trèfle", d: "carreau", h: "cœur", s: "pique" };
const RANKS = { T: "10" }; // J, Q, K et A s'affichent tels quels
const SPEEDS = { 3: "Hyper", 5: "Turbo", 10: "Normal" };

// Place des adversaires autour de la table, en % (selon leur nombre), dans
// l'ordre du jeu : le premier est à ta gauche. Toi, tu es en bas au centre.
const SEATS = {
  1: [[50, 9]],
  2: [[14, 30], [86, 30]],
  3: [[12, 60], [50, 9], [88, 60]],
  4: [[12, 60], [26, 10], [74, 10], [88, 60]],
  5: [[12, 68], [12, 31], [50, 9], [88, 31], [88, 68]],
  6: [[12, 71], [12, 33], [30, 9], [70, 9], [88, 33], [88, 71]],
  7: [[11, 78], [11, 55], [11, 31], [50, 9], [89, 31], [89, 55], [89, 78]],
  8: [[11, 78], [11, 55], [11, 31], [30, 9], [70, 9], [89, 31], [89, 55], [89, 78]],
};
const MY_BET = [50, 70];
const BOTTOM_SEAT = [50, 86]; // pour un spectateur, un joueur prend la place du bas

// Les réactions : une liste fermée, la même que sur le serveur.
const EMOTES = {
  clap: ["👏", "Bravo"],
  laugh: ["😂", "Mort de rire"],
  wow: ["😮", "Waouh"],
  ouch: ["😬", "Aïe"],
  fire: ["🔥", "En feu"],
  think: ["🤔", "Hmm"],
  cool: ["😎", "Tranquille"],
  luck: ["🍀", "Bonne chance"],
  money: ["💰", "Jackpot"],
  cry: ["😭", "Snif"],
  angry: ["😤", "Grr"],
  sleep: ["😴", "Zzz"],
  poker: ["😐", "Poker face"],
  pray: ["🙏", "Pitié"],
  skull: ["💀", "Achevé"],
  eyes: ["👀", "Je te vois"],
  muscle: ["💪", "Costaud"],
  party: ["🥳", "La fête"],
  clown: ["🤡", "Le clown"],
  salute: ["🫡", "Respect"],
};
// Les réactions spéciales, gagnées en jouant (poker/cosmetics.py) : elles traversent la table.
const SPECIAL_EMOTES = {
  rocket: ["🚀", "Décollage"],
  handshake: ["🤝", "Bien joué"],
  ice: ["🧊", "Sang-froid"],
  hat: ["🎩", "Chapeau bas"],
  crown: ["👑", "Royal"],
  bolt: ["⚡", "Éclair"],
  storm: ["🌪️", "Tempête"],
  sunrise: ["🌅", "Renaissance"],
};
const emoteOf = (key) => EMOTES[key] || SPECIAL_EMOTES[key];
const EMOTE_TIME = 2600; // ms d'affichage d'une bulle
const EMOTE_GAP = 3000; // ms entre deux réactions, comme sur le serveur

let socket = null;
let state = null;
let code = null;
let retries = 0;
let quitting = false;
let raise = { turn: null, amount: 0 };
let startedAt = Date.now();
let turnDeadline = 0; // heure (ms) de la fin du compte à rebours affiché
let levelDeadline = 0; // heure (ms) du prochain niveau de blinds

// Distribution : les cartes arrivent une par une depuis le paquet.
const DEAL_GAP = 140; // ms entre deux cartes de joueur
const BOARD_GAP = 320; // ms entre deux cartes du tableau
const DEAL_TIME = 420; // durée du trajet d'une carte
const FLIP_TIME = 380; // durée du retournement à l'abattage
const RUNOUT_PAUSE = 700; // ms entre les cartes montrées et la suite du tableau, après un tapis
const RUNOUT_GAP = 900; // ms entre deux cartes du tableau, après un tapis
const reducedMotion = matchMedia("(prefers-reduced-motion: reduce)").matches;
const deals = new Map(); // clé de carte -> heure d'arrivée (ms)
const flips = new Map(); // clé de carte -> heure du retournement (ms)
const faceUp = new Set(); // cartes déjà vues face visible : elles ne se retournent plus
let dealHand = null;
let dealCursor = 0; // heure de la dernière carte prévue
let settleUntil = 0; // fin de toutes les animations en cours
let settleTimer = null;
let settling = false; // des cartes sont encore en route : on cache le résultat
let revealDone = 0; // après un tapis : fin du retournement des mains montrées (ms)
let oddsTimers = []; // les mises à jour des chances, carte après carte
let freshView = true; // après une connexion, rien n'est animé

// ---------- Petits outils ----------

// Crée un élément. Le texte passe par textContent : un pseudo ne peut donc
// jamais contenir de code.
function h(tag, props = {}, ...children) {
  const element = document.createElement(tag);
  for (const [key, value] of Object.entries(props)) {
    if (key === "class") element.className = value;
    else if (key === "style") element.style.cssText = value;
    else if (key.startsWith("on")) element.addEventListener(key.slice(2), value);
    else if (key in element) element[key] = value;
    else element.setAttribute(key, value);
  }
  element.append(...children.flat(Infinity).filter((c) => c !== null && c !== false && c !== undefined && c !== ""));
  return element;
}

function svg(tag, attributes = {}, ...children) {
  const element = document.createElementNS("http://www.w3.org/2000/svg", tag);
  for (const [key, value] of Object.entries(attributes)) element.setAttribute(key, value);
  element.append(...children);
  return element;
}

const ICONS = {
  menu: "M4 7h16M4 12h16M4 17h16",
  history: "M9 6.5h11M9 12h11M9 17.5h11M4.5 6.5h.01M4.5 12h.01M4.5 17.5h.01",
  close: "M6 6l12 12M18 6L6 18",
  eye: "M2 12s3.5-7 10-7 10 7 10 7-3.5 7-10 7S2 12 2 12zM12 9a3 3 0 1 0 0 6a3 3 0 1 0 0-6z",
  back: "M15 5l-7 7 7 7",
  next: "M9 5l7 7-7 7",
};
const icon = (name, size = 22) => svg("svg", { viewBox: "0 0 24 24", width: size, height: size, "aria-hidden": "true", class: "icon-svg" }, svg("path", { d: ICONS[name] }));

const number = (value) => value.toLocaleString("fr-FR");
const signed = (value) => (value > 0 ? "+" : "") + number(value);
// Les montants du jeu, en jetons ou en big blinds selon le choix du joueur.
function chips(value) {
  if (!inBlinds || !state?.table) return number(value);
  const blinds = value / state.table.blinds[1];
  return `${blinds.toLocaleString("fr-FR", { maximumFractionDigits: 1 })} BB`;
}
const plural = (count, word) => `${number(count)} ${word}${count > 1 ? "s" : ""}`;
const ordinal = (place) => `${place}${place === 1 ? "er" : "e"}`;

// Le stockage peut être bloqué par le navigateur : l'app doit marcher sans.
const store = {
  get(key) { try { return localStorage.getItem(key); } catch { return null; } },
  set(key, value) { try { localStorage.setItem(key, value); } catch { /* tant pis */ } },
  remove(key) { try { localStorage.removeItem(key); } catch { /* tant pis */ } },
};

let inBlinds = store.get("unit") === "bb";

// Les préférences du joueur, gardées sur son téléphone.
const prefs = {
  get sound() { return store.get("sound") !== "off"; },
  get vibrate() { return store.get("vibrate") !== "off"; },
  get fourColors() { return store.get("colors") === "4"; },
  get pauseAfter() { const value = store.get("pause"); return value === null ? 120 : Number(value) || 0; },
  get emotes() { return store.get("emotes") !== "off"; },
  get photos() { return store.get("photos") !== "off"; },
};

// Les photos masquées une par une, par le nom du joueur.
const hiddenPhotos = () => new Set(JSON.parse(store.get("hidden-photos") || "[]"));

function togglePhoto(name) {
  const hidden = hiddenPhotos();
  if (hidden.has(name)) hidden.delete(name);
  else hidden.add(name);
  store.set("hidden-photos", JSON.stringify([...hidden]));
}

// Sa propre photo se voit toujours ; celles des autres, selon les réglages.
function photoShown(player) {
  if (!player.photo) return false;
  if (account && player.name === account.name) return true;
  return prefs.photos && !hiddenPhotos().has(player.name);
}

function applyPrefs() {
  document.body.classList.toggle("four-colors", prefs.fourColors);
  Skins.apply(mySkins());
  sounds.enabled = prefs.sound;
}

let toastTimer;
function toast(text, duration = 3500) {
  const box = document.getElementById("toast");
  box.textContent = text;
  box.classList.add("on");
  clearTimeout(toastTimer);
  toastTimer = setTimeout(() => box.classList.remove("on"), duration);
}

async function share(text, url) {
  if (navigator.share) {
    try {
      await navigator.share(url ? { text, url } : { text });
      return;
    } catch (error) {
      if (error.name === "AbortError") return;
    }
  }
  copy(url ? `${text} ${url}` : text);
}

async function copy(text) {
  try {
    await navigator.clipboard.writeText(text);
    toast("Copié");
  } catch {
    // Sans HTTPS, le navigateur bloque la copie : ancienne méthode.
    const area = h("textarea", { value: text, style: "position:fixed;opacity:0" });
    document.body.append(area);
    area.select();
    const copied = document.execCommand("copy");
    area.remove();
    toast(copied ? "Copié" : "Copie impossible, sélectionne le texte à la main");
  }
}

// ---------- Connexion ----------

function send(message) {
  if (socket?.readyState === WebSocket.OPEN) socket.send(JSON.stringify(message));
  else toast("Connexion perdue, nouvelle tentative…");
}

function connect(extra = {}) {
  const current = new WebSocket(`${location.protocol === "https:" ? "wss" : "ws"}://${location.host}/ws`);
  let finished = false;
  socket = current;
  freshView = true;
  lastRender = null;
  current.onopen = () => current.send(JSON.stringify({ code, token: store.get(`token-${code}`), session: store.get("session") || undefined, ...extra }));
  current.onmessage = (event) => {
    if (quitting || current !== socket) return;
    const data = JSON.parse(event.data);
    if (data.type === "welcome") {
      store.set(`token-${code}`, data.token);
      history.replaceState(null, "", `/t/${code}`);
      extra = { token: data.token };
      retries = 0;
    } else if (data.type === "state") {
      if (!state || state.code !== data.code) freshView = true;
      const previous = state;
      state = data;
      levelDeadline = Date.now() + (data.level?.next_in ?? 0) * 1000;
      turnDeadline = Date.now() + data.time_left * 1000;
      react(previous, data);
      render();
    } else if (data.type === "emote") {
      showEmote(data);
    } else if (data.type === "advice") {
      showAdvice(data);
    } else if (data.type === "review_details") {
      showReviewDetails(data);
    } else if (data.type === "say") {
      showSay(data);
    } else if (data.type === "award") {
      showAward(data);
    } else if (data.type === "error") {
      autoTurn = null;
      toast(data.message);
      render();
    } else if (data.type === "moved") {
      // Tournoi : la table a été équilibrée, on rejoint la nouvelle.
      finished = true;
      store.set(`token-${data.code}`, data.token);
      code = data.code;
      toast(`Tu changes de table : table ${data.table}`);
      connect();
    } else if (data.type === "closed") {
      finished = true;
      goTournament(data.tournament, data.message);
    } else if (data.type === "need_name") {
      finished = true;
      showJoin();
    } else if (data.type === "fatal") {
      finished = true;
      goHome(data.message);
    }
  };
  current.onclose = (event) => {
    if (finished || quitting || current !== socket) return;
    if (event.code === 4001) {
      showMessage("Table ouverte ailleurs", "Tu joues maintenant depuis un autre onglet ou téléphone.", "Reprendre ici", () => connect(extra));
      return;
    }
    if ((event.code === 4002 || event.code === 4003) && state?.tournament) {
      goTournament(state.tournament.id); // tournoi : la page dit où est sa table
      return;
    }
    retries += 1;
    if (retries === 1) toast("Connexion perdue, nouvelle tentative…");
    setTimeout(() => current === socket && connect(extra), Math.min(1000 * retries, 5000));
  };
}

function goHome(message) {
  if (code) store.remove(`token-${code}`);
  code = state = null;
  document.querySelectorAll("dialog").forEach((dialog) => dialog.close());
  history.replaceState(null, "", "/");
  showHome();
  if (message) toast(message);
}

function leave() {
  quitting = true;
  send({ type: "leave" });
  const tour = state?.tournament;
  if (tour) goTournament(tour.id, state.spectator || state.state === "ended" ? null : "Tu as quitté le tournoi");
  else goHome("Tu as quitté la table");
}

// Les sons et vibrations qui accompagnent un nouvel état.
function react(previous, next) {
  if (!previous || previous.code !== next.code || next.state !== "playing" || freshView) return;
  const { table } = next;
  if (table.turn === next.me && table.actions.fold && previous.turn_id !== next.turn_id) {
    sounds.turn();
    if (prefs.vibrate) navigator.vibrate?.([40, 60, 40]);
  }
  const now = table.history?.[0];
  const before = previous.table.history?.[0];
  if (now && before && now.hand === before.hand && now.actions.length > before.actions.length) {
    const { action } = now.actions.at(-1);
    if (action === "fold") sounds.fold();
    else if (action === "check") sounds.check();
    else if (["call", "bet", "raise"].includes(action)) sounds.chips();
  }
}

// ---------- Accueil ----------

function nameFields() {
  if (account) {
    // Connecté : le pseudo est celui du compte, et l'âge a été déclaré à l'inscription.
    return {
      elements: [h("label", {}, "Ton pseudo, celui de ton compte", h("input", { type: "text", value: account.name, readOnly: true }))],
      read: () => ({ name: account.name, adult: true }),
      valid: () => true,
    };
  }
  const name = h("input", { type: "text", maxLength: 14, required: true, autocomplete: "nickname", value: store.get("name") || "" });
  const adult = h("input", { type: "checkbox", required: true, checked: store.get("adult") === "1" });
  return {
    elements: [
      h("label", {}, "Ton pseudo", name),
      h("label", { class: "check" }, adult, h("span", {}, "J'ai 18 ans ou plus. Je sais que les jetons sont fictifs et ne valent rien.")),
    ],
    read() {
      store.set("name", name.value.trim());
      store.set("adult", "1");
      return { name: name.value.trim(), adult: adult.checked, avatar: store.get("avatar") || undefined,
        frame: Skins.parse(store.get("skins")).frame || undefined };
    },
    valid() {
      if (!name.value.trim()) name.value = "";
      return name.reportValidity() && adult.reportValidity();
    },
  };
}

function enter(roomCode, identity) {
  stopTournament();
  code = roomCode;
  quitting = false;
  startedAt = Date.now();
  connect(identity);
}

function logo() {
  return h("div", { class: "logo", "aria-hidden": "true" }, card("As", "tilt-left"), card("Kh", "tilt-right"));
}

function showHome() {
  stopTournament();
  const identity = nameFields();
  const codeInput = h("input", { type: "text", maxLength: 6, autocomplete: "off", autocapitalize: "characters", placeholder: "6 caractères" });

  const create = async () => {
    if (!identity.valid()) return;
    try {
      const response = await fetch("/api/rooms", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({}),
      });
      const data = await response.json();
      if (!response.ok) throw new Error(data.detail);
      enter(data.code, identity.read());
    } catch (error) {
      toast(error.message || "Le serveur ne répond pas");
    }
  };
  const join = (event) => {
    event.preventDefault();
    const value = codeInput.value.trim().toUpperCase();
    if (value.length !== 6) return toast("Le code contient 6 caractères");
    if (identity.valid()) enter(value, identity.read());
  };

  app.replaceChildren(h("div", { class: "page home" },
    h("header", { class: "stack" },
      logo(),
      h("h1", {}, "Poker entre amis"),
      h("p", { class: "muted" }, "Texas Hold'em, Blind Bluff, poker indien et jeu en équipes (2 contre 2, 2v2v2, 2v2v2v2), avec des jetons fictifs.")),
    h("div", { class: "stack" },
      avatarButton(showHome),
      ...identity.elements,
      h("button", { class: "main", onclick: create }, "Créer une table"),
      h("p", { class: "small muted" }, "Tu choisiras la partie libre ou le sit and go dans le salon.")),
    h("div", { class: "or" }, "ou"),
    h("form", { class: "stack", onsubmit: join, noValidate: true },
      h("label", {}, "Code de la table", codeInput),
      h("button", {}, "Rejoindre")),
    h("button", { class: "train-entry", onclick: openTrainer },
      h("span", {}, h("strong", {}, "S'entraîner seul"), h("span", { class: "small muted" }, "Des exercices courts, notés comme la review.")),
      icon("next")),
    tournamentEntry(),
    appearanceEntry(),
    accountEntry()));
}

function showJoin() {
  const identity = nameFields();
  const join = (event) => {
    event.preventDefault();
    if (identity.valid()) enter(code, identity.read());
  };
  app.replaceChildren(h("form", { class: "page home", onsubmit: join, noValidate: true },
    h("header", { class: "stack" }, logo(), h("h1", {}, "On t'attend à la table"), h("p", { class: "code" }, code)),
    h("div", { class: "stack" }, avatarButton(showJoin), ...identity.elements, h("button", { class: "main" }, "Rejoindre la table"))));
}

function showMessage(title, text, button, action) {
  app.replaceChildren(h("div", { class: "page home" },
    h("h1", {}, title), h("p", { class: "muted" }, text), h("button", { class: "main", onclick: action }, button)));
}

// ---------- Salon ----------

let inviteBase = location.origin;

const GAMES = { holdem: "Texas Hold'em", blind_bluff: "Blind Bluff", duo: "En équipes", indian: "Poker indien" };
// Le jeu en équipes de deux : 2, 3 ou 4 équipes (poker/duo.py).
const TEAM_GAMES = { 2: "2 contre 2", 3: "2v2v2", 4: "2v2v2v2" };
// Les cartes de chacun : une au poker indien, deux sinon (en équipes, chaque allié tient les siennes).
const holeCards = (table) => (table?.variant === "indian" ? 1 : 2);
const gameName = (settings) => (settings.game === "duo" ? TEAM_GAMES[settings.teams] ?? GAMES.duo : GAMES[settings.game]);
const GAME_RULES = {
  indian: "Une seule carte, sur ton front : tu vois celle de tous les autres, jamais la tienne. "
    + "Un seul tour de mise, la plus haute carte gagne (l'As en tête). À la fin, chacun découvre sa carte. De 2 à 8 joueurs.",
  blind_bluff: "Deux cartes : une que tu es seul à voir, une que tous voient sauf toi. "
    + "Pas de cartes communes, un seul tour de mise. Une paire bat une carte haute. De 2 à 6 joueurs.",
  duo: "Des équipes de deux. Tu vois les cartes de ton allié et votre tapis est commun. Le tableau n'a que "
    + "3 cartes, retournées une par une, avec un tour de mise avant la première et après chacune : votre main "
    + "prend les 5 meilleures cartes parmi vos 4 et les 3 du tableau. À chaque main, un seul de vous deux décide, "
    + "l'autre peut le conseiller. Toutes les équipes doivent être complètes.",
};
const TEAMS = ["team-a", "team-b", "team-c", "team-d"];
const ADVICE = { fold: "Couche-toi", check: "Checke", call: "Suis", raise: "Relance" };
const ADVICE_TIME = 6000; // ms d'affichage d'un conseil

const duo = () => state?.settings?.game === "duo";
// En 2 contre 2, une équipe porte les deux prénoms : « Ana et Léo gagnent ».
const many = (name) => duo() && name.includes(" et ");
// « d'Ana », « de Ben » : « de » s'élide devant une voyelle (« d'Yves », mais « de Yann »).
const ofName = (name) => (/^([aeiouàâäéèêëîïôöûüœ]|y[^aeiouy])/i.test(name) ? `d'${name}` : `de ${name}`);
const won = (player, winner) => winner.pid === player.pid || Boolean(winner.team && winner.team === player.team);

function settingsText(settings) {
  const blinds = settings.mode === "sng" || settings.rising
    ? `blinds qui montent toutes les ${settings.level_time} minutes (${SPEEDS[settings.level_time]})`
    : "blinds 10 / 20";
  return `${gameName(settings)}, ${number(settings.stack)} jetons chacun, ${blinds}, ${settings.turn_time} secondes par tour.`;
}

// Un choix parmi quelques options, en boutons côte à côte.
function choice(label, options, value, onPick) {
  return h("div", { class: "choice", role: "group", "aria-label": label },
    h("span", { class: "small muted" }, label),
    h("div", { class: "options" }, options.map(([key, text]) =>
      h("button", { class: key === value ? "picked" : "", "aria-pressed": key === value, onclick: () => key !== value && onPick(key) }, text))));
}

function settingsPanel() {
  const { settings } = state;
  const pick = (key) => (value) => send({ type: "settings", [key]: value });
  const sng = settings.mode === "sng";
  return h("section", { class: "stack box" },
    h("h2", {}, "Réglages"),
    choice("Jeu", Object.entries(GAMES), settings.game, pick("game")),
    settings.game === "duo" && choice("Équipes", Object.entries(TEAM_GAMES).map(([n, text]) => [Number(n), text]), settings.teams, pick("teams")),
    GAME_RULES[settings.game] && h("p", { class: "small muted" }, GAME_RULES[settings.game]),
    choice("Mode", [["free", "Partie libre"], ["sng", "Sit and go"]], settings.mode, pick("mode")),
    h("p", { class: "small muted" }, sng
      ? "Pas de recharge, blinds qui montent : le dernier joueur avec des jetons gagne. Départ quand la table est pleine ou lancé par toi."
      : "Recharge gratuite quand tu n'as plus de jetons. Tu décides quand la partie s'arrête."),
    choice("Jetons de départ", [1000, 1500, 2000, 5000].map((v) => [v, number(v)]), settings.stack, pick("stack")),
    choice("Temps par tour", [20, 30, 60].map((v) => [v, `${v} s`]), settings.turn_time, pick("turn_time")),
    !sng && choice("Blinds", [[false, "Fixes, 10 / 20"], [true, "Qui montent"]], settings.rising, pick("rising")),
    (sng || settings.rising) && choice("Vitesse des blinds", [3, 5, 10].map((v) => [v, `${SPEEDS[v]} · ${v} min`]), settings.level_time, pick("level_time")));
}

function status(player) {
  if (player.bot) return "Bot";
  if (!player.online) return "Déconnecté";
  return player.pid === state.host ? "Hôte" : "Prêt";
}

function lobbyList(players, isHost) {
  return h("ul", { class: "list" }, players.map((p) =>
    h("li", {},
      h("span", { class: "who" }, avatar(p), h("span", {}, p.name + (p.pid === state.me ? " (toi)" : ""),
        p.bot && p.style && h("span", { class: "small muted" }, ` · ${p.style}`),
        levelBadge(p) && h("span", { class: "badge-line small" }, levelBadge(p)))),
      isHost && p.bot
        ? h("button", { class: "plain danger small", "aria-label": `Retirer ${p.name}`, onclick: () => send({ type: "remove_bot", pid: p.pid }) }, "Retirer")
        : h("span", { class: "small muted" }, status(p)))));
}

// 2 contre 2 : les deux équipes, et de quoi changer de camp.
function lobbyTeams(isHost) {
  return [
    h("div", { class: "teams" }, TEAMS.slice(0, state.settings.teams ?? 2).map((team, index) =>
      h("div", { class: `team-box ${team}` },
        h("h3", {}, `Équipe ${index + 1}`),
        lobbyList(state.table.players.filter((p) => p.team === team), isHost)))),
    !state.spectator && h("button", { onclick: () => send({ type: "team" }) }, "Changer d'équipe"),
  ];
}

function showLobby() {
  const url = `${inviteBase}/t/${state.code}`;
  const isHost = state.me === state.host;
  const ready = state.table.players.filter((p) => p.online).length;
  const sng = state.settings.mode === "sng";
  const missing = duo() && state.table.players.length < state.max_players;
  app.replaceChildren(h("div", { class: "page" },
    h("header", { class: "stack" },
      h("h1", {}, "Invite tes amis"),
      h("p", { class: "code" }, state.code),
      h("p", { class: "link small muted" }, url),
      h("button", { onclick: () => share("Rejoins ma table de poker :", url) }, "Partager le lien")),
    h("section", {},
      h("h2", {}, `${plural(state.table.players.length, "joueur")}${sng || duo() ? ` sur ${state.max_players}` : ""}`),
      duo() ? lobbyTeams(isHost) : lobbyList(state.table.players, isHost),
      isHost && state.table.players.length < state.max_players && h("button", { onclick: () => send({ type: "add_bot" }) }, "Ajouter un bot")),
    isHost ? settingsPanel() : h("p", { class: "small muted" }, `${sng ? "Sit and go" : "Partie libre"} : ${settingsText(state.settings)}`),
    state.spectator && [
      h("p", { class: "muted" }, state.can_sit ? "Une place s'est libérée." : "La table est complète : tu regardes en attendant une place."),
      h("button", { class: "main", disabled: !state.can_sit, onclick: () => send({ type: "sit" }) }, "S'asseoir")],
    !state.spectator && (isHost
      ? h("button", { class: "main", disabled: ready < 2 || missing, onclick: () => send({ type: "start" }) },
        missing ? "Il faut 4 joueurs : ajoute des bots" : ready < 2 ? "Il manque un joueur" : sng ? "Lancer le sit and go" : "Commencer la partie")
      : h("p", { class: "muted" }, "L'hôte va lancer la partie.")),
    h("button", { class: "plain danger", onclick: leave }, "Quitter la table")));
}

// ---------- Cartes, avatars et jetons ----------

function card(value, extra = "") {
  if (!value) return h("div", { class: `card down ${extra}`, role: "img", "aria-label": "Carte cachée" });
  const [rank, suit] = value;
  const label = RANKS[rank] || rank;
  return h("div", { class: `card s-${suit}${"dh".includes(suit) ? " red" : ""} ${extra}`, role: "img", "aria-label": `${label} de ${SUIT_NAMES[suit]}` },
    h("div", { class: "face" }, h("span", { class: "rank" }, label), h("span", { class: "suit" }, SUITS[suit]), h("span", { class: "pip" }, SUITS[suit])),
    h("div", { class: "back" }));
}

// Les animations en boucle (cadres, tapis) suivent l'horloge : la table est redessinée
// à chaque nouvelle, elles reprennent ainsi où elles en étaient au lieu de repartir.
const loopDelay = () => `--since:${-(Date.now() % 3_600_000) / 1000}s`;

function initials(name) {
  const words = name.split(" ").filter(Boolean);
  const parts = words[0] === "Bot" && words.length > 1 ? words.slice(1) : words;
  return parts.slice(0, 2).map((word) => [...word][0]).join("").toUpperCase() || "?";
}

// Une couleur stable pour chaque pseudo.
function hue(name) {
  let value = 7;
  for (const char of name) value = (value * 31 + char.codePointAt(0)) % 3600;
  return value % 360;
}

// L'avatar d'un joueur : son visage dessiné s'il en a composé un, sinon ses initiales.
function avatar(player, extra = null) {
  let face = player.avatar ? Avatars.draw(player.avatar) : h("span", {}, initials(player.name));
  const photo = photoShown(player);
  // Pas de chargement différé : la table est redessinée souvent, la photo ne doit pas clignoter.
  if (photo) face = h("img", { class: "face", src: player.photo, alt: "" });
  const frame = player.frame ? ` frame-${player.frame}` : "";
  return h("div", { class: `avatar${player.bot ? " bot" : ""}${player.avatar || photo ? " drawn" : ""}${frame}`, style: `--hue:${hue(player.name)};${frame ? loopDelay() : ""}`, "aria-hidden": "true" },
    face, extra);
}

// Les mains posées sur le bord de la table, de la couleur du visage dessiné.
function hands(player) {
  const skin = !photoShown(player) && player.avatar && Avatars.skinOf(player.avatar);
  if (!skin) return null;
  return h("div", { class: "hands", style: `--skin:${skin}`, "aria-hidden": "true" }, h("span"), h("span"));
}

// Le compte à rebours, en cercle autour de l'avatar.
function ring() {
  const total = state.time_total || state.turn_time;
  // Un délai positif : le temps de distribution, avant que le compte à rebours commence.
  const delay = (state.time_left - total).toFixed(1);
  return svg("svg", { class: `ring${state.banking ? " bank" : ""}`, viewBox: "0 0 48 48", "aria-hidden": "true" },
    svg("circle", { cx: 24, cy: 24, r: 22, pathLength: 100, style: `animation-duration:${total}s;animation-delay:${delay}s` }));
}

const CHIP_COLORS = ["#e8e3d6", "#c8453c", "#2f8a58", "#30353a", "#7a52c2", "#e0a84a"];

// Une petite pile de jetons, plus haute et plus précieuse quand la mise grossit.
function chipStack(amount, extra = "") {
  const big = state?.table?.blinds[1] || 20;
  const ratio = amount / big;
  const tier = [1, 5, 20, 50, 200].filter((step) => ratio >= step).length;
  const count = 1 + (ratio >= 3) + (ratio >= 12);
  const discs = [];
  for (let i = 0; i < count; i++) {
    discs.push(h("i", { class: "chip", style: `--c:${CHIP_COLORS[Math.max(0, tier - (count - 1 - i))]};--i:${i}` }));
  }
  return h("span", { class: `chip-stack ${extra}` }, discs);
}

// ---------- Distribution animée ----------

const cardKey = (hand, owner, index) => `${hand}:${owner}:${index}`;

function plan(map, key, at) {
  map.set(key, at);
  settleUntil = Math.max(settleUntil, at + (map === flips ? FLIP_TIME : DEAL_TIME));
  if (map === deals) sounds.card((at - Date.now()) / 1000);
}

// Prévoit l'heure d'arrivée de chaque nouvelle carte, à la suite des autres.
function scheduleDeals(table) {
  const now = Date.now();
  if (dealHand !== table.hand_no) {
    deals.clear();
    flips.clear();
    faceUp.clear();
    dealHand = table.hand_no;
    dealCursor = 0;
    revealDone = 0;
  }
  const instant = freshView || reducedMotion;
  freshView = false;
  const queue = (keys, gap) => {
    let at = Math.max(now, dealCursor);
    for (const key of keys) {
      if (deals.has(key)) continue;
      if (instant) { deals.set(key, 0); continue; }
      plan(deals, key, at);
      dealCursor = at += gap;
    }
  };

  // Comme un vrai donneur : une carte à chacun en partant de la gauche du bouton, deux fois.
  const order = table.players
    .filter((p) => p.in_hand)
    .sort((a, b) => ((a.seat - table.button + 8) % 9) - ((b.seat - table.button + 8) % 9));
  // Une carte connue dès la donne (la sienne, ou une carte front en Blind Bluff) arrive face visible.
  for (const p of order) {
    (p.cards || []).forEach((value, i) => {
      const key = cardKey(table.hand_no, p.pid, i);
      if (value && !deals.has(key)) faceUp.add(key);
    });
  }
  const count = (p) => p.cards?.length || holeCards(table);
  const rounds = [...Array(Math.max(2, ...order.map(count))).keys()];
  queue(rounds.flatMap((i) => order.filter((p) => i < count(p)).map((p) => cardKey(table.hand_no, p.pid, i))), DEAL_GAP);

  // À l'abattage, les cartes des adversaires se retournent. Après un tapis,
  // elles se retournent avant le reste du tableau, puis il sort lentement.
  const boardKeys = table.board.map((_, i) => cardKey(table.hand_no, "board", i));
  const runoutFrom = table.phase === "showdown" ? table.result.runout_from : null;
  const reveal = () => {
    const revealAt = Math.max(now, dealCursor);
    let revealed = false;
    for (const p of table.players) {
      if (!p.cards) continue;
      p.cards.forEach((value, i) => {
        const key = cardKey(table.hand_no, p.pid, i);
        if (!value || faceUp.has(key) || flips.has(key)) return;
        faceUp.add(key);
        if (instant) return flips.set(key, 0);
        plan(flips, key, revealAt);
        revealed = true;
      });
    }
    if (revealed) {
      revealDone = revealAt + FLIP_TIME;
      dealCursor = revealDone + RUNOUT_PAUSE;
    }
  };
  if (runoutFrom !== null && runoutFrom !== undefined) {
    queue(boardKeys.slice(0, runoutFrom), BOARD_GAP);
    reveal();
    queue(boardKeys.slice(runoutFrom), RUNOUT_GAP);
  } else {
    queue(boardKeys, BOARD_GAP);
    reveal();
  }

  settling = now < settleUntil;
  clearTimeout(settleTimer);
  if (settling) settleTimer = setTimeout(() => state?.state === "playing" && render(), settleUntil - now + 30);
}

function animate(element, frames, at, duration, now) {
  const animation = element.animate(frames, {
    duration,
    delay: Math.max(0, at - now),
    fill: "backwards",
    easing: "cubic-bezier(.2, .7, .3, 1)",
  });
  if (at < now) animation.currentTime = now - at; // reprend là où on en était
}

// Joue les animations après l'affichage, quand les positions sont connues.
function playDeals(items) {
  if (reducedMotion) return;
  const deck = document.querySelector(".deck")?.getBoundingClientRect();
  const now = Date.now();
  for (const { element, key } of items) {
    const at = deals.get(key) ?? 0;
    const flip = flips.get(key);
    const face = !element.classList.contains("down");
    if (deck && now - at < DEAL_TIME) {
      const box = element.getBoundingClientRect();
      const dx = deck.left + deck.width / 2 - (box.left + box.width / 2);
      const dy = deck.top + deck.height / 2 - (box.top + box.height / 2);
      const start = `translate(${dx}px, ${dy}px) scale(${deck.width / box.width}) rotate(-25deg)`;
      const turn = face ? " rotateY(180deg)" : "";
      animate(element, [
        { transform: start + turn, visibility: "hidden" },
        { visibility: "visible", offset: 0.01 },
        ...(face ? [{ transform: "translate(0, 0) scale(1) rotate(0deg) rotateY(180deg)", offset: 0.6 }] : []),
        { transform: "none", visibility: "visible" },
      ], at, DEAL_TIME, now);
    } else if (flip !== undefined && now - flip < FLIP_TIME) {
      animate(element, [{ transform: "rotateY(180deg)" }, { transform: "none" }], flip, FLIP_TIME, now);
    }
  }
}

// ---------- Jetons qui bougent ----------

let lastRender = null; // la main, la rue et les mises du dernier affichage
let paidHand = null; // main dont les gains ont déjà été envoyés aux gagnants

function centerOf(element) {
  if (!element) return null;
  const box = element.getBoundingClientRect();
  return { x: box.left + box.width / 2, y: box.top + box.height / 2 };
}

function captureBets() {
  const spots = new Map();
  for (const bet of document.querySelectorAll(".bet[data-pid]")) {
    spots.set(bet.dataset.pid, { ...centerOf(bet.querySelector(".chip-stack")), amount: Number(bet.dataset.amount) });
  }
  return spots;
}

// Une pile de jetons qui vole d'un point à un autre, puis disparaît.
function fly(amount, from, to, delay = 0) {
  if (!from || !to) return;
  const ghost = chipStack(amount, "flying");
  ghost.style.left = `${from.x}px`;
  ghost.style.top = `${from.y}px`;
  document.body.append(ghost);
  const animation = ghost.animate([
    { transform: "translate(-50%, -50%)" },
    { transform: `translate(calc(-50% + ${to.x - from.x}px), calc(-50% + ${to.y - from.y}px))` },
  ], { duration: 450, delay, easing: "cubic-bezier(.3, .6, .3, 1)", fill: "both" });
  animation.onfinish = animation.oncancel = () => ghost.remove();
}

function floatGain(amount, at, delay) {
  if (!at) return;
  const label = h("div", { class: "gain" }, `+${chips(amount)}`);
  label.style.left = `${at.x}px`;
  label.style.top = `${at.y - 28}px`;
  document.body.append(label);
  const animation = label.animate([
    { transform: "translate(-50%, 6px)", opacity: 0 },
    { transform: "translate(-50%, -4px)", opacity: 1, offset: 0.2 },
    { transform: "translate(-50%, -30px)", opacity: 0 },
  ], { duration: 1800, delay, easing: "ease-out", fill: "both" });
  animation.onfinish = animation.oncancel = () => label.remove();
}

function moveChips(before, table, instant) {
  const previous = lastRender;
  lastRender = {
    hand: table.hand_no,
    street: table.board.length,
    phase: table.phase,
    bets: new Map(table.players.map((p) => [p.pid, p.bet])),
  };
  if (instant || reducedMotion || !previous || previous.hand !== table.hand_no) return;
  const newStreet = previous.street !== table.board.length || (previous.phase !== table.phase && table.phase === "showdown");
  if (newStreet) {
    // Fin du tour de mise : les mises rejoignent le pot.
    const pot = centerOf(document.querySelector(".pot .chip-stack"));
    for (const spot of before.values()) fly(spot.amount, spot, pot);
    return;
  }
  // Nouvelle mise : les jetons partent du joueur.
  for (const bet of document.querySelectorAll(".bet[data-pid]")) {
    if ((previous.bets.get(bet.dataset.pid) ?? 0) >= Number(bet.dataset.amount)) continue;
    const from = centerOf(document.querySelector(`[data-player="${bet.dataset.pid}"] .avatar`));
    const to = centerOf(bet);
    if (!from || !to) continue;
    bet.animate([
      { transform: `translate(calc(-50% + ${from.x - to.x}px), calc(-50% + ${from.y - to.y}px))`, opacity: 0.2 },
      { transform: "translate(-50%, -50%)", opacity: 1 },
    ], { duration: 340, easing: "cubic-bezier(.3, .6, .3, 1)" });
  }
}

// À l'abattage, une fois les cartes posées, le pot part vers les gagnants.
function payWinners(table, instant) {
  if (!showResult() || paidHand === table.hand_no) return;
  paidHand = table.hand_no;
  if (instant || reducedMotion) return;
  const pot = centerOf(document.querySelector(".pot .chip-stack"));
  table.result.winners.forEach((winner, index) => {
    const to = centerOf(document.querySelector(`[data-player="${winner.pid}"] .avatar`));
    fly(winner.amount, pot, to, index * 160);
    floatGain(winner.amount, to, index * 160 + 350);
  });
  if (table.result.winners.some((w) => w.pid === state.me || (w.team && w.team === state.team))) sounds.win();
  else sounds.chips(0.1);
  // Plus le pot est gros, plus la fête est grande.
  const big = table.blinds[1] || 1;
  const top = Math.max(...table.result.winners.map((w) => w.amount));
  const strength = BIG_POTS.filter((step) => top >= step * big).length;
  const winner = table.result.winners.find((w) => w.amount === top);
  if (strength) setTimeout(() => celebratePot(winner.pid, strength), 450);
}

const BIG_POTS = [30, 60, 120]; // en grosses blinds : pluie de jetons, puis plus dense, puis « Pot géant »

// Des jetons jaillissent de l'avatar du gagnant et retombent autour de lui.
function celebratePot(pid, strength) {
  const at = centerOf(document.querySelector(`[data-player="${pid}"] .avatar`));
  if (!at) return;
  sounds.shower(strength);
  const count = [0, 12, 22, 36][strength];
  for (let i = 0; i < count; i++) {
    const piece = h("span", { class: "spark-chip", "aria-hidden": "true", style: `--c:${CHIP_COLORS[i % CHIP_COLORS.length]}` });
    piece.style.left = `${at.x}px`;
    piece.style.top = `${at.y}px`;
    document.body.append(piece);
    const dx = (Math.random() - 0.5) * (120 + strength * 70);
    const rise = 60 + Math.random() * (50 + strength * 40);
    const fall = 40 + Math.random() * 80;
    const spin = (Math.random() - 0.5) * 1080;
    const animation = piece.animate([
      { transform: "translate(-50%, -50%) scale(.5)", opacity: 0 },
      { transform: `translate(calc(-50% + ${dx * 0.5}px), calc(-50% - ${rise}px)) rotateX(${spin / 2}deg) scale(1)`, opacity: 1, offset: 0.4 },
      { transform: `translate(calc(-50% + ${dx}px), calc(-50% + ${fall}px)) rotateX(${spin}deg) scale(.9)`, opacity: 0 },
    ], { duration: 1300 + Math.random() * 500, delay: Math.random() * 260 * strength, easing: "cubic-bezier(.25, .6, .45, 1)", fill: "both" });
    animation.onfinish = animation.oncancel = () => piece.remove();
  }
  if (strength >= 3) {
    const banner = h("div", { class: "pot-banner", role: "status" }, "Pot géant !");
    document.querySelector(".felt")?.append(banner);
    setTimeout(() => banner.remove(), 2600);
  }
  const box = document.querySelector(`[data-player="${pid}"] .avatar`);
  box?.animate([{ transform: "scale(1)" }, { transform: `scale(${1 + strength * 0.08})` }, { transform: "scale(1)" }],
    { duration: 600, easing: "ease-out" });
}

// ---------- Réactions ----------

const bubbles = new Map(); // pid -> { emote ou text, at } : la dernière réaction ou le dernier conseil
let emoteMenu = false;
let emoteReadyAt = 0;

// La bulle d'un joueur. Recréée à chaque affichage, elle reprend son animation où elle en était.
function bubble(pid) {
  const shown = bubbles.get(pid);
  if (!shown) return null;
  const age = Date.now() - shown.at;
  if (age >= (shown.text ? ADVICE_TIME : EMOTE_TIME)) {
    bubbles.delete(pid);
    return null;
  }
  if (shown.text) return h("span", { class: "bubble text", style: `animation-delay:-${age}ms` }, shown.text);
  const [glyph, label] = emoteOf(shown.emote);
  return h("span", { class: `bubble${SPECIAL_EMOTES[shown.emote] ? " special" : ""}`, role: "img", "aria-label": label, style: `animation-delay:-${age}ms` }, glyph);
}

// ---------- Conseils entre alliés (2 contre 2) ----------

let advice = null; // le dernier conseil reçu : { pid, name, text, turn }
let adviceSent = null; // le tour pour lequel ton conseil est parti

function adviceText({ advice: kind, amount }) {
  return kind === "raise" && amount ? `${ADVICE.raise} à ${chips(amount)}` : ADVICE[kind] ?? kind;
}

// Le conseil de l'allié, au-dessus des boutons de celui qui décide.
function allyTip() {
  if (!advice || advice.turn !== state.turn_id || advice.pid === state.me) return null;
  return h("p", { class: "ally-tip" }, `Conseil ${ofName(advice.name)} : `, h("b", {}, advice.text));
}

function showAdvice(data) {
  if (!state || !ADVICE[data.advice]) return;
  const name = state.table.players.find((p) => p.pid === data.pid)?.name ?? "ton allié";
  advice = { pid: data.pid, name, text: adviceText(data), turn: data.turn_id };
  bubbles.set(data.pid, { text: advice.text, at: Date.now() });
  sounds.emote();
  // Sans tout réafficher : un clic en cours ne doit pas se perdre.
  const avatarBox = document.querySelector(`[data-player="${data.pid}"] .avatar`);
  if (avatarBox) {
    avatarBox.querySelector(".bubble")?.remove();
    avatarBox.append(bubble(data.pid));
  }
  const panel = document.querySelector(".controls");
  const tip = allyTip();
  if (panel && tip && state.table.turn === state.me) {
    panel.querySelector(".ally-tip")?.remove();
    panel.prepend(tip);
  }
}

function sendAdvice(kind) {
  adviceSent = state.turn_id;
  send({ type: "advice", advice: kind });
  render();
}

// L'allié qui ne décide pas : il regarde et conseille.
function advicePanel(turnPlayer) {
  const sent = adviceSent === state.turn_id;
  return [
    h("p", { class: "wait small muted" }, sent
      ? `Conseil envoyé à ${turnPlayer.name}.`
      : `${turnPlayer.name} décide pour votre équipe. Ton conseil :`),
    h("div", { class: "pre" }, state.table.advice.map((kind) =>
      h("button", { disabled: sent, onclick: () => sendAdvice(kind) }, ADVICE[kind]))),
  ];
}

function showEmote({ pid, emote }) {
  if (!emoteOf(emote) || !state) return;
  if (pid !== state.me && !prefs.emotes) return;
  bubbles.set(pid, { emote, at: Date.now() });
  sounds.emote();
  if (SPECIAL_EMOTES[emote]) burst(pid, emote);
  // Sans tout réafficher : un clic en cours ne doit pas se perdre.
  const avatarBox = document.querySelector(`[data-player="${pid}"] .avatar`);
  if (avatarBox) {
    avatarBox.querySelector(".bubble")?.remove();
    avatarBox.append(bubble(pid));
  }
}

// La réplique d'un adversaire de l'entraîneur, dans sa bulle.
function showSay({ pid, text }) {
  if (!state || typeof text !== "string") return;
  bubbles.set(pid, { text, at: Date.now() });
  const avatarBox = document.querySelector(`[data-player="${pid}"] .avatar`);
  if (avatarBox) {
    avatarBox.querySelector(".bubble")?.remove();
    avatarBox.append(bubble(pid));
  }
}

// Une réaction spéciale : des copies jaillissent de l'avatar et traversent la table.
function burst(pid, emote) {
  if (reducedMotion) return;
  const from = centerOf(document.querySelector(`[data-player="${pid}"] .avatar`));
  if (!from) return;
  const [glyph] = SPECIAL_EMOTES[emote];
  const count = 9;
  for (let i = 0; i < count; i++) {
    const piece = h("span", { class: "burst", "aria-hidden": "true" }, glyph);
    piece.style.left = `${from.x}px`;
    piece.style.top = `${from.y}px`;
    document.body.append(piece);
    let frames;
    const spread = 90 + Math.random() * 90;
    if (emote === "rocket") {
      // Les fusées décollent vers le haut, en éventail.
      const dx = (i - (count - 1) / 2) * 22;
      frames = [{ transform: "translate(-50%, -50%) scale(.4)", opacity: 0 },
        { transform: `translate(calc(-50% + ${dx * 0.3}px), -50%) scale(1)`, opacity: 1, offset: 0.15 },
        { transform: `translate(calc(-50% + ${dx}px), calc(-50% - ${spread * 2}px)) scale(.8)`, opacity: 0 }];
    } else if (emote === "storm") {
      // La tempête tourne autour de l'avatar avant de s'éloigner.
      const start = (i / count) * 360;
      frames = [0, 0.25, 0.5, 0.75, 1].map((t) => {
        const angle = ((start + t * 540) * Math.PI) / 180;
        const radius = 20 + t * spread;
        return { transform: `translate(calc(-50% + ${Math.cos(angle) * radius}px), calc(-50% + ${Math.sin(angle) * radius}px)) rotate(${t * 720}deg)`, opacity: t < 0.8 ? 1 : 0, offset: t };
      });
    } else {
      const angle = (i / count) * Math.PI * 2 + Math.random() * 0.4;
      const dx = Math.cos(angle) * spread;
      const dy = Math.sin(angle) * spread;
      frames = [{ transform: "translate(-50%, -50%) scale(.3)", opacity: 0 },
        { transform: `translate(calc(-50% + ${dx * 0.35}px), calc(-50% + ${dy * 0.35}px)) scale(1.15)`, opacity: 1, offset: 0.2 },
        { transform: `translate(calc(-50% + ${dx}px), calc(-50% + ${dy + 30}px)) scale(.7) rotate(${(Math.random() - 0.5) * 90}deg)`, opacity: 0 }];
    }
    const animation = piece.animate(frames, { duration: 1500 + Math.random() * 400, delay: i * 40, easing: "cubic-bezier(.2, .7, .3, 1)", fill: "both" });
    animation.onfinish = animation.oncancel = () => piece.remove();
  }
}

function sendEmote(emote) {
  emoteMenu = false;
  emoteReadyAt = Date.now() + EMOTE_GAP;
  send({ type: "emote", emote });
  document.querySelector(".emote-menu")?.remove();
  const toggle = document.querySelector(".emote-toggle");
  if (toggle) toggle.disabled = true;
  setTimeout(() => {
    const current = document.querySelector(".emote-toggle");
    if (current) current.disabled = false;
  }, EMOTE_GAP);
}

function emotePicker() {
  return h("div", { class: "emotes" },
    emoteMenu && h("div", { class: "emote-menu", role: "menu", "aria-label": "Réactions" },
      Object.entries(EMOTES).map(([key, [glyph, label]]) =>
        h("button", { role: "menuitem", "aria-label": label, title: label, onclick: () => sendEmote(key) }, glyph)),
      (state.special_emotes || []).map((key) => {
        const [glyph, label] = SPECIAL_EMOTES[key];
        return h("button", { role: "menuitem", class: "special", "aria-label": label, title: label, onclick: () => sendEmote(key) }, glyph);
      })),
    h("button", {
      class: "emote-toggle",
      "aria-label": "Envoyer une réaction",
      "aria-expanded": String(emoteMenu),
      disabled: Date.now() < emoteReadyAt,
      onclick: () => { emoteMenu = !emoteMenu; render(); },
    }, "🙂"));
}

// Toucher ailleurs ferme le choix des réactions, sans tout réafficher.
document.addEventListener("pointerdown", (event) => {
  if (emoteMenu && !event.target.closest(".emotes")) {
    emoteMenu = false;
    document.querySelector(".emote-menu")?.remove();
    document.querySelector(".emote-toggle")?.setAttribute("aria-expanded", "false");
  }
});

// ---------- Chances pendant un tapis ----------

// « 62 % » ; sous 1 % ou au-dessus de 99 %, une main n'est ni morte ni gagnée d'avance.
function oddsText(value) {
  if (value > 0 && value < 1) return "< 1 %";
  if (value > 99 && value < 100) return "> 99 %";
  return `${Math.round(value)} %`;
}

// Les chances de chaque main pour les cartes du tableau déjà posées, une fois les mains retournées.
function oddsLine() {
  const { table } = state;
  const lines = table.phase === "showdown" && settling ? table.result.odds : null;
  const now = Date.now();
  if (!lines || now < revealDone) return null;
  const landed = table.board.filter((_, i) => (deals.get(cardKey(table.hand_no, "board", i)) ?? 0) + DEAL_TIME <= now).length;
  return lines[landed] ?? null;
}

// Sous chaque main montrée, le pourcentage remplace « All-in » et change à chaque carte.
function tickOdds() {
  const line = oddsLine();
  if (!line) return;
  const top = Math.max(...Object.values(line));
  for (const tag of document.querySelectorAll("[data-odds]")) {
    const value = line[tag.dataset.odds];
    if (value === undefined) continue;
    let pill = tag.querySelector(".chance");
    if (!pill) {
      pill = h("span", { class: "chance" });
      tag.replaceChildren(pill);
    }
    const text = oddsText(value);
    pill.className = ["chance", value === top && "lead", value === 0 && "dead"].filter(Boolean).join(" ");
    pill.style.setProperty("--p", `${value}%`);
    pill.title = `${text} de chances de gagner`;
    if (pill.textContent !== text) {
      if (pill.textContent && !reducedMotion) pill.animate([{ transform: "scale(1.25)" }, { transform: "none" }], { duration: 300, easing: "ease-out" });
      pill.textContent = text;
    }
  }
}

// Une mise à jour à la fin du retournement, puis à chaque carte qui se pose.
function scheduleOdds(table) {
  oddsTimers.forEach(clearTimeout);
  oddsTimers = [];
  if (table.phase !== "showdown" || !table.result.odds || !settling) return;
  const now = Date.now();
  const landings = table.board.map((_, i) => (deals.get(cardKey(table.hand_no, "board", i)) ?? 0) + DEAL_TIME);
  for (const at of new Set([revealDone, ...landings])) {
    if (at > now) oddsTimers.push(setTimeout(() => state?.state === "playing" && tickOdds(), at - now + 15));
  }
}

const oddsTag = (player) => {
  const odds = state.table.phase === "showdown" && settling ? state.table.result.odds : null;
  return odds?.some((line) => line && player.pid in line) ? { "data-odds": player.pid } : {};
};

// Après un tapis : gagner avec peu de chances au départ, ça se remarque.
function comebackNote(result) {
  const start = result.odds?.[result.runout_from];
  const end = result.odds?.[5];
  if (!start || !end) return null;
  const pid = Object.keys(end).find((key) => end[key] === 100);
  if (!pid || start[pid] > 25) return null;
  const player = state.table.players.find((p) => p.pid === pid);
  if (!player) return null;
  return h("span", { class: "comeback" },
    `Retournement : ${player.team_name || player.name} n'avait que ${oddsText(start[pid])} au moment du tapis`);
}

// ---------- Table ----------

const showResult = () => state.table.phase === "showdown" && !settling;

function topBar() {
  const { table, level } = state;
  const tour = state.tournament;
  const notes = [
    tour && `table ${tour.table}`,
    state.alive && `${state.alive} en course`,
    state.ending && "dernière main",
  ].filter(Boolean);
  const title = level
    ? [h("strong", {}, `Niveau ${level.number} · ${chips(level.blinds[0])}/${chips(level.blinds[1])}`,
        level.ante ? h("span", { class: "ante" }, ` · ante ${chips(level.ante)}`) : null),
      h("span", { class: "small muted" }, h("span", { class: "level-clock" }), notes.map((note) => ` · ${note}`))]
    : [h("strong", {}, `Table ${state.code}`),
      h("span", { class: "small muted" }, `Blinds ${chips(table.blinds[0])}/${chips(table.blinds[1])}`, notes.map((note) => ` · ${note}`))];
  return h("header", { class: "bar" },
    h("button", { class: "icon", "aria-label": "Menu", onclick: showMenu }, icon("menu")),
    h("div", { class: "title" }, title),
    h("button", { class: "icon", "aria-label": "Historique des mains", onclick: showHistory }, icon("history")));
}

function tickClocks() {
  const clock = document.querySelector(".level-clock");
  const level = state?.level;
  if (!clock || !level) return;
  if (!level.next) clock.textContent = "Dernier niveau";
  else if (!level.running) clock.textContent = "Blinds en pause";
  else {
    const seconds = Math.max(0, Math.round((levelDeadline - Date.now()) / 1000));
    clock.textContent = `Niveau ${level.number + 1} dans ${Math.floor(seconds / 60)}:${String(seconds % 60).padStart(2, "0")}`;
  }
}

setInterval(() => {
  tickClocks();
  // Les 5 dernières secondes de ton tour font un petit bruit.
  if (state?.state === "playing" && state.table.turn === state.me && state.table.actions.fold) {
    const left = (turnDeadline - Date.now()) / 1000;
    if (left > 0.3 && left <= 5.5) sounds.tick();
  }
}, 1000);

function stackText(player) {
  let stack = player.stack;
  if (state.table.phase === "showdown" && settling) {
    // Le gain n'apparaît qu'une fois toutes les cartes posées.
    stack -= state.table.result.winners.find((w) => won(player, w))?.amount ?? 0;
  }
  if (player.all_in || (settling && stack === 0 && player.in_hand && !player.folded)) return "All-in";
  return chips(stack);
}

function playerTag(player) {
  if (showResult() && state.table.result.hands[player.pid]) return state.table.result.hands[player.pid];
  if (!player.online) return "Déconnecté";
  if (player.away) return "Absent";
  if (player.place) return `Éliminé · ${ordinal(player.place)}`;
  if (!player.in_hand) return player.stack ? "Prochaine main" : "Sans jetons";
  if (state.table.turn === player.pid && state.banking) return "Réserve de temps";
  // 2 contre 2 : on voit qui décide pour chaque équipe, et qui conseille.
  if (player.team && !player.folded) return player.lead ? player.last || "Décide" : "Conseille";
  return player.last;
}

function tagClass(player) {
  if (showResult()) {
    if (state.table.result.winners.some((w) => won(player, w))) return "win";
    if (state.table.result.hands[player.pid]) return "shown";
  }
  if (!player.online || player.away) return "warn";
  if (player.all_in || player.last === "All-in") return "hot";
  if (["Bet", "Raise"].includes(player.last)) return "accent";
  return "";
}

function seatClass(player) {
  const winner = showResult() && state.table.result.winners.some((w) => won(player, w));
  return [
    state.table.turn === player.pid && "turn",
    winner && "winner",
    (player.folded || !player.in_hand) && "out",
    player.team,
    player.team && player.team === state.team && player.pid !== state.me && "ally",
  ].filter(Boolean).join(" ");
}

function betSpot([x, y]) {
  if (y < 20) return [x, y + 15]; // en haut : sous le joueur
  if (y > 80) return [x, y - 16]; // en bas : au-dessus du joueur
  return [x < 50 ? x + 17 : x - 17, y]; // sur les côtés : vers le centre
}

function betView(player, [x, y]) {
  if (!player.bet) return null;
  return h("div", { class: "bet", style: `left:${x}%;top:${y}%`, "data-pid": player.pid, "data-amount": player.bet },
    chipStack(player.bet), h("span", { class: "amount" }, chips(player.bet)));
}

function seat(player, spot, dealt) {
  if (!spot) return null;
  const [x, y] = spot;
  const side = y < 20 ? "top" : y > 80 ? "bottom" : x < 50 ? "left" : "right";
  const playing = player.in_hand && !player.folded;
  const cards = playing ? (player.cards || Array(holeCards(state.table)).fill(null)).map((c, i) => dealt(c, player.pid, i)) : [];
  return [
    h("div", { class: `seat side-${side} ${seatClass(player)}`, style: `left:${x}%;top:${y}%`, "data-player": player.pid,
      onclick: () => showPlayer(player) },
      h("div", { class: `cards${player.cards ? " shown" : ""}` }, cards),
      h("div", { class: "sitter" }, avatar(player, [state.table.turn === player.pid && ring(), bubble(player.pid)])),
      h("div", { class: "plate" },
        hands(player),
        h("div", { class: "name" }, player.name),
        h("div", { class: "stack-size" }, stackText(player))),
      h("div", { class: `tag ${tagClass(player)}`, ...oddsTag(player) }, playerTag(player)),
      player.seat === state.table.button && h("div", { class: "dealer", title: "Bouton" }, "D")),
    betView(player, betSpot(spot)),
  ];
}

function mySeat(me, dealt) {
  const { table } = state;
  const cards = me.cards && me.in_hand ? me.cards.map((c, i) => dealt(c, me.pid, i)) : [];
  // La carte front (la 2e en Blind Bluff, la seule au poker indien) : les autres la voient, pas toi.
  const front = { blind_bluff: 1, indian: 0 }[table.variant];
  if (front !== undefined && cards[front]?.classList.contains("down")) {
    cards[front].classList.add("mine-front");
    cards[front].setAttribute("aria-label", "Ta carte front : les autres la voient, pas toi");
  }
  const live = me.in_hand && !me.folded;
  const hand = live && table.my_hand && !showResult() && !settling ? table.my_hand : playerTag(me);
  return h("section", { class: `me ${seatClass(me)}`, "aria-label": "Ton jeu", "data-player": me.pid },
    h("div", { class: "cards" }, cards),
    h("div", { class: "plate" },
      avatar(me, [table.turn === me.pid && ring(), bubble(me.pid)]),
      h("div", { class: "who" }, h("div", { class: "name" }, me.name), h("div", { class: "stack-size" }, stackText(me))),
      me.seat === table.button && h("div", { class: "dealer", title: "Tu as le bouton" }, "D")),
    h("div", { class: `tag ${live ? "" : tagClass(me)}`, ...oddsTag(me) }, hand));
}

function potView() {
  const { table } = state;
  const amount = table.phase === "showdown" ? table.result.pot : table.pot;
  if (!amount) return h("div", { class: "pot empty" });
  return h("div", { class: "pot" }, chipStack(amount), h("span", {}, `Pot ${chips(amount)}`));
}

function centerMessage() {
  const { phase, result } = state.table;
  if (settling) return null;
  // Le gagnant de la dernière main reste affiché, même si la partie se met en pause ensuite.
  if (phase !== "showdown") return state.paused ? h("p", { class: "message" }, "Pause : il faut 2 joueurs présents avec des jetons.") : null;
  return h("p", { class: "message" }, result.winners.map((w, index) =>
    [index > 0 && h("br"), h("b", {}, w.name), ` ${many(w.name) ? "gagnent" : "gagne"} ${chips(w.amount)}`, w.hand && ` · ${w.hand.toLowerCase()}`]),
    comebackNote(result));
}

// À l'abattage, les 5 cartes gagnantes ressortent et les autres s'effacent.
function bestCards() {
  if (!showResult()) return null;
  const { result } = state.table;
  if (!result.showdown) return null;
  return new Set(result.winners.flatMap((w) => result.best?.[w.pid] ?? []));
}

// Blind Bluff : pas de cartes communes, la règle se rappelle à leur place pendant les premières mains.
const BLUFF_HINT_HANDS = 3;
let bluffHintLast = null; // la dernière main de la visite où le rappel s'affiche

const RULE_HINTS = {
  blind_bluff: "Ta carte de gauche, toi seul la vois. Celle de droite, tout le monde la voit sauf toi.",
  indian: "Ta carte, tout le monde la voit sauf toi. Regarde celles des autres : la plus haute gagne.",
};

function bluffHint(table) {
  if (!RULE_HINTS[table.variant] || state.spectator || table.phase !== "preflop") return null;
  bluffHintLast ??= table.hand_no + BLUFF_HINT_HANDS - 1;
  if (table.hand_no > bluffHintLast) return null;
  return h("p", { class: "rule-hint" }, RULE_HINTS[table.variant]);
}

function showGame() {
  const { table } = state;
  const me = state.spectator ? null : table.players.find((p) => p.pid === state.me);
  let others;
  let bottom = null;
  if (me) {
    others = [...table.players.filter((p) => p.seat > me.seat), ...table.players.filter((p) => p.seat < me.seat)];
  } else {
    // Un spectateur voit tout le monde : le premier joueur prend la place du bas.
    [bottom, ...others] = [...table.players].sort((a, b) => a.seat - b.seat);
  }
  const places = SEATS[others.length] || [];
  const instant = freshView || reducedMotion;
  const before = captureBets();

  scheduleDeals(table);
  scheduleOdds(table);
  const best = bestCards();
  const moving = [];
  const dealt = (value, owner, index) => {
    let extra = "";
    if (best && value) extra = best.has(value) ? "best" : owner === "board" ? "dim" : "";
    const element = card(value, extra);
    moving.push({ element, key: cardKey(table.hand_no, owner, index) });
    return element;
  };
  const board = table.board.map((c, i) => dealt(c, "board", i));

  const focused = document.activeElement?.id;
  app.replaceChildren(h("div", { class: "game" },
    topBar(),
    h("section", { class: "arena", "aria-label": "Table" },
      h("div", { class: "rail" }, h("div", { class: "felt", style: loopDelay() }, h("span", { class: "brand" }, "Poker entre amis"))),
      state.spectators > 0 && h("span", { class: "watchers", role: "img", "aria-label": plural(state.spectators, "spectateur") }, icon("eye", 16), state.spectators),
      h("div", { class: "center" },
        h("div", { class: "deck", "aria-hidden": "true" }),
        potView(),
        h("div", { class: "board cards" }, board.length ? board : bluffHint(table)),
        centerMessage()),
      others.map((p, index) => seat(p, places[index], dealt)),
      bottom && seat(bottom, BOTTOM_SEAT, dealt),
      me && betView(me, MY_BET),
      me && mySeat(me, dealt),
      me && emotePicker()),
    h("section", { class: "controls", "aria-label": "Actions" }, me ? controls(me) : watchControls())));
  playDeals(moving);
  moveChips(before, table, instant);
  payWinners(table, instant);
  if (focused) document.getElementById(focused)?.focus();
  fillHistory();
  tickClocks();
  tickOdds();
}

// ---------- Actions ----------

let preAction = null; // { kind, street, amount } : l'action choisie à l'avance
let autoTurn = null; // le tour où une pré-action a déjà été envoyée

const streetKey = () => `${state.table.hand_no}:${state.table.board.length}`;

function act(action, amount = 0) {
  document.querySelectorAll(".controls button, .controls input").forEach((b) => (b.disabled = true));
  send({ type: "action", action, amount, turn_id: state.turn_id });
}

// L'action préparée devient une vraie action, si elle a encore un sens.
function resolvePreAction(legal) {
  const pre = preAction;
  preAction = null;
  if (!pre || pre.street !== streetKey()) return null;
  if (pre.kind === "check_fold") return legal.check ? "check" : "fold";
  if (pre.kind === "check") return legal.check ? "check" : null;
  if (pre.kind === "fold") return "fold";
  if (pre.kind === "call") return legal.call === pre.amount ? "call" : null;
  if (pre.kind === "call_any") return legal.check ? "check" : "call";
  return null;
}

function controls(me) {
  const { table } = state;
  const legal = table.actions;
  const turnPlayer = table.players.find((p) => p.pid === table.turn);

  if (settling && table.phase === "showdown") {
    return h("p", { class: "wait muted" }, "Les cartes sortent…");
  }
  if (me.away) {
    return [h("p", { class: "wait muted" }, "Tu es noté absent : tes mains sont couchées."),
      h("button", { class: "main", onclick: () => send({ type: "back" }) }, "Je suis là")];
  }
  if (!legal.fold) {
    if (me.place) {
      return h("p", { class: "wait muted" }, state.tournament
        ? `Tu termines ${ordinal(me.place)} sur ${state.tournament.entrants}. Le tournoi continue sans toi.`
        : `Tu termines ${ordinal(me.place)}. La partie continue sans toi.`);
    }
    if (me.stack === 0 && !(table.turn && me.in_hand) && state.settings.mode !== "sng") {
      return [h("p", { class: "wait muted" }, "Tu n'as plus de jetons."),
        h("button", { class: "main", onclick: () => send({ type: "recharge" }) }, `Reprendre ${number(state.fresh_stack)} jetons gratuits`)];
    }
    if (table.advice?.length && turnPlayer) return advicePanel(turnPlayer);
    const deciding = !me.team || me.lead; // en 2 contre 2, seul celui qui décide prépare son action
    if (turnPlayer && me.in_hand && !me.folded && me.stack > 0 && deciding) return preActions(me, turnPlayer);
    let text = "La prochaine main arrive.";
    if (turnPlayer) text = `${turnPlayer.name} réfléchit.`;
    if (turnPlayer && !deciding && me.in_hand && !me.folded) {
      const lead = table.players.find((p) => p.team === me.team && p.lead);
      if (lead) text += ` ${lead.name} décide pour votre équipe cette main.`;
    }
    else if (state.paused) {
      text = state.tournament ? "Ta table attend un joueur d'une autre table." : "La partie reprendra dès qu'un autre joueur revient.";
    }
    return h("p", { class: "wait muted" }, text);
  }

  // C'est ton tour : une action préparée part toute seule.
  if (autoTurn === state.turn_id) return h("p", { class: "wait muted" }, "Action envoyée…");
  const automatic = resolvePreAction(legal);
  if (automatic) {
    const turnId = state.turn_id;
    autoTurn = turnId;
    setTimeout(() => send({ type: "action", action: automatic, amount: 0, turn_id: turnId }), 0);
    return h("p", { class: "wait muted" }, "Action envoyée…");
  }
  return actionPanel(me, legal);
}

// Un spectateur peut seulement s'asseoir, si une place est libre, ou partir.
function watchControls() {
  const tour = state.tournament;
  if (tour) {
    const text = tour.place
      ? `Tu termines ${ordinal(tour.place)} sur ${tour.entrants}. Tu regardes la suite.`
      : `Tu regardes la table ${tour.table} du tournoi.`;
    return [h("p", { class: "wait muted" }, text),
      h("div", { class: "row" },
        h("button", { onclick: () => { quitting = true; send({ type: "leave" }); goHome(); } }, "Accueil"),
        h("button", { class: "main", onclick: leave }, "Voir le tournoi"))];
  }
  const sng = state.settings.mode === "sng";
  let text = "La table est complète : tu regardes la partie.";
  if (state.can_sit) text = "Une place est libre : assieds-toi pour jouer dès la prochaine main.";
  else if (sng) text = "Le sit and go est lancé : tu regardes jusqu'à la fin.";
  const sit = state.can_sit || !sng;
  return [
    h("p", { class: "wait muted" }, text),
    h("div", { class: sit ? "row" : "" },
      h("button", { class: "danger", style: sit ? "" : "width:100%", onclick: leave }, "Quitter la table"),
      sit && h("button", { class: "main", disabled: !state.can_sit, onclick: () => send({ type: "sit" }) }, "S'asseoir")),
  ];
}

function preActions(me, turnPlayer) {
  const { table } = state;
  const top = Math.max(...table.players.map((p) => p.bet));
  const toCall = Math.min(top - me.bet, me.stack);
  if (preAction && (
    preAction.street !== streetKey()
    || (preAction.kind === "call" && preAction.amount !== toCall)
    || (preAction.kind === "check" && toCall > 0)
  )) preAction = null; // une relance annule ce qui ne tient plus
  const options = toCall > 0
    ? [["fold", "Fold"], ["call", `Call ${chips(toCall)}`], ["call_any", "Call any"]]
    : [["check_fold", "Check / Fold"], ["check", "Check"], ["call_any", "Call any"]];
  const pick = (kind) => () => {
    preAction = preAction?.kind === kind ? null : { kind, street: streetKey(), amount: toCall };
    render();
  };
  return [
    h("p", { class: "wait small muted" }, `${turnPlayer.name} réfléchit. Tu peux préparer ton action :`),
    h("div", { class: "pre" }, options.map(([kind, label]) =>
      h("button", { class: preAction?.kind === kind ? "picked" : "", "aria-pressed": preAction?.kind === kind, onclick: pick(kind) }, label))),
  ];
}

// Les montants proposés, comme sur les sites de poker.
function presets(table, me, legal) {
  const big = table.blinds[1];
  const top = Math.max(...table.players.map((p) => p.bet));
  const pot = table.pot + legal.call; // le pot une fois ta part suivie
  const base = me.bet + legal.call; // ta mise une fois suivi
  if (table.board.length === 0 && top <= big) {
    // Ouverture avant le flop : en grosses blinds.
    return [["2 BB", 2 * big], ["2,5 BB", 2.5 * big], ["3 BB", 3 * big], ["4 BB", 4 * big], ["Pot", base + pot]];
  }
  if (top > 0) {
    // Face à une mise : en multiples de la mise, ou relance de la taille du pot.
    return [["2,5x", 2.5 * top], ["3x", 3 * top], ["4x", 4 * top], ["Pot", base + pot]];
  }
  // Première mise après le flop : une part du pot.
  return [["¼", pot / 4], ["⅓", pot / 3], ["½", pot / 2], ["⅔", (pot * 2) / 3], ["¾", (pot * 3) / 4], ["Pot", pot]];
}

function actionPanel(me, legal) {
  const { table } = state;
  const tip = allyTip();
  const buttons = [
    h("button", { id: "fold", class: "danger", onclick: () => act("fold") }, "Fold"),
    legal.check
      ? h("button", { id: "check", onclick: () => act("check") }, "Check")
      : h("button", { id: "call", onclick: () => act("call") }, legal.call === me.stack ? "All-in" : "Call", h("small", {}, chips(legal.call))),
  ];
  const finish = (parts) => {
    // On ne joue pas avant d'avoir vu ses cartes arriver.
    if (settling) parts.flat(Infinity).forEach((part) => part?.querySelectorAll?.("button, input").forEach((b) => (b.disabled = true)));
    return parts;
  };
  if (!legal.raise) return finish([tip, h("div", { class: "buttons" }, buttons)]);

  const { min, max } = legal.raise;
  if (raise.turn !== state.turn_id) raise = { turn: state.turn_id, amount: min };
  const opening = table.players.every((p) => p.bet === 0);
  const unit = table.blinds[0] || 1; // les montants avancent par petite blind
  const clamp = (value) => (value >= max ? max : Math.max(min, Math.min(max, Math.round(value / unit) * unit)));
  const raiseButton = h("button", { id: "raise", class: "main", onclick: () => act("raise", raise.amount) });
  const slider = h("input", { id: "slider", type: "range", min, max, step: 1, value: raise.amount, "aria-label": "Montant de la mise" });
  const field = h("input", { id: "amount", type: "text", inputMode: "numeric", autocomplete: "off", value: raise.amount, "aria-label": "Montant exact de la mise" });
  const choices = presets(table, me, legal).map(([label, value]) => [label, clamp(value)]);
  if (choices.length < 6) choices.push(["All-in", max]);
  const presetButtons = choices.map(([label, amount]) =>
    h("button", { "data-amount": amount, onclick: () => setAmount(amount) }, label));

  function setAmount(value, typing = false) {
    raise.amount = Math.max(min, Math.min(max, Math.round(value)));
    slider.value = raise.amount;
    if (!typing) field.value = raise.amount;
    const word = raise.amount === max ? "All-in" : opening ? "Bet" : "Raise to";
    raiseButton.replaceChildren(word, h("small", {}, chips(raise.amount)));
    presetButtons.forEach((b) => b.classList.toggle("picked", Number(b.dataset.amount) === raise.amount));
  }
  slider.addEventListener("pointerdown", () => { sliding = state.turn_id; });
  slider.addEventListener("input", () => {
    const value = Number(slider.value);
    // On avance par petite blind, sauf tout au bout du curseur.
    setAmount(value >= max - unit / 2 ? max : clamp(value));
  });
  field.addEventListener("input", () => {
    const value = Number(field.value.replace(/\D/g, ""));
    if (value) setAmount(value, true);
  });
  field.addEventListener("change", () => setAmount(raise.amount));
  const step = (direction) => setAmount(clamp(raise.amount + direction * table.blinds[1]));
  setAmount(raise.amount);
  return finish([
    tip,
    min < max && h("div", { class: "presets" }, presetButtons),
    min < max && h("div", { class: "amount-row" },
      h("button", { class: "step", "aria-label": "Diminuer la mise", onclick: () => step(-1) }, "−"),
      slider,
      h("button", { class: "step", "aria-label": "Augmenter la mise", onclick: () => step(1) }, "+"),
      field),
    h("div", { class: "buttons" }, buttons, raiseButton),
  ]);
}

// ---------- Historique des mains ----------

const STREETS = { preflop: "Preflop", flop: "Flop", turn: "Turn", river: "River" };
const STREET_CARDS = { preflop: [0, 0], flop: [0, 3], turn: [3, 4], river: [4, 5] };
// Le jeu en équipes : 3 cartes communes, une à chaque rue.
const TEAM_STREETS = { preflop: "Preflop", flop: "1re carte", turn: "2e carte", river: "3e carte" };
const TEAM_STREET_CARDS = { preflop: [0, 0], flop: [0, 1], turn: [1, 2], river: [2, 3] };
let historyList = null;

function actionText(action) {
  const amount = chips(action.amount);
  const text = {
    small_blind: `paie la petite blind ${amount}`,
    big_blind: `paie la grosse blind ${amount}`,
    ante: `paie l'ante ${amount}`,
    fold: "se couche",
    check: "checke",
    call: `suit ${amount}`,
    bet: `mise ${amount}`,
    raise: `relance à ${amount}`,
    leave: "quitte la table",
  }[action.action] || action.action;
  return action.all_in ? `${text} (tapis)` : text;
}

function historyHand(entry) {
  const now = Date.now();
  const current = entry.hand === state.table.hand_no && state.state === "playing";
  // Pendant la distribution, l'historique ne dévoile rien avant la table.
  const arrived = (key) => !current || (deals.get(key) ?? 0) <= now;
  const board = entry.board.filter((_, i) => arrived(cardKey(entry.hand, "board", i)));
  const hidden = current && settling;
  const name = (pid) => entry.players[pid]?.name ?? "?";
  const mini = (cards) => h("span", { class: "minis" }, cards.map((c) => card(c, "mini")));
  const mine = entry.players[state.me]?.cards ?? (state.team && entry.players[state.team]?.cards);
  const self = (pid) => pid === state.me || (state.team && pid === state.team);

  const streets = [];
  for (const action of entry.actions) {
    if (streets.at(-1)?.street !== action.street) streets.push({ street: action.street, actions: [] });
    streets.at(-1).actions.push(action);
  }

  const result = entry.result && !hidden ? entry.result : null;
  return h("article", { class: "hand" },
    h("header", {},
      h("h3", {}, `Main ${entry.hand}`),
      entry.running && h("span", { class: "small live" }, "en cours"),
      result && h("span", { class: "small muted" }, `Pot ${chips(result.pot)}`)),
    h("div", { class: "hand-cards" },
      mine && h("span", { class: "small muted" }, state.team ? "Vos cartes " : "Tes cartes ", mini(mine)),
      board.length > 0 && h("span", { class: "small muted" }, "Tableau ", mini(board))),
    streets.map(({ street, actions }) => {
      const teams = state.table.variant === "duo";
      const [from, to] = (teams ? TEAM_STREET_CARDS : STREET_CARDS)[street];
      return h("section", { class: "street" },
        h("h4", {}, (teams ? TEAM_STREETS : STREETS)[street], to > from && board.length >= to && mini(board.slice(from, to))),
        h("ol", {}, actions.map((a) => h("li", { class: self(a.player) ? "self" : "" },
          h("b", {}, name(a.player)), " ", actionText(a)))));
    }),
    result && h("section", { class: "street" },
      result.showdown && h("h4", {}, "Abattage"),
      h("ol", {},
        Object.entries(result.hands).map(([pid, hand]) => h("li", {},
          h("b", {}, name(pid)), many(name(pid)) ? " montrent " : " montre ", mini(entry.players[pid]?.cards || []), ` ${hand.toLowerCase()}`)),
        result.winners.map((w) => h("li", { class: "won" },
          h("b", {}, w.name), ` ${many(w.name) ? "gagnent" : "gagne"} ${chips(w.amount)}`, w.hand && ` (${w.hand.toLowerCase()})`)))));
}

function fillHistory() {
  if (!historyList || !state?.table) return;
  const hands = state.table.history || [];
  historyList.replaceChildren(...(hands.length
    ? hands.map(historyHand)
    : [h("p", { class: "muted" }, "Aucune main jouée pour l'instant.")]));
}

function showHistory() {
  historyList = h("div", { class: "history" });
  const dialog = h("dialog", { class: "wide", "aria-label": "Historique des mains", onclose: () => { dialog.remove(); historyList = null; } },
    h("div", { class: "dialog-head" },
      h("h2", {}, "Historique des mains"),
      h("button", { class: "icon", "aria-label": "Fermer", onclick: () => dialog.close() }, icon("close"))),
    historyList);
  fillHistory();
  document.body.append(dialog);
  dialog.showModal();
}

// ---------- Menu et réglages ----------

function toggle(label, value, onChange) {
  const input = h("input", { type: "checkbox", role: "switch", checked: value, onchange: () => onChange(input.checked) });
  return h("label", { class: "toggle" }, h("span", {}, label), input);
}

function showMenu() {
  const isHost = state.me === state.host;
  const sng = state.settings.mode === "sng";
  const dialog = h("dialog", { "aria-label": "Menu", onclose: () => dialog.remove() });
  const close = (action) => () => { dialog.close(); action?.(); };
  const remember = (key, on, off) => (checked) => {
    store.set(key, checked ? on : off);
    applyPrefs();
    render();
  };
  dialog.append(h("div", { class: "stack" },
    h("div", { class: "dialog-title" },
      h("h2", {}, state.tournament ? state.tournament.label : `Table ${state.code}`),
      h("button", { class: "icon", "aria-label": "Fermer", onclick: close() }, icon("close"))),
    state.tournament && h("dl", { class: "facts tournament-facts" },
      [["Table", `${state.tournament.table} sur ${state.tournament.tables}`],
        ["En course", `${state.tournament.alive} sur ${state.tournament.entrants}`],
        ["Tapis moyen", chips(state.tournament.average)]].map(([title, text]) => h("div", {}, h("dt", {}, title), h("dd", {}, text)))),
    state.tournament
      ? h("button", { onclick: close(() => share(`Viens suivre le ${state.tournament.label.toLowerCase()} :`, `${inviteBase}/tournoi/${state.tournament.id}`)) }, "Partager le tournoi")
      : h("button", { onclick: close(() => share("Rejoins ma table de poker :", `${inviteBase}/t/${state.code}`)) }, "Inviter un ami"),
    h("button", { onclick: close(() => showAppearance(render)) }, "Apparence : tapis, cartes, cadre"),
    h("section", { class: "prefs" },
      toggle("Sons", prefs.sound, remember("sound", "on", "off")),
      toggle("Vibrations", prefs.vibrate, remember("vibrate", "on", "off")),
      toggle("Jeu 4 couleurs", prefs.fourColors, remember("colors", "4", "2")),
      toggle("Réactions des autres joueurs", prefs.emotes, remember("emotes", "on", "off")),
      toggle("Photos des autres joueurs", prefs.photos, remember("photos", "on", "off")),
      toggle("Montants en grosses blinds", inBlinds, (checked) => {
        inBlinds = checked;
        store.set("unit", checked ? "bb" : "chips");
        render();
      }),
      choice("Proposer une pause après", [[60, "1 h"], [120, "2 h"], [180, "3 h"], [0, "Jamais"]], prefs.pauseAfter, (value) => {
        store.set("pause", String(value));
        dialog.close();
        showMenu();
      })),
    isHost && !sng && h("div", { class: "row" },
      h("button", { onclick: close(() => send({ type: "add_bot" })), disabled: state.table.players.length >= state.max_players }, "Ajouter un bot"),
      h("button", { onclick: close(() => send({ type: "remove_bot" })), disabled: !state.table.players.some((p) => p.bot) }, "Retirer un bot")),
    isHost && h("button", { onclick: close(() => send({ type: "end" })), disabled: state.ending }, sng ? "Arrêter après cette main" : "Terminer après cette main"),
    h("button", { class: "danger", onclick: close(state.tournament && !state.spectator ? confirmAbandon : leave) },
      state.tournament && !state.spectator ? "Abandonner le tournoi" : "Quitter la table")));
  document.body.append(dialog);
  dialog.showModal();
}

function confirmAbandon() {
  const dialog = h("dialog", { onclose: () => dialog.remove() },
    h("div", { class: "stack" },
      h("h2", {}, "Abandonner le tournoi ?"),
      h("p", { class: "muted" }, `Tu prends la place du moment, ${ordinal(state.alive || 1)}, et tu ne pourras pas revenir. `
        + "Pour une pause, ferme simplement l'app : tes mains seront couchées jusqu'à ton retour."),
      h("div", { class: "row" },
        h("button", { onclick: () => dialog.close() }, "Rester"),
        h("button", { class: "danger", onclick: () => { dialog.close(); leave(); } }, "Abandonner"))));
  document.body.append(dialog);
  dialog.showModal();
}

// La pause proposée après le temps choisi par le joueur.
function pauseDialog() {
  const minutes = prefs.pauseAfter;
  const played = minutes >= 60 ? plural(minutes / 60, "heure") : plural(minutes, "minute");
  const dialog = h("dialog", { "aria-label": "Pause", onclose: () => dialog.remove() },
    h("div", { class: "stack" },
      h("h2", {}, "Et si tu faisais une pause ?"),
      h("p", { class: "muted" }, `Tu joues depuis ${played}. Tu peux changer ce rappel dans le Menu.`),
      h("button", { class: "main", onclick: () => dialog.close() }, "Continuer à jouer"),
      h("button", { class: "danger", onclick: () => { dialog.close(); leave(); } }, "Quitter la table")));
  document.body.append(dialog);
  dialog.showModal();
}

setInterval(() => {
  const limit = prefs.pauseAfter;
  if (limit && state?.state === "playing" && Date.now() - startedAt > limit * 60_000) {
    startedAt = Date.now();
    pauseDialog();
  }
}, 30_000);

// ---------- Review ----------

const RATINGS = {
  brilliant: ["Brillant", "!!"],
  best: ["Meilleur", "★"],
  great: ["Très bon", "✓"],
  good: ["Bon", "✓"],
  inaccuracy: ["Imprécision", "?!"],
  mistake: ["Erreur", "?"],
  blunder: ["Gaffe", "??"],
};

function badge(rating, label = RATINGS[rating][0]) {
  return h("span", { class: `badge r-${rating}` }, h("b", { "aria-hidden": "true" }, RATINGS[rating][1]), label);
}

const minis = (cards) => h("span", { class: "minis" }, cards.map((c) => card(c, "mini")));

function situation(item) {
  return h("p", { class: "small muted situation" },
    `Main ${item.hand} · ${STREETS[item.street]} · `, minis(item.cards), item.board.length > 0 && [" · ", minis(item.board)]);
}

function decisionCard(heading, item) {
  return h("article", { class: `decision r-${item.rating}` },
    h("header", {}, h("span", { class: "small muted" }, heading), badge(item.rating)),
    h("h3", {}, item.title),
    situation(item),
    h("p", {}, `${item.action}. ${item.text}`),
    item.advice && h("p", { class: "advice" }, item.advice));
}

function keyMoment(key) {
  return h("article", { class: "decision key" },
    h("header", {}, h("span", { class: "small muted" }, "Ton moment clé"), h("strong", { class: key.net > 0 ? "up" : "down" }, signed(key.net))),
    h("h3", {}, `Main ${key.hand}`),
    h("p", { class: "small muted situation" }, "Tes cartes ", minis(key.cards), key.board.length > 0 && [" · Tableau ", minis(key.board)]),
    h("p", {}, key.text));
}

function reviewSection() {
  if (state.spectator) return null;
  const { review } = state;
  if (!review) {
    return h("section", { class: "stack review" }, h("h2", {}, "Ta review"),
      h("p", { class: "muted" }, state.reviewing ? "Ta review se prépare…"
        : state.tournament ? "La review ne note pas encore les tournois."
          : state.settings.game !== "holdem" ? "La review note seulement les parties de Texas Hold'em." : "Pas de review pour cette partie."));
  }
  const { counts } = review;
  const tally = [
    ["brilliant", counts.brilliant], ["best", counts.best], ["good", counts.great + counts.good, "Très bon / Bon"],
    ["inaccuracy", counts.inaccuracy], ["mistake", counts.mistake], ["blunder", counts.blunder],
  ];
  const noted = `${review.rated} ${review.rated > 1 ? "décisions notées" : "décision notée"} sur ${review.decisions}`;
  const weakest = review.weakest;
  return h("section", { class: "stack review" },
    h("h2", {}, "Ta review"),
    h("p", { class: "small muted" }, `${noted}. Seuls les cas clairs sont notés, et la review juge la décision, jamais le résultat.`),
    review.accuracy !== null && h("div", { class: "accuracy" },
      h("strong", {}, `${review.accuracy} %`),
      h("span", { class: "small muted" }, `de précision sur ${plural(review.important, "décision importante")}. Les abandons évidents ne comptent pas.`)),
    review.key && keyMoment(review.key),
    review.best && decisionCard("Ton meilleur coup", review.best),
    review.mistake && decisionCard("Une erreur à travailler", review.mistake),
    !review.best && !review.mistake && h("p", { class: "muted" }, "Aucun cas clair à noter dans cette partie."),
    h("ul", { class: "tally", "aria-label": "Tes notes" }, tally.map(([rating, count, label]) =>
      h("li", {}, badge(rating, label), h("strong", {}, count)))),
    review.kinds.length > 0 && h("ul", { class: "kinds", "aria-label": "Par type de décision" }, review.kinds.map(kindLine)),
    weakest?.theme && h("button", { onclick: () => window.open(`/entrainement?theme=${weakest.theme}`, "_blank", "noopener") },
      `S'entraîner : ${weakest.label.toLowerCase()}`),
    review.detail_count > 0 && h("button", { onclick: () => send({ type: "review_details" }) }, "Revoir les mains notées"));
}

function kindLine(kind) {
  const total = kind.good + kind.bad;
  return h("li", {},
    h("div", { class: "line" }, h("span", {}, kind.label),
      h("span", { class: "small muted" }, kind.bad ? `${kind.good} bien jouées · ${kind.bad} à revoir` : `${kind.good} bien jouées`)),
    h("div", { class: "kind-bar", role: "img", "aria-label": `${kind.good} sur ${total} bien jouées` },
      h("i", { class: "ok", style: `flex: ${kind.good}` }), kind.bad > 0 && h("i", { class: "ko", style: `flex: ${kind.bad}` })));
}

function reviewHand(view, items) {
  const rated = new Map(items.map((item) => [item.index, item]));
  const name = (pid) => view.names[pid] ?? "?";
  const mini = (cards) => h("span", { class: "minis" }, cards.map((c) => card(c, "mini")));
  const streets = [];
  view.actions.forEach((action, index) => {
    if (streets.at(-1)?.street !== action.street) streets.push({ street: action.street, lines: [] });
    const item = rated.get(index);
    streets.at(-1).lines.push(h("li", { class: `${action.player === state.me ? "self" : ""}${item ? ` rated r-${item.rating}` : ""}` },
      h("b", {}, name(action.player)), " ", actionText(action), item && [" ", badge(item.rating)]));
    if (item) {
      streets.at(-1).lines.push(h("li", { class: `verdict-note r-${item.rating}` },
        h("strong", {}, item.title), " ", item.text, item.advice && h("span", { class: "advice-line" }, item.advice)));
    }
  });
  return h("article", { class: "hand" },
    h("header", {},
      h("h3", {}, `Main ${view.hand}`),
      view.net !== 0 && h("strong", { class: view.net > 0 ? "up" : "down" }, signed(view.net))),
    h("div", { class: "hand-cards" },
      h("span", { class: "small muted" }, "Tes cartes ", mini(view.cards)),
      view.board.length > 0 && h("span", { class: "small muted" }, "Tableau ", mini(view.board))),
    streets.map(({ street, lines }) => {
      const [from, to] = STREET_CARDS[street];
      return h("section", { class: "street" },
        h("h4", {}, STREETS[street], to > from && view.board.length >= to && mini(view.board.slice(from, to))),
        h("ol", {}, lines));
    }),
    (Object.keys(view.shown).length > 0 || view.winners.length > 0) && h("section", { class: "street" },
      Object.keys(view.shown).length > 0 && h("h4", {}, "Abattage"),
      h("ol", {},
        Object.entries(view.shown).map(([pid, cards]) => h("li", {},
          h("b", {}, name(pid)), " montre ", mini(cards), view.hands[pid] ? ` ${view.hands[pid].toLowerCase()}` : "")),
        view.winners.map((w) => h("li", { class: "won" },
          h("b", {}, w.name), ` gagne ${chips(w.amount)}`, w.hand && ` (${w.hand.toLowerCase()})`)))));
}

function showReviewDetails({ details, hands }) {
  document.querySelectorAll("dialog.review-details").forEach((old) => old.remove());
  const numbers = Object.keys(hands).map(Number).sort((a, b) => a - b);
  const dialog = h("dialog", { class: "wide review-details", "aria-label": "Mains notées", onclose: () => dialog.remove() },
    h("div", { class: "dialog-head" },
      h("h2", {}, "Mains notées"),
      h("button", { class: "icon", "aria-label": "Fermer", onclick: () => dialog.close() }, icon("close"))),
    h("div", { class: "history" },
      h("p", { class: "small muted" }, "Chaque main notée, rejouée avec ce que tu voyais : tes cartes, le tableau et les mains montrées à l'abattage."),
      numbers.map((number) => reviewHand(hands[number], details.filter((item) => item.hand === number)))));
  document.body.append(dialog);
  dialog.showModal();
}

// ---------- Entraîneur ----------

const GOOD_RATINGS = ["brilliant", "best", "great", "good"];
const TRAIN_RECENT = 50; // réponses gardées pour la précision de chaque thème
const RANK_ORDER = "AKQJT98765432";
const STRIP_TEXT = { fold: "couché", hero: "toi", wait: "" };
let trainer = null; // la séance en cours : thème, exercice, réponse, score
let themes = null; // la liste des thèmes, demandée une fois au serveur

const bb = (value) => value.toLocaleString("fr-FR", { maximumFractionDigits: 1 });

function progress(theme) {
  try {
    return JSON.parse(store.get(`train-${theme}`)) || { done: 0, recent: [] };
  } catch {
    return { done: 0, recent: [] };
  }
}

function saveProgress(theme, right) {
  const saved = progress(theme);
  saved.done += 1;
  saved.recent = [...saved.recent, right ? 1 : 0].slice(-TRAIN_RECENT);
  store.set(`train-${theme}`, JSON.stringify(saved));
}

function progressText(theme) {
  const { done, recent } = progress(theme);
  if (!done) return "Pas encore commencé";
  const rate = Math.round((100 * recent.reduce((sum, value) => sum + value, 0)) / recent.length);
  return `${plural(done, "exercice")} · ${rate} % de bonnes réponses`;
}

function openTrainer() {
  history.pushState({ trainer: true }, "", "/entrainement");
  showTrainer();
}

function leaveTrainer() {
  trainer = null;
  if (history.state?.trainer) {
    history.back(); // popstate ramène à l'accueil
  } else {
    history.replaceState(null, "", "/");
    showHome();
  }
}

async function loadThemes() {
  if (!themes) {
    const response = await fetch("/api/train");
    if (!response.ok) throw new Error("Le serveur ne répond pas");
    themes = (await response.json()).themes;
  }
  return themes;
}

function trainHead(title, back, label, score = null) {
  return h("header", { class: "train-head" },
    h("button", { class: "icon", "aria-label": label, onclick: back }, icon("back")),
    h("h1", {}, title),
    score);
}

function showTrainer() {
  trainer = null;
  const adult = store.get("adult") === "1";
  const consent = h("input", { type: "checkbox", required: true, checked: adult });
  const start = (theme) => {
    if (!consent.reportValidity()) return;
    store.set("adult", "1");
    startTraining(theme);
  };
  const list = h("div", { class: "stack" }, h("p", { class: "muted" }, "Chargement des thèmes…"));
  const rivals = h("section", { class: "stack rivals" });
  app.replaceChildren(h("div", { class: "page trainer" },
    trainHead("Entraînement", leaveTrainer, "Retour à l'accueil"),
    h("p", { class: "muted" }, "Des situations tirées au hasard, notées avec les mêmes règles que la review. Seuls les cas clairs sont proposés."),
    !adult && h("label", { class: "check" }, consent, h("span", {}, "J'ai 18 ans ou plus. Je sais que les jetons sont fictifs et ne valent rien.")),
    rivals,
    h("h2", {}, "Exercices"),
    list));
  loadPersonas().then((found) => rivals.replaceChildren(...personaSection(found)))
    .catch(() => rivals.replaceChildren());
  loadThemes().then((found) => {
    list.replaceChildren(
      h("ul", { class: "themes" }, found.map((theme) => h("li", {},
        h("button", { class: "theme", onclick: () => start(theme.key) },
          h("strong", {}, theme.title),
          h("span", { class: "small muted" }, theme.text),
          h("span", { class: "small progress" }, progressText(theme.key)))))),
      h("button", { class: "main", onclick: () => start("melange") }, "Tout mélanger"),
      h("p", { class: "small muted" }, "Ta progression reste sur cet appareil."));
  }).catch(() => {
    list.replaceChildren(h("p", { class: "muted" }, "Le serveur ne répond pas."), h("button", { onclick: showTrainer }, "Réessayer"));
  });
}

// ---------- Adversaires de l'entraîneur ----------

let personaCache = null; // { personas, beaten } : les personnages et ceux déjà battus

async function loadPersonas(fresh = false) {
  if (personaCache && !fresh) return personaCache;
  personaCache = await api("/api/personas");
  return personaCache;
}

// Les défis gagnés sans compte restent sur l'appareil.
function localBeaten() {
  try {
    const list = JSON.parse(store.get("beaten") || "[]");
    return Array.isArray(list) ? list : [];
  } catch {
    return [];
  }
}

// Les défis gagnés : par le compte, ou sur cet appareil.
function beatenSet(found) {
  return new Set([...(found?.beaten || []), ...localBeaten()]);
}

function personaSection(found) {
  const beaten = beatenSet(found);
  const count = found.personas.filter((p) => beaten.has(p.key)).length;
  return [
    h("h2", {}, "Défier un adversaire"),
    h("p", { class: "muted" }, "Des personnages inventés, chacun avec un vrai style de jeu. Un sit and go en tête-à-tête, noté par la review."),
    h("ul", { class: "personas" }, found.personas.map((persona) => h("li", {},
      h("button", { class: `persona${beaten.has(persona.key) ? " beaten" : ""}`, onclick: () => showPersona(persona, beaten.has(persona.key)) },
        avatar({ name: persona.name, avatar: persona.avatar }),
        h("strong", {}, persona.name),
        h("span", { class: "small muted" }, `niveau ${persona.level}`),
        h("span", { class: "small" }, persona.label),
        beaten.has(persona.key) && h("span", { class: "won", "aria-label": "défi gagné" }, "✓"))))),
    h("p", { class: "small muted" }, count
      ? `Défis gagnés : ${count} sur ${found.personas.length}${account ? "" : ", sur cet appareil"}.`
      : "Commence par Gaston : il paie tout, même quand il ne devrait pas."),
  ];
}

function showPersona(persona, beaten = false) {
  const identity = nameFields();
  const dialog = h("dialog", { class: "persona-card", "aria-label": persona.name, onclose: () => dialog.remove() });
  const go = async () => {
    if (!identity.valid()) return;
    const who = identity.read();
    try {
      const data = await api("/api/challenge", { method: "POST", body: { persona: persona.key } });
      dialog.close();
      history.replaceState(null, "", "/");
      enter(data.code, who);
    } catch (error) {
      toast(error.message);
    }
  };
  dialog.append(h("div", { class: "stack" },
    h("div", { class: "dialog-title" },
      h("span", { class: "who" }, avatar({ name: persona.name, avatar: persona.avatar }),
        h("span", {}, h("h2", {}, persona.name), h("span", { class: "small muted" }, `Niveau ${persona.level} · ${persona.label}`))),
      h("button", { class: "icon", "aria-label": "Fermer", onclick: () => dialog.close() }, icon("close"))),
    h("p", {}, persona.bio),
    h("p", { class: "small muted" }, `Son style vient d'un jeu bien connu : ${persona.archetype}.`),
    h("p", { class: "tip" }, h("b", {}, "Pour gagner : "), persona.tip),
    beaten && h("p", { class: "small up" }, "✓ Tu as déjà gagné ce défi. Une revanche ?"),
    !account && h("div", { class: "stack" }, ...identity.elements),
    h("button", { class: "main", onclick: go }, `Défier ${persona.name}`),
    h("p", { class: "small muted" }, "Tête-à-tête, 1 500 jetons chacun, blinds qui montent toutes les 5 minutes.")));
  document.body.append(dialog);
  dialog.showModal();
}

function fetchExercise(theme) {
  const pending = fetch(`/api/train/${theme}`).then(async (response) => {
    const data = await response.json().catch(() => ({}));
    if (!response.ok) throw new Error(data.detail || "Le serveur ne répond pas");
    return data;
  });
  pending.catch(() => {}); // l'erreur sera montrée quand on attendra cet exercice
  return pending;
}

function startTraining(theme) {
  trainer = { theme, exercise: null, next: null, picked: null, shown: null, error: null, right: 0, total: 0 };
  nextExercise();
}

async function nextExercise() {
  const session = trainer;
  if (!session) return;
  const pending = session.next || fetchExercise(session.theme);
  Object.assign(session, { next: null, exercise: null, picked: null, shown: null, error: null });
  renderExercise();
  try {
    const exercise = await pending;
    if (trainer !== session) return;
    session.exercise = exercise;
    session.next = fetchExercise(session.theme); // la suivante se prépare pendant que tu réfléchis
    renderExercise();
  } catch (error) {
    if (trainer !== session) return;
    session.error = error.message || "Le serveur ne répond pas";
    renderExercise();
  }
}

function pick(key) {
  const session = trainer;
  if (!session?.exercise) return;
  const first = session.picked === null;
  if (first) {
    session.picked = key;
    const option = session.exercise.options.find((o) => o.key === key);
    const right = GOOD_RATINGS.includes(option.verdict.rating);
    session.total += 1;
    if (right) session.right += 1;
    saveProgress(session.exercise.theme, right);
    if (right) sounds.win();
    else sounds.fold();
  }
  session.shown = key;
  renderExercise(first);
}

function handClass([a, b]) {
  const order = "23456789TJQKA";
  const [high, low] = order.indexOf(a[0]) >= order.indexOf(b[0]) ? [a, b] : [b, a];
  if (high[0] === low[0]) return high[0] + low[0];
  return high[0] + low[0] + (high[1] === low[1] ? "s" : "o");
}

function seatStrip(seats) {
  return h("ol", { class: "seats-strip", "aria-label": "Ordre de parole" }, seats.map((seat) =>
    h("li", { class: `strip-${seat.state}`, title: seat.state === "shove" ? "Tapis" : "" },
      h("b", {}, seat.name),
      h("span", {}, seat.amount !== null ? `${bb(seat.amount)} BB` : STRIP_TEXT[seat.state]))));
}

function optionButton(option) {
  const session = trainer;
  const answered = session.picked !== null;
  const classes = ["option"];
  if (answered) classes.push("rated", `r-${option.verdict.rating}`);
  if (option.key === session.picked) classes.push("picked");
  if (answered && option.key === session.shown) classes.push("shown");
  return h("button", { class: classes.join(" "), onclick: () => pick(option.key) },
    h("span", {}, option.label),
    answered && badge(option.verdict.rating));
}

function verdictCard(option, picked) {
  const { verdict } = option;
  return h("article", { class: `decision r-${verdict.rating}` },
    h("header", {}, h("span", { class: "small muted" }, `${picked ? "Ton choix" : "Autre choix"} · ${option.label}`), badge(verdict.rating)),
    h("h3", {}, verdict.title),
    h("p", {}, verdict.text),
    verdict.advice && h("p", { class: "advice" }, verdict.advice));
}

function oddsBars({ equity, needed }) {
  const row = (label, value, extra) => h("div", { class: `odds-row ${extra}` },
    h("span", { class: "small" }, label),
    h("span", { class: "odds-bar" }, h("i", { style: `width: ${Math.round(value * 100)}%` })),
    h("strong", { class: "small" }, `${Math.round(value * 100)} %`));
  return h("div", { class: "odds", "aria-label": "Tes chances et le prix à payer" },
    row("Tes chances", equity, equity >= needed ? "up" : "down"),
    row("Il te fallait", needed, "need"));
}

function outsList(outs) {
  return h("div", { class: "outs" },
    h("p", { class: "small muted" }, `Tes outs : ${plural(outs.length, "carte")}`),
    h("div", { class: "out-cards" }, outs.map((c) => card(c, "mini"))));
}

function rangeGrid(range, hero) {
  const inRange = new Set(range.hands);
  const cells = [];
  for (let i = 0; i < 13; i++) {
    for (let j = 0; j < 13; j++) {
      const [a, b] = [RANK_ORDER[i], RANK_ORDER[j]];
      const hand = i === j ? a + b : i < j ? `${a}${b}s` : `${b}${a}o`;
      cells.push(h("span", { class: `cell${inRange.has(hand) ? " in" : ""}${hand === hero ? " hero" : ""}` }, hand));
    }
  }
  return h("figure", { class: "range" },
    h("figcaption", { class: "small" }, h("strong", {}, range.title), ` · ${bb(range.share)} % des mains. Ta main, ${hero}, est entourée.`),
    h("div", { class: "grid13", role: "img", "aria-label": `${range.title} : ${range.hands.join(", ")}` }, cells));
}

function renderExercise(firstAnswer = false) {
  const session = trainer;
  if (!session) return;
  const exercise = session.exercise;
  const theme = themes?.find((t) => t.key === session.theme);
  const title = session.theme === "melange" ? "Tout mélangé" : theme?.title || exercise?.title || "Entraînement";
  const score = session.total > 0 && h("span", { class: "score", "aria-label": "Bonnes réponses de la séance" }, `${session.right} / ${session.total}`);
  const head = trainHead(title, showTrainer, "Retour aux thèmes", score);
  if (session.error) {
    app.replaceChildren(h("div", { class: "page trainer" }, head,
      h("p", { class: "muted" }, session.error),
      h("button", { class: "main", onclick: nextExercise }, "Réessayer")));
    return;
  }
  if (!exercise) {
    app.replaceChildren(h("div", { class: "page trainer" }, head, h("p", { class: "muted" }, "Préparation de la situation…")));
    return;
  }
  const answered = session.picked !== null;
  const shown = answered && exercise.options.find((o) => o.key === session.shown);
  const next = answered && h("button", { class: "main", onclick: nextExercise }, "Exercice suivant");
  const verdict = shown && verdictCard(shown, shown.key === session.picked);
  const { numbers } = exercise;
  app.replaceChildren(h("div", { class: "page trainer" },
    head,
    session.theme === "melange" && h("p", { class: "small muted theme-name" }, exercise.title),
    exercise.seats && seatStrip(exercise.seats),
    h("div", { class: "train-felt", style: loopDelay() },
      exercise.board.length > 0 && h("div", { class: "cards train-board" }, exercise.board.map((c) => card(c))),
      h("div", { class: "cards train-hand" }, exercise.cards.map((c) => card(c)))),
    numbers && h("p", { class: "small muted numbers" },
      `Ton tapis ${bb(numbers.stack)} BB · Pot ${bb(numbers.pot)} BB · À payer ${bb(numbers.to_call)} BB`),
    h("p", { class: "question" }, exercise.question),
    h("div", { class: `answers n${exercise.options.length}` }, exercise.options.map(optionButton)),
    answered && h("p", { class: "small muted" }, "Touche un autre choix pour voir sa note."),
    verdict,
    next,
    answered && exercise.facts.needed !== undefined && oddsBars(exercise.facts),
    answered && exercise.outs && outsList(exercise.outs),
    answered && exercise.range && rangeGrid(exercise.range, handClass(exercise.cards))));
  if (firstAnswer) {
    next.focus({ preventScroll: true });
    verdict.scrollIntoView({ block: "nearest", behavior: reducedMotion ? "auto" : "smooth" });
  }
}

// Au clavier : 1, 2, 3… pour choisir, flèche droite pour l'exercice suivant.
document.addEventListener("keydown", (event) => {
  if (!trainer?.exercise || event.altKey || event.ctrlKey || event.metaKey) return;
  const option = trainer.exercise.options[Number(event.key) - 1];
  if (option && trainer.picked === null) pick(option.key);
  else if (event.key === "ArrowRight" && trainer.picked !== null) nextExercise();
});

addEventListener("popstate", () => {
  if (code) return; // en partie, l'adresse ne change pas l'écran
  stopTournament();
  const tournamentPath = location.pathname.match(/^\/tournoi\/(\d+)$/);
  if (tournamentPath) showTournament(Number(tournamentPath[1]));
  else if (location.pathname === "/entrainement") showTrainer();
  else if (location.pathname === "/compte") showAccount();
  else {
    trainer = null;
    showHome();
  }
});

// ---------- Compte ----------

let account = null; // le compte connecté : { id, name, created }

const ACCOUNT_MODES = [["login", "Connexion"], ["signup", "Créer un compte"]];
const ACCOUNT_TEXT = {
  login: "Ton compte garde le bilan de tes parties, sur tous tes appareils.",
  signup: "Pas d'adresse e-mail : un pseudo et un mot de passe suffisent. Tu recevras un code de secours, "
    + "à garder pour changer un mot de passe oublié.",
  recover: "Avec le code de secours reçu à l'inscription, choisis un nouveau mot de passe. Tu recevras un nouveau code.",
};
const formatDay = (when) => new Date(when).toLocaleDateString("fr-FR", { day: "numeric", month: "long", year: "numeric" });

async function api(path, { method = "GET", body } = {}) {
  const headers = {};
  if (body) headers["Content-Type"] = "application/json";
  const token = store.get("session");
  if (token) headers.Authorization = `Bearer ${token}`;
  let response;
  try {
    response = await fetch(path, { method, headers, body: body && JSON.stringify(body) });
  } catch {
    throw new Error("Le serveur ne répond pas");
  }
  const data = await response.json().catch(() => ({}));
  if (response.status === 401) signedOut();
  if (!response.ok) throw new Error(typeof data.detail === "string" ? data.detail : "Demande refusée");
  return data;
}

function signedIn(data) {
  store.set("session", data.token);
  store.set("name", data.account.name);
  store.set("adult", "1");
  account = data.account;
  applyPrefs();
}

function signedOut() {
  store.remove("session");
  account = null;
  applyPrefs();
}

// La session gardée sur l'appareil est-elle encore valable ? Rend la page du compte, ou null.
async function checkAccount() {
  if (!store.get("session")) return null;
  try {
    const data = await api("/api/account");
    account = data.account;
    applyPrefs();
    return data;
  } catch {
    return null; // hors ligne : la session reste, on réessaiera
  }
}

function openAccount() {
  history.pushState({ account: true }, "", "/compte");
  showAccount();
}

function leaveAccount() {
  if (history.state?.account) {
    history.back(); // popstate ramène à l'accueil
  } else {
    history.replaceState(null, "", "/");
    showHome();
  }
}

function accountEntry() {
  if (!account) return h("button", { class: "plain small", onclick: openAccount }, "Se connecter ou créer un compte");
  return h("button", { class: "train-entry account-entry", onclick: openAccount },
    h("span", { class: "who" }, avatar({ name: account.name, avatar: account.avatar, photo: account.photo, frame: myFrame() }),
      h("span", {}, h("strong", {}, account.name), h("span", { class: "small muted" }, "Ton compte et tes parties"))),
    icon("next"));
}

async function showAccount() {
  if (store.get("session")) {
    app.replaceChildren(h("div", { class: "page" }, trainHead("Ton compte", leaveAccount, "Retour à l'accueil"),
      h("p", { class: "muted" }, "Chargement…")));
    const data = await checkAccount();
    if (location.pathname !== "/compte" || code) return; // on est parti entre-temps
    if (data) return showProfile(data);
    if (store.get("session")) {
      // La session existe encore, mais le serveur ne répond pas.
      return app.replaceChildren(h("div", { class: "page" }, trainHead("Ton compte", leaveAccount, "Retour à l'accueil"),
        h("p", { class: "muted" }, "Le serveur ne répond pas. Réessaie dans un moment.")));
    }
  }
  showAccountForm("login");
}

function showAccountForm(mode) {
  const name = h("input", { type: "text", minLength: 3, maxLength: 14, required: true, autocomplete: "username", autocapitalize: "off", value: store.get("name") || "" });
  const password = h("input", { type: "password", minLength: 8, maxLength: 128, required: true, autocomplete: mode === "login" ? "current-password" : "new-password" });
  const recovery = h("input", { type: "text", maxLength: 24, required: true, autocomplete: "off", autocapitalize: "characters", spellcheck: false, placeholder: "ABCD-EFGH-JKMN-PQRS" });
  const adult = h("input", { type: "checkbox", required: true });
  const fields = { login: [name, password], signup: [name, password, adult], recover: [name, recovery, password] }[mode];
  const submit = async (event) => {
    event.preventDefault();
    if (!fields.every((input) => input.reportValidity())) return;
    const button = form.querySelector("button.main");
    button.disabled = true;
    const body = { name: name.value.trim(), password: password.value };
    if (mode === "signup") body.adult = adult.checked;
    if (mode === "recover") body.recovery = recovery.value;
    try {
      const data = await api(`/api/account/${mode}`, { method: "POST", body });
      signedIn(data);
      if (data.recovery) showRecoveryCode(data.recovery, mode === "recover");
      else showAccount();
    } catch (error) {
      toast(error.message);
      button.disabled = false;
    }
  };
  const label = { login: "Mot de passe", signup: "Mot de passe, 8 caractères ou plus", recover: "Nouveau mot de passe" }[mode];
  const form = h("form", { class: "stack", onsubmit: submit, noValidate: true },
    h("label", {}, "Pseudo", name),
    mode === "recover" && h("label", {}, "Code de secours", recovery),
    h("label", {}, label, password),
    mode === "signup" && h("label", { class: "check" }, adult, h("span", {}, "J'ai 18 ans ou plus. Je sais que les jetons sont fictifs et ne valent rien.")),
    h("button", { class: "main" }, { login: "Se connecter", signup: "Créer mon compte", recover: "Changer le mot de passe" }[mode]));
  app.replaceChildren(h("div", { class: "page account" },
    trainHead(mode === "recover" ? "Mot de passe oublié" : "Ton compte", leaveAccount, "Retour à l'accueil"),
    mode !== "recover" && choice("Compte", ACCOUNT_MODES, mode, showAccountForm),
    h("p", { class: "small muted" }, ACCOUNT_TEXT[mode]),
    form,
    mode === "login" && h("button", { class: "plain small", onclick: () => showAccountForm("recover") }, "Mot de passe oublié ?"),
    mode === "recover" && h("button", { class: "plain small", onclick: () => showAccountForm("login") }, "Retour à la connexion")));
}

// Le code de secours n'est montré qu'une fois : on ne continue qu'après l'avoir noté.
function showRecoveryCode(recovery, renewed) {
  const noted = h("input", { type: "checkbox" });
  const next = h("button", { class: "main", disabled: true, onclick: () => showAccount() }, "Continuer");
  noted.addEventListener("change", () => (next.disabled = !noted.checked));
  app.replaceChildren(h("div", { class: "page account" },
    h("h1", {}, renewed ? "Ton nouveau code de secours" : "Ton code de secours"),
    h("p", {}, "Note-le et garde-le en lieu sûr : c'est le seul moyen de changer ton mot de passe si tu l'oublies. "
      + "Il ne sera plus jamais affiché."),
    h("p", { class: "recovery-code" }, recovery),
    h("button", { onclick: () => copy(recovery) }, "Copier le code"),
    h("label", { class: "check" }, noted, h("span", {}, "J'ai noté mon code de secours.")),
    next));
}

const GAME_MODES = { free: "partie libre", sng: "sit and go", tournament: "tournoi" };

function gameLine(game) {
  const ranked = game.mode !== "free" && game.place;
  const result = ranked ? `${ordinal(game.place)} sur ${game.players}` : signed(game.net);
  return h("li", {},
    h("span", {},
      h("strong", {}, GAMES[game.game] ?? game.game),
      h("span", { class: "small muted" }, ` · ${GAME_MODES[game.mode] ?? game.mode}`),
      h("br"),
      h("span", { class: "small muted" }, `${formatDay(game.played)} · ${plural(game.hands, "main")}`)),
    h("span", { class: "result" },
      h("strong", { class: game.net > 0 || game.place === 1 ? "up" : "" }, result),
      game.accuracy !== null && h("span", { class: "small muted" }, `précision ${game.accuracy} %`)));
}

function showProfile({ account: me, stats, games, level, titles }) {
  account = me;
  applyPrefs();
  const worn = titles.find((title) => title.key === me.title);
  const facts = [
    ["Parties terminées", number(stats.games)],
    ["Mains jouées", number(stats.hands)],
    ["Bilan en partie libre", stats.free ? signed(stats.net) : "Aucune jouée"],
    ["Sit and go", stats.sng ? `${number(stats.sng_wins)} gagné${stats.sng_wins > 1 ? "s" : ""} sur ${number(stats.sng)}` : "Aucun joué"],
    ["Tournois", stats.tournaments
      ? `${number(stats.tournaments)} joué${stats.tournaments > 1 ? "s" : ""} · au mieux ${ordinal(stats.best)}` : "Aucun joué"],
  ]; // la précision est avec le niveau, plus bas
  app.replaceChildren(h("div", { class: "page account" },
    trainHead("Ton compte", leaveAccount, "Retour à l'accueil"),
    h("div", { class: "who" },
      h("button", { class: "avatar-edit", "aria-label": "Changer d'avatar", onclick: () => showAvatarEditor(showAccount) },
        avatar({ name: me.name, avatar: me.avatar, photo: me.photo, frame: myFrame() })),
      h("span", {}, h("strong", {}, me.name),
        h("span", { class: "badge-line" }, [worn?.name, `niveau ${level.ladder[level.index].name}`].filter(Boolean).join(" · ")),
        h("span", { class: "small muted" }, `Compte créé le ${formatDay(me.created)}`))),
    h("dl", { class: "facts" }, facts.map(([title, text]) => h("div", {}, h("dt", {}, title), h("dd", {}, text)))),
    photoSection(me),
    appearanceEntry(showAccount),
    levelSection(level),
    titlesSection(titles, me.title),
    h("section", { class: "stack" },
      h("h2", {}, "Dernières parties"),
      games.length
        ? h("ul", { class: "list games" }, games.map(gameLine))
        : h("p", { class: "muted" }, "Tes parties terminées apparaîtront ici. Elles comptent quand tu joues connecté.")),
    h("button", { onclick: logout }, "Se déconnecter"),
    h("button", { class: "plain danger", onclick: confirmDelete }, "Supprimer mon compte")));
}

// ---------- Niveaux et surnoms ----------

// Ce que les autres voient d'un joueur qui a un compte : « la Comète · niveau solide ».
// Le niveau débutant, celui de tout nouveau compte, n'est pas montré au salon.
function levelBadge(player) {
  const level = player.level && player.level !== "débutant" && `niveau ${player.level}`;
  return [player.title, level].filter(Boolean).join(" · ");
}

function levelSection(level) {
  const { ladder, index, precision, sample, hands } = level;
  const next = ladder[index + 1];
  let measure;
  if (precision === null) {
    measure = `Ta précision se mesure dès 20 décisions importantes notées par la review au Texas Hold'em. Tu en as ${number(sample)} pour l'instant.`;
  } else {
    measure = `Précision de ${precision} % sur tes ${number(sample)} dernières décisions importantes, avec ${plural(hands, "main")} de Texas Hold'em.`;
  }
  const needs = next && [
    (precision ?? 0) < next.precision && `${next.precision} % de précision`,
    hands < next.hands && `${number(next.hands - hands)} mains de plus`,
  ].filter(Boolean);
  return h("section", { class: "stack levels" },
    h("h2", {}, `Niveau ${ladder[index].name}`),
    h("p", {}, measure),
    next
      ? h("p", { class: "muted" }, needs.length
        ? `Pour le niveau ${next.name}, il te faut ${needs.join(" et ")}.`
        : `Le niveau ${next.name} t'attend à la fin de ta prochaine partie notée.`)
      : h("p", { class: "muted" }, "C'est le plus haut niveau. Bravo !"),
    h("ol", { class: "list ladder" }, ladder.map((step, at) =>
      h("li", { class: at < index ? "done" : at === index ? "now" : "" },
        h("span", { class: "who" }, h("span", { class: "rank" }, at < index ? "✓" : String(at + 1)), `Niveau ${step.name}`),
        h("span", { class: "small muted" }, at === 0 ? "Au départ" : `${step.precision} % · ${number(step.hands)} mains`)))),
    h("p", { class: "small muted" }, "Seules comptent les parties de Texas Hold'em notées par la review. Un niveau atteint reste acquis."));
}

function titlesSection(titles, wornKey) {
  const won = titles.filter((title) => title.earned);
  const sorted = [...won, ...titles.filter((title) => !title.earned)];
  return h("section", { class: "stack titles" },
    h("h2", {}, `Surnoms · ${won.length} sur ${titles.length}`),
    h("p", { class: "muted" }, won.length
      ? "Celui que tu portes s'affiche avec ton pseudo, au salon et sur ta fiche à la table."
      : "Ils se gagnent en jouant. Celui que tu portes s'affiche avec ton pseudo, au salon et sur ta fiche à la table."),
    h("ul", { class: "list" }, sorted.map((title) =>
      h("li", { class: title.earned ? "won" : "locked" },
        h("span", { class: "title-text" }, h("strong", {}, title.name), h("span", { class: "small muted" }, title.how)),
        title.earned
          ? h("button", { class: `small${title.key === wornKey ? " on" : ""}`, onclick: () => wearTitle(title.key === wornKey ? null : title.key) },
            title.key === wornKey ? "Retirer" : "Porter")
          : h("span", { class: "small muted" }, "À gagner")))));
}

async function wearTitle(key) {
  try {
    await api("/api/account/title", { method: "POST", body: { title: key } });
    const data = await checkAccount();
    if (data && location.pathname === "/compte") showProfile(data);
    toast(key ? "Surnom porté" : "Surnom retiré");
  } catch (error) {
    toast(error.message);
  }
}

// La fiche d'un joueur, quand on le touche à la table.
function showPlayer(player) {
  const dialog = h("dialog", { "aria-label": player.name, onclose: () => dialog.remove() });
  let about;
  const persona = player.persona && personaCache?.personas.find((p) => p.key === player.persona);
  if (persona) about = `${persona.bio} Pour gagner : ${persona.tip}`;
  else if (player.persona) {
    // Liste pas encore chargée (page rechargée pendant un défi) : la fiche se complète ensuite, une fois.
    if (!personaCache) loadPersonas().then(() => dialog.isConnected && (dialog.close(), showPlayer(player))).catch(() => {});
    about = `Un adversaire de l'entraîneur, au style ${player.style}.`;
  } else if (player.bot) about = `Un bot du serveur, au style ${player.style}.`;
  else if (player.level) about = `Niveau ${player.level}`;
  else about = "Joue sans compte : pas de niveau ni de surnom.";
  dialog.append(h("div", { class: "stack player-card" },
    h("div", { class: "dialog-title" },
      h("span", { class: "who" }, avatar(player), h("h2", {}, player.name)),
      h("button", { class: "icon", "aria-label": "Fermer", onclick: () => dialog.close() }, icon("close"))),
    player.title && h("p", { class: "badge-line" }, player.title),
    h("p", { class: "muted" }, about),
    player.photo && player.pid !== state?.me && h("button", { class: "plain small", onclick: () => {
      togglePhoto(player.name);
      dialog.close();
      render();
    } }, hiddenPhotos().has(player.name) ? "Montrer sa photo" : "Masquer sa photo")));
  document.body.append(dialog);
  dialog.showModal();
}

// ---------- Photo de profil ----------

const PHOTO_SIZE = 160; // pixels de côté : assez pour l'écran, peu de données envoyées

// Recadre au centre et réduit la photo sur le téléphone : seule la petite image part au serveur.
// L'image du fichier : createImageBitmap, ou une balise <img> si le navigateur ne sait pas
// (certains Safari avec les photos HEIC de l'iPhone).
async function readImage(file) {
  try {
    return await createImageBitmap(file);
  } catch {
    const url = URL.createObjectURL(file);
    try {
      const image = new Image();
      image.src = url;
      await image.decode();
      return image;
    } finally {
      URL.revokeObjectURL(url);
    }
  }
}

async function shrinkPhoto(file) {
  const bitmap = await readImage(file);
  const side = Math.min(bitmap.width, bitmap.height);
  if (!side) throw new Error("image vide");
  const canvas = document.createElement("canvas");
  canvas.width = canvas.height = PHOTO_SIZE;
  canvas.getContext("2d").drawImage(bitmap, (bitmap.width - side) / 2, (bitmap.height - side) / 2, side, side, 0, 0, PHOTO_SIZE, PHOTO_SIZE);
  bitmap.close?.();
  const encode = (type) => new Promise((resolve) => canvas.toBlob(resolve, type, 0.82));
  const webp = await encode("image/webp");
  const blob = webp?.type === "image/webp" ? webp : await encode("image/jpeg");
  if (!blob) throw new Error("encodage impossible");
  return blob;
}

async function uploadPhoto(file) {
  let blob;
  try {
    blob = await shrinkPhoto(file);
  } catch {
    return toast("Cette image ne peut pas être lue");
  }
  const response = await fetch("/api/account/photo", {
    method: "POST",
    headers: { Authorization: `Bearer ${store.get("session")}`, "Content-Type": blob.type },
    body: blob,
  }).catch(() => null);
  const data = await response?.json().catch(() => ({}));
  if (!response?.ok) return toast(data?.detail || "Le serveur ne répond pas");
  account.photo = data.photo;
  toast("Photo enregistrée");
  showAccount();
}

function photoSection(me) {
  const input = h("input", { type: "file", accept: "image/jpeg,image/png,image/webp", hidden: true,
    onchange: () => input.files[0] && uploadPhoto(input.files[0]) });
  const remove = async () => {
    try {
      await api("/api/account/photo/remove", { method: "POST" });
      account.photo = null;
      showAccount();
    } catch (error) {
      toast(error.message);
    }
  };
  return h("section", { class: "stack" },
    h("h2", {}, "Photo de profil"),
    h("p", { class: "muted" }, me.photo
      ? "Ta photo remplace ton avatar aux tables. Chacun peut choisir de ne pas voir les photos des autres."
      : "Une photo à la place de ton avatar, réduite sur ton téléphone avant l'envoi. Les autres joueurs la voient aux tables."),
    input,
    h("div", { class: "row" },
      h("button", { onclick: () => input.click() }, me.photo ? "Changer de photo" : "Choisir une photo"),
      me.photo && h("button", { class: "plain danger", onclick: remove }, "Retirer la photo")));
}

// ---------- Avatar ----------

let rewardsCache = null; // ce qui se gagne, et ce que ce compte a gagné (poker/cosmetics.py)

async function loadRewards(fresh = false) {
  if (rewardsCache && !fresh) return rewardsCache;
  try {
    rewardsCache = await api("/api/rewards");
  } catch {
    rewardsCache ??= { avatar: [] };
  }
  return rewardsCache;
}

const myAvatar = () => (account ? account.avatar : store.get("avatar")) || null;

// Le bouton de l'accueil : ton avatar, et de quoi le changer.
function avatarButton(refresh) {
  const code = myAvatar();
  return h("button", { type: "button", class: "avatar-pick", onclick: () => showAvatarEditor(refresh) },
    avatar({ name: account?.name || store.get("name") || "?", avatar: code, photo: account?.photo, frame: myFrame() }),
    h("span", {}, h("strong", {}, code ? "Ton avatar" : "Choisis ton avatar"),
      h("span", { class: "small muted" }, code ? "Touche pour le changer." : "Un visage à composer ou un personnage, vu de tous à la table.")));
}

async function showAvatarEditor(onSaved) {
  const rewards = await loadRewards(true);
  const lockOf = (key, value) => rewards.avatar.find((r) => r.trait === key && r.value === value && !r.open);
  const free = (key, value) => !lockOf(key, value);
  const current = myAvatar();
  // Deux façons d'avoir un avatar : un visage à composer, ou un personnage tout fait.
  let character = Avatars.characterOf(current);
  let tab = character === null ? "face" : "characters";
  let traits = Avatars.parse(character === null && current ? current : Avatars.random(free));
  const code = () => (tab === "characters" && character !== null ? `c-${character}` : Avatars.format(traits));
  const dialog = h("dialog", { class: "avatar-editor", "aria-label": "Ton avatar", onclose: () => dialog.remove() });
  const preview = h("div", { class: "avatar-preview" });
  const caption = h("p", { class: "avatar-caption" });
  const tabs = h("div", { class: "avatar-tabs", role: "tablist" });
  const rows = h("div", { class: "avatar-rows" });
  const option = ({ name, lock, picked, drawn, pick }) => h("button", {
    type: "button",
    class: `avatar-option${picked ? " picked" : ""}${lock ? " locked" : ""}`,
    title: lock ? `${name} : à gagner, ${lock.need}` : name,
    "aria-label": lock ? `${name}, à gagner : ${lock.need}` : name,
    "aria-pressed": String(picked),
    onclick: () => (lock ? toast(`${name} : à gagner, ${lock.need}`) : pick()),
  }, drawn, lock && h("span", { class: "lock", "aria-hidden": "true" }, "🔒"));
  const faceRows = () => Avatars.TRAITS.map(([key, label, names]) => h("fieldset", { class: "avatar-row" },
    h("legend", {}, label),
    h("div", { class: "avatar-options" }, names.map((name, value) => {
      const choice = { ...traits, [key]: value };
      return option({
        name, lock: lockOf(key, value), picked: traits[key] === value,
        drawn: Avatars.draw(Avatars.format(choice)),
        pick: () => { traits = choice; draw(); },
      });
    }))));
  const characterRows = () => Avatars.CATEGORIES.map(([category, label]) => h("fieldset", { class: "avatar-row" },
    h("legend", {}, label),
    h("div", { class: "avatar-options characters" }, Avatars.CHARACTERS.map((person, number) => person.category === category && option({
      name: person.name, lock: lockOf("character", number), picked: character === number,
      drawn: Avatars.draw(`c-${number}`),
      pick: () => { character = number; draw(); },
    })))));
  const draw = () => {
    preview.replaceChildren(Avatars.draw(code(), "Ton avatar"));
    caption.textContent = tab === "characters" && character !== null ? Avatars.CHARACTERS[character].name : "";
    tabs.replaceChildren(...[["face", "Visage"], ["characters", "Personnages"]].map(([key, label]) =>
      h("button", { type: "button", role: "tab", class: tab === key ? "picked" : "", "aria-selected": String(tab === key),
        onclick: () => { tab = key; if (key === "characters" && character === null) character = 0; draw(); } }, label)));
    rows.replaceChildren(...(tab === "characters" ? characterRows() : faceRows()));
  };
  const randomize = () => {
    if (tab === "face") traits = Avatars.parse(Avatars.random(free));
    else {
      const open = Avatars.CHARACTERS.map((_, number) => number).filter((number) => free("character", number));
      character = open[Math.floor(Math.random() * open.length)];
    }
    draw();
  };
  const save = async () => {
    const chosen = code();
    if (account) {
      try {
        const data = await api("/api/account/avatar", { method: "POST", body: { avatar: chosen } });
        account.avatar = data.avatar;
      } catch (error) {
        return toast(error.message);
      }
    }
    store.set("avatar", chosen);
    dialog.close();
    toast("Avatar enregistré");
    onSaved?.(chosen);
  };
  dialog.append(h("div", { class: "stack" },
    h("div", { class: "dialog-title" },
      h("h2", {}, "Ton avatar"),
      h("button", { class: "icon", "aria-label": "Fermer", onclick: () => dialog.close() }, icon("close"))),
    preview,
    caption,
    h("div", { class: "row" },
      h("button", { type: "button", onclick: randomize }, "Au hasard"),
      h("button", { type: "button", class: "main", onclick: save }, "Enregistrer")),
    tabs,
    rows,
    h("p", { class: "small muted" }, account
      ? "Ton avatar suit ton compte. Les éléments marqués d'un cadenas se gagnent en jouant."
      : "Ton avatar reste sur cet appareil. Les éléments marqués d'un cadenas se gagnent avec un compte, en jouant.")));
  draw();
  document.body.append(dialog);
  dialog.showModal();
}

// ---------- Apparence : tapis, cartes et cadre ----------

const mySkins = () => (account ? account.skins : store.get("skins")) || Skins.NONE;
const myFrame = () => Skins.parse(mySkins()).frame;

// Un aperçu de chaque choix, dessiné avec les vraies classes de la table.
function skinSample(key, value) {
  if (key === "felt") return h("div", { class: `skin-felt felt-${value}` }, h("div", { class: "felt", style: loopDelay() }));
  if (key === "back") return h("div", { class: `cards back-${value}` }, card(null), card(null));
  if (key === "deck") return h("div", { class: `cards deck-${value}` }, card("Ah"), card("Ks"));
  return avatar({ name: account?.name || store.get("name") || "?", avatar: myAvatar(), photo: account?.photo, frame: value });
}

async function showAppearance(onSaved) {
  const rewards = await loadRewards(true);
  const lockOf = (key, value) => (rewards.skins || []).find((r) => r.trait === key && r.value === value && !r.open);
  let values = Skins.parse(mySkins());
  const dialog = h("dialog", { class: "avatar-editor", "aria-label": "Apparence", onclose: () => { dialog.remove(); applyPrefs(); } });
  const preview = h("div");
  const families = h("div", { class: "skin-families" });
  const draw = () => {
    Skins.apply(Skins.format(values)); // toute la page sert d'aperçu
    preview.replaceChildren(h("div", { class: "skin-preview train-felt", style: loopDelay() },
      h("div", { class: "cards" }, card("As"), card("Kd"), card("Th"), card(null)),
      skinSample("frame", values.frame)));
    families.replaceChildren(...Skins.FAMILIES.map(([key, label, names]) => h("fieldset", { class: "avatar-row" },
      h("legend", {}, label),
      h("div", { class: "skin-options" }, names.map((name, value) => {
        const lock = lockOf(key, value);
        const picked = values[key] === value;
        return h("button", {
          type: "button",
          class: `skin-option${picked ? " picked" : ""}${lock ? " locked" : ""}`,
          "aria-label": lock ? `${name}, à gagner : ${lock.need}` : name,
          "aria-pressed": String(picked),
          onclick: () => {
            if (lock) return toast(`${name} : à gagner, ${lock.need}`);
            values = { ...values, [key]: value };
            draw();
          },
        }, skinSample(key, value), h("span", {}, name), lock && h("span", { class: "need" }, lock.need),
        lock && h("span", { class: "lock", "aria-hidden": "true" }, "🔒"));
      })))));
  };
  const save = async () => {
    const code = Skins.format(values);
    if (account) {
      try {
        const data = await api("/api/account/skins", { method: "POST", body: { skins: code } });
        account.skins = data.skins;
      } catch (error) {
        return toast(error.message);
      }
    } else {
      store.set("skins", code);
      // À une table : les autres voient le nouveau cadre tout de suite.
      if (state && socket?.readyState === WebSocket.OPEN) send({ type: "frame", frame: values.frame });
    }
    dialog.close();
    toast("Apparence enregistrée");
    onSaved?.(code);
  };
  dialog.append(h("div", { class: "stack" },
    h("div", { class: "dialog-title" },
      h("h2", {}, "Apparence"),
      h("button", { class: "icon", "aria-label": "Fermer", onclick: () => dialog.close() }, icon("close"))),
    preview,
    h("button", { type: "button", class: "main", onclick: save }, "Enregistrer"),
    families,
    h("p", { class: "small muted" }, account
      ? "Le tapis et les cartes ne changent que ta table. Le cadre de ton avatar se voit de tous. "
        + "Les skins marqués d'un cadenas se gagnent en montant de niveau ou avec un surnom, jamais en boutique."
      : "Tes choix restent sur cet appareil. Le cadre de ton avatar se voit de tous. "
        + "Les skins marqués d'un cadenas se gagnent avec un compte, en montant de niveau ou avec un surnom.")));
  draw();
  document.body.append(dialog);
  dialog.showModal();
}

function appearanceEntry(refresh) {
  return h("button", { class: "train-entry", onclick: () => showAppearance(refresh) },
    h("span", {}, h("strong", {}, "Apparence"), h("span", { class: "small muted" }, "Tapis, cartes et cadre d'avatar.")),
    icon("next"));
}

// Ce qu'un niveau ou un surnom vient d'ouvrir, d'après le catalogue du serveur.
function unlockedBy(rewards, needs) {
  const found = [];
  for (const item of rewards.avatar || []) {
    if (!needs.has(item.need)) continue;
    if (item.trait === "character") {
      const person = Avatars.CHARACTERS[item.value];
      if (person) found.push(`${person.name} (personnage)`);
      continue;
    }
    const trait = Avatars.TRAITS.find(([key]) => key === item.trait);
    if (trait) found.push(`${trait[2][item.value]} (avatar)`);
  }
  for (const item of rewards.skins || []) {
    if (!needs.has(item.need)) continue;
    const family = Skins.FAMILIES.find(([key]) => key === item.trait);
    if (family) found.push(`${family[2][item.value]} (${family[1].toLowerCase()})`);
  }
  for (const item of rewards.emotes || []) {
    if (needs.has(item.need) && SPECIAL_EMOTES[item.emote]) found.push(`${SPECIAL_EMOTES[item.emote].join(" ")} (réaction)`);
  }
  return found;
}

// Un niveau ou un surnom gagné : une vraie fête, avec ce qui vient de s'ouvrir.
async function showAward({ level, titles }) {
  if (!level && !titles.length) return;
  const needs = new Set([level && `niveau ${level}`, ...titles.map((title) => `surnom ${title}`)].filter(Boolean));
  const rewards = await loadRewards(true);
  const unlocked = unlockedBy(rewards, needs);
  sounds.fanfare();
  const dialog = h("dialog", { class: "award", "aria-label": "Récompense", onclose: () => dialog.remove() });
  const confetti = h("div", { class: "confetti", "aria-hidden": "true" },
    reducedMotion ? [] : Array.from({ length: 36 }, (_, i) => h("i", {
      style: `--x:${Math.random() * 100}%;--d:${(Math.random() * 0.9).toFixed(2)}s;--r:${Math.round(Math.random() * 720 - 360)}deg;`
        + `--c:${["#e0a84a", "#f2836a", "#7fb2e5", "#8fd18a", "#c39be8", "#faf8f2"][i % 6]}`,
    })));
  dialog.append(confetti, h("div", { class: "stack" },
    h("div", { class: "award-badge", "aria-hidden": "true" }, level ? "★" : "✦"),
    level && h("h2", {}, `Niveau ${level} !`),
    titles.length > 0 && h(level ? "p" : "h2", { class: level ? "award-title" : "" },
      titles.length > 1 ? `Nouveaux surnoms : ${listing(titles)}` : `Nouveau surnom : ${titles[0]}`),
    titles.length > 0 && h("p", { class: "small muted" }, "À porter depuis ton compte."),
    unlocked.length > 0 && h("div", { class: "award-unlocks" },
      h("p", { class: "small muted" }, "Tu viens de débloquer :"),
      h("ul", {}, unlocked.map((name) => h("li", {}, name)))),
    h("div", { class: "row" },
      unlocked.length > 0 ? h("button", { onclick: () => { dialog.close(); showAppearance(state ? render : null); } }, "Apparence") : h("span"),
      h("button", { class: "main", onclick: () => dialog.close() }, "Super !"))));
  document.body.append(dialog);
  dialog.showModal();
}

async function logout() {
  try {
    await api("/api/account/logout", { method: "POST" });
  } catch {
    // la session est oubliée sur l'appareil quand même
  }
  signedOut();
  toast("Tu es déconnecté");
  leaveAccount();
}

function confirmDelete() {
  const password = h("input", { type: "password", required: true, autocomplete: "current-password" });
  const remove = async (event) => {
    event.preventDefault();
    if (!password.reportValidity()) return;
    try {
      await api("/api/account/delete", { method: "POST", body: { password: password.value } });
      dialog.close();
      signedOut();
      toast("Ton compte et ses données sont supprimés");
      leaveAccount();
    } catch (error) {
      toast(error.message);
    }
  };
  const dialog = h("dialog", { onclose: () => dialog.remove() },
    h("form", { class: "stack", onsubmit: remove, noValidate: true },
      h("h2", {}, "Supprimer ton compte ?"),
      h("p", { class: "muted" }, "Ton compte, tes sessions et le bilan de tes parties seront effacés pour de bon."),
      h("label", {}, "Mot de passe", password),
      h("div", { class: "row" },
        h("button", { type: "button", onclick: () => dialog.close() }, "Annuler"),
        h("button", { class: "danger" }, "Supprimer"))));
  document.body.append(dialog);
  dialog.showModal();
}

// ---------- Résumé de soirée ----------

const formatDate = (when) => new Date(when).toLocaleString("fr-FR", { weekday: "long", day: "numeric", month: "long", hour: "2-digit", minute: "2-digit" });

// « Ana », « Ana et Léo », « Ana, Léo et Zoé », puis « Ana, Léo et 4 autres ».
function listing(names, most = 3) {
  // Des équipes (« Ana et Léo ») : un « et » de plus les mélangerait, un point les sépare.
  if (names.some((name) => name.includes(" et "))) {
    if (names.length > most) return `${names.slice(0, most - 1).join(" · ")} · ${names.length - most + 1} autres`;
    return names.join(" · ");
  }
  if (names.length > most) return `${names.slice(0, most - 1).join(", ")} et ${names.length - most + 1} autres`;
  return names.length > 1 ? `${names.slice(0, -1).join(", ")} et ${names.at(-1)}` : names.join("");
}

function summaryFacts() {
  const { summary } = state;
  const best = Math.max(0, ...summary.ranking.map((line) => line.knockouts));
  const killers = summary.ranking.filter((line) => best && line.knockouts === best).map((line) => line.name);
  return [
    ["Plus gros pot", summary.biggest_pot && `${number(summary.biggest_pot.amount)} pour ${listing(summary.biggest_pot.names)}`],
    ["Plus gros tapis gagné", summary.biggest_all_in ? `${number(summary.biggest_all_in.amount)} par ${summary.biggest_all_in.name}` : "Aucun ce soir"],
    ["Le plus d'éliminations", killers.length ? `${listing(killers)} (${best})` : "Personne n'a été éliminé"],
  ];
}

function summaryText() {
  const sng = state.summary.mode === "sng";
  const lines = state.summary.ranking.map((line, index) => sng
    ? `${ordinal(line.place)} ${line.name}`
    : `${index + 1}. ${line.name} : ${signed(line.net)}`);
  const facts = summaryFacts().map(([title, text]) => `${title} : ${text}`);
  const tour = state.tournament;
  const title = tour ? `${tour.label}, ${plural(tour.entrants, "joueur")}`
    : `${sng ? "Sit and go" : "Soirée poker"}, ${plural(state.summary.hands, "main")}`;
  return [title, ...lines, "", ...facts, "", "Jetons fictifs."].join("\n");
}

function dateSection(isHost) {
  const date = state.next_date;
  const parts = [h("h2", {}, "La prochaine soirée")];
  if (date) {
    parts.push(h("p", {}, formatDate(date.when)),
      h("p", { class: "small muted" }, `Partants : ${date.yes.join(", ") || "personne pour l'instant"}${date.no.length ? `. Indisponibles : ${date.no.join(", ")}` : ""}`),
      !state.spectator && h("div", { class: "row" },
        h("button", { class: date.mine === true ? "main" : "", "aria-pressed": date.mine === true, onclick: () => send({ type: "vote", yes: true }) }, "Je viens"),
        h("button", { class: date.mine === false ? "main" : "", "aria-pressed": date.mine === false, onclick: () => send({ type: "vote", yes: false }) }, "Pas dispo")));
  } else if (!isHost) {
    parts.push(h("p", { class: "muted" }, "L'hôte peut proposer une date."));
  }
  if (isHost) {
    const input = h("input", { id: "date", type: "datetime-local", value: dateDraft, oninput: () => (dateDraft = input.value) });
    parts.push(h("label", {}, date ? "Changer la date" : "Proposer une date", input),
      h("button", { onclick: () => (input.value ? send({ type: "date", when: input.value }) : toast("Choisis une date")) }, "Proposer au groupe"));
  }
  return h("section", { class: "stack" }, parts);
}

let dateDraft = "";

function rankingTable(summary) {
  if (summary.mode === "sng") {
    return h("table", { class: "ranking places" },
      h("thead", {}, h("tr", {}, h("th", {}, "Place"), h("th", {}, duo() ? "Équipe" : "Joueur"), h("th", {}, "Pots gagnés"), h("th", {}, "Éliminés"))),
      h("tbody", {}, summary.ranking.map((line) => h("tr", { class: line.place === 1 ? "up" : "" },
        h("td", {}, ordinal(line.place)), h("td", {}, line.name), h("td", {}, line.wins), h("td", {}, line.knockouts)))));
  }
  return h("table", { class: "ranking" },
    h("thead", {}, h("tr", {}, h("th", {}, duo() ? "Équipe" : "Joueur"), h("th", {}, "Pots gagnés"), h("th", {}, "Éliminés"), h("th", {}, "Bilan"))),
    h("tbody", {}, summary.ranking.map((line) => h("tr", {},
      h("td", {}, line.name, line.left && h("span", { class: "small muted" }, " (parti)")),
      h("td", {}, line.wins), h("td", {}, line.knockouts),
      h("td", { class: line.net > 0 ? "up" : "" }, signed(line.net))))));
}

// Défi de l'entraîneur : le personnage a le dernier mot. Sans compte, la victoire se garde sur l'appareil.
function quoteView(quote) {
  if (!quote) return null;
  if (!quote.won && !account && state.challenge) {
    const local = new Set(localBeaten());
    local.add(state.challenge);
    store.set("beaten", JSON.stringify([...local]));
  }
  if (personaCache && !quote.won) personaCache = null; // la liste se rechargera avec la coche
  return h("figure", { class: "quote" },
    avatar({ name: quote.name, avatar: quote.avatar }),
    h("blockquote", {}, `« ${quote.text} »`, h("figcaption", { class: "small muted" }, quote.name)));
}

function showSummary() {
  const { summary } = state;
  const isHost = state.me === state.host;
  const focused = document.activeElement?.id;
  if (focused === "date" && document.querySelector(".summary") && isHost) {
    // Ne pas fermer le calendrier pendant que l'hôte choisit.
    const old = document.activeElement;
    old.addEventListener("blur", () => setTimeout(() => state?.state === "ended" && showSummary()), { once: true });
    return;
  }
  if (state.tournament) return showTournamentEnd();
  const sng = summary.mode === "sng";
  const myself = state.table.players.find((p) => p.pid === state.me);
  const myName = myself?.team_name ?? myself?.name;
  const mine = summary.ranking.find((line) => line.name === myName);
  const winner = summary.ranking[0];
  let headline = `${plural(summary.hands, "main jouée").replace("main jouées", "mains jouées")} avec des jetons fictifs.`;
  if (sng && winner) {
    const finish = !mine ? "" : duo() ? ` Votre équipe termine ${ordinal(mine.place)}.` : ` Tu termines ${ordinal(mine.place)}.`;
    headline = winner === mine
      ? (duo() ? "Votre équipe remporte le sit and go. Bravo !" : "Tu remportes le sit and go. Bravo !")
      : `${winner.name} ${many(winner.name) ? "remportent" : "remporte"} le sit and go.${finish}`;
  }
  app.replaceChildren(h("div", { class: "page summary" },
    h("header", { class: "stack" },
      h("h1", {}, state.challenge ? "Fin du défi" : sng ? "Fin du sit and go" : "Résumé de la soirée"),
      h("p", { class: "muted" }, headline)),
    quoteView(summary.quote),
    rankingTable(summary),
    reviewSection(),
    h("dl", { class: "facts" }, summaryFacts().map(([title, text]) => h("div", {}, h("dt", {}, title), h("dd", {}, text)))),
    h("button", { onclick: () => share(summaryText()) }, "Partager le résumé"),
    isHost
      ? h("button", { class: "main", onclick: () => send({ type: "rematch" }) }, "Revanche")
      : h("p", { class: "muted" }, "L'hôte peut lancer la revanche."),
    state.spectator && state.can_sit && h("button", { onclick: () => send({ type: "sit" }) }, "S'asseoir pour la revanche"),
    // Un défi de l'entraîneur : pas de prochaine soirée à fixer, mais un autre adversaire à choisir.
    state.challenge
      ? h("button", { onclick: () => { leave(); openTrainer(); } }, "Choisir un autre adversaire")
      : dateSection(isHost),
    h("button", { class: "plain danger", onclick: leave }, "Quitter la table")));
}

function showTournamentEnd() {
  const { summary, tournament: tour } = state;
  const winner = summary.ranking[0];
  const mine = tour.place;
  // Sans humain en course, les bots ne finissent pas le tournoi entre eux : leurs jetons les classent.
  const ending = summary.by_chips ? "Il ne restait que des bots : ils sont classés selon leurs jetons."
    : winner ? `${winner.name} remporte le tournoi.` : "Le tournoi est fini.";
  const headline = mine === 1 ? "Tu remportes le tournoi. Bravo !"
    : `${ending}${mine ? ` Tu termines ${ordinal(mine)} sur ${tour.entrants}.` : ""}`;
  app.replaceChildren(h("div", { class: "page summary" },
    h("header", { class: "stack" }, h("h1", {}, "Fin du tournoi"), h("p", { class: "muted" }, headline)),
    rankingTable(summary),
    h("dl", { class: "facts" }, summaryFacts().map(([title, text]) => h("div", {}, h("dt", {}, title), h("dd", {}, text)))),
    h("button", { onclick: () => share(summaryText()) }, "Partager le classement"),
    h("button", { class: "main", onclick: leave }, "Voir le tournoi")));
}

// ---------- Tournois ----------

const PARIS = "Europe/Paris";
const TOURNAMENT_FACTS = ["18 places, tables de 6", "1 500 jetons", "Niveaux de 5 minutes", "Gratuit, sans lot"];
let tournaments = null; // la dernière liste reçue du serveur
let tournamentShown = null; // l'id du tournoi affiché
let tournamentPoll = null; // la prochaine mise à jour de sa page
let tournamentTick = null; // le compte à rebours, chaque seconde
let clockSkew = 0; // l'heure du serveur moins celle de l'appareil, en ms

const serverNow = () => Date.now() + clockSkew;
const capitalize = (text) => text.charAt(0).toUpperCase() + text.slice(1);

function syncClock(now) {
  if (now) clockSkew = Date.parse(now) - Date.now();
}

// « ce soir », « aujourd'hui », « demain », « lundi 21 décembre » : l'heure est déjà dans le nom.
function tournamentDay(item) {
  const day = (date) => date.toLocaleDateString("fr-FR", { timeZone: PARIS });
  const start = new Date(item.starts);
  if (day(start) === day(new Date(serverNow()))) {
    return parseInt(item.label.replace(/^Tournoi de /, ""), 10) >= 18 ? "ce soir" : "aujourd'hui";
  }
  if (day(start) === day(new Date(serverNow() + 86400000))) return "demain";
  return start.toLocaleDateString("fr-FR", { weekday: "long", day: "numeric", month: "long", timeZone: PARIS });
}

const registrations = (count) => (count ? plural(count, "inscription") : "aucune inscription");

function countdown(item) {
  const seconds = Math.max(0, Math.round((Date.parse(item.starts) - serverNow()) / 1000));
  if (seconds < 60) return seconds ? `départ dans ${seconds} s` : "départ imminent";
  const minutes = Math.round(seconds / 60);
  if (minutes < 60) return `départ dans ${minutes} min`;
  const rest = minutes % 60;
  return `départ dans ${Math.floor(minutes / 60)} h${rest ? ` ${String(rest).padStart(2, "0")}` : ""}`;
}

async function loadTournaments() {
  const data = await api("/api/tournaments");
  syncClock(data.now);
  tournaments = data.tournaments;
  return tournaments;
}

// Celui de l'accueil : le sien qui a commencé, sinon celui qui se joue, le prochain, le dernier fini.
function featured(items) {
  return items.find((t) => t.table) || items.find((t) => t.state === "running")
    || items.find((t) => t.state === "open") || [...items].reverse().find((t) => t.state === "finished");
}

function tournamentEntry() {
  const slot = h("div", { class: "tournament-slot" });
  const fill = (items) => {
    const item = items && featured(items);
    slot.replaceChildren(...(item ? [tournamentCard(item)] : []));
  };
  fill(tournaments);
  loadTournaments().then(fill).catch(() => {});
  return slot;
}

function tournamentCard(item) {
  let text;
  if (item.table) text = "Il a commencé : rejoins ta table";
  else if (item.state === "running") text = `En cours · ${item.alive} en course sur ${item.entrants}`;
  else if (item.state === "finished") text = item.place ? `Fini · tu termines ${ordinal(item.place)}` : `Fini · ${item.winner} gagne`;
  else text = `${capitalize(tournamentDay(item))} · ${item.mine ? "ta place est réservée" : registrations(item.registered)}`;
  return h("button", { class: `train-entry tournament-entry${item.table ? " live" : ""}`, onclick: () => openTournament(item.id) },
    h("span", {}, h("strong", {}, item.label), h("span", { class: "small muted" }, text)),
    icon("next"));
}

function openTournament(id) {
  history.pushState({ tournament: id }, "", `/tournoi/${id}`);
  showTournament(id);
}

function leaveTournament() {
  stopTournament();
  if (history.state?.tournament) {
    history.back(); // popstate ramène à l'accueil
  } else {
    history.replaceState(null, "", "/");
    showHome();
  }
}

function stopTournament() {
  clearTimeout(tournamentPoll);
  clearInterval(tournamentTick);
  tournamentPoll = tournamentTick = tournamentShown = null;
}

// Depuis une table : la page du tournoi la remplace.
function goTournament(id, message) {
  if (code) store.remove(`token-${code}`);
  code = state = null;
  document.querySelectorAll("dialog").forEach((dialog) => dialog.close());
  history.replaceState(null, "", `/tournoi/${id}`);
  showTournament(id);
  if (message) toast(message);
}

async function showTournament(id, previous = null) {
  clearTimeout(tournamentPoll);
  tournamentShown = id;
  const page = (...children) => app.replaceChildren(h("div", { class: "page tournament" },
    trainHead("Tournoi", leaveTournament, "Retour à l'accueil"), ...children));
  if (!previous) {
    clearInterval(tournamentTick);
    page(h("p", { class: "muted" }, "Chargement…"));
  }
  let item;
  try {
    item = await api(`/api/tournaments/${id}`);
  } catch (error) {
    if (tournamentShown !== id || code) return;
    if (previous) {
      tournamentPoll = setTimeout(() => showTournament(id, previous), 10000); // hors ligne un moment
      return;
    }
    page(h("p", { class: "muted" }, error.message));
    return;
  }
  if (tournamentShown !== id || code) return; // on est parti entre-temps
  syncClock(item.now);
  if (previous?.state === "open" && item.table) {
    toast("Le tournoi commence !");
    enter(item.table, {}); // il démarre sous nos yeux : direction la table
    return;
  }
  renderTournament(item);
  if (item.state === "open" || item.state === "running") {
    const soon = item.state === "running" || Date.parse(item.starts) - serverNow() < 3 * 60000;
    tournamentPoll = setTimeout(() => showTournament(id, item), soon ? 4000 : 30000);
  }
}

function renderTournament(item) {
  const top = window.scrollY;
  app.replaceChildren(h("div", { class: "page tournament" },
    trainHead(item.label, leaveTournament, "Retour à l'accueil"),
    h("p", { class: "lead" }, tournamentStatus(item)),
    tournamentAction(item),
    h("ul", { class: "tags" }, TOURNAMENT_FACTS.map((fact) => h("li", {}, fact))),
    tournamentPeople(item)));
  window.scrollTo(0, top); // une mise à jour ne fait pas remonter la page
  clearInterval(tournamentTick);
  if (item.state === "open") {
    tournamentTick = setInterval(() => {
      const element = document.querySelector(".countdown");
      if (element) element.textContent = countdown(item);
    }, 1000);
  }
}

function tournamentStatus(item) {
  if (item.state === "open") return [capitalize(tournamentDay(item)), " · ", h("span", { class: "countdown" }, countdown(item))];
  if (item.state === "running") {
    const { level } = item;
    const ante = level.ante ? ` · ante ${number(level.ante)}` : "";
    return `Niveau ${level.number} · ${number(level.blinds[0])}/${number(level.blinds[1])}${ante} · ${item.alive} en course sur\u00a0${item.entrants}`;
  }
  if (item.state === "finished") return item.winner ? `Terminé · ${item.winner} gagne le tournoi` : "Terminé";
  return "Annulé";
}

function tournamentAction(item) {
  const note = (text) => h("p", { class: "box" }, text);
  const finish = item.place && note(`Tu termines ${ordinal(item.place)} sur ${item.entrants}.`);
  if (item.state === "running") {
    return item.table ? h("button", { class: "main", onclick: () => enter(item.table, {}) }, "Rejoindre ma table") : finish;
  }
  if (item.state !== "open") return finish;
  if (!store.get("session")) {
    return h("div", { class: "stack" },
      h("button", { class: "main", onclick: openAccount }, "Se connecter pour s'inscrire"),
      h("p", { class: "small muted" }, "Il faut un compte : il garde ta place et ton classement."));
  }
  if (item.mine) {
    return h("div", { class: "stack" },
      note("Ta place est réservée. Reviens à l'heure du départ : ta table t'attendra. Si tu n'es pas là, tes mains seront couchées."),
      h("button", { class: "plain", onclick: () => register(item, false) }, "Annuler mon inscription"));
  }
  if (item.registered >= item.seats) return note("Le tournoi est complet.");
  return h("button", { class: "main", onclick: () => register(item, true) }, "S'inscrire");
}

async function register(item, yes) {
  try {
    const fresh = await api(`/api/tournaments/${item.id}/${yes ? "register" : "unregister"}`, { method: "POST" });
    syncClock(fresh.now);
    if (tournamentShown === item.id) renderTournament(fresh);
    toast(yes ? "Inscription faite" : "Inscription annulée");
  } catch (error) {
    toast(error.message);
  }
}

function tournamentPeople(item) {
  if (item.state === "open") {
    return h("section", { class: "stack" },
      h("h2", {}, `Inscriptions · ${item.registered} sur ${item.seats}`),
      item.players.length
        ? h("ul", { class: "list" }, item.players.map((player) => h("li", {},
          h("span", { class: "who" }, avatar(player),
            h("span", {}, player.name, player.title && h("span", { class: "badge-line small" }, player.title))))))
        : h("p", { class: "muted" }, "Personne pour l'instant."),
      h("p", { class: "small muted" }, "Au départ, des bots prennent les places libres. Les tables s'équilibrent au fil des éliminations."));
  }
  const sections = [];
  if (item.tables?.length && !item.table) {
    sections.push(h("section", { class: "stack" }, h("h2", {}, "Tables"),
      h("ul", { class: "list" }, item.tables.map((table) => h("li", {},
        h("span", {}, h("strong", {}, `Table ${table.number}`), h("span", { class: "small muted" }, ` · ${plural(table.players, "joueur")}`)),
        h("button", { class: "small", onclick: () => enter(table.code, {}) }, "Regarder"))))));
  }
  if (item.standings?.length) {
    sections.push(h("section", { class: "stack" }, h("h2", {}, "Classement"),
      h("ol", { class: "list standings" }, item.standings.map((line, index) => h("li", { class: line.place === 1 ? "up" : "" },
        h("span", { class: "who" }, h("span", { class: "rank" }, line.place ? ordinal(line.place) : String(index + 1)), line.name),
        line.chips !== undefined && h("span", { class: "small muted" }, `${number(line.chips)}${line.table ? ` · table ${line.table}` : ""}`))))));
  }
  return sections;
}

// ---------- Démarrage ----------

// Le doigt sur le curseur de mise : la table attend qu'il se lève pour se redessiner,
// sinon le curseur serait remplacé en plein geste. Un nouveau tour passe quand même.
let sliding = null; // le tour pendant lequel le curseur est tenu
let renderLater = false;

function releaseSlider() {
  if (sliding === null) return;
  sliding = null;
  if (renderLater) {
    renderLater = false;
    render();
  }
}
for (const type of ["pointerup", "pointercancel"]) addEventListener(type, releaseSlider);

function render() {
  if (!state) return;
  if (sliding !== null && state.state === "playing" && state.turn_id === sliding) {
    renderLater = true;
    return;
  }
  sliding = null;
  renderLater = false;
  if (state.state !== "playing") {
    dealHand = null; // une revanche repart de la main 1
    freshView = false; // la première main sera distribuée sous nos yeux
    lastRender = null;
  }
  if (state.state === "lobby") showLobby();
  else if (state.state === "ended") showSummary();
  else showGame();
}

applyPrefs();

// Depuis "localhost", le lien d'invitation doit utiliser l'adresse Wi-Fi.
if (["localhost", "127.0.0.1"].includes(location.hostname)) {
  fetch("/api/lan").then((r) => r.json()).then(({ address }) => {
    if (address) inviteBase = `http://${address}:${location.port}`;
    if (state?.state === "lobby") render();
  }).catch(() => {});
}

const invitation = location.pathname.match(/^\/t\/([A-Za-z0-9]{6})$/);
if (invitation) {
  code = invitation[1].toUpperCase();
  if (store.get(`token-${code}`)) connect();
  else showJoin();
} else if (location.pathname === "/compte") {
  showAccount();
} else if (/^\/tournoi\/\d+$/.test(location.pathname)) {
  showTournament(Number(location.pathname.split("/")[2]));
} else if (location.pathname === "/entrainement") {
  const theme = new URLSearchParams(location.search).get("theme");
  history.replaceState(null, "", "/entrainement");
  if (theme && store.get("adult") === "1") {
    loadThemes().then((found) => (found.some((t) => t.key === theme) ? startTraining(theme) : showTrainer())).catch(showTrainer);
  } else {
    showTrainer();
  }
} else {
  showHome();
}

// Une session gardée : le compte s'affiche dès que le serveur l'a reconnue.
if (store.get("session") && location.pathname !== "/compte") {
  checkAccount().then((data) => {
    const typing = document.activeElement?.matches("input, textarea");
    if (!data || code || typing) return;
    if (location.pathname === "/") showHome();
    else if (invitation && !store.get(`token-${invitation[1].toUpperCase()}`)) showJoin();
  });
}
