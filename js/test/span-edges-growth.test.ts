// Doubling tests of the span-edge rules (criterion 6 of the span-edge note (issue #5)): the time
// at sizes n, 2n and 4n, each the fastest of five runs; a doubling that costs more than three times as much fails.
//   - long spans       the edge cleaner (valueEdges, both modes) on a span with n unpaired brackets before a name that
//                      ends in n combining marks (the left edge loses n characters, the right edge's cluster is long)
//   - many spans       n names before "'s", each a model span: whole words with the possessive stop (R2) and the plain
//                      cleaning (R1); n block entries before "'s" (R4)
//   - joiner chains    one span at the start of a word of n hyphenated parts that ends in "'s"
//   - table cells      a column of n cells "Anderson's" with an allow entry: the vote on and off (R5)
// Each place starts at a size whose time is at least about 5 ms on the laptop alone (8 ms or more measured there), so
// that one timer reading or one pause of the collector is not a ratio: since 1.7.4 the two long spans start at 80,000
// (were 20,000: about 2.9 ms), the names before "'s" at 8,000 (4,000: about 5.9 ms) and the table cells at 4,000 (2,000:
// about 4.6 ms); the bound and the fastest of five stay (the 1.7.4 freeze checklist, section 8).
import { describe, expect, it } from "vitest";
import { Lists } from "../src/lists";
import { detectTableSpans, finishDetect } from "../src/table";
import type { Span } from "../src/types";
import { plainSpans, valueEdges } from "../src/vault";

const LIMIT = 3;
const fastest = (f: () => unknown) => {
  let best = Infinity;
  for (let i = 0; i < 5; i++) {
    const t0 = performance.now();
    f();
    best = Math.min(best, performance.now() - t0);
  }
  return best;
};
const grows = (name: string, n: number, make: (n: number) => () => unknown) => {
  make(n)(); // (warm-up)
  const times = [n, 2 * n, 4 * n].map((k) => fastest(make(k)));
  const ratios = [times[1] / times[0], times[2] / times[1]];
  const line = `${name}: n ${n}/${2 * n}/${4 * n}, ms ${times.map((t) => t.toFixed(2)).join("/")}, ratios ${ratios.map((r) => r.toFixed(2)).join(" ")}`;
  console.log(line);
  for (const r of ratios) expect(r, line).toBeLessThanOrEqual(LIMIT);
};
const person = (start: number, end: number): Span => ({ start, end, label: "PERSON", source: "model" });

describe.skipIf(process.env.PII_SKIP_TIMING === "1")("span edges: doubling", () => {
  it("long spans", () => {
    grows("long span, unpaired brackets and a long cluster", 80000, (n) => {
      const text = "(".repeat(n) + "Alice" + "\u0301".repeat(n);
      return () => [valueEdges(text, 0, text.length, "PERSON"), valueEdges(text, 0, text.length, "PERSON", true)];
    });
    grows("long span, white space and punctuation at both edges", 80000, (n) => {
      const text = " .".repeat(n) + "Alice" + ". ".repeat(n);
      return () => valueEdges(text, 0, text.length, "PERSON");
    });
  });

  it("many spans", () => {
    grows("many spans before 's", 8000, (n) => {
      const text = Array.from({ length: n }, () => "Kim's car.").join(" ");
      const spans = Array.from({ length: n }, (_, i) => person(i * 11, i * 11 + 2));
      return () => plainSpans(text, finishDetect(text, spans, null, true));
    });
    grows("many block entries before 's", 4000, (n) => {
      const text = Array.from({ length: n }, () => "Kim's car.").join(" ");
      const lists = new Lists(undefined, [{ text: "Kim", label: "PERSON" }]);
      return () => finishDetect(text, [], lists, true);
    });
  });

  it("joiner chains", () => {
    grows("one span in a word of n hyphenated parts ending in 's", 20000, (n) => {
      const text = Array.from({ length: n }, () => "ab").join("-") + "'s car";
      return () => finishDetect(text, [person(0, 1)], null, true);
    });
  });

  it("table cells", () => {
    for (const vote of [true, false])
      grows(`a column of n cells Anderson's, vote ${vote}`, 4000, (n) => {
        const text = "name\n" + Array.from({ length: n }, () => "Anderson's").join("\n");
        const spans = Array.from({ length: n }, (_, i) => person(5 + 11 * i, 5 + 11 * i + 8));
        const lists = new Lists(["Anderson"], undefined);
        return () => detectTableSpans(text, spans, { delimiter: ",", vote }, undefined, [], true, lists);
      });
  });
});
