// Les skins : le tapis, le dos et les faces des cartes, le cadre de l'avatar.
// Un code de 4 nombres, « 2-1-0-1 », dans l'ordre de SKIN_TRAITS (poker/cosmetics.py).
// Le dessin est en CSS (static/style.css) : ce fichier ne fait que les nommer et
// poser les classes. Seul le cadre se voit des autres joueurs.
"use strict";

const Skins = (() => {
  const FAMILIES = [
    ["felt", "Tapis", ["Émeraude", "Minuit", "Bordeaux", "Ardoise", "Lagon", "Velours", "Cuir et or", "Aurore", "Braise"]],
    ["back", "Dos des cartes", ["Rayures", "Grenat", "Pois", "Soleil", "Rose des vents", "Couronne", "Constellation"]],
    ["deck", "Faces des cartes", ["Classique", "Gros chiffres", "Ivoire", "Nuit"]],
    ["frame", "Cadre de l'avatar", ["Aucun", "Argent", "Or", "Halo du maître", "Éclair", "Orage", "Lauriers"]],
  ];
  const NONE = FAMILIES.map(() => 0).join("-");

  // Les choix d'un code, ou ceux de départ s'il est faux.
  function parse(code) {
    const parts = String(code || "").split("-").map(Number);
    const ok = parts.length === FAMILIES.length
      && parts.every((value, i) => Number.isInteger(value) && value >= 0 && value < FAMILIES[i][2].length);
    return Object.fromEntries(FAMILIES.map(([key], i) => [key, ok ? parts[i] : 0]));
  }

  const format = (values) => FAMILIES.map(([key]) => values[key] || 0).join("-");

  // Pose les classes du tapis et des cartes sur la page : felt-2, back-1, deck-0.
  function apply(code) {
    const values = parse(code);
    const body = document.body;
    for (const name of [...body.classList]) if (/^(felt|back|deck)-\d+$/.test(name)) body.classList.remove(name);
    for (const key of ["felt", "back", "deck"]) body.classList.add(`${key}-${values[key]}`);
  }

  return { FAMILIES, NONE, parse, format, apply };
})();
