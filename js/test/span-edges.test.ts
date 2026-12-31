// Issue #5, span edges (the span-edge note): the shared fixed-span cases of criterion 2
// (python/tests/span_edge_cases.json, run by all six packages), the snapping cases of criterion 3
// (native/core/tests/snap_cases.json, also run against the C core by native/core/tests/run_tests.py) and the expected
// outputs of the note that do not need a model.
import { existsSync, readFileSync } from "node:fs";
import { describe, expect, it } from "vitest";
import { applyRedaction, redactWithVault } from "../src/redactor";
import { Lists } from "../src/lists";
import { detectTableSpans, finishDetect } from "../src/table";
import { createVault, plainSpans, valueEdges, valueSpans } from "../src/vault";
import type { Span } from "../src/types";

interface EdgeCase {
  id: string;
  text: string;
  start: number;
  end: number;
  label: string;
  source: Span["source"];
  vault: [number, number] | null;
  plain: [number, number] | null;
}
const edgeCases: EdgeCase[] = JSON.parse(readFileSync(new URL("../../python/tests/span_edge_cases.json", import.meta.url), "utf8")).cases;
/** UTF-16 offset of each code point index of `t`. */
const units = (t: string) => {
  const u = [0];
  for (const ch of t) u.push(u[u.length - 1] + ch.length);
  return u;
};

describe("criterion 2: shared fixed-span cases", () => {
  it(`all ${edgeCases.length} cases, vault and plain, through the span helpers`, () => {
    const bad: string[] = [];
    for (const c of edgeCases) {
      const u = units(c.text);
      const cp = new Map(u.map((x, i) => [x, i]));
      const span: Span = { start: u[c.start], end: u[c.end], label: c.label, source: c.source };
      for (const mode of ["vault", "plain"] as const) {
        const got = mode === "vault" ? valueSpans(c.text, [span]) : plainSpans(c.text, [span]);
        const want = c[mode];
        const g = got.length ? [cp.get(got[0].start), cp.get(got[0].end)] : null;
        if (JSON.stringify(g) !== JSON.stringify(want)) bad.push(`${c.id} ${mode}: ${JSON.stringify(g)} want ${JSON.stringify(want)}`);
      }
      // plain and vault edges agree, except x1, x2 and spans the vault keeps as found
      const x = c.label === "SECRET" || c.id.startsWith("hand/x1-");
      if (!x && JSON.stringify(c.vault) !== JSON.stringify(c.plain)) bad.push(`${c.id}: plain and vault differ`);
    }
    expect(bad.slice(0, 10)).toEqual([]);
  });

  it("through the public APIs: what the vault learns, and the plain applicator over the cleaned spans", () => {
    const bad: string[] = [];
    for (const c of edgeCases) {
      if (c.source === "vault" || c.id.includes("/table/") || c.id.includes("/regex/")) continue; // (the vault rows: helper level)
      const u = units(c.text);
      const span: Span = { start: u[c.start], end: u[c.end], label: c.label, source: c.source };
      const vault = createVault();
      applyRedaction(c.text, [span], { vault });
      const learned = vault.entries().map((e) => e.value);
      const want = c.vault ? [c.text.slice(u[c.vault[0]], u[c.vault[1]])] : [];
      const asMarked = c.text.slice(span.start, span.end);
      if (JSON.stringify(learned) !== JSON.stringify(c.source === "block" ? (asMarked.trim() ? [asMarked] : []) : want))
        bad.push(`${c.id} vault learned ${JSON.stringify(learned)}`);
      // mask mode: one mask character per code point of the cleaned span
      const p = plainSpans(c.text, [span]);
      const masked = applyRedaction(c.text, p, { mode: "mask" });
      const wantMasked = c.plain
        ? c.text.slice(0, u[c.plain[0]]) + "*".repeat(c.plain[1] - c.plain[0]) + c.text.slice(u[c.plain[1]])
        : c.text;
      if (masked !== wantMasked) bad.push(`${c.id} mask ${JSON.stringify(masked)}`);
    }
    expect(bad.slice(0, 10)).toEqual([]);
  });
});

interface SnapRow {
  id: string;
  text: string;
  spans: [number, number, string, number][];
  want: [number, number, string, number][];
  plain: boolean;
  words: boolean;
  delimiter?: "," | "\t" | ";";
  vote?: boolean;
  allow?: [string, string | null][];
  block?: [string, string][];
}
const snapRows: SnapRow[] = JSON.parse(readFileSync(new URL("../../native/core/tests/snap_cases.json", import.meta.url), "utf8")).rows;
const SRC: Record<number, Span["source"]> = { 1: "model", 2: "regex", 3: "model+regex", 4: "table", 8: "block" };
const BITS: Record<string, number> = { model: 1, regex: 2, "model+regex": 3, table: 4, block: 8 };

describe("criterion 3: snapping cases (the same table as the C core)", () => {
  for (const r of snapRows) {
    it(r.id, () => {
      const u = units(r.text);
      const cp = new Map(u.map((x, i) => [x, i]));
      const spans: Span[] = r.spans.map(([s, e, label, src]) => ({ start: u[s], end: u[e], label, source: SRC[src] }));
      const allow = r.allow?.map(([text, label]) => (label === null ? text : { text, label }));
      const block = r.block?.map(([text, label]) => ({ text, label }));
      const lists = allow || block ? new Lists(allow, block as never) : null;
      const got = r.plain
        ? finishDetect(r.text, spans, lists, r.words)
        : detectTableSpans(r.text, spans, { delimiter: r.delimiter, vote: r.vote }, undefined, [], r.words, lists);
      expect(got.map((s) => [cp.get(s.start), cp.get(s.end), s.label, BITS[s.source]])).toEqual(r.want);
    });
  }
});

describe("expected outputs of the note (model-free rows)", () => {
  const person = (text: string, part: string, at = text.indexOf(part)): Span => ({ start: at, end: at + part.length, label: "PERSON", source: "model" });
  const detect = (text: string, spans: Span[], lists: Lists | null = null) => finishDetect(text, spans, lists, true);
  const plain = (text: string, spans: Span[], opts = {}) => applyRedaction(text, plainSpans(text, spans), opts);

  it("short replay: Al's car", () => {
    const text = "Al's car";
    const found = detect(text, [person(text, "Al")]);
    expect(plain(text, found)).toBe("[PERSON] car");
    const vault = createVault();
    applyRedaction(text, found, { vault });
    expect(vault.entries().map((e) => e.value)).toEqual(["Al's"]);
    expect(vault.find("Then Al's car again").map((h) => h.value)).toEqual(["Al's"]); // a detector-free repeat
  });

  it("whitespace stem: a PERSON span ' Al' before 's keeps the 1.7.2 widening", () => {
    const text = "x Al's car";
    expect(detect(text, [{ start: 1, end: 4, label: "PERSON", source: "model" }]).map((s) => text.slice(s.start, s.end))).toEqual([" Al's"]);
  });

  it("persisted vault: [PERSON_1] = Kim's", () => {
    const vault = createVault([{ tag: "[PERSON_1]", label: "PERSON", value: "Kim's" }]);
    const text = "Kim's car. Kim is here.";
    const found = detect(text, [person(text, "Kim", 0), person(text, "Kim", 11)]);
    const out = redactWithVault(text, found, vault).text; // (redact with a vault: the known values are searched too)
    expect(out).toBe("[PERSON_1] car. [PERSON_2] is here.");
    expect(vault.restore(out)).toBe(text);
  });

  it("SECRET: dad's, and a SECRET marked with its spaces", () => {
    const a = "My password is dad's";
    const found = detect(a, [{ start: 15, end: 18, label: "SECRET", source: "model" }]);
    expect(plain(a, found)).toBe("My password is [SECRET]");
    const b = 'pw: " hunter2 "';
    expect(plain(b, [{ start: 5, end: 14, label: "SECRET", source: "model" }])).toBe('pw: "[SECRET]"');
  });

  it("block over SECRET: every character 1.7.2 covered stays covered", () => {
    const text = "Dad's car";
    const lists = new Lists(undefined, [{ text: "Dad", label: "PERSON" }]);
    const found = detect(text, [{ start: 0, end: 3, label: "SECRET", source: "model" }], lists);
    expect(found.map((s) => [s.start, s.end])).toEqual([[0, 5]]);
  });

  it("split grapheme: !\\u0301Alice", () => {
    const text = "!" + String.fromCharCode(0x301) + "Alice";
    const span: Span = { start: 0, end: text.length, label: "PERSON", source: "model" };
    expect(plain(text, [span])).toBe("!" + String.fromCharCode(0x301) + "[PERSON]");
    const vault = createVault();
    expect(applyRedaction(text, [span], { vault })).toBe("!" + String.fromCharCode(0x301) + "[PERSON_1]");
    expect(vault.entries().map((e) => e.value)).toEqual(["Alice"]);
  });

  it("explicit spans: applyRedaction applies the caller's ranges as given", () => {
    expect(applyRedaction("x 1998.", [{ start: 2, end: 7, label: "DATE_OF_BIRTH", source: "model" }])).toBe("x [DATE_OF_BIRTH]");
  });

  it("final allow: allow=[Kim], Kim's car", () => {
    const text = "Kim's car";
    const found = detect(text, [person(text, "Kim")], new Lists(["Kim"], undefined));
    expect(plain(text, found)).toBe("Kim's car");
  });

  it("short value: I met Al.", () => {
    const text = "I met Al.";
    const span = person(text, "Al.");
    expect(plain(text, [span])).toBe("I met [PERSON]");
    const vault = createVault();
    expect(applyRedaction(text, [span], { vault })).toBe("I met [PERSON_1]");
    expect(vault.entries().map((e) => e.value)).toEqual(["Al."]);
  });

  it("CRLF: Kim, CR, LF, Lee", () => {
    const text = "Kim\r\nLee";
    const span = person(text, "Kim\r\n");
    expect(plain(text, [span])).toBe("[PERSON]\r\nLee");
    const vault = createVault();
    applyRedaction(text, [span], { vault });
    expect(vault.entries().map((e) => e.value)).toEqual(["Kim"]);
  });

  it("callbacks get the cleaned span and its text", () => {
    const text = "He lives at 12 Main St.";
    const seen: [number, number, string][] = [];
    const out = plain(text, [{ start: 12, end: 23, label: "ADDRESS", source: "model" }], {
      replace: (s: Span, orig: string) => (seen.push([s.start, s.end, orig]), "<A>"),
    });
    expect(out).toBe("He lives at <A>.");
    expect(seen).toEqual([[12, 22, "12 Main St"]]);
  });

  it("x1: a DATE_OF_BIRTH timestamp keeps its time in the plain paths", () => {
    const text = "Born 1990-01-02T00:00.";
    expect(plain(text, [{ start: 5, end: 22, label: "DATE_OF_BIRTH", source: "model" }])).toBe("Born [DATE_OF_BIRTH].");
    expect(valueEdges(text, 5, 22, "DATE_OF_BIRTH")).toEqual([5, 15]);
  });
});

describe("criterion 7: the README examples of span edges, run", () => {
  const READMES = ["js", "python", "swift", "android", "flutter", "rust", "native/core"].flatMap((p) => [`${p}/README.md`, `${p}/README.ko.md`]);
  const read = (p: string) => readFileSync(new URL(`../../${p}`, import.meta.url), "utf8");
  const model = (text: string, part: string, label: string): Span => ({ start: text.indexOf(part), end: text.indexOf(part) + part.length, label, source: "model" });
  const redact = (text: string, spans: Span[], lists: Lists | null = null) => {
    const found = finishDetect(text, spans, lists, true);
    return applyRedaction(text, plainSpans(text, found));
  };
  const RQ = String.fromCharCode(0x2019);
  const PACKAGES = READMES.filter((p) => !p.startsWith("native/core"));
  // (each example with the span a model marks, and the text the READMEs quote: the six packages' and, for the address,
  // the core's)
  const examples: [string, string, Span[], string, string[]][] = [
    ["He lives at 12 Main St.", "He lives at [ADDRESS].", [model("He lives at 12 Main St.", "12 Main St.", "ADDRESS")], "12 Main St.", READMES],
    ["(CLM-IND-98271)", "([ID_NUMBER])", [model("(CLM-IND-98271)", "CLM-IND-98271)", "ID_NUMBER")], "(CLM-IND-98271)", PACKAGES],
    ["I met Al.", "I met [PERSON]", [model("I met Al.", "Al.", "PERSON")], "I met Al.", PACKAGES],
    ["Kim's car", "[PERSON]'s car", [model("Kim's car", "Ki", "PERSON")], "Kim's car", PACKAGES],
    ["Tiffany & Co.", "[ORG]", [model("Tiffany & Co.", "Tiffany & Co.", "ORG")], "Tiffany & Co.", PACKAGES],
  ];
  for (const [input, output, spans, quoted, where] of examples)
    it(`${input} -> ${output}`, () => {
      expect(redact(input, spans)).toBe(output);
      for (const p of where) expect(read(p).includes(quoted), p).toBe(true);
    });

  it("block entries match before all four spellings of the possessive, and allow sees the stopped span", () => {
    const lists = new Lists(undefined, [{ text: "Kim", label: "PERSON" }]);
    for (const k of ["Kim's", "Kim" + RQ + "s", "Kim'S", "Kim" + RQ + "S"]) {
      expect(redact(k, [], lists)).toBe("[PERSON]" + k.slice(3));
      for (const p of READMES) expect(read(p).includes(`"${k}"`), `${p} ${k}`).toBe(true);
    }
    expect(redact("Kim's car", [model("Kim's car", "Kim", "PERSON")], new Lists(["Kim"], undefined))).toBe("Kim's car");
    expect(redact("McDonald's menu", [model("McDonald's menu", "McDonald", "ORG")])).toBe("[ORG] menu");
    expect(redact("Al's car", [model("Al's car", "Al", "PERSON")])).toBe("[PERSON] car");
  });
});

// Criterion 1 with a real model (nano): every plain entry point masks, returns and passes the cleaned spans.
const MODELS = process.env.PII_MODELS ?? new URL("./models/", import.meta.url).pathname;
const localFetch = (async (url: string) => new Response(readFileSync(url.replace("file://", "")))) as unknown as typeof fetch;
describe.skipIf(!existsSync(`${MODELS}/pii-nano/onnx/model_q4.onnx`))("criterion 1: the plain entry points with a model (nano)", () => {
  const TEXTS = [
    "He lives at 12 Main St.", "The claim (CLM-IND-98271) was filed.", "Born on 1990-01-02.", "Kim's car. Kim’s car.",
    "Call Maria Lopez at 010-1234-5678.", "Email kim@example.com, please.", "My password is hunter2!", "I met Al.",
    "Write to “Maria Lopez” at (02) 1234-5678.",
  ];
  it("redact, redactTable, the replace callback, mask mode and the AI SDK middleware without a vault", async () => {
    const { createRedactor } = await import("../src/redactor");
    const { piiMiddleware } = await import("../src/ai-sdk");
    const r = await createRedactor({ size: "nano", modelUrl: `file://${MODELS}/pii-nano/`, fetch: localFetch, cache: false });
    for (const text of TEXTS) {
      const found = await r.detect(text);
      const out = await r.redact(text);
      expect(out.spans, text).toEqual(plainSpans(text, found)); // (the cleaned spans, label and source kept)
      expect(plainSpans(text, out.spans), text).toEqual(out.spans);
      expect(out.text, text).toBe(applyRedaction(text, out.spans));
      const seen: [Span, string][] = [];
      await r.redact(text, { replace: (s, orig) => (seen.push([s, orig]), "<X>") });
      expect(seen, text).toEqual(out.spans.map((s) => [s, text.slice(s.start, s.end)]));
      const masked = (await r.redact(text, { mode: "mask" })).text;
      expect(Array.from(masked).filter((c) => c === "*").length, text).toBe(out.spans.reduce((n, s) => n + Array.from(text.slice(s.start, s.end)).length, 0) + Array.from(text).filter((c) => c === "*").length);
      const sent: any = await piiMiddleware({ redactor: r }).transformParams({ params: { prompt: [{ role: "user", content: [{ type: "text", text }] }] } } as any);
      expect(sent.prompt[0].content[0].text, text).toBe(out.text);
    }
    const csv = "name,address\nKim Minsu,12 Main St.\nLee Jiwon,3 Oak Ave.\n";
    const t = await r.redactTable(csv);
    const raw = await r.detectTable(csv);
    expect(t.spans).toEqual(plainSpans(csv, raw));
    expect(t.text).toBe(applyRedaction(csv, t.spans));
    await r.dispose();
  }, 120000);
});
