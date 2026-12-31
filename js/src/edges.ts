// Span edges: what a detector's span holds at its edges that is not part of the value (valueEdges), for the vault paths
// and the plain masking paths, and the possessive stop of whole words (rules R1 to R3 of
// the span-edge note of issue #5). No class syntax, so node can run it with its types stripped
// (native/core/tests/js_table.mjs reads js/src/table.ts, which imports this file).
import { EDGE_EXTEND, EDGE_EXTEND_LETTERS, EDGE_PREPEND } from "./edge_tables.js";

export type Ranges = readonly (readonly [number, number])[];
// Scripts written without spaces between words (letters and marks of Thai, Lao, Myanmar, Khmer, Tai Tham, Balinese,
// Javanese, Han, Hiragana and Katakana): the same code point ranges in every package.
export const NO_SPACE: Ranges = [
  [0x0e01, 0x0e3a], [0x0e40, 0x0e4e], // Thai
  [0x0e81, 0x0ecf], // Lao
  [0x1000, 0x103f], [0x1050, 0x108f], [0x109a, 0x109d], [0xa9e0, 0xa9ef], [0xa9fa, 0xa9fe], [0xaa60, 0xaa7f], // Myanmar
  [0x1780, 0x17d3], [0x17d7, 0x17d7], [0x17dc, 0x17dd], [0x19e0, 0x19ff], // Khmer
  [0x1a20, 0x1a5e], [0x1a60, 0x1a7c], [0x1a7f, 0x1a7f], [0x1aa7, 0x1aa7], // Tai Tham
  [0x1b00, 0x1b4c], // Balinese
  [0xa980, 0xa9c0], [0xa9cf, 0xa9cf], // Javanese
  [0x2e80, 0x2fdf], [0x3005, 0x3005], [0x3007, 0x3007], [0x3021, 0x3029], [0x3038, 0x303b], // Han radicals, marks
  [0x3041, 0x3096], [0x309d, 0x309f], // Hiragana
  [0x30a1, 0x30fa], [0x30fd, 0x30ff], [0x31f0, 0x31ff], [0xff66, 0xff6f], [0xff71, 0xff9d], // Katakana
  [0x1b000, 0x1b16f], // kana supplement and extensions
  [0x3400, 0x4dbf], [0x4e00, 0x9fff], [0xf900, 0xfaff], [0x20000, 0x3347f], // Han, to Extension J
];
export const inRanges = (r: Ranges) => (c: string) => {
  const cp = c.codePointAt(0)!;
  return r.some(([a, b]) => cp >= a && cp <= b);
};
export const noSpace = inRanges(NO_SPACE);
const WORD = /^[\p{L}\p{N}\p{M}_]$/u;
export const isWord = (c: string) => WORD.test(c);
/** The last character of s.slice(Math.max(0, end - 2), end): a surrogate pair as one, a lone surrogate as it is,
 *  undefined when that is empty. What Array.from(s.slice(Math.max(0, end - 2), end)).pop() gives, without the array
 *  and the slice (B5 (e)). */
export const endingAt = (s: string, end: number): string => {
  const from = Math.max(0, end - 2);
  const to = Math.min(end, s.length);
  if (from >= to) return undefined as unknown as string;
  if (to - from === 2) {
    const high = s.charCodeAt(from);
    const low = s.charCodeAt(from + 1);
    if (high >= 0xd800 && high <= 0xdbff && low >= 0xdc00 && low <= 0xdfff) return s.slice(from, to);
  }
  return s.charAt(to - 1);
};
export const charBefore = (text: string, i: number) => (i <= 0 ? "" : endingAt(text, i));
/** A precomposed Hangul syllable (U+AC00 to U+D7A3). */
export const syllable = (c: string) => {
  const cp = c.codePointAt(0)!;
  return cp >= 0xac00 && cp <= 0xd7a3;
};
/** Long enough to be found again at word edges: 3 characters, or 2 when one is in a script written without spaces or
 *  both are Hangul syllables (Korean particles may follow them). */
export const findable = (v: string) => {
  const chars = Array.from(v);
  return chars.length >= 3 || (chars.length === 2 && (chars.some(noSpace) || chars.every(syllable)));
};

// What a span's edges can hold that is not part of the value (all in the basic plane, so one UTF-16 unit each): white
// space (Unicode White_Space); sentence punctuation (. , ; : ! ? and the ellipsis, ideographic and full-width forms);
// brackets and quotation marks, each with its partner.
const EDGE_SPACE = new Set([
  0x9, 0xa, 0xb, 0xc, 0xd, 0x20, 0x85, 0xa0, 0x1680, 0x2000, 0x2001, 0x2002, 0x2003, 0x2004, 0x2005, 0x2006, 0x2007,
  0x2008, 0x2009, 0x200a, 0x2028, 0x2029, 0x202f, 0x205f, 0x3000,
]);
const EDGE_STOP = new Set([0x2e, 0x2c, 0x3b, 0x3a, 0x21, 0x3f, 0x2026, 0x3001, 0x3002, 0xff01, 0xff0c, 0xff0e, 0xff1a, 0xff1b, 0xff1f]);
const DOT = 0x2e;
const BRACKETS: [number, number][] = [
  [0x28, 0x29], [0x5b, 0x5d], [0x7b, 0x7d], [0x3c, 0x3e], [0x201c, 0x201d], [0x2018, 0x2019], [0xab, 0xbb], [0x300c, 0x300d],
  [0x300e, 0x300f], [0xff08, 0xff09], [0xff3b, 0xff3d], [0xff5b, 0xff5d], [0x3008, 0x3009], [0x300a, 0x300b], [0x3010, 0x3011],
  [0xff1c, 0xff1e], [0x3014, 0x3015],
];
const CLOSER = new Map(BRACKETS); // an opening bracket: its closing one
const OPENER = new Map(BRACKETS.map(([o, c]) => [c, o])); // a closing bracket: its opening one
const EDGE_QUOTE = new Set([0x22, 0x27, 0x60]); // " ' and `, their own partners
const SMALL_B = 0x62;
/** A date as ISO 8601 writes it, followed by "T" and a digit: the start of an ISO timestamp. */
const STAMP = /^[0-9]{4}-[0-9]{2}-[0-9]{2}[Tt][0-9]/;

// Rule R3 of the span-edge note (issue #5): every edge the cleaner sets is an
// extended grapheme cluster boundary of the text. The clusters are read with the tables of native/core/scripts/gen_edges.mjs
// (Unicode 17.0), the same in every package. A cluster whose first character is one the cleaner would peel goes whole when
// it is CR LF or when the rest of it is Extend, ZWJ or SpacingMark characters none of which is a letter; any other cluster
// at an edge stays whole.
const inPairs = (r: readonly number[], c: number): boolean => {
  let lo = 0;
  let hi = r.length >> 1;
  while (lo < hi) {
    const mid = (lo + hi) >> 1;
    if (c > r[2 * mid + 1]) lo = mid + 1;
    else if (c < r[2 * mid]) hi = mid;
    else return true;
  }
  return false;
};
/** Grapheme_Cluster_Break Extend, ZWJ or SpacingMark: joins the character before it (unless that one is a control). */
const clusterExtend = (c: number) => inPairs(EDGE_EXTEND, c);
const EXTEND_LETTER = new Set(EDGE_EXTEND_LETTERS);
/** The controls among the characters the cleaner peels: no mark joins them (GB4, GB5). */
const EDGE_CONTROL = new Set([0x9, 0xa, 0xb, 0xc, 0xd, 0x85, 0x2028, 0x2029]);
/** The end of the cluster that starts at `a` (before `b`) when the cleaner may peel it whole, else -1. */
function leftCluster(text: string, a: number, b: number): number {
  const c = text.codePointAt(a)!;
  if (c === 0xd && a + 1 < b && text.charCodeAt(a + 1) === 0xa) return a + 2;
  let e = a + (c > 0xffff ? 2 : 1);
  if (EDGE_CONTROL.has(c)) return e;
  while (e < b) {
    const x = text.codePointAt(e)!;
    if (!clusterExtend(x)) break;
    if (EXTEND_LETTER.has(x)) return -1;
    e += x > 0xffff ? 2 : 1;
  }
  return e;
}
/** The start of the cluster that ends at `b` (after `a`) when the cleaner may peel it whole, else -1; and where the walk
 *  back over the cluster's marks stopped (the result does not depend on `a` while that place is after `a`). */
function rightCluster(text: string, a: number, b: number): [number, number] {
  const back = (i: number) => {
    const lo = text.charCodeAt(i - 1);
    return i - 2 >= a && lo >= 0xdc00 && lo <= 0xdfff && text.charCodeAt(i - 2) >= 0xd800 && text.charCodeAt(i - 2) <= 0xdbff ? i - 2 : i - 1;
  };
  let s = back(b);
  if (text.charCodeAt(s) === 0xa && s - 1 >= a && text.charCodeAt(s - 1) === 0xd) return [s - 1, s - 1];
  let c = text.codePointAt(s)!;
  let letter = false;
  while (s > a && clusterExtend(c)) {
    letter ||= EXTEND_LETTER.has(c);
    s = back(s);
    c = text.codePointAt(s)!;
  }
  if (clusterExtend(c) || letter) return [-1, s]; // (only extending characters left, or a letter among them)
  if (EDGE_CONTROL.has(c) && s + 1 < b) return [-1, s]; // (a control takes no mark: the cluster at the edge is the marks alone)
  if (s > a && inPairs(EDGE_PREPEND, text.codePointAt(back(s))!)) return [-1, s]; // (a prepended cluster starts before s)
  return [s, s];
}

/** [start, end) of `text`, a span a detector found with `label`, without what its edges hold that is not part of the
 *  value: a model can mark "Kim Minsu." at the end of a sentence, an address with the " (" after it, a name with the
 *  quotation marks around it or a bytes literal's "b'", and the vault would learn that as the value. At either edge
 *  white space goes. Then, except in a SECRET (a password can end with "!" or hold brackets): sentence punctuation (at
 *  the start not a ".", and at the end of an ORG not its "." : "Tiffany & Co."); a bracket whose partner is not in the
 *  span, a bracket that opens at the end or closes at the start; a straight quotation mark that is the only one of its
 *  kind left in the span; a pair of brackets, or the only two of one straight quotation mark, around all the rest; and
 *  the "b'" of a Python bytes literal at the start. A date of birth that goes on into the time of its ISO timestamp
 *  ("1990-01-02T00") is cut at the date, the edge where the vault finds a known date in a timestamp. A bracket whose
 *  partner is inside stays ("(02) 1234-5678"). undefined when nothing but white space and punctuation is left; the span
 *  without its white space when what is left is too short to be found again (`findable`). Every edge is a grapheme
 *  cluster boundary (R3): a cluster at an edge goes whole or stays whole ("!" with a combining accent before "Alice"
 *  goes with its accent; CR LF goes as one). `plain` (the plain masking paths, rule R1 of the span-edge note): a SECRET
 *  span is not cleaned at all (x2) and the timestamp cut is not made (x1). One pass over the span (the bracket partners
 *  in an array): time in proportion to its length. The same in every package. */
export function valueEdges(text: string, start: number, end: number, label = "", plain = false): [number, number] | undefined {
  if (plain && label === "SECRET") return [start, end];
  // the partner of each bracket in the span (one pass: a stack for each kind of bracket), and how many of each straight
  // quotation mark the span holds, kept as its edges go
  const partner = new Int32Array(end - start).fill(-1); // (at i - start; -1: none)
  const open = new Map<number, number[]>();
  const quotes = new Map<number, number>();
  for (let i = start; i < end; i++) {
    const c = text.charCodeAt(i);
    if (CLOSER.has(c)) {
      let stack = open.get(c);
      if (!stack) open.set(c, (stack = []));
      stack.push(i);
    } else if (OPENER.has(c)) {
      const j = open.get(OPENER.get(c)!)?.pop();
      if (j !== undefined) {
        partner[i - start] = j;
        partner[j - start] = i;
      }
    } else if (EDGE_QUOTE.has(c)) quotes.set(c, (quotes.get(c) ?? 0) + 1);
  }
  let a = start;
  let b = end;
  // (rightCluster kept for one b while its walk stopped after a: a long run of marks at the right edge is walked once,
  // however many characters the left edge loses, so the time stays in proportion to the span's length)
  let rb = -1;
  let rs = -1;
  let rstop = -1;
  const right = () => {
    if (b !== rb || rstop <= a) [rs, rstop, rb] = [...rightCluster(text, a, b), b];
    return rs;
  };
  // (the first character of the cluster at each edge, when that cluster may go whole; -1 when it stays)
  for (let s: number; a < b && (s = right()) >= 0 && EDGE_SPACE.has(text.charCodeAt(s)); ) b = s;
  for (let e: number; a < b && (e = leftCluster(text, a, b)) >= 0 && EDGE_SPACE.has(text.charCodeAt(a)); ) a = e;
  const [ws, we] = [a, b];
  const secret = label === "SECRET";
  while (a < b && !secret) {
    const s = right();
    const last = s >= 0 ? text.charCodeAt(s) : -1;
    if (
      EDGE_SPACE.has(last) ||
      (EDGE_STOP.has(last) && !(last === DOT && label === "ORG")) ||
      CLOSER.has(last) || // a bracket that opens at the end
      (OPENER.has(last) && partner[s - start] < a) || // one that closes what the span does not open
      (EDGE_QUOTE.has(last) && quotes.get(last) === 1)
    ) {
      if (EDGE_QUOTE.has(last)) quotes.set(last, 0);
      b = s;
      continue;
    }
    const e = leftCluster(text, a, b);
    const first = e >= 0 ? text.charCodeAt(a) : -1;
    if (
      EDGE_SPACE.has(first) ||
      (EDGE_STOP.has(first) && first !== DOT) ||
      OPENER.has(first) || // a bracket that closes at the start
      (CLOSER.has(first) && !(partner[a - start] >= 0 && partner[a - start] < b)) || // one that opens what the span does not close
      (EDGE_QUOTE.has(first) && quotes.get(first) === 1)
    ) {
      if (EDGE_QUOTE.has(first)) quotes.set(first, 0);
      a = e;
      continue;
    }
    // a pair around all the rest
    if (s >= 0 && e >= 0 && e <= s && ((CLOSER.has(first) && partner[a - start] === s) || (EDGE_QUOTE.has(first) && last === first && quotes.get(first) === 2))) {
      if (EDGE_QUOTE.has(first)) quotes.set(first, 0);
      a = e;
      b = s;
      continue;
    }
    // the "b'" of a Python bytes literal (not a "b" at the end of a word: "Bob'"); the "b" is a cluster of its own and
    // the quotation mark's cluster goes whole
    const q = text.charCodeAt(a + 1);
    if (first === SMALL_B && b - a >= 2 && EDGE_QUOTE.has(q) && !isWord(charBefore(text, a))) {
      const qe = leftCluster(text, a + 1, b);
      if (qe >= 0) {
        quotes.set(q, (quotes.get(q) ?? 1) - 1);
        a = qe;
        continue;
      }
    }
    break;
  }
  if (!plain && label === "DATE_OF_BIRTH" && b - a > 11 && STAMP.test(text.slice(a, a + 12))) b = a + 10;
  if (a >= b) return undefined;
  if (a === ws && b === we) return [a, b];
  return findable(text.slice(a, b)) ? [a, b] : [ws, we];
}

/** `spans` of `text` with `valueEdges`, for the vault to learn; a span with nothing left is left out. A block-list span
 *  (its entry is exact) and a known value's span stay as they are. `plain`: the cleaning of the plain masking paths
 *  (`plainSpans`). */
export function valueSpans<S extends { start: number; end: number; label?: string; source?: string }>(text: string, spans: readonly S[], plain = false): S[] {
  let out: S[] | undefined;
  for (let i = 0; i < spans.length; i++) {
    const s = spans[i];
    const edges =
      s.source === "block" || s.source === "vault" || !(0 <= s.start && s.start < s.end && s.end <= text.length)
        ? ([s.start, s.end] as [number, number])
        : valueEdges(text, s.start, s.end, s.label, plain);
    if (edges && edges[0] === s.start && edges[1] === s.end) {
      out?.push(s);
      continue;
    }
    out ??= spans.slice(0, i);
    if (edges) out.push({ ...s, start: edges[0], end: edges[1] });
  }
  return out ?? (spans as S[]);
}

/** The spans the plain masking paths mask (rule R1 of the span-edge note): `valueSpans` without the timestamp cut (x1)
 *  and with a SECRET span as it was marked (x2); a block-list span stays as marked, a span with nothing left is dropped
 *  and a value too short to be found again keeps its punctuation (the short fallback). */
export const plainSpans = <S extends { start: number; end: number; label?: string; source?: string }>(text: string, spans: readonly S[]): S[] =>
  valueSpans(text, spans, true);

/** Rule R2 of the span-edge note: whether the value the vault would learn from `text[start, end)` with `label` (after
 *  `valueEdges`) exists and is long enough to be found again. Judged on its base characters (what is not Extend, ZWJ or
 *  SpacingMark and not a conjoining Hangul vowel or final), the fewest any package's reading has, so that a value no
 *  package's vault could find again keeps the widening over its "'s". The same in the C core (native/core/src/api.c). */
export function cliticStem(text: string, start: number, end: number, label: string): boolean {
  const v = valueEdges(text, start, end, label);
  if (!v) return false;
  const base = Array.from(text.slice(v[0], v[1])).filter((c) => {
    const cp = c.codePointAt(0)!;
    return !clusterExtend(cp) && !(cp >= 0x1160 && cp <= 0x11ff) && !(cp >= 0xd7b0 && cp <= 0xd7ff);
  });
  return findable(base.join(""));
}
