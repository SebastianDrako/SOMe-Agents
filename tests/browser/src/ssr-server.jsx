import { renderToString } from "react-dom/server";
import { writeFileSync } from "node:fs";
import { App } from "./ssr-app.jsx";
writeFileSync("pages/dist/ssr.html", `<!doctype html><meta charset="utf-8"><title>SSR</title><div id="root">${renderToString(<App />)}</div>
<script>setTimeout(() => { const s = document.createElement("script"); s.src = "/dist/ssr-client.js"; document.body.append(s); }, 700);</script>`);
