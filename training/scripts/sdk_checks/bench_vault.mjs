// Time of the npm vault middlewares on the workloads of bench_workloads.json: vault work only, a detector that finds
// nothing (or a stand-in that finds the row names, for the "learned" workloads). Release standard 1.7.1, gate 7 (the
// 200-row workload and the historical workloads are recorded) and D4 (at most 1.5x the base on matched workloads and
// hardware, the same script on the same machine; the private release gate runs both trees); release standard 1.7.3,
// section 3.4 (B1 to B5, B9, B10: the b1 and b10 workloads; the private release gate runs the B3 protocol).
//
//   node training/scripts/sdk_checks/bench_vault.mjs [--root <checkout>] [--dist <dir>] [--runs 3] [--only id-or-group,...]
//       [--scale 1] [--json <file>]
//   node training/scripts/sdk_checks/bench_vault.mjs --root <tree> --b3 <b2 workload> --entry aisdk|lcjs [--calls 5]
//       [--warmup 1] [--cold 3] [--bytes N] [--known K] [--json <file>]
//   node training/scripts/sdk_checks/bench_vault.mjs --describe [--only ...]
//
// --root   the source tree to time (default: this repository); its js/dist must be built (cd js && npm run build)
// --runs   timed calls per workload (after one untimed warm-up call on the 200-row workload); the median is reported. A
//          workload with min_runs (b10) gets at least that many.
// --only   workload ids or groups (gate7, record, shapes, b10, b1); without it every group but b1
// --scale  multiplies rows and bytes (0.125 for a quick check that the script works; 1 for the gate)
// --b3     one b2 workload by B3: --warmup untimed calls on it, then --calls timed calls, each with a new vault that
//          holds the values and a new middleware, both made outside the clock. --entry: aisdk (the AI SDK
//          piiMiddleware.transformParams) or lcjs (the LangChain.js piiMiddleware's wrapModelCall with a made-up request
//          and a handler that does nothing). Every call's output is checked: values left in a form the shape writes,
//          the controls byte for byte (in order, each value replaced by something short), and the sha256 of what is
//          sent (the private release gate compares it with BASE172's).
// --cold   B9: this many cold calls instead (a new vault, its tag calls and the first call of a new middleware, timed
//          together), no warm-up
// --bytes, --known  the size and the number of values instead of the workload's (B5 a)
// --describe  each b2 workload's sha256, bytes, occurrences and controls, line for line as bench_vault.py prints them
// Inputs are built from fixed lists (no randomness) and are the same as bench_vault.py's: compare the printed hashes.
// "names left" counts the known names of the input still in what the middleware returns, in any of the forms the input
// writes them (plain, %20, %2520, +, a Unicode escape); a tree that is faster because it masks less shows there.
// "record s" is the record's time at fda47ab, where it has one.
import { execFileSync } from "node:child_process";
import { createHash } from "node:crypto";
import { readFileSync, writeFileSync } from "node:fs";
import { cpus, loadavg, platform, release } from "node:os";
import { dirname, join, resolve } from "node:path";
import { fileURLToPath, pathToFileURL } from "node:url";

const HERE = dirname(fileURLToPath(import.meta.url));
const REPO = resolve(HERE, "../../..");
const args = process.argv.slice(2);
const opt = (name, dflt) => {
  const i = args.indexOf(`--${name}`);
  return i >= 0 && i + 1 < args.length ? args[i + 1] : dflt;
};
const flag = (name) => args.includes(`--${name}`);
const root = resolve(opt("root", REPO));
const dist = resolve(opt("dist", join(root, "js", "dist")));
const runs = Math.max(1, Number(opt("runs", "3")));
const scale = Number(opt("scale", "1"));
const only = opt("only", "").split(",").filter(Boolean);
const jsonOut = opt("json", "");

const W = JSON.parse(readFileSync(join(HERE, "bench_workloads.json"), "utf8"));

const BS = String.fromCharCode(92);
const NAMES = Array.from({ length: W.first.length * W.last.length }, (_, i) => `${W.first[i % W.first.length]} ${W.last[Math.floor(i / W.first.length)]}`);
const fill = (t, m) => t.replaceAll("{name}", m.name ?? "").replaceAll("{d}", String(m.d ?? "")).replaceAll("{r}", String(m.r ?? "")).replaceAll("{n}", String(m.n ?? ""));

function makeRows(n, k) {
  return Array.from({ length: n }, (_, i) => ({ id: 100000 + i, note: fill(W.notes[i % W.notes.length], { n: 5000 + ((i * 7919) % 10007) }), name: NAMES[i % k] }));
}

function makeProse(size, k) {
  const out = [];
  let len = -1;
  for (let j = 0; len < size; j++) {
    const m = { name: NAMES[(j * 31) % k], d: (j % 28) + 1, r: 100 + (j % 400) };
    const s = j % 3 === 0 ? fill(W.prose[Math.floor(j / 3) % W.prose.length], m) : fill(W.plain[j % W.plain.length], m);
    out.push(s);
    len += s.length + 1;
  }
  return out.join(" ");
}

function makeNested(size, k) {
  const q = '"';
  const out = [];
  let len = -1;
  for (let j = 0; len < size; j++) {
    const name = NAMES[(j * 17) % k];
    let s;
    switch (j % 6) {
      case 0: s = `GET /search?q=${name.replaceAll(" ", "%20")}&page=${j}`; break;
      case 1: s = `ref=${name.replaceAll(" ", "%2520")}`; break;
      case 2: s = `form who=${name.replaceAll(" ", "+")}&n=${j}`; break;
      case 3: s = `{${q}payload${q}:${q}{${BS}${q}who${BS}${q}:${BS}${q}${name}${BS}${q}}${q}}`; break;
      case 4: s = `note ${name.replaceAll(" ", `${BS}u0020`)}`; break;
      default: s = `path C:${BS}Users${BS}data${BS}n${j} q=a+b`;
    }
    out.push(s);
    len += s.length + 1;
  }
  return out.join("\n");
}

/** The ways the inputs write a name. */
const forms = (name) => [name, name.replaceAll(" ", "%20"), name.replaceAll(" ", "%2520"), name.replaceAll(" ", "+"), name.replaceAll(" ", `${BS}u0020`)];

// ---- B2 (release standard 1.7.3, section 3.4): six shapes built to an exact size, the same rules as bench_vault.py ----
//
// A document is a list of parts that alternate control text and value occurrences: [c0, v1, c1, v2, ..., cn] (always odd
// in length; a control may be empty only at the ends). Joined, the parts are the text (for data: its compact JSON). The
// controls are what must stay byte for byte; "controls" counts the non-empty ones. A unit (a sentence, a line, an
// object) is added while it fits; the rest is filled with ASCII: for text the last control string gets the filler cut
// to length, for data the last object's control leaf (a row's note, an object's ref) is lengthened.

const B2_DATA = new Set(["jsondata", "keys"]);
const blen = (s) => Buffer.byteLength(s, "utf8");
const js = (s) => JSON.stringify(s);
const pad2 = (n, w = 2) => String(n).padStart(w, "0");

function b2Values(values, known) {
  if (values === "VN") return NAMES.slice(0, known).map((v) => ["PERSON", v]);
  if (values === "VM") return W.vm.slice(0, known).map((x) => [x.label, x.value]);
  throw new Error(`value set ${values}`);
}

function b2Fill(t, m) {
  for (const [k, v] of Object.entries(m)) t = t.replaceAll(`{${k}}`, String(v));
  return t;
}

function joinParts(parts, piece) {
  parts[parts.length - 1] += piece[0];
  for (let i = 1; i < piece.length; i++) parts.push(piece[i]);
}

function textDoc(unit, sep, size) {
  const parts = [""];
  let total = 0;
  let j = 0;
  for (;;) {
    const u = unit(j);
    const ub = u.reduce((a, p) => a + blen(p), 0) + (j ? sep.length : 0);
    if (total + ub > size) break;
    if (j) parts[parts.length - 1] += sep;
    joinParts(parts, u);
    total += ub;
    j++;
  }
  const d = size - total;
  if (d) {
    const filler = W.b2.filler;
    parts[parts.length - 1] += ((j ? sep : "") + filler.repeat(Math.floor(d / filler.length) + 2)).slice(0, d);
  }
  return parts;
}

function dataDoc(obj, size) {
  const pieces = [];
  const objs = [];
  let total = 2;
  let j = 0;
  for (;;) {
    const [p, o] = obj(j, "");
    const ub = p.reduce((a, x) => a + blen(x), 0) + (j ? 1 : 0);
    if (total + ub > size) break;
    pieces.push(p);
    objs.push(o);
    total += ub;
    j++;
  }
  if (!objs.length) throw new Error(`${size} bytes hold no object`);
  const d = size - total;
  if (d) {
    const filler = W.b2.filler;
    const [p, o] = obj(j - 1, filler.repeat(Math.floor(d / filler.length) + 2).slice(0, d));
    pieces[pieces.length - 1] = p;
    objs[objs.length - 1] = o;
  }
  const parts = ["["];
  pieces.forEach((p, i) => {
    if (i) parts[parts.length - 1] += ",";
    joinParts(parts, p);
  });
  parts[parts.length - 1] += "]";
  return [parts, objs];
}

/** One B2 workload: { parts, text, data (data shapes), occurrences, controls, forms }. */
function b2Build(shape, vals, size) {
  const V = vals.map(([, v]) => v);
  const k = V.length;
  const B = W.b2;
  const q = '"';
  let parts;
  let data = null;
  if (shape === "prose") {
    parts = textDoc((j) => {
      const m = { name: "", d: (j % 28) + 1, r: 100 + (j % 400) };
      if (j % 3 === 0) {
        const [a, b] = W.prose[Math.floor(j / 3) % W.prose.length].split("{name}");
        return [fill(a, m), V[(j * 31) % k], fill(b, m)];
      }
      return [fill(W.plain[j % W.plain.length], m)];
    }, " ", size);
  } else if (shape === "logs") {
    parts = textDoc((j) => {
      const t = 8 * 3600 + j * 7;
      const ts = `2026-11-${pad2(1 + Math.floor(t / 86400))}T${pad2(Math.floor(t / 3600) % 24)}:${pad2(Math.floor(t / 60) % 60)}:${pad2(t % 60)}.${pad2((j * 137) % 1000, 3)}Z`;
      const m = { ts, level: B.levels[j % B.levels.length], svc: B.services[j % B.services.length], req: ((j * 2654435761) % 4294967296).toString(16).padStart(8, "0"),
        n: 5000 + ((j * 7919) % 10007), p: 1 + (j % 40), ms: (j * 31) % 500 };
      if (j % 2 === 0) {
        const [a, b] = B.log_value.split("{v}");
        const qq = Math.floor(j / 2) % 2 === 0 ? q : "";
        return [b2Fill(a, m) + qq, V[(Math.floor(j / 2) * 7) % k], qq + b2Fill(b, m)];
      }
      return [b2Fill(B.log_plain, m)];
    }, "\n", size);
  } else if (shape === "jsontext" || shape === "jsondata") {
    let objs;
    [parts, objs] = dataDoc((i, pad) => {
      const note = fill(W.notes[i % W.notes.length], { n: 5000 + ((i * 7919) % 10007) }) + pad;
      const v = V[i % k];
      return [[`{"id":${100000 + i},"note":${js(note)},"name":"`, v, '"}'], { id: 100000 + i, note, name: v }];
    }, size);
    if (shape === "jsondata") data = objs;
  } else if (shape === "keys") {
    [parts, data] = dataDoc((j, pad) => {
      const va = V[(2 * j * 13) % k];
      const vb = V[((2 * j + 1) * 13) % k];
      const na = fill(W.notes[(2 * j) % W.notes.length], { n: 5000 + ((2 * j * 7919) % 10007) });
      const nb = fill(W.notes[(2 * j + 1) % W.notes.length], { n: 5000 + (((2 * j + 1) * 7919) % 10007) });
      const ref = `R-${pad2((j * 7919) % 100000, 5)}` + pad;
      return [['{"', va, `":${js(na)},"`, vb, `":${js(nb)},"ref":${js(ref)}}`], { [va]: na, [vb]: nb, ref }];
    }, size);
  } else if (shape === "nested") {
    parts = textDoc((j) => {
      const name = V[(j * 17) % k];
      switch (j % 6) {
        case 0: return ["GET /search?q=", name.replaceAll(" ", "%20"), `&page=${j}`];
        case 1: return ["ref=", name.replaceAll(" ", "%2520"), ""];
        case 2: return ["form who=", name.replaceAll(" ", "+"), `&n=${j}`];
        case 3: return [`{${q}payload${q}:${q}{${BS}${q}who${BS}${q}:${BS}${q}`, name, `${BS}${q}}${q}}`];
        case 4: return ["note ", name.replaceAll(" ", `${BS}u0020`), ""];
        default: return [`path C:${BS}Users${BS}data${BS}n${j} q=a+b`];
      }
    }, "\n", size);
  } else {
    throw new Error(`shape ${shape}`);
  }
  const text = parts.join("");
  if (data !== null && text !== JSON.stringify(data)) throw new Error(`${shape}: the parts do not join to the compact JSON of the data`);
  if (blen(text) !== size) throw new Error(`${shape}: ${blen(text)} bytes, not ${size}`);
  const fs = V.map((v) => (shape === "nested" ? [...new Set(forms(v))] : [v]));
  let controls = 0;
  for (let i = 0; i < parts.length; i += 2) if (parts[i]) controls++;
  return { parts, text, data, occurrences: (parts.length - 1) / 2, controls, forms: fs };
}

const gapLimit = (v) => Math.max(48, 3 * v.length);

/** "" when every control of `parts` stands in `out` byte for byte and in order, each value replaced by something short
 *  (a placeholder); otherwise where it first fails. (bench_vault.py check_fragments.) */
function checkFragments(out, parts) {
  const c0 = parts[0];
  if (!out.startsWith(c0)) return "control 0 changed";
  let pos = c0.length;
  const n = parts.length;
  for (let i = 1; i < n; i += 2) {
    const v = parts[i];
    const c = parts[i + 1];
    const lim = gapLimit(v);
    if (i + 2 >= n) {
      const at = out.length - c.length;
      if (!out.endsWith(c) || at < pos + 1 || at - pos > lim) return `last control (after occurrence ${(i + 1) / 2}) changed`;
      return "";
    }
    const idx = out.indexOf(c, pos + 1);
    if (idx < 0 || idx > pos + lim) return `control ${(i + 1) / 2} (after occurrence ${(i + 1) / 2}) not found: ${JSON.stringify(c.slice(0, 40))}`;
    pos = idx + c.length;
  }
  return pos === out.length ? "" : "text after the last control";
}

/** How many values still stand in `blob` in a form the shape writes. */
const b2Left = (blob, fs) => fs.filter((f) => f.some((x) => blob.includes(x))).length;

function b2Workloads() {
  return W.workloads.filter((w) => w.kind === "b2" && (!only.length || only.includes(w.id) || only.includes(w.group)));
}

if (flag("describe")) {
  for (const w of b2Workloads()) {
    const vals = b2Values(w.values, w.known);
    const doc = b2Build(w.shape, vals, w.bytes);
    const digest = createHash("sha256").update(doc.text).digest("hex");
    console.log(`${w.id} sha256=${digest} bytes=${blen(doc.text)} occurrences=${doc.occurrences} controls=${doc.controls} values=${vals.length}`);
  }
  process.exit(0);
}

const lib = await import(pathToFileURL(join(dist, "index.js")).href);
const { piiMiddleware } = await import(pathToFileURL(join(dist, "ai-sdk.js")).href);

/** A stand-in detector that finds the given names (the "learned" workloads); the same in both trees. */
function finder(names) {
  return {
    sensitivity: 0,
    async detect(text) {
      const spans = [];
      for (const v of names) for (let i = text.indexOf(v); i >= 0; i = text.indexOf(v, i + v.length)) spans.push({ start: i, end: i + v.length, label: "PERSON", source: "model" });
      return spans.sort((a, b) => a.start - b.start);
    },
  };
}
const NONE = { sensitivity: 0, detect: async () => [] };

/** The AI SDK prompt of a b2 workload: a user message for prose, a tool result otherwise. */
function b2Prompt(shape, doc) {
  if (shape === "prose") return [{ role: "user", content: [{ type: "text", text: doc.text }] }];
  const output = B2_DATA.has(shape) ? { type: "json", value: doc.data } : { type: "text", value: doc.text };
  return [
    { role: "user", content: [{ type: "text", text: "Read the tool result." }] },
    { role: "assistant", content: [{ type: "tool-call", toolCallId: "c1", toolName: "tool", input: {} }] },
    { role: "tool", content: [{ type: "tool-result", toolCallId: "c1", toolName: "tool", output }] },
  ];
}

/** The prompt of one call and the text hashed to show the input is the same in both languages. */
function build(w) {
  const k = w.known;
  if (w.kind === "b2") {
    const vals = b2Values(w.values, k);
    const doc = b2Build(w.shape, vals, Math.round(w.bytes * scale));
    return { prompt: b2Prompt(w.shape, doc), hashed: doc.text, size: blen(doc.text), names: vals.map(([, v]) => v), vals };
  }
  if (w.kind === "rows") {
    const rows = makeRows(Math.max(1, Math.round(w.rows * scale)), k);
    const text = JSON.stringify(rows);
    const output = w.shape === "data" ? { type: "json", value: rows } : { type: "text", value: text };
    const prompt = [
      { role: "user", content: [{ type: "text", text: "Look up the customers." }] },
      { role: "assistant", content: [{ type: "tool-call", toolCallId: "c1", toolName: "crm", input: {} }] },
      { role: "tool", content: [{ type: "tool-result", toolCallId: "c1", toolName: "crm", output }] },
    ];
    return { prompt, hashed: text, size: Buffer.byteLength(text), names: NAMES.slice(0, Math.min(k, rows.length)) };
  }
  if (w.kind === "prose") {
    const text = makeProse(Math.round(w.bytes * scale), k);
    return { prompt: [{ role: "user", content: [{ type: "text", text }] }], hashed: text, size: Buffer.byteLength(text), names: NAMES.slice(0, k) };
  }
  const text = makeNested(Math.round(w.bytes * scale), k);
  const prompt = [
    { role: "user", content: [{ type: "text", text: "Read the log." }] },
    { role: "assistant", content: [{ type: "tool-call", toolCallId: "c1", toolName: "log", input: {} }] },
    { role: "tool", content: [{ type: "tool-result", toolCallId: "c1", toolName: "log", output: { type: "text", value: text } }] },
  ];
  return { prompt, hashed: text, size: Buffer.byteLength(text), names: NAMES.slice(0, k) };
}

/** Every string in what is sent: values and keys, through arrays and objects. */
function strings(x, out) {
  if (typeof x === "string") out.push(x);
  else if (Array.isArray(x)) for (const v of x) strings(v, out);
  else if (x && typeof x === "object") for (const [k, v] of Object.entries(x)) (out.push(k), strings(v, out));
  return out;
}

async function once(w, input, check) {
  const vault = lib.createVault();
  if (!w.learn) for (const [label, v] of input.vals ?? NAMES.slice(0, w.known).map((v) => ["PERSON", v])) vault.tag(label, v);
  const mw = piiMiddleware({ redactor: w.learn ? finder(input.names) : NONE, vault });
  const prompt = structuredClone(input.prompt);
  const t0 = performance.now();
  const out = await mw.transformParams({ params: { prompt } });
  const s = (performance.now() - t0) / 1000;
  let left = null;
  if (check) {
    const blob = strings(out.prompt, []).join(String.fromCharCode(10));
    left = input.names.filter((v) => forms(v).some((f) => blob.includes(f))).length;
  }
  return { s, left };
}

const median = (xs) => {
  const a = [...xs].sort((x, y) => x - y);
  return a.length % 2 ? a[(a.length - 1) / 2] : (a[a.length / 2 - 1] + a[a.length / 2]) / 2;
};
let sha = "";
try {
  sha = execFileSync("git", ["-C", root, "rev-parse", "--short", "HEAD"], { encoding: "utf8" }).trim();
} catch {
  // a tree copied by `git archive` (another machine) names its commit in .bench-sha
  try {
    sha = readFileSync(join(root, ".bench-sha"), "utf8").trim().slice(0, 7);
  } catch {
    sha = "unknown";
  }
}
const meta = {
  lang: "npm",
  root,
  sha,
  version: JSON.parse(readFileSync(join(root, "js", "package.json"), "utf8")).version,
  node: process.version,
  platform: `${platform()} ${release()}`,
  cpu: `${cpus()[0]?.model ?? "?"} x${cpus().length}`,
  loadavg_start: loadavg().map((x) => Math.round(x * 100) / 100),
  runs,
  scale,
  // whether node was started with --expose-gc: without it the memory mode's gc() calls do nothing (KT13)
  gc: typeof globalThis.gc === "function",
};

/** The ESM entry of a package installed in the tree's js folder (the instance the built langchain entry imports). */
function esmEntry(name) {
  const dir = join(root, "js", "node_modules", name);
  const pkg = JSON.parse(readFileSync(join(dir, "package.json"), "utf8"));
  let e = pkg.exports?.["."] ?? pkg.module ?? pkg.main;
  if (e && typeof e === "object") e = e.import ?? e.default;
  if (e && typeof e === "object") e = e.default;
  return { href: pathToFileURL(join(dir, e)).href, version: pkg.version };
}

async function b3Main() {
  const w = W.workloads.find((x) => x.id === opt("b3", ""));
  if (!w || w.kind !== "b2") {
    console.error(`--b3 ${opt("b3", "")}: no b2 workload of that id`);
    process.exit(2);
  }
  const entry = opt("entry", "aisdk");
  const calls = Number(opt("calls", "5"));
  const warmups = Number(opt("warmup", "1"));
  const cold = Number(opt("cold", "0"));
  const size = Number(opt("bytes", "0")) || w.bytes;
  const known = Number(opt("known", "0")) || w.known;
  const shape = w.shape;
  const vals = b2Values(w.values, known);
  const doc = b2Build(shape, vals, size);
  const digest = createHash("sha256").update(doc.text).digest("hex");

  let lcMiddleware = null;
  let make; // (middleware) => { run(), sent() }: one call's input, made outside the clock
  if (entry === "aisdk") {
    meta.entry = "AI SDK piiMiddleware.transformParams";
    make = (mw) => {
      const prompt = structuredClone(b2Prompt(shape, doc));
      let out;
      return {
        run: async () => { out = await mw.transformParams({ params: { prompt } }); },
        sent: () => {
          const p = out.prompt;
          const part = shape === "prose" ? p[0].content[0].text : p[2].content[0].output.value;
          return { part, all: JSON.stringify(p), blob: strings(p, []).join("\n") };
        },
      };
    };
  } else if (entry === "lcjs") {
    const lc = esmEntry("langchain");
    meta.entry = "LangChain.js piiMiddleware wrapModelCall";
    meta.langchain = lc.version;
    const { HumanMessage, AIMessage, ToolMessage } = await import(lc.href);
    ({ piiMiddleware: lcMiddleware } = await import(pathToFileURL(join(dist, "langchain.js")).href));
    const messages = () => {
      if (shape === "prose") return [new HumanMessage(doc.text)];
      const content = B2_DATA.has(shape) ? structuredClone(doc.data) : doc.text;
      return [new HumanMessage("Read the tool result."), new AIMessage({ content: "", tool_calls: [{ id: "c1", name: "tool", args: {} }] }),
        new ToolMessage({ content, tool_call_id: "c1" })];
    };
    make = (mw) => {
      const msgs = messages();
      const request = { model: undefined, messages: msgs, systemPrompt: undefined, systemMessage: undefined, tools: [], toolChoice: undefined,
        responseFormat: undefined, state: { messages: msgs }, runtime: {} };
      let got;
      const handler = async (r) => { got = r.messages; return new AIMessage("ok"); };
      return {
        run: async () => { await mw.wrapModelCall(request, handler); },
        sent: () => {
          const part = shape === "prose" ? got[0].content : got[2].content;
          const rows = got.map((m) => [m._getType?.() ?? m.type, m.content, m.tool_calls ?? [], m.tool_call_id ?? null]);
          return { part, all: JSON.stringify(rows), blob: got.flatMap((m) => strings([m.content, m.tool_calls ?? []], [])).join("\n") };
        },
      };
    };
  } else {
    console.error(`--entry ${entry}: aisdk or lcjs`);
    process.exit(2);
  }
  const middleware = (vault) => (entry === "aisdk" ? piiMiddleware({ redactor: NONE, vault }) : lcMiddleware({ redactor: NONE, vault }));

  async function call(isCold) {
    const vaultOf = () => {
      const vault = lib.createVault();
      for (const [label, v] of vals) vault.tag(label, v);
      return vault;
    };
    let one;
    let t0;
    if (isCold) {
      // the input is made outside the clock (a copy of the prompt), the vault, its tag calls and the middleware inside it
      const holder = { mw: null };
      const pending = make({ transformParams: (x) => holder.mw.transformParams(x), wrapModelCall: (r, h) => holder.mw.wrapModelCall(r, h) });
      t0 = performance.now();
      holder.mw = middleware(vaultOf());
      one = pending;
    } else {
      one = make(middleware(vaultOf()));
      t0 = performance.now();
    }
    await one.run();
    const s = (performance.now() - t0) / 1000;
    const sent = one.sent();
    const out = typeof sent.part === "string" ? sent.part : JSON.stringify(sent.part);
    return { s, left: b2Left(sent.blob, doc.forms), fragments: checkFragments(out, doc.parts), sent_sha256: createHash("sha256").update(sent.all).digest("hex"), out_bytes: blen(out) };
  }

  if (flag("memory")) {
    // B5 (e) of the 1.7.3 standard, in a process of its own and not timed: the peak resident memory after one call minus
    // the resident memory before it, against the input's bytes (Node's maxRSS is in KiB: made bytes here); and what the
    // vault of the workload's values holds (the heap it takes). Run with --expose-gc for a collection before each reading.
    const gc = globalThis.gc;
    gc?.();
    const heap0 = process.memoryUsage().heapUsed;
    const vault = lib.createVault();
    for (const [label, v] of vals) vault.tag(label, v);
    gc?.();
    const vaultBytes = process.memoryUsage().heapUsed - heap0;
    const one = make(middleware(vault));
    gc?.();
    const before = process.memoryUsage().rss;
    await one.run();
    const peak = process.resourceUsage().maxRSS * 1024;
    const bytes = blen(doc.text);
    const res = { meta, mode: "memory", entry, workload: { id: w.id, shape, values: w.values, bytes: size, known }, input_bytes: bytes, rss_before: before, peak_after: peak, call_bytes: peak - before, times_input: (peak - before) / bytes, vault_bytes: vaultBytes };
    console.log(`memory ${entry} ${w.id} bytes=${bytes}: call ${peak - before} bytes (${((peak - before) / bytes).toFixed(1)} times the input), vault ${vaultBytes} bytes`);
    if (jsonOut) writeFileSync(jsonOut, JSON.stringify(res, null, 1) + "\n");
    return;
  }
  const mode = cold ? "cold" : "b3";
  console.log(`# bench_vault.mjs ${mode} ${entry}: ${w.id} (${shape}, ${w.values}, ${size} bytes, ${known} values) node ${meta.node}${meta.langchain ? `, langchain ${meta.langchain}` : ""}, ${root} at ${sha}, load ${meta.loadavg_start.join(" ")}`);
  console.log(`# input sha256=${digest} bytes=${blen(doc.text)} occurrences=${doc.occurrences} controls=${doc.controls}`);
  const warm = [];
  const timed = [];
  const tag = (r) => `left=${r.left} fragments=${r.fragments || "ok"}`;
  if (cold) {
    for (let i = 0; i < cold; i++) {
      const r = await call(true);
      timed.push(r);
      console.log(`cold ${i + 1}: ${r.s.toFixed(4)} s ${tag(r)}`);
    }
  } else {
    for (let i = 0; i < warmups; i++) {
      const r = await call(false);
      warm.push(r);
      console.log(`warm-up ${i + 1}: ${r.s.toFixed(4)} s ${tag(r)}`);
    }
    for (let i = 0; i < calls; i++) {
      const r = await call(false);
      timed.push(r);
      console.log(`call ${i + 1}: ${r.s.toFixed(4)} s ${tag(r)} sent=${r.sent_sha256.slice(0, 12)}`);
    }
  }
  meta.loadavg_end = loadavg().map((x) => Math.round(x * 100) / 100);
  const res = {
    meta, mode, entry,
    workload: { id: w.id, group: w.group, shape, values: w.values, bytes: size, known },
    input: { sha256: digest, bytes: blen(doc.text), occurrences: doc.occurrences, controls: doc.controls },
    warmup: warm, calls: timed,
  };
  if (jsonOut) writeFileSync(jsonOut, JSON.stringify(res, null, 1) + "\n");
}

if (opt("b3", "")) {
  await b3Main();
  process.exit(0);
}

const list = W.workloads.filter((w) => (only.length ? only.includes(w.id) || only.includes(w.group) : w.group !== "b1"));
console.log(`# bench_vault.mjs: ${root} at ${sha} (npm ${meta.version}), node ${meta.node}, ${meta.cpu}, load ${meta.loadavg_start.join(" ")}, runs ${runs}, scale ${scale}`);
// warm-up: the code paths of the 200-row workload, not timed
{
  const w = W.workloads.find((x) => x.id === "rows200-data");
  await once(w, build(w), false);
}
const results = [];
console.log("| workload | input | known | median s | min s | max s | runs | record s | names left | input sha256 |");
console.log("|---|---|---|---|---|---|---|---|---|---|");
for (const w of list) {
  const input = build(w);
  const hash = createHash("sha256").update(input.hashed).digest("hex").slice(0, 12);
  const times = [];
  let left = null;
  const n = Math.max(runs, w.min_runs ?? 0);
  for (let r = 0; r < n; r++) {
    const got = await once(w, input, r === 0);
    times.push(got.s);
    if (r === 0) left = got.left;
  }
  const rec = w.record?.npm ?? null;
  const res = { id: w.id, group: w.group, bytes: input.size, known: w.known, learn: !!w.learn, times, median: median(times), min: Math.min(...times), max: Math.max(...times), record: rec, left, hash };
  results.push(res);
  console.log(
    `| ${w.id} | ${(input.size / 1024).toFixed(0)} KB | ${w.known}${w.learn ? " (learned)" : ""} | ${res.median.toFixed(3)} | ${res.min.toFixed(3)} | ${res.max.toFixed(3)} | ${n} | ${rec !== null && scale === 1 ? rec : "-"} | ${left} | ${hash} |`,
  );
}
meta.loadavg_end = loadavg().map((x) => Math.round(x * 100) / 100);
console.log(`# load at the end ${meta.loadavg_end.join(" ")}`);
if (jsonOut) writeFileSync(jsonOut, JSON.stringify({ meta, results }, null, 1) + "\n");
