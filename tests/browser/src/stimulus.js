import * as Turbo from "@hotwired/turbo";
import { Application, Controller } from "@hotwired/stimulus";
Turbo.start();
Application.start().register("fav", class extends Controller {
  static targets = ["out"];
  toggle() { this.outTarget.textContent = "Guardado en favoritos"; window.__did = "fav"; }
});
