import { h, render } from "preact";
import { useState } from "preact/hooks";
import htm from "htm";
const html = htm.bind(h);
const tabs = { Fechas: "Bogotá, 14 mar 2027 en el Movistar Arena", Discos: "Último álbum: Ruido Blanco (2026)", Prensa: "Contacto de prensa" };
function App() {
  const [t, setT] = useState("Fechas");
  return html`<div><div class="tabs">${Object.keys(tabs).map(k => html`<div class=${"tab" + (k === t ? " is-active" : "")} onClick=${() => setT(k)}>${k}</div>`)}</div>
    <div class="panel">${tabs[t]}</div></div>`;
}
render(html`<${App} />`, document.getElementById("root"));
