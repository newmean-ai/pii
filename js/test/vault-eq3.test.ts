// EQ3 of the 1.7.3 release standard (section 3.2), in this package: the differential cases of eq3-cases.ts (the same
// cases as python/tests/eq3_cases.py, checked by their digest), check (b) on every case (no plant left, every control
// byte for byte, every placeholder held and restored to the value planted at its place), and check (a) on the fixed
// public subset: what the plain vault API and the AI SDK middleware return and send, the vault afterwards and what it
// restores are those of BASE172, recorded in python/tests/vault_eq3_base172.json. Check (a) on every case runs in the
// full run against a BASE172 tree (training/scripts/sdk_checks/eq3_record.mjs).
import { createHash } from "node:crypto";
import { readFileSync } from "node:fs";
import { describe, expect, it } from "vitest";
import { piiMiddleware } from "../src/ai-sdk";
import { createVault } from "../src/vault";
import { cases, check, digest, run, subset } from "./eq3-cases";

const BASE = JSON.parse(readFileSync(new URL("../../python/tests/vault_eq3_base172.json", import.meta.url), "utf8"));
const lib = { createVault, piiMiddleware };

describe("EQ3 differential cases", () => {
  const all = cases();

  it("are the cases of the Python generator (at least 20,000, the same digest)", () => {
    expect(all.length).toBeGreaterThanOrEqual(20_000);
    expect(all.length).toBe(BASE.cases);
    expect(digest(all)).toBe(BASE.digest);
    expect(digest(subset(all))).toBe(BASE.subset_digest);
  });

  it("check (b): every case, zero problems", async () => {
    const problems: string[] = [];
    for (const c of all) {
      const [outputs, vault] = await run(c, lib);
      const bad = check(c, outputs, vault);
      if (bad) problems.push(`${c.id} (${c.entry}): ${bad}`);
    }
    expect(problems.slice(0, 10)).toEqual([]);
    expect(problems.length).toBe(0);
  }, 300_000);

  it("check (a): the fixed subset gives what BASE172 gave", async () => {
    const chosen = subset(all);
    expect(chosen.length).toBe(BASE.npm.length);
    const differ: string[] = [];
    for (let k = 0; k < chosen.length; k++) {
      const [, , record] = await run(chosen[k], lib);
      const mine = { ...record, vault: createHash("sha256").update(record.vault).digest("hex") };
      if (JSON.stringify(mine) !== JSON.stringify(BASE.npm[k])) differ.push(chosen[k].id);
    }
    expect(differ.slice(0, 10)).toEqual([]);
  }, 300_000);
});
