English | [한국어](README.ko.md)

# newmean-pii native core

One C library that every native package (Python, Android, iOS, Flutter) compiles: it loads the published
`newmean-pii-<size>` model files, tokenizes, runs the model and returns the spans to mask, the same spans as `detect()` of
the npm package [`@newmean-ai/pii`](../../js) with `regex: false` (same token ids and offsets, bit-identical logits).
Plain C11, no dependencies, no network, no global state.

## Layout

| Path | Port of | What |
|---|---|---|
| `pii.h` | | Public API (the only header packages include) |
| `src/engine.c`, `src/simd.h` | `js/engine/pii.c` | Inference: same kernels, same order of floating-point operations |
| `src/onnx.c` | `js/src/engines/onnx-weights.ts` | Minimal protobuf reader; lays `model_<variant>.onnx` out for the engine (same checks) |
| `src/tokenizer.c`, `src/unicode_tables.h` | `js/src/tokenizer.ts` | Unigram tokenizer over `tokenizer.web.json` (Precompiled normalizer, WhitespaceSplit, Metaspace, Viterbi) |
| `src/api.c` | `js/src/decode.ts`, `combine` in `js/src/redactor.ts` | Windows, best tag per token, BIO spans, merging, label filter |
| `src/util.c` | | JSON and base64 readers, UTF-8 decoding with offset tables, aligned memory |
| `src/sha256.c`, `src/models.c` | `js/src/models.ts` | SHA-256 and the pinned file sizes and hashes (generated) |
| `scripts/` | | `gen_models.py` (pins from `js/src/models.ts`), `gen_unicode.py` (grapheme tables) |
| `tests/` | | `pii_cli.c` (test CLI), `run_tests.py` (parity tests), `js_detect.mjs` (npm engine for comparison) |

## API

> **Using the C API directly.** The supported way to use the core is through the packages (npm, Python, Swift, Android,
> Flutter), which bundle the core of their own release and are tested against it. The C API is source-compatible only:
> compile against the `pii.h` of the core you link, and expect to rebuild on every release. Binaries are not compatible
> across releases; since 1.4.0 an options struct from another release's header is rejected with `PII_ERR_ARG`
> (`struct_size` must equal `pii_options_size()` / `pii_table_options_size()`), and no shared library is published.

```c
#include "pii.h"

// files: https://huggingface.co/newmean-ai/pii-<size>/resolve/v1.1.0/{onnx/model_<variant>.onnx, tokenizer.web.json}
if (pii_verify_file(onnx, onnx_len, "medium", "q4e") || pii_verify_file(tok, tok_len, "medium", "tokenizer")) { /* refuse */ }
char err[256];
pii_model *m = pii_model_load(onnx, onnx_len, tok, tok_len, err, sizeof err);  // the input buffers may be freed now

pii_options o;
pii_options_init(&o);         // sensitivity 0, all labels
o.sensitivity = 0.3;          // > 0 masks more, < 0 masks less (npm `sensitivity`)
o.labels = PII_LABELS_LEVEL1; // npm LEVEL1_LABELS; or PII_LABEL_BIT(PII_EMAIL) | ...
o.keep_emoji = 0;             // default: emoji are never read or masked (npm `keepEmoji`)
o.whole_words = 1;            // default 1: a span that ends inside a word covers the whole word; 0: 1.2 spans (npm `wholeWords`)
o.strict_short_names = 0;     // 1: short texts (<= 8 tokens) need stronger evidence to be read as names (npm `strictShortNames`)

// user lists (1.4.0): validate once, share the handle across calls and threads, free after the last call
const pii_term allow[] = {{"제주", strlen("제주"), -1}, {"경기", strlen("경기"), PII_PERSON}};  // -1: any label
const pii_term block[] = {{"박지훈", strlen("박지훈"), PII_PERSON}};
pii_lists *lists;
pii_list_error lerr;          // list, index, reason (PII_LIST_ERR_*); never the text
if (pii_lists_create(allow, 2, block, 1, &lists, &lerr) != PII_OK) { /* report lerr; do not detect without the lists */ }
o.lists = lists;

pii_span *spans;
size_t n;
if (pii_detect(m, text, strlen(text), &o, &spans, &n) == PII_OK) {
  for (size_t i = 0; i < n; i++)  // sorted, non-overlapping
    printf("%s [%zu, %zu)\n", spans[i].label_name, spans[i].byte_start, spans[i].byte_end);
  pii_spans_free(spans);
}

pii_table_options t;
pii_table_options_init(&t);   // delimiter auto, header row, column vote on
t.delimiter = ',';            // 0 (auto), ',', '\t', ';' or '|' (markdown pipe table)
t.context = PII_TABLE_CONTEXT_HEADER;  // also read cells of distinct-valued columns as "<header>: <value>"
if (pii_detect_table(m, csv, strlen(csv), &o, &t, &spans, &n) == PII_OK) pii_spans_free(spans);
pii_lists_free(lists);         // after every call that borrowed it
pii_model_free(m);
```

- **Spans** carry `[start, end)` in UTF-8 bytes, code points (Python `str`) and UTF-16 units (JavaScript, Java/Kotlin,
  Dart, `NSString`), so wrappers convert nothing. Invalid UTF-8 bytes count as one code point each. Span offsets are
  widened to extended grapheme cluster boundaries (UAX #29) of the whole input, so a span never splits an emoji ZWJ
  sequence, flag, skin tone, keycap or combining sequence; token offsets fall on code point boundaries only. Slice by code
  points or UTF-16 units, not by Swift `Character` indices. Pass standard UTF-8: `String.getBytes(UTF_8)` on the JVM, not
  JNI `GetStringUTFChars` (modified UTF-8 splits emoji into surrogates and NUL into two bytes, which changes tokens and
  offsets); `str.encode("utf-8", "surrogatepass")` in Python.
- **Errors**: functions return `PII_OK` or a `PII_ERR_*` code (`pii_strerror` gives the message); `pii_model_load` writes
  its reason to `err`. Since 1.4.0 an allocation failure that would change the result (word widening, block matching)
  returns `PII_ERR_NOMEM`; 1.3 skipped the word widening and returned fewer masked characters. Truncated or corrupted model and tokenizer files fail with a message, never crash. Returned arrays
  are owned by the caller and freed with `pii_spans_free` / `pii_tokens_free` (not `free`, which may belong to another C
  runtime on Windows). Texts up to `INT32_MAX` bytes; working memory grows with the text, plus one window (at release 1.7.3 the peak memory of the test CLI's process, its own copies of the text included, rose by 53 to 54 bytes per input byte on 1 to 4 MB of text).
- **Options** follow the npm package: `sensitivity` (the O logit gets `-sensitivity`; NaN or infinite is `PII_ERR_ARG` since
  1.4.1), `labels` (bit set; default all 13).
  `extra` takes spans from a wrapper's pattern layer and merges them exactly like the npm `combine` (the model's label
  wins; a pattern label counts only where no model label of the same family covers the text), so the pattern layer can
  stay in each language. `keep_emoji` (default 0) takes emoji out of the text the model reads, so the model does not read them as PII;
  spans keep the input's offsets, an emoji inside a span splits it, and a keycap is read as its bare character (a span over
  it covers the whole keycap). 1 gives the model the text as given (1.0 behaviour). `whole_words` (default 1 since 1.3.0; 0 gives the 1.2 spans): a span that starts or ends inside a word is widened to the whole word ("R23" → `[ID_NUMBER]`, not `[ID_NUMBER]23`); letters of scripts written without spaces (Chinese, Japanese, Thai, Khmer, …) never extend a span
  (table mode: inside the cell), and a word ends where Hangul meets digits or Latin letters (「010-1234-5678입니다」 → `[PHONE]입니다`), and Korean particles after a Hangul span are left as they are (「홍길동님께」 → `[PERSON]님께`). Since 1.7.4 the widening stops before a possessive "'s" (an apostrophe ' or ’ and one s or S that ends the word) for PERSON, PERSON_L2, EMAIL and PHONE: "Kim's car" → "[PERSON]'s car"; other labels and a value too short to be found again on its own keep it ("McDonald's", "St Mary's", "Al's"). It changes where a span ends, not what is masked: a short value the model misreads as a name, such as 「경기도」, becomes `[PERSON]` rather than `[PERSON]기도`; `strict_short_names` leaves such values alone. The word table `src/word_tables.h` and `js/src/word_tables.ts` are
  written by `node scripts/gen_words.mjs` (pinned Unicode 17.0 data), so both packages use the same characters. `strict_short_names` (default 0): with 1, a
  text the model reads as at most 8 tokens (a survey answer, a table cell) gets -3 on the PERSON and PERSON_L2 logits, so
  「경기」, 「남성」, 「네이버」 are left alone and 「김민지」 is still found (large, measured for release 1.3.0: short PII-free survey items masked 7.9% →
  4.3%, lone names found 98.9% → 96.5%); longer texts are unchanged.
- **Span edges** (since 1.7.4): `pii_detect` and `pii_detect_table` give the spans as the model marked them, after whole words; the packages' `redact` and `redactTable` then leave out what the edges hold that is not part of the value (white space, sentence punctuation, unpaired brackets and quotation marks: "12 Main St." → "[ADDRESS]."), as their vaults do. The allow list is compared with the span after the stop before "'s".
- **User lists** (1.4.0, `pii_options.lists`, the npm options `allow` and `block`): `block` entries are masked wherever they
  start and end on a word boundary (the `whole_words` rules; a Hangul entry also matches before Korean particles, and since 1.7.4 an entry of PERSON, PERSON_L2, EMAIL or PHONE also before a possessive: "Kim's", "Kim’s", "Kim'S" and "Kim’S"), with the
  entry's label and source `PII_SOURCE_BLOCK`, also where the model finds nothing and whatever `labels` enables; a region
  with a block match takes the block label. A span whose whole text is an `allow` entry of its label family is dropped
  (table mode: also before the column vote). ASCII letters are compared case-insensitively, nothing else is normalized:
  pass NFC text (NFD Hangul from macOS exports never matches an NFC entry). `pii_lists_create` checks every entry (strict
  UTF-8, 1 to 64 code points, no NUL or line breaks, no leading or trailing white space, a known label, at most 10,000 per
  list, no form in both lists, one label per block form) and reports the first problem as list, index and reason.
- **Struct sizes**: `pii_options` and `pii_table_options` must come from the header of the same release: since 1.4.0 a
  `struct_size` other than the library's (`pii_options_size()`, `pii_table_options_size()`) is `PII_ERR_ARG` (earlier
  releases accepted an older prefix; 1.0 and 1.2 layouts can share a size, so they are not decoded). The C API promises
  source compatibility only; the packages bundle the core, and no shared library is published.
- **Pins and defaults**: `pii_model_file(size, file)` gives the path, size and SHA-256 of each published file;
  `pii_default_variant(size)` the npm default (`q4e` for large and medium, `q4` for small and nano). Default size:
  `PII_DEFAULT_SIZE` (`medium`).
- **Table mode**: `pii_detect_table(model, utf8, len, options, table, &out, &n)` reads a CSV, TSV, semicolon-separated or
  markdown pipe table (RFC 4180 fields) with `pii_detect`, clips every span to a cell value (delimiters, quotes, line breaks
  and separator lines stay unmasked, so a redaction that inserts none of them keeps the table valid) and, with
  `table->vote`, masks a column of short values (at least 5 non-empty data cells, median at most 40 code points and 4
  words) whose cells are PERSON, EMAIL, PHONE or USERNAME in at least 4 cells and 80% of them (source `PII_SOURCE_TABLE`;
  placeholders such as `N/A`, EMAIL values without `@` and PHONE values with fewer than 6 digits are skipped). The header
  row (`table->header`, default 1) is never voted on. Grapheme widening stops at the edges of the cell value. Text that is
  not a table gives exactly the spans of `pii_detect`; `table` may be NULL (defaults); an unknown delimiter is `PII_ERR_ARG`.
  `table->context = PII_TABLE_CONTEXT_HEADER` (default `PII_TABLE_CONTEXT_NONE`), with a header row, also reads each
  non-empty data cell of a column whose non-empty values are at least 80% distinct on its own as "<header>: <value>" and adds
  those spans: fewer misses on name, contact and ID columns, more PII-free cells masked, one more model call per such cell.
- **Threads**: a `pii_model` and a `pii_lists` are immutable after creation. Any number of threads may call `pii_detect` /
  `pii_detect_table` / `pii_tokenize` on one model (and one lists handle) at once; each call allocates its own scratch memory (about 4.5 MB for a full 256-token window, measured for release 1.0.0; less for short texts).
  The first call that needs the matrix kernel, including `pii_build_info()`, fixes the kernel for the process (x86-64,
  see [Kernel](#build)).
- `pii_tokenize` returns token ids and offsets (without `<s>` and `</s>`); `pii_model_get_info` the model shape;
  `pii_build_info` the matrix kernel the process runs.

Left to each language (small and idiomatic there): the regex layer (`js/src/regex.ts`, off by default as in npm) and the
redaction modes of `applyRedaction` (`tag` → `[FAMILY]` with `PERSON_L2` → `PERSON` and `URL_L2` → `URL`; `mask` → one
mask character per code point; `blank`).

## Build

```bash
make                 # build/libpii.a, build/libpii.{dylib,so}, build/pii_cli
make FMA=1           # fused multiply-add kernels by default (x86-64: needs FMA3, adds -mfma; arm64 has them by default)
make NOFMA=1         # no fused kernel (arm64: the plain kernel)
make CFLAGS=-DPII_NO_AVX2   # x86-64: the 4-wide kernel only
make asan            # build/asan/pii_cli with AddressSanitizer + UndefinedBehaviorSanitizer
make tsan            # build/tsan/pii_cli with ThreadSanitizer (pii_cli race: 16 first callers of the kernel choice)

cmake -S native/core -B build && cmake --build build      # targets newmean::pii (static), newmean::pii_shared
#   -DPII_FMA=ON  -DPII_NO_FMA=ON  -DPII_BUILD_SHARED=OFF  -DPII_BUILD_TESTS=ON  -DPII_SANITIZE=ON
```

C11 with `-O3 -Wall -Wextra -Wshadow`. The SIMD layer (`src/simd.h`) uses GCC/Clang vector extensions, which compile to
NEON on arm64 and SSE on x86-64; other compilers (MSVC) get a scalar path with the same IEEE operations
(`-DPII_SCALAR` forces it). `-ffp-contract=off` (MSVC: `/fp:precise`) is part of the build: it keeps every multiply and
add separate, as in the WebAssembly engine. Little-endian targets only (the model files are little-endian).

**Kernel.** `pii_build_info()` names the matrix kernel the process runs. Every kernel without `+fma` multiplies and adds
separately, so their logits are bit-identical to each other on every CPU and equal to the npm package's baseline
(SIMD128) WebAssembly build; the `+fma` kernels fuse multiply and add and give each other's logits, equal to the
relaxed-SIMD build where that build fuses (Chrome on arm64, for example). Logits of the two kinds differ in the last bits;
spans were identical on every fixture row checked.

- arm64: `neon+fma`, 16 output columns at a time, the default since 1.5.0 (about 1.5× as fast as the plain kernel on
  Apple M5); `neon` in a `PII_NO_FMA` build.
- x86-64 with GCC or Clang (since 1.7.2; `sse` before): chosen once per process, by the first call that needs it (a
  model run or `pii_build_info()`), from CPUID leaves 1 and 7 and, only when OSXSAVE is set, XGETBV (a leaf above the
  highest one counts as zeros): `avx2` (8 columns per vector) where the CPU has AVX and AVX2 and the operating system saves the XMM and
  YMM registers, else `sse` (4 columns). `NEWMEAN_PII_KERNEL` in the environment, set before that first call, picks
  another: `avx2+fma` (also needs FMA3), `avx2` or `sse`; an unknown name, or a kernel the CPU or the build lacks, keeps
  the default, and changing it later has no effect. A `PII_FMA` build (`-mfma`) makes the fused kernels the default
  (`avx2+fma`, else `sse+fma`, which `NEWMEAN_PII_KERNEL=sse+fma` also picks); a `PII_NO_FMA` build has no fused kernel;
  `-DPII_NO_AVX2` compiles the 4-wide kernel only. AVX2 and FMA instructions appear only in the 8-wide kernels, which carry
  a target attribute, so a build for baseline x86-64 runs on any x86-64 CPU.
- MSVC (Windows): `scalar`. Other compilers and targets: `vector` or `scalar`.

## Tests

```bash
make && make asan && python3 tests/run_tests.py [--only pins,selftest,tokenizer,offsets,predict,js,threads,asan,fuzz] [--bench]
```

Python standard library only. The fixtures and model copies are private (validation text) and are read in place, never
copied: `PII_FIXTURES` (default `js/test/fixtures`) and `PII_MODELS` (default `js/test/models`); every test skips when
they are absent. `PII_SIZES=nano,medium` limits the sizes. `fuzz` runs only when named (`PII_FUZZ=N` sets its size).

| Test | Checks | Target |
|---|---|---|
| pins | model files match the pinned size and SHA-256 | all |
| selftest | `combine` cases of `js/test/combine.test.ts`; arguments, label filter, `extra` spans in UTF-16 units, invalid UTF-8, long texts; truncated and mutated model and tokenizer files fail cleanly; the x86-64 kernel choice on named CPUs and CPUID edge cases | all |
| tokenizer | ids and offsets vs the npm package's `Tokenizer` (node + `js/dist`) and vs Hugging Face `tokenizers` on `tokenize.jsonl` (3,273 rows) | npm: 100%; Hugging Face: ids 100%, offsets all but 3 rows at most (as the npm test) |
| offsets | UTF-8, code point and UTF-16 offsets vs Python on hard texts: emoji and ZWJ sequences, flags, combining marks, CJK, RTL and bidi controls, zero-width characters, CRLF, NUL, lone surrogates, invalid UTF-8, empty and blank input, special-token strings, 10,000+ tokens; spans sorted and inside the text | all |
| predict | spans vs the Python evaluator for every run of `js/test/predict.test.ts` (412 rows each) | ≥ 99% of rows, as the npm test |
| js | spans vs the npm package's own WebAssembly engine (`node`, `js/dist`, `tests/js_detect.mjs`); `PII_JS=all` for every run | 100% |
| threads | 4 threads sharing one model (nano, medium; short and multi-window texts) give the single-thread results | identical |
| asan | selftest, 600 tokenizer rows, offsets, 60 nano rows and 3 threads under ASan + UBSan | clean |
| fuzz | `pii_cli fuzz`: N truncated or bit-flipped model files, N / 2 mutated tokenizer files, 2N random byte strings (ASan + UBSan when built) | load or fail with a message; spans inside the input |

Results at release 1.7.3 on Apple M5 Pro (macOS, Apple clang 21, default build), 2026-12-17:

| Test | Result |
|---|---|
| pins | 12/12 files (4 sizes × q4, q4e, tokenizer) |
| selftest | passed (default build and ASan + UBSan) |
| tokenizer | ids 3,273/3,273; offsets 3,273/3,273 against the npm package, 3,272/3,273 against Hugging Face |
| predict large q4e, medium q4e bias −0.5 | 412/412 each (100%) |
| predict large q4, medium q4e, medium q4, small q4, small q4e | 411/412 each (99.76%) |
| predict nano q4 | 410/412 (99.51%) |
| predict nano q4e | 409/412 (99.27%) |
| predict nano q4 bias 1 | 408/412 (99.03%) |
| js (all ten runs of predict) | 412/412 each: the default arm64 build (`neon+fma`) against the relaxed-SIMD build |
| threads | nano q4 and medium q4e, 203 texts × 4 threads: 0 differences; 153 texts × 8 threads: 0 differences |
| asan | no reports |
| offsets | 24 hard texts (up to 13,996 tokens): every UTF-8, code point and UTF-16 offset equal to Python's |
| fuzz (ASan + UBSan) | nano q4 and nano q4e, each: 800 mutated model files and 400 tokenizer files, each loads or fails with a message; 1,600 random byte strings, spans and tokens inside the input; no reports. No leaks (`leaks --atExit`, nano q4: 600 more model files, 300 tokenizer files and 1,200 byte strings) |
| other builds (release 1.0.0, 2026-10-31) | GCC 16 (NEON and `-DPII_SCALAR`) give byte-identical output to Apple clang on all 412 nano q4 rows; x86-64 (`-target x86_64-apple-macos12`, with and without `-mfma -DPII_FMA`) compiles without warnings, not run |
| x86-64 kernels (release 1.7.2, 2026-11-25) | compiled, not run here: Apple clang 21, LLVM 23 and GCC 16 with `-Werror` in every flag set; AVX2 and FMA instructions only in the 8-wide kernels, no fused multiply-add in `avx2`. Run on x86-64 GitHub Actions runners by the kernel gates of `python-wheels.yml`: logits digests equal to those of the code before the change, `avx2` about 1.8 to 2.3 times as fast as `sse` |

Rows that differ from the Python evaluator differ in the npm package as well: in each of them a span of the evaluator
starts or ends inside a grapheme cluster (in Bengali, in Telugu, or in the script of Hindi and Marathi), and `detect()`
widens the span to the whole cluster, as both packages do.

Speed at release 1.5.0, one thread on Apple M5 Pro, default build (`neon+fma`, `--bench`; the plain kernel,
`make NOFMA=1`, in brackets; the faster of two runs, with other programs running on the machine):

| Model | Short text (≤ 64 tokens) | Fixture text | 1,062-token text |
|---|---|---|---|
| medium q4e (default) | 10.2 ms (14.4 ms) | 38.9 ms (57.7 ms) | 349 ms (523 ms) |

Before 1.5.0 every build used the plain kernel with 8-column tiles (medium: 14.9 / 59.7 / 550 ms).

## Relation to `js/engine/pii.c`

`src/engine.c` is the same engine with three mechanical changes: wasm SIMD128 intrinsics become the `v_*` functions of
`src/simd.h` (one per intrinsic, same lane-wise IEEE operation), the bump allocator becomes `malloc`, and the global model
state becomes an immutable `pii_engine` plus per-call scratch (`pii_ws`). Kernels, the `.piiw` layout, the 4-bit panel
format, the exp/erf approximations and the order of every sum are unchanged; `js/engine/pii.c` itself is not touched.
Changes to the engine should be made in both files and checked with the `js` test.

The tokenizer and `combine` follow the npm package where it differs from Hugging Face or from a code point count:

- When the normalizer replaces a grapheme (for example `e` + U+0301 → `é`), every new character is aligned to the whole
  grapheme, as `tokenizer.ts` does; Hugging Face aligns each to one original character (`NormalizedString::transform`).
  Token offsets therefore equal the npm package's on all 3,273 rows and Hugging Face's on 3,272 at release 1.7.3 (`e\u0301cole`: `[0, 2]`
  rather than `[0, 1]`). A span never ends between a letter and a combining mark the normalizer merged with it.
- Where overlapping model spans are merged into one region, the longest span gives the label, its length counted in
  UTF-16 units as `redactor.ts` does (an emoji counts 2).

## Licence

Apache-2.0 ([LICENSE](LICENSE), [NOTICE](NOTICE)).
