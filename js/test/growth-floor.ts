// The noise floor of the vault middlewares' doubling tests (vault-growth.test.ts), KT15 of the 1.7.3 release
// standard. The bound does not move: a doubling may cost at most LIMIT times as
// much. What changes is how a size is timed:
//   - each call gets a new vault and a new middleware, made before the clock starts (as before);
//   - a size is timed as the fastest of RUNS calls (as before); when that is under FLOOR_MS, it is timed again as the
//     fastest of RUNS batches of such fresh calls that together take at least FLOOR_MS, and its time is per call (a
//     single call of a millisecond reads the timer and the collector more than the code: over six runs of every test,
//     one test at one size spread by up to 1.5 to 1.67 times under 10 ms against 1.30 between 10 and 20);
//   - when a ratio is over LIMIT, the three sizes are timed once more, and the path is rejected only when a ratio is
//     over LIMIT in that second measurement too (the plan of the doubling helper, doubling.ts, that the other doubling
//     tests of this package use).
// A batch keeps a path's growth: n squared that starts far under the floor still doubles to four times
// (a test kept on the private branch plants it).
// Each line ("growth | ...", with "| second" when a second measurement was taken) is also appended to the file
// PII_DOUBLING_LOG names, as doubling.ts does: the test runner's report does not hold what a passing test prints, and
// the timing phase of the private release gate keeps the file, so a G record counts the second measurements.
// Segments (KT18 of the 1.7.3 release standard): a place whose doubling pays a step at a memory limit of npm's search
// (MEMO_CHARS, 65,536 characters: a longer text leaves find's memo when a shorter one is read after it, and is searched
// again later in the call) is timed in segments that each lie on one side of the limit (measureSegments). Each segment
// is timed by the plan above, with the same bound and the same second measurement, and the place is rejected when any
// segment is; only the doubling that crosses the limit is not timed, so n squared on either side of it still
// quadruples. The step across (the time at a segment's first size over the time at the last size before it, divided by
// their size ratio; 1 is no step) is written in the line, "step", and is not bounded: a step that grows is not caught.

import { appendFileSync } from "node:fs";

export const LIMIT = 3;
export const FLOOR_MS = 10;
export const RUNS = 3;
export const MAX_BATCH = 4096;

/** One call, ready to run (its vault and middleware made). */
export type Run = () => Promise<unknown>;
/** Makes a fresh run of one size. */
export type Fresh = () => Run;

export interface Timed {
  ms: number;
  sent: unknown;
  batch: number;
}

/** The time of one size, per call: the fastest of RUNS fresh calls, or of RUNS batches when one call is under the floor. */
export async function fastestFloored(fresh: Fresh, floorMs = FLOOR_MS): Promise<Timed> {
  let ms = Infinity;
  let sent: unknown;
  for (let i = 0; i < RUNS; i++) {
    const run = fresh();
    const t0 = performance.now();
    sent = await run();
    ms = Math.min(ms, performance.now() - t0);
  }
  if (ms >= floorMs) return { ms, sent, batch: 1 };
  const batch = Math.min(MAX_BATCH, Math.ceil(floorMs / Math.max(ms, 0.001)));
  let best = Infinity;
  for (let i = 0; i < RUNS; i++) {
    const runs = Array.from({ length: batch }, () => fresh());
    const t0 = performance.now();
    for (const run of runs) sent = await run();
    best = Math.min(best, (performance.now() - t0) / batch);
  }
  return { ms: best, sent, batch };
}

export interface GrowthResult {
  sizes: number[];
  first: Timed[];
  ratios: number[];
  second: Timed[] | null;
  secondRatios: number[] | null;
  rejected: boolean;
  line: string;
  /** What the largest size sent in the first measurement. */
  last: unknown;
}

const ratiosOf = (t: Timed[]): number[] => t.slice(1).map((x, i) => (t[i].ms > 0 ? x.ms / t[i].ms : Infinity));
const msOf = (t: Timed[]) => t.map((x) => x.ms.toFixed(1)).join("/");
const rsOf = (r: number[]) => r.map((x) => x.toFixed(2)).join(" ");

/** Times the sizes by the plan above; fresh(n) makes the fresh runs of size n (its input made once). */
export async function measureGrowth(name: string, sizes: number[], fresh: (n: number) => Fresh, floorMs = FLOOR_MS): Promise<GrowthResult> {
  const at = sizes.map(fresh);
  await fastestFloored(at[0], floorMs); // (warm-up)
  const once = async (): Promise<Timed[]> => {
    const t: Timed[] = [];
    for (const f of at) t.push(await fastestFloored(f, floorMs));
    return t;
  };
  const first = await once();
  const ratios = ratiosOf(first);
  let second: Timed[] | null = null;
  let secondRatios: number[] | null = null;
  if (Math.max(...ratios) > LIMIT) {
    second = await once();
    secondRatios = ratiosOf(second);
  }
  const rejected = Math.max(...ratios) > LIMIT && secondRatios !== null && Math.max(...secondRatios) > LIMIT;
  let line = `${name}: n ${sizes.join("/")}, ms ${msOf(first)}, ratios ${rsOf(ratios)}`;
  if (first.some((t) => t.batch > 1)) line += ` | batch ${first.map((t) => t.batch).join("/")}`;
  if (second && secondRatios) line += ` | second ms ${msOf(second)}, ratios ${rsOf(secondRatios)}`;
  if (rejected) line += " | REJECTED";
  const log = process.env.PII_DOUBLING_LOG;
  if (log) appendFileSync(log, `growth | ${line}${String.fromCharCode(10)}`);
  return { sizes, first, ratios, second, secondRatios, rejected, line, last: first[first.length - 1].sent };
}

export interface SegmentsResult {
  segments: GrowthResult[];
  /** The step between each segment and the next, from their first measurements: (time at the next one's first size /
   *  time at this one's last size) / (size ratio). Logged, not bounded. */
  steps: number[];
  rejected: boolean;
  line: string;
  /** What the largest size of the last segment sent in its first measurement. */
  last: unknown;
}

/** Times each segment (sizes a doubling apart, at least two, all on one side of a memory limit) by the plan above and
 *  rejects when any segment is rejected (KT18). One segment is measureGrowth itself; with more, each segment's line is
 *  logged on its own, named with its place among the segments, and a line of the steps between them follows. */
export async function measureSegments(name: string, segments: readonly (readonly number[])[], fresh: (n: number) => Fresh, floorMs = FLOOR_MS): Promise<SegmentsResult> {
  if (segments.length === 0 || segments.some((s) => s.length < 2 || s.some((n, i) => i > 0 && n !== 2 * s[i - 1])))
    throw new Error(`${name}: each segment needs two sizes or more, each twice the one before: ${JSON.stringify(segments)}`);
  const results: GrowthResult[] = [];
  for (let k = 0; k < segments.length; k++) {
    const label = segments.length === 1 ? name : `${name} [segment ${k + 1} of ${segments.length}]`;
    results.push(await measureGrowth(label, [...segments[k]], fresh, floorMs));
  }
  const steps: number[] = [];
  const parts: string[] = [];
  for (let k = 0; k + 1 < results.length; k++) {
    const a = results[k], b = results[k + 1];
    const na = a.sizes[a.sizes.length - 1], nb = b.sizes[0];
    const step = b.first[0].ms / a.first[a.first.length - 1].ms / (nb / na);
    steps.push(step);
    parts.push(`n ${na} -> ${nb}, step ${step.toFixed(2)}`);
  }
  if (parts.length > 0) {
    const stepLine = `${name} [steps]: ${parts.join("; ")} (logged, not bounded)`;
    const log = process.env.PII_DOUBLING_LOG;
    if (log) appendFileSync(log, `growth | ${stepLine}${String.fromCharCode(10)}`);
  }
  return {
    segments: results,
    steps,
    rejected: results.some((r) => r.rejected),
    line: [...results.map((r) => r.line), ...(parts.length > 0 ? [`steps ${steps.map((s) => s.toFixed(2)).join(" ")}`] : [])].join(" || "),
    last: results[results.length - 1].last,
  };
}
