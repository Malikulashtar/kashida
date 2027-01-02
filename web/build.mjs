/* Everything in one HTML file that opens with a double-click: node build.mjs */
import { build } from "esbuild";
import { readFileSync, readdirSync, writeFileSync, existsSync, statSync } from "node:fs";
import { dirname, resolve } from "node:path";
import { fileURLToPath } from "node:url";
const here = dirname(fileURLToPath(import.meta.url)), at = (...p) => resolve(here, ...p), read = (p) => readFileSync(at(p));
const safe = (s) => s.replace(/<\/script/gi, "<\\/script").replace(/<!--/g, "<\\!--");
const engine = readdirSync(at("../backend/app"), { recursive: true }).filter((f) => /\.(py|json|onnx)$/.test(f)).map((f) => `../backend/app/${f}`).concat("engine/bridge.py"), packed = statSync(at(".parts/app.zip")).mtimeMs;
const late = engine.filter((f) => statSync(at(f)).mtimeMs > packed); if (late.length) throw new Error(`The engine has changed since it was packed (${late.join(", ")}). Run pack.py first; see README.md.`);
const debug = process.argv.includes("--debug");
const js = await build({
  entryPoints: [at("src/main.tsx")], bundle: true, write: false, format: "iife", target: ["chrome109", "safari16.4", "firefox115"], minify: !debug, jsx: "automatic", legalComments: "none",
  alias: { "@": at("src"), react: at("node_modules/react"), "react-dom": at("node_modules/react-dom") }, tsconfigRaw: { compilerOptions: { jsx: "react-jsx" } }, loader: { ".json": "json" },
  define: { HOST: JSON.stringify(read("src/host.js").toString()), SAMPLE: JSON.stringify(read("../samples/naskh-manuscript-line.png").toString("base64")), VERSION: JSON.stringify(JSON.parse(read("package.json")).version), "process.env.NODE_ENV": '"production"', "import.meta.url": '"https://local.invalid/"' },
});
const font = readdirSync(at("node_modules/@fontsource-variable/noto-naskh-arabic/files")).find((f) => /arabic-arabic-wght-normal\.woff2$/.test(f));
const css = `@font-face{font-family:"Noto Naskh Arabic Variable";font-weight:400 700;font-display:swap;src:url(data:font/woff2;base64,${read(`node_modules/@fontsource-variable/noto-naskh-arabic/files/${font}`).toString("base64")}) format("woff2")}\n` + read("src/app.css");
const parts = readdirSync(at(".parts")).map((f) => `<script type="application/octet-stream" data-part="${f.replace(/\.gz$/, "")}"${f.endsWith(".gz") ? ' data-gz="1"' : ""}>${read(`.parts/${f}`).toString("base64")}</script>`).join("\n");
const notes = existsSync(at("NOTICES.txt")) ? `<!--\n${read("NOTICES.txt")}\n-->\n` : "";
const html = `<!DOCTYPE html>
<html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><title>Kashida</title>
<meta name="description" content="Widens handwritten Naskh with curved Kashidas, without changing a letter. Works offline; files stay on this device.">
<style>${css}</style></head><body><div id="root"></div>
${parts}
<script>${safe(js.outputFiles[0].text)}</script>
${notes}</body></html>`;
writeFileSync(at("../Kashida.html"), html); console.log("Kashida.html", (html.length / 1e6).toFixed(1), "MB; page code", (js.outputFiles[0].text.length / 1e3).toFixed(0), "KB");
