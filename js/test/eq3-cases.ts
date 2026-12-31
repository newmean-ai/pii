// The EQ3 differential cases of the 1.7.3 release standard (section 3.2): the generator of python/tests/eq3_cases.py,
// written the same way with the same seeded random numbers, so that both packages read the same cases (both test
// suites assert the same digest, the "digest" of python/tests/vault_eq3_base172.json). See python/tests/eq3_cases.py for
// the cases, segments, entries and families. Also the npm runner and check (b) (python/tests/eq3_run.py for Python):
// run() gives what the entry returned or sent and the record that check (a) compares with the tree of BASE172; check()
// is check (b). Only erasable TypeScript, and no import from ../src: the private release gate runs this file with Node's
// type stripping against another tree's js/dist (`lib`).
import { createHash } from "node:crypto";
import { readFileSync } from "node:fs";

type Seg = { c?: string; m?: string; p?: string; pm?: string; n?: number; v?: string };
type Pair = [Seg[], Seg[]];
export interface Eq3Case {
  id: string;
  family: string;
  entry: string;
  vault: [string, string][];
  learn: [string, string][];
  fields?: Seg[][];
  data?: Pair[];
}

const VOCAB = JSON.parse(readFileSync(new URL("../../python/tests/eq3_vocab.json", import.meta.url), "utf8"));
export const SEED = 1730;
export const PER_FAMILY = 1720;
const NL = String.fromCharCode(10);
const TAB = String.fromCharCode(9);
const NBSP = String.fromCharCode(0xa0);
const EM_SPACE = String.fromCharCode(0x2003);
export const KEYS = ["note", "memo", "text", "info", "line", "body"];
const ALL = ["hide", "hide_value", "user", "tool_text", "tool_data", "tool_json"];
export const MIDDLEWARE = ["user", "tool_text", "tool_data", "tool_json"];
const DATA = ["tool_data", "tool_json"];

/** mulberry32: 32-bit state, the same numbers as the Python generator. */
class Rng {
  a: number;
  constructor(seed: number) {
    this.a = seed >>> 0;
  }
  next(): number {
    this.a = (this.a + 0x6d2b79f5) >>> 0;
    let t = this.a;
    t = Math.imul(t ^ (t >>> 15), t | 1) >>> 0;
    t = (t ^ (t + Math.imul(t ^ (t >>> 7), t | 61))) >>> 0;
    return (t ^ (t >>> 14)) >>> 0;
  }
  below(n: number): number {
    return this.next() % n;
  }
  pick<T>(xs: readonly T[]): T {
    return xs[this.below(xs.length)];
  }
}

const C = (s: string, m?: string): Seg => (m === undefined ? { c: s } : { c: s, m });
const P = (s: string, v?: string): Seg => ({ p: s, v: v === undefined ? s : v });
const PM = (s: string, v: string): Seg => ({ pm: s, v });

/** Full-width ASCII: U+0021 to U+007E moved by 0xFEE0, a space as U+3000. */
const wide = (s: string): string =>
  Array.from(s, (c) => {
    const x = c.codePointAt(0)!;
    return c === " " ? String.fromCharCode(0x3000) : x >= 0x21 && x <= 0x7e ? String.fromCharCode(x + 0xfee0) : c;
  }).join("");

class Gen {
  r: Rng;
  constructor(rng: Rng) {
    this.r = rng;
  }
  words(n: number): string {
    const out: string[] = [];
    for (let k = 0; k < n; k++) out.push(this.r.pick(VOCAB.words));
    return out.join(" ");
  }
  name2(): string {
    const f = this.r.pick(VOCAB.first);
    return `${f} ${this.r.pick(VOCAB.last)}`;
  }
  spare(): string {
    const f = this.r.pick(VOCAB.first);
    return `${f} ${this.r.pick(VOCAB.spare_last)}`;
  }
  email(): string {
    const w = this.r.pick(VOCAB.words);
    const n = 100 + this.r.below(900);
    return `${w}.${n}@${this.r.pick(VOCAB.domains)}.example`;
  }
  phone(): string {
    const cc = this.r.pick(["1", "44", "49", "81", "82"]);
    const a = 100 + this.r.below(900);
    const b = 1000 + this.r.below(9000);
    return `+${cc}-${a}-${b}-${1000 + this.r.below(9000)}`;
  }
  idnum(): string {
    const a = 100000 + this.r.below(900000);
    return `ID-${a}-${10 + this.r.below(90)}`;
  }
  number(): string {
    // nine to twelve digits, no zero in front or at the end
    let d = String(1 + this.r.below(9));
    const k = 7 + this.r.below(3);
    for (let j = 0; j < k; j++) d += String(this.r.below(10));
    return d + String(1 + this.r.below(9));
  }
  address(): string {
    const n = 100 + this.r.below(900);
    const street = this.r.pick(VOCAB.streets);
    const city = this.r.pick(VOCAB.cities);
    return `${n} ${street}, ${city} ${10000 + this.r.below(90000)}`;
  }
  url(): string {
    const h = this.r.pick(VOCAB.hosts);
    return `https://${h}.example/u/${1000 + this.r.below(9000)}`;
  }
  value(): [string, string] {
    const k = this.r.below(6);
    if (k === 0) return ["EMAIL", this.email()];
    if (k === 1) return ["PHONE", this.phone()];
    if (k === 2) return ["ID_NUMBER", this.idnum()];
    if (k === 3) return ["URL", this.url()];
    return ["PERSON", this.name2()];
  }
  distractors(i: number): [string, string][] {
    const n = [0, 3, 24, 96][i % 4];
    const out: [string, string][] = [];
    const seen = new Set<string>();
    while (out.length < n) {
      const v = this.spare();
      if (!seen.has(v)) {
        seen.add(v);
        out.push(["PERSON", v]);
      }
    }
    return out;
  }
}

const withDistractors = (g: Gen, i: number, vault: [string, string][]): [string, string][] => {
  const extra = g.distractors(i);
  if (extra.length === 0) return vault;
  const cut = g.r.below(extra.length + 1);
  const at = g.r.below(vault.length + 1);
  return [...extra.slice(0, cut), ...vault.slice(0, at), ...extra.slice(cut), ...vault.slice(at)];
};

const around = (g: Gen, segs: Seg[]): Seg[] => {
  const before = C(g.words(1 + g.r.below(3)) + " ");
  const after = C(" " + g.words(1 + g.r.below(3)));
  return [before, ...segs, after];
};

const joined = (g: Gen, parts: Seg[][]): Seg[] => {
  const out: Seg[] = [];
  parts.forEach((p, k) => {
    if (k) out.push(C(" " + g.words(1 + g.r.below(2)) + " "));
    out.push(...p);
  });
  return out;
};

const numberSpellings = (v: string): string[] => {
  const mant = `${v[0]}.${v.slice(1)}`;
  const e = v.length - 1;
  return [`${mant}e${e}`, `${v}.0`, `${mant}E+${e}`, `${v}.000`];
};

type Made = { vault: [string, string][]; learn?: [string, string][]; fields?: Seg[][]; data?: Pair[]; entries: string[] };

function famNested(g: Gen, i: number): Made {
  const a = g.name2();
  const kind = i % 3;
  let b: string;
  if (kind === 0) b = `${a} ${g.r.pick(VOCAB.last)}`;
  else if (kind === 1) b = `${g.r.pick(VOCAB.first)} ${a}`;
  else {
    const f = g.r.pick(VOCAB.first);
    b = `${f} ${a} ${g.r.pick(VOCAB.last)}`;
  }
  const vault: [string, string][] = g.r.below(2) ? [["PERSON", a], ["PERSON", b]] : [["PERSON", b], ["PERSON", a]];
  const fields = [around(g, joined(g, [[P(b)], [P(a)]]))];
  fields.push(around(g, [P(a)]));
  if (i % 2) fields.reverse();
  return { vault, fields, entries: ALL };
}

function famOverlap(g: Gen, i: number): Made {
  const f1 = g.r.pick(VOCAB.first) as string;
  const l1 = g.r.pick(VOCAB.last) as string;
  let f2 = g.r.pick(VOCAB.first) as string;
  const a = `${f1} ${l1}`;
  let b = `${l1} ${f2}`;
  if (a === b || f1 === f2) {
    f2 = VOCAB.first[(VOCAB.first.indexOf(f1) + 1) % VOCAB.first.length];
    b = `${l1} ${f2}`;
  }
  let region = `${f1} ${l1} ${f2}`;
  const vault: [string, string][] = i % 2 === 0 ? [["PERSON", a], ["PERSON", b]] : [["PERSON", b], ["PERSON", a]];
  if (i % 3 === 2) {
    const l2 = g.r.pick(VOCAB.last);
    vault.push(["PERSON", `${f2} ${l2}`]);
    region = `${region} ${l2}`;
  }
  return { vault, fields: [around(g, [P(region)])], entries: ALL };
}

function famRepeated(g: Gen, i: number): Made {
  const kind = i % 4;
  if (kind === 3) {
    const v = g.r.pick([...VOCAB.han, ...VOCAB.kana]) as string;
    const before = C(g.r.pick(VOCAB.han_text));
    const segs = [before, P(v), P(v), C(g.r.pick(VOCAB.han_text))];
    return { vault: [["PERSON", v]], fields: [segs], entries: ALL };
  }
  const [label, v] = kind < 2 ? ["PERSON", g.name2()] : g.value();
  const sep = g.r.pick([" ", ", ", " / ", "; ", NL, " - "]);
  const fields = [around(g, [P(v), C(sep), P(v), C(sep), P(v)])];
  if (kind === 1 && label === "PERSON") fields.push(around(g, [C(v + v)]));
  return { vault: [[label, v]], fields, entries: ALL };
}

function famFolded(g: Gen, i: number): Made {
  const kind = i % 8;
  if (kind === 0) {
    const v = g.name2();
    const s = g.r.pick([v.toUpperCase(), v.toLowerCase(), v[0].toLowerCase() + v.slice(1).toUpperCase()]);
    return { vault: [["PERSON", v]], fields: [around(g, [P(s, v)])], entries: ALL };
  }
  if (kind === 1) {
    const v = g.email();
    const first = around(g, [P(v.toUpperCase(), v)]);
    return { vault: [["EMAIL", v]], fields: [first, around(g, [P(wide(v), v)])], entries: ALL };
  }
  if (kind === 2) {
    const v = g.r.pick(VOCAB.single) as string;
    const first = around(g, [P(v.toUpperCase(), v)]);
    return { vault: [["PERSON", v]], fields: [first, around(g, [C(v.toLowerCase())])], entries: ALL };
  }
  if (kind === 3) {
    const v = g.r.pick(VOCAB.capitals) as string;
    const ups = [v.toUpperCase()];
    if (v.includes("i")) ups.push(v.split("i").join(String.fromCharCode(0x130)).toUpperCase());
    if (v.includes(String.fromCharCode(0xdf))) ups.push(v.split(String.fromCharCode(0xdf)).join(String.fromCharCode(0x1e9e)).toUpperCase());
    return { vault: [["PERSON", v]], fields: ups.map((u) => around(g, [P(u, v)])), entries: ALL };
  }
  if (kind === 4) {
    const v = g.r.pick([...VOCAB.accented, ...VOCAB.hangul]) as string;
    return { vault: [["PERSON", v]], fields: [around(g, [P(v.normalize("NFD"), v)])], entries: ALL };
  }
  if (kind === 5) {
    const v = g.name2();
    return { vault: [["PERSON", v]], fields: [around(g, [P(wide(v), v)])], entries: ALL };
  }
  if (kind === 6) {
    const v = g.name2();
    const [first, second] = g.r.below(2) ? [v, v.toUpperCase()] : [v.toUpperCase(), v];
    const written = g.r.pick([v, v.toUpperCase()]);
    return { vault: [["PERSON", first], ["PERSON", second]], fields: [around(g, [P(written, first)])], entries: ALL };
  }
  const v = g.r.pick(VOCAB.single) as string;
  const [first, second] = g.r.below(2) ? [v, v.toUpperCase()] : [v.toUpperCase(), v];
  const one = around(g, [P(v.toUpperCase(), first)]);
  return { vault: [["PERSON", first], ["PERSON", second]], fields: [one, around(g, [P(v, v)])], entries: ALL };
}

function famWhite(g: Gen, i: number): Made {
  const kind = i % 4;
  if (kind < 2) {
    const v = g.name2();
    const [f, l] = v.split(" ");
    const ws = g.r.pick([TAB, "  ", NBSP, NL, EM_SPACE, ` ${TAB} `]);
    return { vault: [["PERSON", v]], fields: [around(g, [PM(f + ws + l, v), C(" and "), P(v)])], entries: ALL };
  }
  if (kind === 2) {
    const v = g.address();
    const [head, tail] = v.split(", ");
    const s = g.r.pick([head + NL + tail, `${head} ${tail}`, `${head},${NL}${tail}`, `${head},  ${tail}`]);
    return { vault: [["ADDRESS", v]], fields: [around(g, [PM(s, v), C(" or "), P(v)])], entries: ALL };
  }
  const v = g.address();
  const [head, tail] = v.split(", ");
  const held = head + NL + tail;
  return { vault: [["ADDRESS", held]], fields: [around(g, [PM(v, held), C(" or "), P(held)])], entries: ALL };
}

function famNumbers(g: Gen, i: number): Made {
  const v = g.number();
  const kind = i % 3;
  if (kind === 0) {
    const s = g.r.pick(numberSpellings(v));
    return { vault: [["ID_NUMBER", v]], fields: [around(g, [PM(s, v), C(" then "), P(v)])], entries: ALL };
  }
  if (kind === 1) {
    const one = around(g, [C(`${v}.7`)]);
    const two = around(g, [C(`1e+${v}`)]);
    return { vault: [["ID_NUMBER", v]], fields: [one, two, around(g, [P(v)])], entries: ALL };
  }
  const data: Pair[] = [[[C("id")], [{ n: Number(v), v }]], [[C("note")], around(g, [P(v)])]];
  return { vault: [["ID_NUMBER", v]], data, entries: DATA };
}

function famEdges(g: Gen, _i: number): Made {
  const a = g.value();
  let b = g.value();
  while (b[1] === a[1]) b = g.value();
  const segs = [P(a[1]), C(` ${g.words(1 + g.r.below(4))} `), P(b[1])];
  return { vault: [a, b], fields: [segs, [P(b[1])]], entries: ALL };
}

function famPlaceholder(g: Gen, i: number): Made {
  const v = g.name2();
  const kind = i % 3;
  if (kind === 0) {
    const segs = [C("see [PERSON_1] and [", `see ${String.fromCharCode(0xff3b)}PERSON_1] and [`), P(v), C("] now")];
    return { vault: [["PERSON", v]], fields: [segs], entries: ALL };
  }
  if (kind === 1) {
    const tagish = `[${v.toUpperCase().split(" ").join("_")}_1]`;
    const segs = [C(`${tagish} `, `${String.fromCharCode(0xff3b)}${tagish.slice(1)} `), P(v)];
    return { vault: [["PERSON", v]], fields: [around(g, segs)], entries: ALL };
  }
  const word = g.r.pick(VOCAB.glued) as string;
  const at = g.r.below(word.length - 3);
  const inner = word.slice(at, at + 4);
  return { vault: [["PERSON", inner], ["PERSON", v]], fields: [around(g, [C(`${word} `), P(v)])], entries: ALL };
}

function famLengths(g: Gen, i: number): Made {
  const kind = i % 4;
  if (kind === 0) {
    const v = g.r.pick([...VOCAB.short, "Q", "Z", String.fromCharCode(0x738b)]) as string;
    return { vault: [["PERSON", v]], fields: [around(g, [C(v)]), [P(v)]], entries: ["hide_value", "tool_data", "tool_json"] };
  }
  if (kind === 1) {
    const k = 20 + g.r.below(200);
    const names: string[] = [];
    for (let j = 0; j < k; j++) names.push(g.name2());
    const v = names.join(" ");
    return { vault: [["PERSON", v]], fields: [around(g, [P(v)])], entries: ALL };
  }
  if (kind === 2) {
    const k = 40 + g.r.below(400);
    let v = "";
    for (let j = 0; j < k; j++) v += g.r.pick(["Ka", "Lo", "Mi", "Nu", "7", "3"]);
    return { vault: [["ID_NUMBER", v]], fields: [around(g, [P(v), C(" "), P(v)])], entries: ALL };
  }
  const unit = g.r.pick(["ha ", "Abc ", "Kim Lee "]);
  const v = unit.repeat(12 + g.r.below(40)).trim();
  return { vault: [["PERSON", v]], fields: [around(g, [P(v)])], entries: ALL };
}

function famNospace(g: Gen, i: number): Made {
  const kind = i % 5;
  if (kind === 0) {
    const v = g.r.pick([...VOCAB.han, ...VOCAB.kana]) as string;
    const before = C(g.r.pick(VOCAB.han_text));
    return { vault: [["PERSON", v]], fields: [[before, P(v), C(g.r.pick(VOCAB.han_text))]], entries: ALL };
  }
  if (kind === 1) {
    const v = g.r.pick(VOCAB.hangul) as string;
    const before = C(`${g.words(1)} `);
    return { vault: [["PERSON", v]], fields: [[before, P(v), C(`${g.r.pick(VOCAB.ko_tail)} `), C(`이${v}`)]], entries: ALL };
  }
  if (kind === 2) {
    const v = g.r.pick(VOCAB.hangul2) as string;
    const before = C(`${g.words(1)} `);
    return { vault: [["PERSON", v]], fields: [[before, P(v), C(`${g.r.pick(VOCAB.ko_tail)} `), C(`${v}금`)]], entries: ALL };
  }
  if (kind === 3) {
    const v = g.r.pick(VOCAB.thai) as string;
    return { vault: [["PERSON", v]], fields: [around(g, [P(v)])], entries: ALL };
  }
  const v = g.r.pick(VOCAB.cyrillic) as string;
  const first = around(g, [P(v)]);
  return { vault: [["PERSON", v]], fields: [first, around(g, [P(v.toUpperCase(), v)])], entries: ALL };
}

function famLeaves(g: Gen, i: number): Made {
  const v = g.name2();
  const [f, l] = v.split(" ");
  let data: Pair[];
  if (i % 2 === 0) data = [[[C(KEYS[0])], [C(f)]], [[C(KEYS[1])], [C(l)]], [[C(KEYS[2])], around(g, [P(v)])]];
  else data = [[[C(f)], [C(l)]], [[P(v)], [C(g.words(2))]], [[C(KEYS[3])], [P(v)]]];
  return { vault: [["PERSON", v]], data, entries: DATA };
}

function famLearned(g: Gen, i: number): Made {
  const n = 1 + (i % 3);
  const learn: [string, string][] = [];
  while (learn.length < n) {
    const x = g.value();
    if (learn.every((y) => x[1] !== y[1])) learn.push(x);
  }
  let held: [string, string][] = [];
  for (let k = 0; k < i % 2; k++) held.push(g.value());
  held = held.filter((h) => learn.every((y) => h[1] !== y[1]));
  const order = Array.from({ length: n }, (_, k) => k);
  for (let k = n - 1; k > 0; k--) {
    const j = g.r.below(k + 1);
    [order[k], order[j]] = [order[j], order[k]];
  }
  const fields = order.map((k) => around(g, [P(learn[k][1]), ...(k !== order[0] ? [C(" and "), P(learn[order[0]][1])] : [])]));
  if (held.length > 0) fields.push(around(g, held.map((h) => P(h[1]))));
  if (i % 4 === 3) {
    const data = fields.map((seg, k): Pair => [[C(KEYS[k % KEYS.length])], seg]);
    return { vault: held, learn, data, entries: DATA };
  }
  return { vault: held, learn, fields, entries: MIDDLEWARE };
}

const FAMILIES: [string, (g: Gen, i: number) => Made][] = [
  ["nested", famNested],
  ["overlap", famOverlap],
  ["repeated", famRepeated],
  ["folded", famFolded],
  ["white-space", famWhite],
  ["numbers", famNumbers],
  ["edges", famEdges],
  ["placeholder-like", famPlaceholder],
  ["lengths", famLengths],
  ["no-space", famNospace],
  ["leaves", famLeaves],
  ["learned", famLearned],
];

/** Every case, in a fixed order: per family, perFamily cases; each takes the next entry its family allows. */
export function cases(seed = SEED, perFamily = PER_FAMILY): Eq3Case[] {
  const out: Eq3Case[] = [];
  FAMILIES.forEach(([name, make], f) => {
    const g = new Gen(new Rng(seed * 1000 + f));
    for (let i = 0; i < perFamily; i++) {
      const c = make(g, i);
      const vault = withDistractors(g, i, c.vault);
      const entry = c.entries[i % c.entries.length];
      const one: Eq3Case = { id: `eq3-${name}-${String(i).padStart(4, "0")}`, family: name, entry, vault, learn: c.learn ?? [] };
      if (c.data) one.data = c.data;
      else if (DATA.includes(entry)) one.data = c.fields!.map((f2, k): Pair => [[C(KEYS[k % KEYS.length])], f2]);
      else one.fields = c.fields;
      out.push(one);
    }
  });
  return out;
}

/** The fixed public subset: the j-th case of it is case j * k + j % k (k = length / n, rounded down), so that each family
 *  and each entry is in it (every k-th case alone would meet only some entries, which go round per family). */
export function subset(all: Eq3Case[], n = 2000): Eq3Case[] {
  const step = Math.max(1, Math.floor(all.length / n));
  const out: Eq3Case[] = [];
  for (let j = 0; j < Math.min(n, Math.floor(all.length / step)); j++) if (j * step + (j % step) < all.length) out.push(all[j * step + (j % step)]);
  return out;
}

/** sha256 of the cases as compact JSON, the same text Python's json.dumps(ensure_ascii=False) writes. */
export const digest = (all: unknown): string => createHash("sha256").update(JSON.stringify(all)).digest("hex");

export const textOf = (segs: Seg[]): string => segs.map((s) => s.c ?? s.p ?? s.pm ?? "").join("");

// --- the npm runner and check (b) ----------------------------------------------------------------------------------

const TAG = /\[[A-Z][A-Z0-9_]{0,31}_[0-9]{1,12}\]/y;
const TAGS = /\[[A-Z][A-Z0-9_]{0,31}_[0-9]{1,12}\]/g;
const FOREIGN = "[PERSON_999999]";

export interface Lib {
  createVault: () => any;
  piiMiddleware: (options: any) => any;
}

/** A stand-in detector: the first place of each learned value in the text it is given. */
const firstPlaces = (learn: [string, string][]) => ({
  sensitivity: 0,
  async detect(text: string) {
    const out: { start: number; end: number; label: string; source: "model" }[] = [];
    for (const [label, value] of learn) {
      const i = text.indexOf(value);
      if (i >= 0) out.push({ start: i, end: i + value.length, label, source: "model" });
    }
    return out.sort((a, b) => a.start - b.start || b.end - a.end);
  },
});

export const dataOf = (pairs: Pair[]): Record<string, unknown> => {
  const out: Record<string, unknown> = {};
  for (const [key, value] of pairs) out[textOf(key)] = value.length === 1 && value[0].n !== undefined ? value[0].n : textOf(value);
  return out;
};

/** The segments of each text the entry gives back: one per field, or the fields joined by a line break (tool_text). */
export const textSegments = (c: Eq3Case): Seg[][] => {
  if (c.entry !== "tool_text") return c.fields!;
  const out: Seg[] = [];
  c.fields!.forEach((f, k) => {
    if (k) out.push({ c: NL });
    out.push(...f);
  });
  return [out];
};

/** [outputs, vault, record] of one case through the AI SDK middleware or the plain vault API of `lib`. */
export async function run(c: Eq3Case, lib: Lib): Promise<[unknown, any, { id: string; sent: string; vault: string; restored: string }]> {
  const vault = lib.createVault();
  for (const [label, value] of c.vault) vault.tag(label, value);
  let outputs: unknown;
  if (c.entry === "hide") outputs = c.fields!.map((f) => vault.hide(textOf(f)));
  else if (c.entry === "hide_value") outputs = c.fields!.map((f) => vault.hideValue(textOf(f)));
  else {
    const mw = lib.piiMiddleware({ redactor: firstPlaces(c.learn), vault });
    const asked = [
      { role: "user", content: [{ type: "text", text: "Read the tool result." }] },
      { role: "assistant", content: [{ type: "tool-call", toolCallId: "c1", toolName: "tool", input: {} }] },
    ];
    const tool = (output: unknown) => ({ role: "tool", content: [{ type: "tool-result", toolCallId: "c1", toolName: "tool", output }] });
    let prompt: unknown[];
    if (c.entry === "user") prompt = c.fields!.map((f) => ({ role: "user", content: [{ type: "text", text: textOf(f) }] }));
    else if (c.entry === "tool_text") prompt = [...asked, tool({ type: "text", value: textOf(textSegments(c)[0]) })];
    else if (c.entry === "tool_data") prompt = [...asked, tool({ type: "json", value: dataOf(c.data!) })];
    else prompt = [...asked, tool({ type: "text", value: JSON.stringify(dataOf(c.data!)) })];
    const out = await mw.transformParams({ params: { prompt } });
    const p = out.prompt as any[];
    if (c.entry === "user") outputs = p.map((m) => m.content[0].text);
    else {
      const o = p[2].content[0].output;
      outputs = c.entry === "tool_data" ? o.value : c.entry === "tool_json" ? JSON.parse(o.value) : [o.value];
    }
  }
  const sent = JSON.stringify(outputs);
  const tags = [...new Set(sent.match(TAGS) ?? [])].sort();
  const record = { id: c.id, sent, vault: JSON.stringify(vault.toJSON()), restored: vault.restore([...tags, FOREIGN].join(" ")) };
  return [outputs, vault, record];
}

const oneText = (out: unknown, segs: Seg[], mw: boolean, vault: any): string | undefined => {
  if (typeof out !== "string") return `not a string: ${JSON.stringify(out)}`;
  let pos = 0;
  for (const s of segs) {
    if (s.c !== undefined || (s.pm !== undefined && !mw)) {
      const want = s.c !== undefined ? (mw && s.m !== undefined ? s.m : s.c) : s.pm!;
      if (!out.startsWith(want, pos)) return `control ${JSON.stringify(want)} not at ${pos} of ${JSON.stringify(out)}`;
      pos += want.length;
      continue;
    }
    TAG.lastIndex = pos;
    const m = TAG.exec(out);
    if (!m) return `plant ${JSON.stringify(s.p ?? s.pm)} not one placeholder at ${pos} of ${JSON.stringify(out)}`;
    const held = vault.value(m[0]);
    if (held !== s.v) return `plant ${JSON.stringify(s.p ?? s.pm)}: ${m[0]} restores to ${JSON.stringify(held)}`;
    pos = TAG.lastIndex;
  }
  return pos === out.length ? undefined : `more after ${pos} of ${JSON.stringify(out)}`;
};

/** Check (b) of a case: undefined, or the first problem. */
export function check(c: Eq3Case, outputs: unknown, vault: any): string | undefined {
  const mw = MIDDLEWARE.includes(c.entry);
  if (c.fields) {
    const texts = textSegments(c);
    const outs = outputs as unknown[];
    if (outs.length !== texts.length) return `${outs.length} outputs for ${texts.length} texts`;
    for (let k = 0; k < texts.length; k++) {
      const bad = oneText(outs[k], texts[k], mw, vault);
      if (bad) return bad;
    }
    return undefined;
  }
  if (outputs === null || typeof outputs !== "object" || Array.isArray(outputs)) return `not an object: ${JSON.stringify(outputs)}`;
  const items = Object.entries(outputs as Record<string, unknown>);
  if (items.length !== c.data!.length) return `${items.length} fields for ${c.data!.length}`;
  for (let k = 0; k < items.length; k++) {
    const [key, value] = items[k];
    const [ks, vs] = c.data![k];
    const kb = oneText(key, ks, mw, vault);
    if (kb) return `key: ${kb}`;
    const vb = vs.length === 1 && vs[0].n !== undefined ? oneText(value, [{ p: String(vs[0].n), v: vs[0].v }], mw, vault) : oneText(value, vs, mw, vault);
    if (vb) return `value: ${vb}`;
  }
  return undefined;
}
