import { LitElement, html, css } from "lit";
class ShowCard extends LitElement {
  static properties = { show: { type: Object } };
  static styles = css`:host{display:block;border:1px solid #ccc;padding:8px}`;
  render() { return html`<slot name="title"></slot><span>${this.show.date}</span>
    <button @click=${() => { window.__did = this.show.id; this.dispatchEvent(new CustomEvent("pick", { bubbles: true, composed: true, detail: this.show.city })); }}>Comprar</button>`; }
}
customElements.define("show-card", ShowCard);
class TourApp extends LitElement {
  static properties = { shows: { state: true }, picked: { state: true } };
  constructor() { super(); this.shows = []; fetch("/api/tour?delay=200").then(r => r.json()).then(d => (this.shows = d)); }
  render() { return html`<div @pick=${e => (this.picked = e.detail)}>${this.shows.map(s => html`<show-card .show=${s}><h3 slot="title">${s.city}</h3></show-card>`)}
    ${this.picked ? html`<p>Elegiste ${this.picked}</p>` : ""}</div>`; }
}
customElements.define("tour-app", TourApp);
