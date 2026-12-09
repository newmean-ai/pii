// Spans of the npm package's detect() (builtin WebAssembly engine, regex and wholeWords off; RELAXED "1" or "0" forces
// its relaxed-SIMD or SIMD128 build, "auto" takes the package's default on this node) for JSON lines
// with a "text" field on stdin; one {"spans": [[start, end, label], ...]} line per input, offsets in UTF-16 units.
// Used by run_tests.py to compare the native core with the WebAssembly engine; reads js/dist (build it with npm run build).
//
//   node js_detect.mjs PACKAGE_DIST MODEL_DIR SIZE VARIANT SENSITIVITY [RELAXED]
//   node js_detect.mjs engine PACKAGE_DIST
//
// "engine" prints which build the package picks by default on this node: "relaxed" (fused multiply-add, where the
// runtime has relaxed SIMD) or "simd128", from the package's own check (relaxedSimdSupported of js/src/engines/builtin.ts,
// in the bundled chunk of js/dist). run_tests.py compares that default, the path a user of this Node gets (Node 20 has no
// relaxed SIMD without a flag), with the C build of the same arithmetic.
import { readFileSync, readdirSync } from "node:fs";
import { join } from "node:path";
import { pathToFileURL } from "node:url";

if (process.argv[2] === "engine") {
  const where = process.argv[3];
  const chunk = readdirSync(where).find((f) => /^builtin(-[A-Za-z0-9_]+)?\.js$/.test(f));
  const mod = chunk ? await import(pathToFileURL(join(where, chunk)).href) : {};
  if (typeof mod.relaxedSimdSupported !== "function") {
    process.stderr.write(`no relaxedSimdSupported in a builtin chunk of ${where}\n`);
    process.exit(2);
  }
  process.stdout.write((mod.relaxedSimdSupported() ? "relaxed" : "simd128") + "\n");
  process.exit(0);
}

const [dist, modelDir, size, variant, sens, relaxed] = process.argv.slice(2);
const { createRedactor } = await import(pathToFileURL(`${dist}/index.js`).href);
const localFetch = async (url) => new Response(readFileSync(new URL(url)));
const r = await createRedactor({
  engine: "builtin",
  // "1" or "0" forces a build; anything else ("auto") is the package's default for this runtime (what a user gets)
  relaxedSimd: relaxed === "1" ? true : relaxed === "0" ? false : undefined,
  size,
  variant,
  modelUrl: pathToFileURL(`${modelDir}/`).href,
  fetch: localFetch,
  cache: false,
  regex: false,
  wholeWords: false,
  sensitivity: Number(sens),
});
const lines = readFileSync(0, "utf8").split("\n").filter((l) => l.trim());
const out = [];
for (const l of lines) {
  const spans = await r.detect(JSON.parse(l).text);
  out.push(JSON.stringify({ spans: spans.map((s) => [s.start, s.end, s.label]) }));
}
await r.dispose();
process.stdout.write(out.join("\n") + "\n");
