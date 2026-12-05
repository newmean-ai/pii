// The doubling floor (REVIEW-GUIDE rule 4; pipeline round 2, step 3 item 6; release standard 1.7.3 EQ9): one helper for
// every doubling test of this package, with its plan fixed here, before any run. The same plan as python/tests/doubling.py:
//   - sizes n, 2n and 4n, after one warm-up call at 4n;
//   - each size is timed in SAMPLES samples; a sample is a batch of calls that together take at least MIN_SAMPLE_MS (the
//     batch size is found once per size before the samples), and its time is per call;
//   - the time of a size is the median of its samples (COUNTS);
//   - a doubling may cost at most BOUND times as much; when a ratio is over it, the three sizes are timed once more, and
//     the path is rejected only when a ratio is over the bound in that second measurement too;
//   - every ratio of both measurements is printed on one line that starts with "doubling", and a second measurement
//     says so ("second"), so that a report counts them.
// make(size) builds what one call needs, outside the clock, and returns the call. A call must be repeatable.

import { appendFileSync } from "node:fs";

export const BOUND = 3;

// Each line is printed and, when PII_DOUBLING_LOG names a file, also appended to it (the gate's step b5-growth keeps the
// lines there: the test runner's report does not hold what a passing test prints)
const report = (line: string): void => {
  console.log(line);
  const log = process.env.PII_DOUBLING_LOG;
  if (log) appendFileSync(log, line + String.fromCharCode(10));
};
export const MIN_SAMPLE_MS = 20;
export const SAMPLES = 3;
export const COUNTS = "median";

export interface DoublingResult {
  name: string;
  sizes: number[];
  batches: number[];
  first: number[];
  ratios: number[];
  second: number[] | null;
  secondRatios: number[] | null;
  rejected: boolean;
  line: string;
}

const batchOf = (call: () => void): number => {
  for (let k = 1; ; k *= 2) {
    const t = performance.now();
    for (let i = 0; i < k; i++) call();
    if (performance.now() - t >= MIN_SAMPLE_MS) return k;
  }
};

const perCall = (call: () => void, k: number): number => {
  const t = performance.now();
  for (let i = 0; i < k; i++) call();
  return (performance.now() - t) / k;
};

const median = (xs: number[]): number => {
  const s = [...xs].sort((a, b) => a - b);
  return s.length % 2 ? s[(s.length - 1) / 2] : (s[s.length / 2 - 1] + s[s.length / 2]) / 2;
};

const once = (calls: (() => void)[], batches: number[]): [number[], number[]] => {
  const times = calls.map((c, i) => median(Array.from({ length: SAMPLES }, () => perCall(c, batches[i]))));
  const ratios = times.slice(1).map((t, i) => (times[i] > 0 ? t / times[i] : Infinity));
  return [times, ratios];
};

const ms = (xs: number[]) => xs.map((t) => t.toFixed(3)).join(", ");
const rs = (xs: number[]) => xs.map((r) => r.toFixed(2)).join(", ");

/** Times the sizes n, 2n and 4n by the plan; "rejected" when both measurements had a ratio over the bound. */
export function measureDoubling(name: string, n: number, make: (size: number) => () => void): DoublingResult {
  const sizes = [n, 2 * n, 4 * n];
  const calls = sizes.map(make);
  calls[calls.length - 1](); // the warm-up
  const batches = calls.map(batchOf);
  const [first, ratios] = once(calls, batches);
  let second: number[] | null = null;
  let secondRatios: number[] | null = null;
  if (Math.max(...ratios) > BOUND) [second, secondRatios] = once(calls, batches);
  const rejected = Math.max(...ratios) > BOUND && secondRatios !== null && Math.max(...secondRatios) > BOUND;
  let line = `doubling ${name} | n [${sizes.join(", ")}] | batch [${batches.join(", ")}] | ${COUNTS} per call (ms) ${ms(first)} | ratios ${rs(ratios)}`;
  if (second && secondRatios) line += ` | second ${ms(second)} ms, ratios ${rs(secondRatios)}`;
  line += rejected ? " | REJECTED" : ` | within ${BOUND}`;
  report(line);
  return { name, sizes, batches, first, ratios, second, secondRatios, rejected, line };
}

/** measureDoubling, and an error with its line when the path is rejected. */
export function assertDoubling(name: string, n: number, make: (size: number) => () => void): DoublingResult {
  const r = measureDoubling(name, n, make);
  if (r.rejected) throw new Error(r.line);
  return r;
}

// The same plan for a path that is a promise (a middleware's transformParams or wrapModelCall): each call is awaited.
const batchOfAsync = async (call: () => Promise<unknown>): Promise<number> => {
  for (let k = 1; ; k *= 2) {
    const t = performance.now();
    for (let i = 0; i < k; i++) await call();
    if (performance.now() - t >= MIN_SAMPLE_MS) return k;
  }
};

const perCallAsync = async (call: () => Promise<unknown>, k: number): Promise<number> => {
  const t = performance.now();
  for (let i = 0; i < k; i++) await call();
  return (performance.now() - t) / k;
};

const onceAsync = async (calls: (() => Promise<unknown>)[], batches: number[]): Promise<[number[], number[]]> => {
  const times: number[] = [];
  for (let i = 0; i < calls.length; i++) {
    const samples: number[] = [];
    for (let s = 0; s < SAMPLES; s++) samples.push(await perCallAsync(calls[i], batches[i]));
    times.push(median(samples));
  }
  return [times, times.slice(1).map((t, i) => (times[i] > 0 ? t / times[i] : Infinity))];
};

/** measureDoubling for a call that returns a promise: the same sizes, batches, samples, bound and second measurement. */
export async function measureDoublingAsync(name: string, n: number, make: (size: number) => () => Promise<unknown>): Promise<DoublingResult> {
  const sizes = [n, 2 * n, 4 * n];
  const calls = sizes.map(make);
  await calls[calls.length - 1](); // the warm-up
  const batches: number[] = [];
  for (const c of calls) batches.push(await batchOfAsync(c));
  const [first, ratios] = await onceAsync(calls, batches);
  let second: number[] | null = null;
  let secondRatios: number[] | null = null;
  if (Math.max(...ratios) > BOUND) [second, secondRatios] = await onceAsync(calls, batches);
  const rejected = Math.max(...ratios) > BOUND && secondRatios !== null && Math.max(...secondRatios) > BOUND;
  let line = `doubling ${name} | n [${sizes.join(", ")}] | batch [${batches.join(", ")}] | ${COUNTS} per call (ms) ${ms(first)} | ratios ${rs(ratios)}`;
  if (second && secondRatios) line += ` | second ${ms(second)} ms, ratios ${rs(secondRatios)}`;
  line += rejected ? " | REJECTED" : ` | within ${BOUND}`;
  report(line);
  return { name, sizes, batches, first, ratios, second, secondRatios, rejected, line };
}

/** measureDoublingAsync, and an error with its line when the path is rejected. */
export async function assertDoublingAsync(name: string, n: number, make: (size: number) => () => Promise<unknown>): Promise<DoublingResult> {
  const r = await measureDoublingAsync(name, n, make);
  if (r.rejected) throw new Error(r.line);
  return r;
}
