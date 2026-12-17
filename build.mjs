// Bundles src/ into dist/ as a single classic script, targeting the oldest browser engine
// we expect on a TV (Tizen 4 / 2018 models ship Chromium 56).
import { copyFileSync, existsSync, mkdirSync, readdirSync, readFileSync } from "node:fs";
import * as esbuild from "esbuild";

function env() {
  const out = {};
  if (!existsSync(".env")) return out;
  for (const line of readFileSync(".env", "utf8").split("\n")) {
    const m = /^\s*([A-Z_]+)\s*=\s*(.*?)\s*$/.exec(line);
    if (m) out[m[1]] = m[2].replace(/^["']|["']$/g, "");
  }
  return out;
}

const e = { ...env(), ...process.env };
const config = {
  haUrl: e.CLACKBOARD_HA_URL ?? "",
  haToken: e.CLACKBOARD_HA_TOKEN ?? "",
  entity: e.CLACKBOARD_ENTITY ?? "input_text.clackboard_message",
  emoji: e.CLACKBOARD_EMOJI ?? "mono", // mono or colour (color works too)
  close: e.CLACKBOARD_CLOSE ?? "", // "empty": close the app once the board has gone blank
  artApp: e.CLACKBOARD_ART_APP ?? "org.tizen.art-app", // opened on close; empty = just close
};

mkdirSync("dist", { recursive: true });
copyFileSync("src/index.html", "dist/index.html");
// Emoji fonts (see src/fonts/README.md).
mkdirSync("dist/fonts", { recursive: true });
for (const f of readdirSync("src/fonts")) if (/\.(ttf|woff2?)$/.test(f)) copyFileSync(`src/fonts/${f}`, `dist/fonts/${f}`);
const opts = {
  entryPoints: ["src/main.ts"],
  bundle: true,
  minify: true,
  format: "iife",
  target: "chrome56",
  outfile: "dist/app.js",
  define: { __CONFIG__: JSON.stringify(config) },
};
// The dashboard card ships inside the integration, which serves it; HACS installs straight from the
// repository, so the built file is committed (CI checks it is current).
const card = {
  entryPoints: ["src/card.ts"],
  bundle: true,
  minify: true,
  format: "iife",
  target: "es2020",
  outfile: "custom_components/clackboard/frontend/clackboard-card.js",
};
if (process.argv.includes("--watch")) {
  await (await esbuild.context(opts)).watch();
  await (await esbuild.context(card)).watch();
  console.log("watching src/ ...");
} else {
  await esbuild.build(opts);
  await esbuild.build(card);
  console.log(`dist/ built${config.haUrl ? ` for ${config.haUrl}` : " (no Home Assistant configured)"}`);
}
