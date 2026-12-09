// The thresholds of the 1.7.3 search (EQ4 of the release standard)
// and its failure points (EQ8). Each threshold has a case below it, above it and across it:
//   - 32 units: a spelling stops in the search index's trie and is confirmed where its first 32 units stand (TRIE_DEPTH)
//   - a long spelling at few places is confirmed one place at a time, at many places by one pass over the text
//   - the memo of find keeps the last 8 texts (MEMO_MAX), for one version of the vault
//   - the vault grows between two searches of one text
//   - a text over 256 Ki characters lets go of what its search made on the way to its hits (LET_GO_CHARS)
//   - one walk of the white-space reading, or of the reading as written for a spelling with other white space
// EQ8: a search whose index walk fails makes the middleware call fail, and nothing is sent.
import { describe, expect, it } from "vitest";
import { AIMessage, HumanMessage } from "langchain";
import { piiMiddleware } from "../src/ai-sdk";
import { piiMiddleware as langchainMiddleware } from "../src/langchain";
import { createVault, failNextSearch, onLetGo } from "../src/vault";

const hits = (v: ReturnType<typeof createVault>, text: string, variants = false) =>
  v.find(text, { variants }).map((h) => [h.start, h.end, h.value]);
const letters = (n: number, from = 0) => Array.from({ length: n }, (_, i) => String.fromCharCode(97 + ((i + from) % 26))).join("");

describe("EQ4: the 32 units of the trie", () => {
  for (const n of [31, 32, 33, 64]) {
    it(`finds a value of ${n} units as written, in capitals, and caseless`, () => {
      const word = letters(n);
      const name = `A${letters(n - 4, 3)} Cd`; // (two words of n units: caseless)
      const v = createVault();
      v.tag("ID_NUMBER", word);
      v.tag("PERSON", name);
      const text = `x ${word} y ${word.toUpperCase()} z ${name.toLowerCase()} w`;
      expect(hits(v, text)).toEqual([
        [2, 2 + n, word],
        [5 + n, 5 + 2 * n, word],
        [8 + 2 * n, 8 + 3 * n, name],
      ]);
    });
  }

  it("a 33-unit value whose first 32 units are another value: each where it stands", () => {
    const short = letters(32);
    const long = `${short}q`;
    const v = createVault();
    v.tag("ID_NUMBER", short);
    v.tag("ID_NUMBER", long);
    expect(hits(v, `a ${long} b ${short} c`)).toEqual([
      [2, 35, long],
      [38, 70, short],
    ]);
  });

  it("across: a long value cut at the end of the text is not found, its shorter value is", () => {
    const long = letters(40);
    const v = createVault();
    v.tag("ID_NUMBER", long);
    v.tag("ID_NUMBER", long.slice(0, 33));
    expect(hits(v, `a ${long.slice(0, 39)}`)).toEqual([]);
    expect(hits(v, `a ${long.slice(0, 33)}`)).toEqual([[2, 35, long.slice(0, 33)]]);
  });
});

describe("EQ4: the root of the trie, first units below 256 in its array and from 256 in its table", () => {
  // (since the first 1.7.3 rc: the root held an array of all 65,536 units, 256 KiB per trie)
  const naive = (vals: readonly string[], text: string) => {
    const out: [number, number, string][] = [];
    for (const v of vals) for (let i = text.indexOf(v); i >= 0; i = text.indexOf(v, i + 1)) out.push([i, i + v.length, v]);
    return out.sort((a, b) => a[0] - b[0] || b[1] - a[1]);
  };
  it("values that start at 255, 256 and far above, next to Latin ones, each where it stands", () => {
    const vals = ["ÿrjan9", "Āda9", "김민수", "สมชาย", "😀x9", "Zed9", "민김수"];
    const v = createVault();
    for (const x of vals) v.tag("ID_NUMBER", x);
    const text = `a ${vals.join(" b ")} c ${[...vals].reverse().join(" ")} 김 สม 😀 Ā ÿ`;
    expect(hits(v, text)).toEqual(naive(vals, text).map(([s, e, x]) => [s, e, x]));
  });
  it("500 values that start with a unit from 256 (the table under the root grows) and 50 below", () => {
    const high = Array.from({ length: 500 }, (_, i) => `${String.fromCharCode(0xac00 + i * 7)}민${i}`);
    const low = Array.from({ length: 50 }, (_, i) => `id${letters(4, i)}${i}`);
    const v = createVault();
    for (const x of [...high, ...low]) v.tag("ID_NUMBER", x);
    const picks = [...high.filter((_, i) => i % 37 === 0), ...low.filter((_, i) => i % 9 === 0)];
    const text = picks.join(" / ") + ` ${String.fromCharCode(0xac00)} 민 id`;
    expect(hits(v, text)).toEqual(naive(picks, text));
  });
});

describe("EQ4: a long spelling at few places and at many", () => {
  const value = Array.from({ length: 20 }, () => "ha").join(" "); // 59 characters that repeat themselves
  it("once in a text: one place, confirmed as it stands", () => {
    const v = createVault();
    v.tag("PERSON", value);
    expect(hits(v, `so ${value} end`)).toEqual([[3, 3 + value.length, value]]);
  });
  it("at the switch and beyond: every overlapping place, merged into one hit", () => {
    const v = createVault();
    v.tag("PERSON", value);
    for (const times of [20, 21, 40, 400]) {
      const run = Array.from({ length: times }, () => "ha").join(" ");
      const text = `so ${run} end`;
      // (the places overlap: one hit from the first place to the end of the last)
      expect(hits(v, text)).toEqual([[3, 3 + run.length, run]]);
    }
  });
});

describe("EQ4: the memo of the last 8 texts", () => {
  it("7, 8 and 9 texts in turn, then the first again: the same hits as a new vault", () => {
    for (const k of [7, 8, 9]) {
      const v = createVault();
      v.tag("PERSON", "Kim Minsu");
      const texts = Array.from({ length: k }, (_, i) => `${i} Kim Minsu and KIM MINSU ${i}`);
      const first = texts.map((t) => hits(v, t, true));
      const again = hits(v, texts[0], true);
      const fresh = createVault();
      fresh.tag("PERSON", "Kim Minsu");
      expect(again).toEqual(hits(fresh, texts[0], true));
      expect(first[0]).toEqual(again);
    }
  });
  it("texts longer than the memo holds together (64 Ki characters), in turn and again: the same hits as a new vault", () => {
    const v = createVault();
    v.tag("PERSON", "Kim Minsu");
    const texts = [30000, 40000, 70000, 10].map((n, i) => `${i} Kim Minsu ` + "x ".repeat(n >> 1) + ` KIM MINSU ${i}`);
    const first = texts.map((t) => hits(v, t, true));
    for (const [i, t] of texts.entries()) {
      const fresh = createVault();
      fresh.tag("PERSON", "Kim Minsu");
      expect(hits(v, t, true)).toEqual(hits(fresh, t, true));
      expect(hits(v, t, true)).toEqual(first[i]);
    }
  });
  it("a value added between two searches of one text is found by the second", () => {
    const v = createVault();
    v.tag("PERSON", "Kim Minsu");
    const text = "Kim Minsu met Lee Jisoo";
    expect(hits(v, text).map((h) => h[2])).toEqual(["Kim Minsu"]);
    v.tag("PERSON", "Lee Jisoo");
    expect(hits(v, text).map((h) => h[2])).toEqual(["Kim Minsu", "Lee Jisoo"]);
    v.clear();
    expect(hits(v, text)).toEqual([]);
  });
  it("the hits it gives back can be changed by the caller without changing the next answer", () => {
    const v = createVault();
    v.tag("PERSON", "Kim Minsu");
    const a = v.find("x Kim Minsu y");
    a[0].end = 99;
    expect(v.find("x Kim Minsu y")[0].end).toBe(11);
  });
  it("a text over 512 Ki characters: what its search made on the way is let go, and each kind of search, again and in another order, gives a new vault's hits", () => {
    const tagAll = (v: ReturnType<typeof createVault>) => {
      v.tag("PERSON", "Kim Minsu");
      v.tag("ADDRESS", "12 Main St\nSeoul");
      v.tag("ID_NUMBER", "AB-12");
      v.tag("PHONE", "010-1234-5678");
    };
    const part = (i: number) => `${i} Kim Minsu, KIM\nMINSU, 12 Main St Seoul, x AB-12 y, 0101234 5678, ab-12 ${"z ".repeat(40)}\n`;
    let text = "";
    for (let i = 0; text.length <= (1 << 19) + 1000; i++) text += part(i);
    const kinds = [
      { loose: false, variants: false },
      { loose: false, variants: true },
      { loose: true, variants: false },
      { loose: true, variants: true },
    ];
    const v = createVault();
    tagAll(v);
    const first = kinds.map((o) => v.find(text, o));
    const again = [...kinds].reverse().map((o) => v.find(text, o)).reverse();
    for (const [i, o] of kinds.entries()) {
      const fresh = createVault();
      tagAll(fresh);
      const want = fresh.find(text, o);
      expect(want.length).toBeGreaterThan(0);
      expect(first[i]).toEqual(want);
      expect(again[i]).toEqual(want);
    }
  });

  it("256 Ki characters: a text of 262,145 lets go of what its search made on the way, one of 262,144 keeps it, and both give a new vault's hits", () => {
    const tagAll = (v: ReturnType<typeof createVault>) => {
      v.tag("PERSON", "Kim Minsu");
      v.tag("ID_NUMBER", "AB-12");
    };
    const part = (i: number) => `${i} Kim Minsu, x AB-12 y, ${"z ".repeat(30)}\n`;
    let body = "";
    for (let i = 0; body.length < 1 << 18; i++) body += part(i);
    const seen: number[] = [];
    onLetGo((n) => seen.push(n));
    try {
      for (const n of [(1 << 18) - 1, 1 << 18, (1 << 18) + 1, (1 << 18) + 2]) {
        const text = body.slice(0, n - 1) + "!";
        expect(text.length).toBe(n);
        const v = createVault();
        tagAll(v);
        seen.length = 0;
        const got = v.find(text);
        expect(seen).toEqual(n > 1 << 18 ? [n] : []);
        const fresh = createVault();
        tagAll(fresh);
        expect(got.length).toBeGreaterThan(0);
        expect(v.find(text, { variants: true })).toEqual(fresh.find(text, { variants: true }));
        expect(got).toEqual(fresh.find(text));
      }
    } finally {
      onLetGo(undefined);
    }
  });
});

describe("EQ4: one walk of the white-space reading", () => {
  it("a value with single spaces, with a line break, and with white space at its ends: as 1.7.2 finds them", () => {
    const v = createVault();
    v.tag("PERSON", "Kim Minsu");
    v.tag("ADDRESS", "12 Main St\nSeoul");
    v.tag("ID_NUMBER", " AB-12 ");
    const text = "Kim Minsu, Kim\nMinsu, 12 Main St\nSeoul, 12 Main St, Seoul, x AB-12 y";
    expect(hits(v, text, true)).toEqual([
      [0, 9, "Kim Minsu"],
      [11, 20, "Kim Minsu"],
      [22, 38, "12 Main St\nSeoul"],
      [40, 57, "12 Main St\nSeoul"],
      [60, 67, " AB-12 "],
    ]);
  });
});

describe("EQ8: a failure in the search fails the call, nothing is sent", () => {
  it("AI SDK: transformParams rejects", async () => {
    const vault = createVault();
    vault.tag("PERSON", "Kim Minsu");
    const mw = piiMiddleware({ vault, redactor: { sensitivity: 0, detect: async () => [] } as never });
    failNextSearch("the search index could not be walked (test)");
    await expect(mw.transformParams!({ params: { prompt: [{ role: "user", content: [{ type: "text", text: "Kim Minsu" }] }] } } as never)).rejects.toThrow(
      "could not be walked",
    );
  });
  it("LangChain.js: wrapModelCall throws and the handler is never called", async () => {
    const vault = createVault();
    vault.tag("PERSON", "Kim Minsu");
    const mw = langchainMiddleware({ vault, redactor: { sensitivity: 0, detect: async () => [] } as never });
    let calls = 0;
    const handler = async () => {
      calls++;
      return new AIMessage("ok");
    };
    failNextSearch("the search index could not be walked (test)");
    await expect(
      (mw as unknown as { wrapModelCall: (r: unknown, h: unknown) => Promise<unknown> }).wrapModelCall({ messages: [new HumanMessage("Kim Minsu")], state: {}, runtime: {} }, handler),
    ).rejects.toThrow("could not be walked");
    expect(calls).toBe(0);
  });
});
