// L'interface. Elle affiche l'état envoyé par le serveur et lui renvoie les
// actions du joueur. Aucune règle du poker n'est décidée ici.
"use strict";

const app = document.getElementById("app");
const SUITS = { c: "♣", d: "♦", h: "♥", s: "♠" };
const SUIT_NAMES = { c: "trèfle", d: "carreau", h: "cœur", s: "pique" };
const RANKS = { T: "10" }; // J, Q, K et A s'affichent tels quels
const PAUSE_AFTER = 2 * 60 * 60 * 1000; // pause proposée après 2 heures

// Place des adversaires autour de la table, en % (selon leur nombre).
const SEATS = {
  1: [[50, 13]],
  2: [[22, 15], [78, 15]],
  3: [[13, 42], [50, 13], [87, 42]],
  4: [[13, 58], [27, 14], [73, 14], [87, 58]],
  5: [[13, 70], [13, 33], [50, 13], [87, 33], [87, 70]],
  6: [[13, 78], [13, 45], [30, 13], [70, 13], [87, 45], [87, 78]],
  7: [[13, 84], [13, 57], [13, 30], [50, 12], [87, 30], [87, 57], [87, 84]],
  8: [[13, 87], [13, 61], [13, 35], [32, 12], [68, 12], [87, 35], [87, 61], [87, 87]],
};

let socket = null;
let state = null;
let code = null;
let retries = 0;
let quitting = false;
let raise = { turn: null, amount: 0 };
let startedAt = Date.now();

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
let dealHand = null;
let dealCursor = 0; // heure de la dernière carte prévue
let settleUntil = 0; // fin de toutes les animations en cours
let settleTimer = null;
let settling = false; // des cartes sont encore en route : on cache le résultat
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
  element.append(...children.flat(Infinity).filter((c) => c !== null && c !== false && c !== undefined));
  return element;
}

const number = (value) => value.toLocaleString("fr-FR");
const signed = (value) => (value > 0 ? "+" : "") + number(value);
// Les montants du jeu, en jetons ou en big blinds selon le choix du joueur.
function chips(value) {
  if (!inBlinds || !state?.table) return number(value);
  const blinds = value / state.table.blinds[1];
  return `${blinds.toLocaleString("fr-FR", { maximumFractionDigits: 1 })} BB`;
}
const plural = (count, word) => `${number(count)} ${word}${count > 1 ? "s" : ""}`;

// Le stockage peut être bloqué par le navigateur : l'app doit marcher sans.
const store = {
  get(key) { try { return localStorage.getItem(key); } catch { return null; } },
  set(key, value) { try { localStorage.setItem(key, value); } catch { /* tant pis */ } },
  remove(key) { try { localStorage.removeItem(key); } catch { /* tant pis */ } },
};

let inBlinds = store.get("unit") === "bb";

let toastTimer;
function toast(text) {
  const box = document.getElementById("toast");
  box.textContent = text;
  box.classList.add("on");
  clearTimeout(toastTimer);
  toastTimer = setTimeout(() => box.classList.remove("on"), 3500);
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
  const full = url ? `${text} ${url}` : text;
  try {
    await navigator.clipboard.writeText(full);
    toast("Copié");
  } catch {
    // Sans HTTPS, le navigateur bloque la copie : ancienne méthode.
    const area = h("textarea", { value: full, style: "position:fixed;opacity:0" });
    document.body.append(area);
    area.select();
    const copied = document.execCommand("copy");
    area.remove();
    toast(copied ? "Copié" : "Copie impossible, sélectionne le lien à la main");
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
  current.onopen = () => current.send(JSON.stringify({ code, token: store.get(`token-${code}`), ...extra }));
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
      state = data;
      levelDeadline = Date.now() + (data.level?.next_in ?? 0) * 1000;
      render();
      tickLevel();
    } else if (data.type === "error") {
      toast(data.message);
      render();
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
  goHome("Tu as quitté la table");
}

// ---------- Accueil ----------

function nameFields() {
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
      return { name: name.value.trim(), adult: adult.checked };
    },
    valid() {
      if (!name.value.trim()) name.value = "";
      return name.reportValidity() && adult.reportValidity();
    },
  };
}

function enter(roomCode, identity) {
  code = roomCode;
  quitting = false;
  startedAt = Date.now();
  connect(identity);
}

function showHome() {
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
      h("h1", {}, "Poker entre amis"),
      h("p", { class: "muted" }, "Texas Hold'em, de 2 à 9 joueurs, avec des jetons fictifs.")),
    h("div", { class: "stack" },
      ...identity.elements,
      h("button", { class: "main", onclick: create }, "Créer une table"),
      h("p", { class: "small muted" }, "Tu choisiras la partie libre ou le sit and go dans le salon.")),
    h("div", { class: "or" }, "ou"),
    h("form", { class: "stack", onsubmit: join, noValidate: true },
      h("label", {}, "Code de la table", codeInput),
      h("button", {}, "Rejoindre"))));
}

function showJoin() {
  const identity = nameFields();
  const join = (event) => {
    event.preventDefault();
    if (identity.valid()) enter(code, identity.read());
  };
  app.replaceChildren(h("form", { class: "page home", onsubmit: join, noValidate: true },
    h("header", { class: "stack" }, h("h1", {}, "On t'attend à la table"), h("p", { class: "code" }, code)),
    h("div", { class: "stack" }, ...identity.elements, h("button", { class: "main" }, "Rejoindre la table"))));
}

function showMessage(title, text, button, action) {
  app.replaceChildren(h("div", { class: "page home" },
    h("h1", {}, title), h("p", { class: "muted" }, text), h("button", { class: "main", onclick: action }, button)));
}

// ---------- Salon ----------

let inviteBase = location.origin;

function status(player) {
  if (player.bot) return "Bot";
  if (!player.online) return "Déconnecté";
  return player.pid === state.host ? "Hôte" : "Prêt";
}

const SPEEDS = { 3: "Hyper", 5: "Turbo", 10: "Normal" };
const ordinal = (place) => `${place}${place === 1 ? "er" : "e"}`;

function settingsText(settings) {
  const blinds = settings.mode === "sng" || settings.rising
    ? `blinds qui montent toutes les ${settings.level_time} minutes (${SPEEDS[settings.level_time]})`
    : "blinds 10 / 20";
  return `${number(settings.stack)} jetons chacun, ${blinds}, ${settings.turn_time} secondes par tour.`;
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
  return h("section", { class: "stack" },
    h("h2", {}, "Réglages"),
    choice("Mode", [["free", "Partie libre"], ["sng", "Sit and go"]], settings.mode, pick("mode")),
    h("p", { class: "small muted" }, sng
      ? "Pas de recharge, blinds qui montent : le dernier joueur avec des jetons gagne. Départ quand la table est pleine ou lancé par toi."
      : "Recharge gratuite quand tu n'as plus de jetons. Tu décides quand la partie s'arrête."),
    choice("Jetons de départ", [1000, 1500, 2000, 5000].map((v) => [v, number(v)]), settings.stack, pick("stack")),
    choice("Temps par tour", [20, 30, 60].map((v) => [v, `${v} s`]), settings.turn_time, pick("turn_time")),
    !sng && choice("Blinds", [[false, "Fixes, 10 / 20"], [true, "Qui montent"]], settings.rising, pick("rising")),
    (sng || settings.rising) && choice("Vitesse des blinds", [3, 5, 10].map((v) => [v, `${SPEEDS[v]} · ${v} min`]), settings.level_time, pick("level_time")));
}

function showLobby() {
  const url = `${inviteBase}/t/${state.code}`;
  const isHost = state.me === state.host;
  const ready = state.table.players.filter((p) => p.online).length;
  app.replaceChildren(h("div", { class: "page" },
    h("header", { class: "stack" },
      h("h1", {}, "Invite tes amis"),
      h("p", { class: "code" }, state.code),
      h("p", { class: "link small muted" }, url),
      h("button", { onclick: () => share("Rejoins ma table de poker :", url) }, "Partager le lien")),
    h("section", {},
      h("h2", {}, plural(state.table.players.length, "joueur")),
      h("ul", { class: "list" }, state.table.players.map((p) =>
        h("li", {}, h("span", {}, p.name + (p.pid === state.me ? " (toi)" : "")),
          isHost && p.bot
            ? h("button", { class: "plain danger small", "aria-label": `Retirer ${p.name}`, onclick: () => send({ type: "remove_bot", pid: p.pid }) }, "Retirer")
            : h("span", { class: "small muted" }, status(p))))),
      isHost && state.table.players.length < 9 && h("button", { onclick: () => send({ type: "add_bot" }) }, "Ajouter un bot")),
    isHost ? settingsPanel() : h("p", { class: "small muted" }, `${state.settings.mode === "sng" ? "Sit and go" : "Partie libre"} : ${settingsText(state.settings)}`),
    isHost
      ? h("button", { class: "main", disabled: ready < 2, onclick: () => send({ type: "start" }) }, ready < 2 ? "Il manque un joueur" : "Commencer la partie")
      : h("p", { class: "muted" }, "L'hôte va lancer la partie."),
    h("button", { class: "plain danger", onclick: leave }, "Quitter la table")));
}

// ---------- Table ----------

function card(value, extra = "") {
  if (!value) return h("div", { class: `card down ${extra}`, role: "img", "aria-label": "Carte cachée" });
  const [rank, suit] = value;
  const label = RANKS[rank] || rank;
  return h("div", { class: `card${"dh".includes(suit) ? " red" : ""} ${extra}`, role: "img", "aria-label": `${label} de ${SUIT_NAMES[suit]}` },
    h("div", { class: "face" }, label, h("span", {}, SUITS[suit])),
    h("div", { class: "back" }));
}

// ---------- Distribution animée ----------

const cardKey = (hand, owner, index) => `${hand}:${owner}:${index}`;

function plan(map, key, at) {
  map.set(key, at);
  settleUntil = Math.max(settleUntil, at + (map === flips ? FLIP_TIME : DEAL_TIME));
}

// Prévoit l'heure d'arrivée de chaque nouvelle carte, à la suite des autres.
function scheduleDeals(table) {
  const now = Date.now();
  if (dealHand !== table.hand_no) {
    deals.clear();
    flips.clear();
    dealHand = table.hand_no;
    dealCursor = 0;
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
  queue([0, 1].flatMap((i) => order.map((p) => cardKey(table.hand_no, p.pid, i))), DEAL_GAP);

  // À l'abattage, les cartes des adversaires se retournent. Après un tapis,
  // elles se retournent avant le reste du tableau, puis il sort lentement.
  const boardKeys = table.board.map((_, i) => cardKey(table.hand_no, "board", i));
  const runoutFrom = table.phase === "showdown" ? table.result.runout_from : null;
  const reveal = () => {
    const revealAt = Math.max(now, dealCursor);
    let revealed = false;
    for (const p of table.players) {
      if (!p.cards || p.pid === state.me) continue;
      p.cards.forEach((_, i) => {
        const key = cardKey(table.hand_no, p.pid, i);
        if (flips.has(key)) return;
        if (instant) return flips.set(key, 0);
        plan(flips, key, revealAt);
        revealed = true;
      });
    }
    if (revealed) dealCursor = revealAt + FLIP_TIME + RUNOUT_PAUSE;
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

function clock() {
  // Un délai positif : le temps de distribution, avant que le compte à rebours commence.
  return h("div", { class: "clock", style: `animation-duration:${state.turn_time}s;animation-delay:${(state.time_left - state.turn_time).toFixed(1)}s` });
}

const showResult = () => state.table.phase === "showdown" && !settling;

// ---------- Niveau des blinds ----------

let levelDeadline = 0; // heure (ms) du prochain niveau

function levelBadge() {
  const { level } = state;
  if (!level) return null;
  const ante = level.ante ? ` (${chips(level.ante)})` : "";
  return h("span", { class: "level small", title: "Niveau des blinds" },
    `Niv. ${level.number} · ${chips(level.blinds[0])}/${chips(level.blinds[1])}${ante}`,
    level.next && h("span", { class: "level-clock muted" }, ""));
}

function tickLevel() {
  const clock = document.querySelector(".level-clock");
  if (!clock || !state?.level?.next) return;
  if (!state.level.running) {
    clock.textContent = " · en pause";
    return;
  }
  const seconds = Math.max(0, Math.round((levelDeadline - Date.now()) / 1000));
  clock.textContent = ` · ${Math.floor(seconds / 60)}:${String(seconds % 60).padStart(2, "0")}`;
}
setInterval(tickLevel, 1000);

function playerTag(player) {
  if (showResult() && state.table.result.hands[player.pid]) return state.table.result.hands[player.pid];
  if (!player.online) return "Déconnecté";
  if (player.away) return "Absent";
  if (player.bet) return [`${player.last} `, h("b", {}, chips(player.bet))];
  if (player.place) return `Éliminé · ${ordinal(player.place)}`;
  if (!player.in_hand) return player.stack ? "Prochaine main" : "Sans jetons";
  return player.last;
}

function plate(player) {
  const isTurn = state.table.turn === player.pid;
  let stack = player.stack;
  if (state.table.phase === "showdown" && settling) {
    // Le gain n'apparaît qu'une fois toutes les cartes posées.
    stack -= state.table.result.winners.find((w) => w.pid === player.pid)?.amount ?? 0;
  }
  return h("div", { class: "plate" },
    h("div", { class: "name" }, player.name),
    h("div", { class: "chips" }, player.all_in || (settling && stack === 0 && player.in_hand && !player.folded) ? "All-in" : chips(stack)),
    isTurn && clock());
}

function seatClass(player) {
  const won = showResult() && state.table.result.winners.some((w) => w.pid === player.pid);
  return [
    state.table.turn === player.pid && "turn",
    won && "winner",
    (player.folded || !player.in_hand) && "out",
  ].filter(Boolean).join(" ");
}

function seat(player, [x, y], dealt) {
  const cards = player.in_hand && !player.folded
    ? h("div", { class: `cards${player.cards ? " shown" : ""}` }, (player.cards || [null, null]).map((c, i) => dealt(c, player.pid, i)))
    : h("div", { class: "cards" });
  return h("div", { class: `seat ${seatClass(player)}`, style: `left:${x}%;top:${y}%` },
    cards, plate(player), h("div", { class: "tag" }, playerTag(player)),
    player.seat === state.table.button && h("div", { class: "dealer", title: "Bouton" }, "D"));
}

function centerMessage() {
  const { phase, result } = state.table;
  if (state.paused && !settling) return h("p", { class: "message" }, "Pause : il faut 2 joueurs présents avec des jetons.");
  if (phase !== "showdown" || settling) return null;
  return h("p", { class: "message" }, result.winners.map((w, index) =>
    [index > 0 && h("br"), h("b", {}, w.name), ` gagne ${chips(w.amount)}`, w.hand && ` (${w.hand.toLowerCase()})`]));
}

function showGame() {
  const { table } = state;
  const me = table.players.find((p) => p.pid === state.me);
  const others = [...table.players.filter((p) => p.seat > me.seat), ...table.players.filter((p) => p.seat < me.seat)];
  const places = SEATS[others.length] || [];
  const pot = table.phase === "showdown" ? table.result.pot : table.pot;

  scheduleDeals(table);
  const moving = [];
  const dealt = (value, owner, index) => {
    const element = card(value);
    moving.push({ element, key: cardKey(table.hand_no, owner, index) });
    return element;
  };
  const board = table.board.map((c, i) => dealt(c, "board", i));
  const mine = me.cards && me.in_hand ? me.cards.map((c, i) => dealt(c, me.pid, i)) : [];

  const focused = document.activeElement?.id;
  app.replaceChildren(h("div", { class: "game" },
    h("header", { class: "bar" },
      h("span", { class: "small muted" }, "Table ", h("strong", {}, state.code), state.ending && " · dernière main",
        state.alive && ` · ${plural(state.alive, "joueur")} en course`),
      levelBadge(),
      h("div", {},
        h("button", { class: "plain", onclick: showHistory }, "Historique"),
        h("button", { class: "plain", onclick: showMenu }, "Menu"))),
    h("section", { class: "arena", "aria-label": "Table" },
      h("div", { class: "felt" }),
      h("div", { class: "center" },
        h("div", { class: "deck", "aria-hidden": "true" }),
        h("div", { class: "pot" }, `Pot ${chips(pot)}`),
        h("div", { class: "cards" }, board),
        centerMessage()),
      others.map((p, index) => seat(p, places[index], dealt))),
    h("section", { class: `me ${seatClass(me)}`, "aria-label": "Ton jeu" },
      h("div", { class: "cards" }, mine),
      h("div", { class: "info" }, plate(me),
        h("div", { class: "tag" }, me.in_hand && !me.folded && table.my_hand && !settling ? table.my_hand : playerTag(me),
          me.seat === table.button && h("span", { class: "dealer", title: "Tu as le bouton" }, "D")))),
    h("section", { class: "controls", "aria-label": "Actions" }, controls(me))));
  playDeals(moving);
  if (focused) document.getElementById(focused)?.focus();
  fillHistory();
}

function controls(me) {
  const { table } = state;
  const legal = table.actions;
  const player = table.players.find((p) => p.pid === table.turn);

  if (settling && table.phase === "showdown") {
    return h("p", { class: "wait muted" }, "Les cartes sortent…");
  }
  if (me.away) {
    return [h("p", { class: "wait muted" }, "Tu es noté absent : tes mains sont couchées."),
      h("button", { class: "main", onclick: () => send({ type: "back" }) }, "Je suis là")];
  }
  if (!legal.fold) {
    if (me.place) {
      return h("p", { class: "wait muted" }, `Tu termines ${ordinal(me.place)}. La partie continue sans toi.`);
    }
    if (me.stack === 0 && !(table.turn && me.in_hand) && state.settings.mode !== "sng") {
      return [h("p", { class: "wait muted" }, "Tu n'as plus de jetons."),
        h("button", { class: "main", onclick: () => send({ type: "recharge" }) }, `Reprendre ${number(state.fresh_stack)} jetons gratuits`)];
    }
    let text = "La prochaine main arrive.";
    if (player) text = `${player.name} réfléchit.`;
    else if (state.paused) text = "La partie reprendra dès qu'un autre joueur revient.";
    return h("p", { class: "wait muted" }, text);
  }

  const act = (action, amount = 0) => {
    document.querySelectorAll(".controls button").forEach((b) => (b.disabled = true));
    send({ type: "action", action, amount, turn_id: state.turn_id });
  };
  const buttons = [
    h("button", { id: "fold", class: "danger", onclick: () => act("fold") }, "Fold"),
    legal.check
      ? h("button", { id: "check", onclick: () => act("check") }, "Check")
      : h("button", { id: "call", onclick: () => act("call") }, legal.call === me.stack ? "All-in" : "Call", h("br"), chips(legal.call)),
  ];
  const finish = (parts) => {
    // On ne joue pas avant d'avoir vu ses cartes arriver.
    if (settling) parts.flat(Infinity).forEach((part) => part?.querySelectorAll?.("button, input").forEach((b) => (b.disabled = true)));
    return parts;
  };
  if (!legal.raise) return finish([h("div", { class: "buttons" }, buttons)]);

  const { min, max } = legal.raise;
  if (raise.turn !== state.turn_id) raise = { turn: state.turn_id, amount: min };
  const opening = table.players.every((p) => p.bet === 0);
  const raiseButton = h("button", { id: "raise", class: "main", onclick: () => act("raise", raise.amount) });
  const slider = h("input", { id: "slider", type: "range", min, max, step: 1, value: raise.amount, "aria-label": "Montant de la mise" });
  const setAmount = (value) => {
    raise.amount = Math.round(Math.max(min, Math.min(max, value)));
    slider.value = raise.amount;
    const word = raise.amount === max ? "All-in" : opening ? "Bet" : "Raise to";
    raiseButton.replaceChildren(word, h("br"), chips(raise.amount));
  };
  slider.addEventListener("input", () => {
    const value = Number(slider.value);
    // On avance par grosse blind, sauf aux deux bouts du curseur.
    const blind = table.blinds[1];
    const rounded = value >= max - blind / 2 ? max : Math.round(value / blind) * blind;
    setAmount(rounded);
  });
  // Une relance de la taille du pot : on suit, puis on ajoute le pot.
  const base = me.bet + legal.call;
  const potAfterCall = table.pot + legal.call;
  const size = (label, value) => h("button", { onclick: () => setAmount(value) }, label);
  setAmount(raise.amount);
  return finish([
    min < max && h("div", { class: "sizes" },
      size("½ Pot", base + potAfterCall / 2), size("Pot", base + potAfterCall), slider, size("All-in", max)),
    h("div", { class: "buttons" }, buttons, raiseButton),
  ]);
}

// ---------- Historique des mains ----------

const STREETS = { preflop: "Preflop", flop: "Flop", turn: "Turn", river: "River" };
const STREET_CARDS = { preflop: [0, 0], flop: [0, 3], turn: [3, 4], river: [4, 5] };
let historyList = null;

function actionText(action) {
  const amount = chips(action.amount);
  const text = {
    small_blind: `posts small blind ${amount}`,
    big_blind: `posts big blind ${amount}`,
    ante: `posts ante ${amount}`,
    fold: "folds",
    check: "checks",
    call: `calls ${amount}`,
    bet: `bets ${amount}`,
    raise: `raises to ${amount}`,
    leave: "leaves the table",
  }[action.action] || action.action;
  return action.all_in ? `${text} (all-in)` : text;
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
  const mine = entry.players[state.me]?.cards;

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
      mine && h("span", { class: "small muted" }, "Tes cartes ", mini(mine)),
      board.length > 0 && h("span", { class: "small muted" }, "Tableau ", mini(board))),
    streets.map(({ street, actions }) => {
      const [from, to] = STREET_CARDS[street];
      return h("section", { class: "street" },
        h("h4", {}, STREETS[street], to > from && board.length >= to && mini(board.slice(from, to))),
        h("ol", {}, actions.map((a) => h("li", { class: a.player === state.me ? "self" : "" },
          h("b", {}, name(a.player)), " ", actionText(a)))));
    }),
    result && h("section", { class: "street" },
      result.showdown && h("h4", {}, "Showdown"),
      h("ol", {},
        Object.entries(result.hands).map(([pid, hand]) => h("li", {},
          h("b", {}, name(pid)), " shows ", mini(entry.players[pid]?.cards || []), ` ${hand.toLowerCase()}`)),
        result.winners.map((w) => h("li", { class: "won" },
          h("b", {}, w.name), ` gagne ${chips(w.amount)}`, w.hand && ` (${w.hand.toLowerCase()})`)))));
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
      h("button", { class: "plain", onclick: () => dialog.close() }, "Fermer")),
    historyList);
  fillHistory();
  document.body.append(dialog);
  dialog.showModal();
}

function showMenu() {
  const isHost = state.me === state.host;
  const dialog = h("dialog", { "aria-label": "Menu", onclose: () => dialog.remove() });
  const close = (action) => () => { dialog.close(); action?.(); };
  dialog.append(h("div", { class: "stack" },
    h("h2", {}, `Table ${state.code}`),
    h("button", { onclick: close(() => share("Rejoins ma table de poker :", `${inviteBase}/t/${state.code}`)) }, "Inviter un ami"),
    h("button", { onclick: close(() => {
      inBlinds = !inBlinds;
      store.set("unit", inBlinds ? "bb" : "chips");
      render();
      fillHistory();
    }) }, inBlinds ? "Montants en jetons" : "Montants en big blinds"),
    isHost && h("div", { class: "row" },
      h("button", { onclick: close(() => send({ type: "add_bot" })), disabled: state.table.players.length >= 9 }, "Ajouter un bot"),
      h("button", { onclick: close(() => send({ type: "remove_bot" })), disabled: !state.table.players.some((p) => p.bot) }, "Retirer un bot")),
    isHost && h("button", { onclick: close(() => send({ type: "end" })), disabled: state.ending }, "Terminer après cette main"),
    h("button", { class: "danger", onclick: close(leave) }, "Quitter la table"),
    h("button", { class: "plain", onclick: close() }, "Retour au jeu")));
  document.body.append(dialog);
  dialog.showModal();
}

// ---------- Résumé de soirée ----------

const formatDate = (when) => new Date(when).toLocaleString("fr-FR", { weekday: "long", day: "numeric", month: "long", hour: "2-digit", minute: "2-digit" });

function summaryFacts() {
  const { summary } = state;
  const best = Math.max(0, ...summary.ranking.map((line) => line.knockouts));
  const killers = summary.ranking.filter((line) => best && line.knockouts === best).map((line) => line.name);
  return [
    ["Plus gros pot", summary.biggest_pot && `${number(summary.biggest_pot.amount)} pour ${summary.biggest_pot.names.join(" et ")}`],
    ["Plus gros tapis gagné", summary.biggest_all_in ? `${number(summary.biggest_all_in.amount)} par ${summary.biggest_all_in.name}` : "Aucun ce soir"],
    ["Le plus d'éliminations", killers.length ? `${killers.join(" et ")} (${best})` : "Personne n'a été éliminé"],
  ];
}

function summaryText() {
  const sng = state.summary.mode === "sng";
  const lines = state.summary.ranking.map((line, index) => sng
    ? `${ordinal(line.place)} ${line.name}`
    : `${index + 1}. ${line.name} : ${signed(line.net)}`);
  const facts = summaryFacts().map(([title, text]) => `${title} : ${text}`);
  return [`${sng ? "Sit and go" : "Soirée poker"}, ${plural(state.summary.hands, "main")}`, ...lines, "", ...facts, "", "Jetons fictifs."].join("\n");
}

function dateSection(isHost) {
  const date = state.next_date;
  const parts = [h("h2", {}, "La prochaine soirée")];
  if (date) {
    parts.push(h("p", {}, formatDate(date.when)),
      h("p", { class: "small muted" }, `Partants : ${date.yes.join(", ") || "personne pour l'instant"}${date.no.length ? `. Indisponibles : ${date.no.join(", ")}` : ""}`),
      h("div", { class: "row" },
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
  app.replaceChildren(h("div", { class: "page summary" },
    h("header", { class: "stack" }, h("h1", {}, "Résumé de la soirée"), h("p", { class: "muted" }, `${plural(summary.hands, "main jouée").replace("main jouées", "mains jouées")} avec des jetons fictifs.`)),
    summary.mode === "sng"
      ? h("table", { class: "ranking" },
        h("thead", {}, h("tr", {}, h("th", {}, "Place"), h("th", {}, "Joueur"), h("th", {}, "Pots gagnés"), h("th", {}, "Éliminés"))),
        h("tbody", {}, summary.ranking.map((line) => h("tr", { class: line.place === 1 ? "up" : "" },
          h("td", {}, ordinal(line.place)), h("td", {}, line.name), h("td", {}, line.wins), h("td", {}, line.knockouts)))))
      : h("table", { class: "ranking" },
        h("thead", {}, h("tr", {}, h("th", {}, "Joueur"), h("th", {}, "Pots gagnés"), h("th", {}, "Éliminés"), h("th", {}, "Bilan"))),
        h("tbody", {}, summary.ranking.map((line) => h("tr", {},
          h("td", {}, line.name, line.left && h("span", { class: "small muted" }, " (parti)")), h("td", {}, line.wins), h("td", {}, line.knockouts),
          h("td", { class: line.net > 0 ? "up" : "" }, signed(line.net)))))),
    h("dl", { class: "facts" }, summaryFacts().map(([title, text]) => h("div", {}, h("dt", {}, title), h("dd", {}, text)))),
    h("button", { onclick: () => share(summaryText()) }, "Partager le résumé"),
    isHost
      ? h("button", { class: "main", onclick: () => send({ type: "rematch" }) }, "Revanche")
      : h("p", { class: "muted" }, "L'hôte peut lancer la revanche."),
    dateSection(isHost),
    h("button", { class: "plain danger", onclick: leave }, "Quitter la table")));
}

// ---------- Démarrage ----------

function render() {
  if (!state) return;
  if (state.state !== "playing") {
    dealHand = null; // une revanche repart de la main 1
    freshView = false; // la première main sera distribuée sous nos yeux
  }
  if (state.state === "lobby") showLobby();
  else if (state.state === "ended") showSummary();
  else showGame();
}

setInterval(() => {
  if (state?.state === "playing" && Date.now() - startedAt > PAUSE_AFTER) {
    startedAt = Date.now();
    toast("Tu joues depuis 2 heures. Et si tu faisais une pause ?");
  }
}, 60_000);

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
} else {
  showHome();
}
