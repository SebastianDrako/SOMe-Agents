import m from "mithril";
let step = 1, city = "";
m.mount(document.getElementById("root"), { view: () => step === 1
  ? m("div", [m("p", "Paso 1 de 2: elige ciudad"), ["Bogotá", "Lima"].map(c => m("a", { onclick: () => { city = c; step = 2; } }, c))])
  : m("div", [m("p", `Paso 2 de 2: ${city}`), m("a", { onclick: () => { window.__did = city; } }, "Finalizar"), m("a", { onclick: () => { step = 1; } }, "Volver")]) });
