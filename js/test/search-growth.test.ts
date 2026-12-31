// Doubling tests of the paths of the 1.7.3 search (EQ9 of the release standard), with the doubling floor's helper (doubling.ts): sizes n, 2n and 4n, at most 3 times per
// doubling. They are written before the search changes and pass on the code of BASE172 too; each axis searches texts
// the vault has not searched just before (nine texts in turn), so that a memo of the last searches cannot answer.
//   - text length            find (with variants) over a text with 2,000 known values, values in it every few words
//   - known values           find over one text, with more and more values held (64 of them in the text)
//   - long values            more and more known values longer than 32 units, each once in the text
//   - a long value repeated  one long value that repeats itself, written again and again
//   - leaves of JSON data    the AI SDK middleware on a tool result with more and more leaves, a value in one of eight
// Timing tests: the private release gate runs the *growth* files alone; PII_SKIP_TIMING=1 skips them.
import { readFileSync } from "node:fs";
import { describe, expect, it } from "vitest";
import { piiMiddleware } from "../src/ai-sdk";
import { createVault, type Vault } from "../src/vault";
import { assertDoubling, assertDoublingAsync } from "./doubling";

const VOCAB = JSON.parse(readFileSync(new URL("../../python/tests/eq3_vocab.json", import.meta.url), "utf8"));
const NAMES: string[] = [];
for (const l of [...VOCAB.last, ...VOCAB.spare_last]) for (const f of VOCAB.first) NAMES.push(`${f} ${l}`);
const VALUES: string[] = [...NAMES, ...Array.from({ length: 2000 - NAMES.length }, (_, i) => `${VOCAB.words[i % VOCAB.words.length]}.${1000 + i}@relay.example`)];
const WORDS: string[] = VOCAB.words;

const held = (values: readonly string[]): Vault => {
  const v = createVault();
  for (const x of values) v.tag(x.includes("@") ? "EMAIL" : "PERSON", x);
  return v;
};
/** Prose of about `size` characters: ordinary words, a value of `values` every fifth word. */
const prose = (size: number, values: readonly string[], salt: number): string => {
  let out = `${salt} `;
  for (let j = 0; out.length < size; j++) out += j % 5 === 4 ? `${values[(j * 31) % values.length]} ` : `${WORDS[(j * 7 + salt) % WORDS.length]} `;
  return out;
};
const cycle = <T>(xs: T[]) => {
  let k = 0;
  return () => xs[k++ % xs.length];
};
const NINE = Array.from({ length: 9 }, (_, i) => i);

describe.skipIf(process.env.PII_SKIP_TIMING === "1")("doubling: the paths of the 1.7.3 search", () => {
  it("text length (2,000 values held)", () => {
    const vault = held(VALUES);
    const r = assertDoubling("search text-length", 16_000, (n) => {
      const next = cycle(NINE.map((s) => prose(n, VALUES, s)));
      return () => void vault.find(next(), { variants: true });
    });
    expect(r.rejected).toBe(false);
  });

  it("known values (one text of 32,000 characters)", () => {
    const inText = VALUES.slice(0, 64);
    const r = assertDoubling("search known-values", 500, (n) => {
      const vault = held(VALUES.slice(0, n));
      const next = cycle(NINE.map((s) => prose(32_000, inText, s)));
      return () => void vault.find(next(), { variants: true });
    });
    expect(r.rejected).toBe(false);
  });

  it("long values (more and more held, each over 32 units; 100 of them in one text)", () => {
    const long = (i: number) => `${NAMES[i % NAMES.length]} ${NAMES[(i * 7 + 3) % NAMES.length]} ${NAMES[(i * 13 + 5) % NAMES.length]} ${i}`;
    const inText = Array.from({ length: 100 }, (_, i) => long(i));
    const texts = NINE.map((s) => `${s} ${inText.map((v, i) => `${WORDS[i % WORDS.length]} ${v}`).join(" ")}`);
    const r = assertDoubling("search long-values", 200, (n) => {
      const vault = held(Array.from({ length: n }, (_, i) => long(i)));
      const next = cycle(texts);
      return () => void vault.find(next(), { variants: true });
    });
    expect(r.rejected).toBe(false);
  });

  it("a long value that repeats itself, written again and again", () => {
    const value = Array.from({ length: 24 }, () => "ha").join(" ");
    const vault = held([value]);
    const r = assertDoubling("search long-repeated", 200, (n) => {
      const next = cycle(NINE.map((s) => `${s} ${Array.from({ length: n }, () => value).join(" ")} end`));
      return () => void vault.find(next(), { variants: true });
    });
    expect(r.rejected).toBe(false);
  });

  // B5 (c), G13: a tool result whose rows' names the vault learns while it is read, on the first call (a new vault each
  // time) and on a later one (the same vault, the names held)
  it("rows learned in the call: 250 to 2,000 rows, first and later call", async () => {
    const rows = (n: number) => Array.from({ length: n }, (_, i) => ({ id: 100000 + i, note: `order ${i}`, name: NAMES[i % NAMES.length] }));
    const finder = (names: string[]) => ({
      sensitivity: 0,
      async detect(text: string) {
        const out: { start: number; end: number; label: string; source: "model" }[] = [];
        for (const v of names) for (let i = text.indexOf(v); i >= 0; i = text.indexOf(v, i + v.length)) out.push({ start: i, end: i + v.length, label: "PERSON", source: "model" });
        return out.sort((a, b) => a.start - b.start);
      },
    });
    const prompt = (n: number) => [
      { role: "user", content: [{ type: "text", text: "Look up the customers." }] },
      { role: "assistant", content: [{ type: "tool-call", toolCallId: "c1", toolName: "crm", input: {} }] },
      { role: "tool", content: [{ type: "tool-result", toolCallId: "c1", toolName: "crm", output: { type: "json", value: rows(n) } }] },
    ];
    const names = (n: number) => [...new Set(rows(n).map((r) => r.name))];
    // 250, 500 and 1,000 rows, then 500, 1,000 and 2,000: every doubling from 250 to 2,000 (B5 (c)); the gate's step
    // b5-growth keeps the printed lines, which give the seconds for 2,000 rows
    for (const start of [250, 500]) {
      const first = await assertDoublingAsync("search learned-rows first", start, (n) => {
        const p = prompt(n);
        const f = finder(names(n));
        return () => piiMiddleware({ vault: createVault(), redactor: f as never }).transformParams({ params: { prompt: p } as never });
      });
      expect(first.rejected).toBe(false);
      const later = await assertDoublingAsync("search learned-rows later", start, (n) => {
        const p = prompt(n);
        const mw = piiMiddleware({ vault: createVault(), redactor: finder(names(n)) as never });
        return () => mw.transformParams({ params: { prompt: p } as never });
      });
      expect(later.rejected).toBe(false);
    }
  }, 600_000);

  it("leaves of JSON data through the AI SDK middleware (a value in one leaf of eight)", async () => {
    const vault = held(VALUES);
    const mw = piiMiddleware({ vault, redactor: { sensitivity: 0, detect: async () => [] } as never });
    const prompts = (n: number) =>
      NINE.map((s) => {
        const data: Record<string, string> = {};
        for (let i = 0; i < n; i++) data[`k${s}_${i}`] = i % 8 === 0 ? `note for ${VALUES[i % VALUES.length]}` : `${WORDS[i % WORDS.length]} ${s} ${i}`;
        return [
          { role: "user", content: [{ type: "text", text: "Read the tool result." }] },
          { role: "assistant", content: [{ type: "tool-call", toolCallId: "c1", toolName: "tool", input: {} }] },
          { role: "tool", content: [{ type: "tool-result", toolCallId: "c1", toolName: "tool", output: { type: "json", value: data } }] },
        ];
      });
    const r = await assertDoublingAsync("search json-leaves", 1_000, (n) => {
      const next = cycle(prompts(n));
      return () => mw.transformParams({ params: { prompt: next() } as never });
    });
    expect(r.rejected).toBe(false);
  }, 120_000);
});
