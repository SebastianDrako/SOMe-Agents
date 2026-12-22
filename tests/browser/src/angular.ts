import "@angular/compiler";
import "zone.js";
import { Component } from "@angular/core";
import { bootstrapApplication } from "@angular/platform-browser";
@Component({ selector: "app-root", standalone: true, template: `
  <h2>Fechas</h2>
  @for (s of shows; track s.id) {
    <article><h3>{{ s.city }}</h3><p>{{ s.date }}</p>
      @if (s.available) { <button (click)="buy(s)">Comprar</button> } @else { <button disabled>Agotado</button> }</article>
  }
  @if (picked) { <p role="status">Elegiste {{ picked }}</p> }` })
class App {
  shows: any[] = []; picked = "";
  constructor() { fetch("/api/tour?delay=300").then(r => r.json()).then(d => (this.shows = d)); }
  buy(s: any) { (window as any).__did = s.id; this.picked = s.city; }
}
bootstrapApplication(App);
