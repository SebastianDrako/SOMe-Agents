// Compiles the framework fixtures to pages/dist. Pages that need no compiler live in pages/ as plain HTML.
import { build } from "esbuild";
import { readdirSync, readFileSync, mkdirSync } from "node:fs";
import { compile } from "svelte/compiler";
import babel from "@babel/core";
import solid from "babel-preset-solid";

const svelte = { name: "svelte", setup(b) {
  b.onLoad({ filter: /\.svelte$/ }, a => ({
    contents: compile(readFileSync(a.path, "utf8"), { filename: a.path, generate: "client", css: "injected" }).js.code,
  }));
} };
const solidJs = { name: "solid", setup(b) {
  b.onLoad({ filter: /solid\.jsx$/ }, async a => ({
    contents: (await babel.transformAsync(readFileSync(a.path, "utf8"), { presets: [solid], filename: a.path })).code,
  }));
} };
mkdirSync("pages/dist", { recursive: true });
const entries = readdirSync("src").filter(f => /\.(jsx|js|ts)$/.test(f) && f !== "ssr-server.jsx" && f !== "ssr-app.jsx");
for (const f of entries) {
  await build({
    entryPoints: [`src/${f}`], outfile: `pages/dist/${f.replace(/\.\w+$/, "")}.js`, bundle: true, minify: true,
    format: "iife", jsx: "automatic", conditions: ["browser", "production"], logLevel: "error",
    define: { "process.env.NODE_ENV": '"production"' }, plugins: [svelte, solidJs],
    loader: { ".css": "css", ".png": "dataurl" }, tsconfigRaw: { compilerOptions: { experimentalDecorators: true } },
  });
}
// Server-rendered React: the HTML exists before the JavaScript that makes it work.
await build({ entryPoints: ["src/ssr-server.jsx"], outfile: "pages/dist/ssr-server.cjs", bundle: true, platform: "node",
  format: "cjs", jsx: "automatic", define: { "process.env.NODE_ENV": '"production"' }, logLevel: "error" })

await import("./pages/dist/ssr-server.cjs");
