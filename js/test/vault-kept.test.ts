// What the middleware keeps of the detector (1.7.3: G14, OD29; EQ6 b to e and B5 d of the release standard): the results
// for the texts of the last call and for at most 256 other texts, per vault generation and detector setting. The
// detector here counts its runs; a call is one transformParams (AI SDK) or one wrapModelCall (LangChain.js).
import { describe, expect, it } from "vitest";
import { AIMessage, HumanMessage } from "langchain";
import { piiMiddleware } from "../src/ai-sdk";
import { piiMiddleware as langchainMiddleware } from "../src/langchain";
import { keptTexts } from "../src/masker";
import { createVault } from "../src/vault";

/** A detector that finds "Kim Minsu" and counts the texts it reads. */
const counting = () => {
  const d = {
    runs: 0,
    sensitivity: 0.5,
    setSensitivity(s: number) {
      d.sensitivity = s;
    },
    async detect(text: string) {
      d.runs++;
      const i = text.indexOf("Kim Minsu");
      return i < 0 ? [] : [{ start: i, end: i + 9, label: "PERSON", source: "model" as const }];
    },
  };
  return d;
};
const prompt = (texts: string[]) => texts.map((text) => ({ role: "user", content: [{ type: "text", text }] }));
const sent = async (mw: ReturnType<typeof piiMiddleware>, texts: string[]) =>
  ((await mw.transformParams!({ params: { prompt: prompt(texts) } } as never)) as { prompt: { content: { text: string }[] }[] }).prompt.map((m) => m.content[0].text);
const texts = (n: number, from = 0) => Array.from({ length: n }, (_, i) => `message ${from + i}: hello`);
const kept = (mw: object) => keptTexts.get(mw)!();

describe("EQ6 (b): what is kept after a call", () => {
  for (const n of [257, 1024, 4096]) {
    it(`a call of ${n} texts: the texts of the last call and at most 256 others`, async () => {
      const mw = piiMiddleware({ vault: createVault(), redactor: counting() as never });
      await sent(mw, texts(n));
      expect(kept(mw)).toBe(n);
      await sent(mw, texts(n, n)); // another n texts: the first call's are now others, at most 256
      expect(kept(mw)).toBeLessThanOrEqual(n + 256);
      expect(kept(mw)).toBe(n + Math.min(n, 256));
    });
  }
  it("a call of 10 texts after one of 4,096: at most 10 + 256", async () => {
    const mw = piiMiddleware({ vault: createVault(), redactor: counting() as never });
    await sent(mw, texts(4096));
    await sent(mw, texts(10, 5000));
    expect(kept(mw)).toBe(10 + 256);
  });
  it("clear() drops everything kept", async () => {
    const vault = createVault();
    const mw = piiMiddleware({ vault, redactor: counting() as never });
    await sent(mw, texts(300));
    vault.clear();
    expect(kept(mw)).toBe(0);
  });
});

describe("B5 (d): a conversation runs the detector once for each new text", () => {
  for (const n of [256, 257, 512, 1024, 4096]) {
    it(`${n} texts, then one more per call`, async () => {
      const d = counting();
      const mw = piiMiddleware({ vault: createVault(), redactor: d as never });
      const conversation = texts(n);
      await sent(mw, conversation);
      expect(d.runs).toBe(n);
      for (let k = 0; k < 3; k++) {
        conversation.push(`new message ${k}`);
        const before = d.runs;
        await sent(mw, conversation);
        expect(d.runs - before).toBe(1);
      }
    });
  }
});

describe("EQ6 (c): a kept result is used only for the same text, middleware, vault generation and setting", () => {
  it("one character changed, the sensitivity changed (also by setSensitivity), a second middleware, clear(): each runs the detector again", async () => {
    const d = counting();
    const vault = createVault();
    const mw = piiMiddleware({ vault, redactor: d as never });
    await sent(mw, ["Kim Minsu wrote"]);
    expect(d.runs).toBe(1);
    await sent(mw, ["Kim Minsu wrote"]);
    expect(d.runs).toBe(1);
    await sent(mw, ["Kim Minsu wrote."]);
    expect(d.runs).toBe(2);
    d.sensitivity = 0.9;
    await sent(mw, ["Kim Minsu wrote"]);
    expect(d.runs).toBe(3);
    d.setSensitivity(0.1);
    await sent(mw, ["Kim Minsu wrote"]);
    expect(d.runs).toBe(4);
    const other = piiMiddleware({ vault, redactor: d as never });
    await sent(other, ["Kim Minsu wrote"]);
    expect(d.runs).toBe(5);
    vault.clear();
    await sent(mw, ["Kim Minsu wrote"]);
    expect(d.runs).toBe(6);
  });
  it("a value tagged after a text's result was kept is masked in that text on the next call", async () => {
    const d = counting();
    const vault = createVault();
    const mw = piiMiddleware({ vault, redactor: d as never });
    expect(await sent(mw, ["Kim Minsu met Lee Jisoo"])).toEqual(["[PERSON_1] met Lee Jisoo"]);
    vault.tag("PERSON", "Lee Jisoo");
    expect(await sent(mw, ["Kim Minsu met Lee Jisoo"])).toEqual(["[PERSON_1] met [PERSON_2]"]);
    expect(d.runs).toBe(1);
  });
});

describe("EQ6 (d): clear() during a call", () => {
  it("fails the call, sends nothing, and nothing kept from it is used later", async () => {
    const vault = createVault();
    let clearing = true;
    let runs = 0;
    const d = {
      sensitivity: 0,
      async detect(text: string) {
        runs++;
        if (clearing) vault.clear();
        const i = text.indexOf("Kim Minsu");
        return i < 0 ? [] : [{ start: i, end: i + 9, label: "PERSON", source: "model" as const }];
      },
    };
    const mw = piiMiddleware({ vault, redactor: d as never });
    await expect(sent(mw, ["Kim Minsu wrote"])).rejects.toThrow("cleared");
    clearing = false;
    expect(await sent(mw, ["Kim Minsu wrote"])).toEqual(["[PERSON_1] wrote"]);
    expect(runs).toBe(2);
  });
});

describe("EQ6 (e): a conversation past 256 texts with every change between its calls (LangChain.js too)", () => {
  it("runs the detector only for texts it has not read under this generation and setting, and masks as before", async () => {
    const d = counting();
    const vault = createVault();
    const mw = langchainMiddleware({ vault, redactor: d as never });
    const call = async (messages: string[]) => {
      let got: string[] = [];
      await (mw as unknown as { wrapModelCall: (r: unknown, h: unknown) => Promise<unknown> }).wrapModelCall(
        { messages: messages.map((m) => new HumanMessage(m)), state: {}, runtime: {} },
        async (req: { messages: HumanMessage[] }) => {
          got = req.messages.map((m) => m.content as string);
          return new AIMessage("ok");
        },
      );
      return got;
    };
    const conversation = texts(300).map((t, i) => (i % 50 === 0 ? `${t} Kim Minsu` : t));
    let out = await call(conversation);
    expect(d.runs).toBe(300);
    expect(out.filter((t) => t.includes("[PERSON_1]")).length).toBe(6);
    conversation.push("and Lee Jisoo");
    out = await call(conversation);
    expect(d.runs).toBe(301);
    d.sensitivity = 0.7; // every text read again under the new setting
    out = await call(conversation);
    expect(d.runs).toBe(602);
    vault.tag("PERSON", "Lee Jisoo"); // a value tagged between calls: masked without reading again
    out = await call(conversation);
    expect(d.runs).toBe(602);
    expect(out[300]).toBe("and [PERSON_2]");
    vault.clear(); // a new generation: everything read again, numbered from 1
    out = await call(conversation);
    expect(d.runs).toBe(903);
    expect(out[0]).toBe("message 0: hello [PERSON_1]");
    expect(out[300]).toBe("and Lee Jisoo");
  });
});
