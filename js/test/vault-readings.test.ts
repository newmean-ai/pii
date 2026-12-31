// The readings of one text (1.7.3): the 2,000 generated cases of python/tests/readings_cases.py, read from the file the
// Python generator writes (python/tests/readings_cases.jsonl: a header line with the seed and the digests, then one case a
// line; synthetic values only). Each case is a vault and one or two calls of redactReadings, as readings_cases.run makes
// them in Python; what they give (the text sent, the placeholders, the vault after each call) has the digest recorded on
// BASE172 (the commit public 1.7.2 was built from). The seed holds a case that G 3dcca1e gave wrong in both packages (a
// range merged over escapes that reached its neighbour, KT17 section 6).
import { createHash } from "node:crypto";
import { readFileSync } from "node:fs";
import { describe, expect, it } from "vitest";
import { piiMiddleware } from "../src/ai-sdk";
import { redactReadings } from "../src/redactor";
import type { Span } from "../src/types";
import { createVault, jsonEscapesView } from "../src/vault";

type Call = {
  text: string;
  loose: boolean;
  through: boolean;
  found: [number, number, string][];
  view_found?: [number, number, string][];
  keep?: string[];
};
type Case = { entries: [string, string][]; calls: Call[] };

const LF = String.fromCharCode(10);
const [headLine, ...lines] = readFileSync(new URL("../../python/tests/readings_cases.jsonl", import.meta.url), "utf8")
  .split(LF)
  .filter((l) => l.length > 0);
const HEAD = JSON.parse(headLine) as { seed: number; count: number; lines: string; results_npm: string };

function spans(found: [number, number, string][]): Span[] {
  return found.map(([start, end, label]) => ({ start, end, label, source: "model" }) as Span);
}

function run(c: Case): unknown[] {
  const vault = createVault();
  for (const [label, value] of c.entries) vault.tag(label, value);
  const steps: unknown[] = [];
  try {
    for (const call of c.calls) {
      const keep = call.keep ? new Set(call.keep) : undefined;
      const view = call.through ? jsonEscapesView(call.text) : undefined;
      const got = view
        ? redactReadings(call.text, [], vault, {
            keep,
            loose: call.loose,
            through: { view, found: spans((call.view_found ?? []).filter(([, b]) => b <= view.text.length)) },
          })
        : redactReadings(call.text, spans(call.found ?? []), vault, { keep, loose: call.loose });
      steps.push([got.text, got.tags, vault.toJSON().entries.map((e) => [e.tag, e.label, e.value])]);
    }
  } catch (e) {
    const err = e as Error;
    steps.push(["error", String(err && err.name) + ": " + String(err && err.message).slice(0, 200)]);
  }
  return steps;
}

// The two shapes that 054ab41 gave wrong (KT17 section 6) reach the public middleware when the detector puts its spans
// there: received text (a user message, searched as received) and a model's own text without a record (searched
// loosely). Each case pins what 1.7.2 sends and the vault afterwards (recorded on BASE172; the same as Python's).
const BS = String.fromCharCode(92);
const learned = (learn: [string, string][]) => ({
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

async function throughMiddleware(role: "user" | "assistant", held: [string, string][], text: string, learn: [string, string][]) {
  const vault = createVault();
  for (const [label, value] of held) vault.tag(label, value);
  // (a stand-in detector: only detect and sensitivity are read)
  const mw = piiMiddleware({ redactor: learned(learn) as any, vault });
  const prompt =
    role === "user"
      ? [{ role: "user", content: [{ type: "text", text }] }]
      : [
          { role: "user", content: [{ type: "text", text: "Go on." }] },
          { role: "assistant", content: [{ type: "text", text }] },
        ];
  const out = (await mw.transformParams({ params: { prompt } } as any)) as any;
  const p = out.prompt as any[];
  const state = vault.toJSON();
  return [p[p.length - 1].content[0].text, state.entries.map((e) => [e.tag, e.label, e.value]), state.counters];
}

describe("the readings through the public middleware (054ab41's shapes, as 1.7.2)", () => {
  it.each(["user", "assistant"] as const)("a merged range that reaches its neighbour (%s)", async (role) => {
    // (generated cases, seed 1753, case 1210, cut down: G 3dcca1e sent and learned otherwise on both paths)
    const got = await throughMiddleware(role, [["PERSON", "'Neil"]], BS.repeat(3) + "%27Neil%EC%9D%80Ann+", [
      ["URL", "Neil%EC%"],
      ["ADDRESS", "%80Ann+"],
    ]);
    expect(got).toEqual([
      "[URL_2]",
      [
        ["[PERSON_1]", "PERSON", "'Neil"],
        ["[URL_1]", "URL", "Neil%EC%"],
        ["[ADDRESS_1]", "ADDRESS", "%80Ann+"],
        ["[URL_2]", "URL", "'Neil" + String.fromCharCode(0xc740) + "Ann+"],
      ],
      { PERSON: 1, URL: 2, ADDRESS: 1 },
    ]);
  });

  it("a merged range that reaches its neighbour in received text", async () => {
    // (generated cases, seed 1744, case 1093, cut down)
    const got = await throughMiddleware("user", [["USERNAME", "kim_minsu"]], BS.repeat(3) + "2442%23kim_Minsu", [
      ["ID_NUMBER", "2442%"],
      ["DATE_OF_BIRTH", "3kim_"],
    ]);
    expect(got).toEqual([
      BS.repeat(3) + "[ID_NUMBER_2]",
      [
        ["[USERNAME_1]", "USERNAME", "kim_minsu"],
        ["[ID_NUMBER_1]", "ID_NUMBER", "2442%"],
        ["[DATE_OF_BIRTH_1]", "DATE_OF_BIRTH", "3kim_"],
        ["[ID_NUMBER_2]", "ID_NUMBER", "2442%23kim_Minsu"],
      ],
      { USERNAME: 1, ID_NUMBER: 2, DATE_OF_BIRTH: 1 },
    ]);
  });

  it.each(["user", "assistant"] as const)("a merged value at the place of a hit (%s)", async (role) => {
    // (the first shape: G 3dcca1e learned a third value on the model path, which searches loosely; no case of this
    // shape was found in received text, and the user path pins the same output so that it stays as 1.7.2)
    const text = BS + "x9E" + BS + '"' + BS + BS + '"Kim' + BS + '"';
    const got = await throughMiddleware(role, [["PERSON", '"Kim"']], text, [["USERNAME", BS + '"']]);
    expect(got).toEqual([
      BS + "x9E[USERNAME_1][PERSON_1]",
      [
        ["[PERSON_1]", "PERSON", '"Kim"'],
        ["[USERNAME_1]", "USERNAME", BS + '"'],
      ],
      { PERSON: 1, USERNAME: 1 },
    ]);
  });
});

describe("generated cases of the readings (readings_cases.jsonl)", () => {
  it("are the Python generator's (the same count and line digest)", () => {
    expect(lines.length).toBe(HEAD.count);
    expect(createHash("sha256").update(lines.join(LF)).digest("hex")).toBe(HEAD.lines);
  });

  // The cases the span-edge fix of issue #5 (1.7.4) changes, by index (from 0), each with the digest of its result line.
  // Case 379: the found span '"}' + ZWJ + 'Mar' loses '"}' at its start, and since 1.7.4 the ZWJ goes with the "}" it
  // joins (rule R3: a cluster at an edge goes whole), so the vault learns "Mar", not ZWJ + "Mar", and the later
  // ZWJ + "Mary-Jane, x\y" is the known "Mary-Jane, x\y" with the ZWJ before it. The same in Python. The other 1,999
  // cases give what BASE172 gives: RESULTS_WITHOUT_T6 is the digest of BASE172's result lines without these cases (made
  // on internal 4d342a3, whose lines for all 2,000 have the digest HEAD.results_npm).
  const T6_CASES = new Map([[379, "9d6e1fb14a06de50c37e476600dc2efdc72cdd4b9aeb24110e6967df8cbbd54a"]]);
  const RESULTS_WITHOUT_T6 = "e8747eb242a3d6e15c66ef54cc32e7c02dc3f972855bbab6369f18ecda40daf5";
  const sha = (s: string) => createHash("sha256").update(s).digest("hex");

  it("give what BASE172 gives (the digest of the results), but for the cases the span-edge fix changes", () => {
    const got = lines.map((l) => run(JSON.parse(l) as Case));
    const out = got.map((g) => JSON.stringify(g));
    expect(sha(out.filter((_, i) => !T6_CASES.has(i)).join(LF))).toBe(RESULTS_WITHOUT_T6);
    for (const [i, digest] of T6_CASES) expect([i, sha(out[i])]).toEqual([i, digest]);
    const [sent, , entries] = got[379][got[379].length - 1] as [string, string[], [string, string, string][]];
    const learned = entries.map((e) => e[2]);
    expect(learned).toContain("Mar");
    expect(learned).not.toContain(String.fromCharCode(0x200d) + "Mar");
    expect(sent).toContain(String.fromCharCode(0x200d) + "[PERSON_2]");
  }, 300_000);
});
