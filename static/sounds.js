// Les sons du jeu. Ils sont fabriqués par le navigateur (Web Audio) : aucun
// fichier à télécharger, et aucun son repris d'une autre application.
"use strict";

const sounds = (() => {
  let context = null;
  let enabled = true;
  let noiseBuffer = null;

  function audio() {
    if (!enabled) return null;
    try {
      context ??= new (window.AudioContext || window.webkitAudioContext)();
      if (context.state === "suspended") context.resume();
      return context;
    } catch {
      return null;
    }
  }

  // Sur mobile, le son ne peut démarrer qu'après un geste du joueur.
  addEventListener("pointerdown", () => enabled && audio(), { capture: true });

  // Un volume qui monte très vite puis s'éteint.
  function envelope(ctx, at, attack, decay, peak) {
    const gain = ctx.createGain();
    gain.gain.setValueAtTime(0.0001, at);
    gain.gain.exponentialRampToValueAtTime(peak, at + attack);
    gain.gain.exponentialRampToValueAtTime(0.0001, at + attack + decay);
    gain.connect(ctx.destination);
    return gain;
  }

  function tone(frequency, { delay = 0, type = "sine", attack = 0.005, decay = 0.15, peak = 0.15, to = null } = {}) {
    const ctx = audio();
    if (!ctx) return;
    const at = ctx.currentTime + Math.max(0, delay);
    const oscillator = ctx.createOscillator();
    oscillator.type = type;
    oscillator.frequency.setValueAtTime(frequency, at);
    if (to) oscillator.frequency.exponentialRampToValueAtTime(to, at + attack + decay);
    oscillator.connect(envelope(ctx, at, attack, decay, peak));
    oscillator.start(at);
    oscillator.stop(at + attack + decay + 0.05);
  }

  function noise({ delay = 0, decay = 0.05, peak = 0.2, frequency = 3000, q = 1, type = "bandpass" } = {}) {
    const ctx = audio();
    if (!ctx) return;
    if (!noiseBuffer) {
      noiseBuffer = ctx.createBuffer(1, ctx.sampleRate / 2, ctx.sampleRate);
      const data = noiseBuffer.getChannelData(0);
      for (let i = 0; i < data.length; i++) data[i] = Math.random() * 2 - 1;
    }
    const at = ctx.currentTime + Math.max(0, delay);
    const source = ctx.createBufferSource();
    source.buffer = noiseBuffer;
    const filter = ctx.createBiquadFilter();
    filter.type = type;
    filter.frequency.value = frequency;
    filter.Q.value = q;
    source.connect(filter);
    filter.connect(envelope(ctx, at, 0.002, decay, peak));
    source.start(at, Math.random() * 0.3);
    source.stop(at + decay + 0.05);
  }

  return {
    get enabled() { return enabled; },
    set enabled(value) { enabled = value; },
    // Une carte qui glisse sur le tapis.
    card(delay = 0) { noise({ delay, decay: 0.05, peak: 0.12, frequency: 2400, q: 0.7 }); },
    // Deux jetons qui s'entrechoquent.
    chips(delay = 0) {
      noise({ delay, decay: 0.025, peak: 0.22, frequency: 5200, q: 8 });
      noise({ delay: delay + 0.05, decay: 0.03, peak: 0.16, frequency: 4400, q: 8 });
    },
    // Deux petits coups sur la table.
    check() {
      tone(150, { decay: 0.07, peak: 0.25, to: 80 });
      tone(150, { delay: 0.11, decay: 0.07, peak: 0.2, to: 80 });
    },
    fold() { noise({ decay: 0.16, peak: 0.07, frequency: 900, q: 0.5, type: "lowpass" }); },
    // C'est ton tour.
    turn() {
      tone(660, { decay: 0.16, peak: 0.07, type: "triangle" });
      tone(990, { delay: 0.11, decay: 0.26, peak: 0.07, type: "triangle" });
    },
    tick() { tone(1250, { decay: 0.035, peak: 0.04, type: "square" }); },
    win() {
      [523, 659, 784, 1047].forEach((frequency, i) =>
        tone(frequency, { delay: i * 0.085, decay: 0.32, peak: 0.07, type: "triangle" }));
    },
    emote() { tone(880, { decay: 0.08, peak: 0.05, to: 1320, type: "sine" }); },
    // Une cascade de jetons, plus longue quand le pot est gros.
    shower(strength = 1) {
      for (let i = 0; i < 4 + strength * 4; i++) this.chips(0.08 + i * 0.07 + Math.random() * 0.03);
    },
    // Une fanfare courte : niveau ou surnom gagné.
    fanfare() {
      [392, 523, 659, 784, 1047, 1319].forEach((frequency, i) =>
        tone(frequency, { delay: i * 0.09, decay: i === 5 ? 0.7 : 0.25, peak: 0.07, type: "triangle" }));
      tone(1568, { delay: 0.6, decay: 0.9, peak: 0.04, type: "sine" });
    },
  };
})();
