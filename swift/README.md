English | [한국어](README.ko.md)

# NewmeanPII (Swift)

Detect and mask personal information in text **on the device**, on iOS and macOS. The same multilingual models
(`newmean-pii-<size>`, 54 languages) and the same spans as the npm package [`@newmean-ai/pii`](../js), run by a small C
core ([`native/core`](../native/core)) compiled into your app. No network at run time once the model files are on the
device; nothing is sent anywhere.

## Install

Swift Package Manager: in Xcode, File › Add Package Dependencies… › `https://github.com/newmean-ai/pii`, product
`NewmeanPII`. Or in `Package.swift`:

```swift
.package(url: "https://github.com/newmean-ai/pii", from: "1.7.4"),
// target: .product(name: "NewmeanPII", package: "pii")
```

iOS 15+, macOS 12+. No dependencies; the package adds about 395 KB of code to an app (a stripped arm64 release build on macOS, release 1.7.3).

## Quick start

```swift
import NewmeanPII

let redactor = try await PIIRedactor(size: .medium)
let (text, spans) = try await redactor.redact("제 메일은 kim@example.com, 전화는 010-1234-5678입니다")
// text: "제 메일은 [EMAIL], 전화는 [PHONE]입니다"
```

## Models

| size | file | notes |
|---|---|---|
| `.nano` | 2.6 MB | one shared layer applied 4 times, rank-32 embeddings |
| `.small` | 7.1 MB | 4 layers, rank-64 embeddings |
| `.medium` (default) | 11.3 MB | 6 layers, rank-192 embeddings |
| `.large` | 15.5 MB | 6 layers, full (pruned-vocabulary) embeddings |

Plus a 0.8 MB tokenizer (shared by all sizes). Default weight file: `q4e` for large and medium, `q4` for small and nano,
as in the npm package. Every file is checked against the size and SHA-256 pinned in the package before it is used.

**Bundled in the app (recommended).** Download the two files of one size from Hugging Face
(`https://huggingface.co/newmean-ai/pii-<size>/resolve/v1.1.0/`): `tokenizer.web.json` and `onnx/model_<variant>.onnx`.
Add them to the app target (a folder reference keeps the `onnx/` folder; plain files land next to each other, which also
works) and pass the folder:

```swift
let redactor = try await PIIRedactor(size: .medium, modelDirectory: Bundle.main.resourceURL!)
```

**Downloaded once.** Without `modelDirectory`, the files are downloaded from Hugging Face on first use into
`Caches/newmean-pii/v1.1.0/pii-<size>/` and checked again on every load. The system may clear Caches; files are then
downloaded again. To prefetch, use another folder, or serve the files yourself:

```swift
let store = PIIModelStore(directory: appSupportURL.appendingPathComponent("newmean-pii"))
let dir = try await store.download(.medium, from: URL(string: "https://example.com/pii-medium/"))  // default: Hugging Face
let redactor = try await PIIRedactor(size: .medium, modelDirectory: dir)
```

No model finds every piece of personal information. The technical report lists miss and over-masking rates per language
and dataset; treat the output as a strong first pass, not a guarantee. Results:
[repository README](https://github.com/newmean-ai/pii#results).

## Labels

`PERSON`, `EMAIL`, `PHONE`, `ADDRESS`, `ID_NUMBER`, `FINANCIAL`, `ORG`, `USERNAME`, `URL`, `DATE_OF_BIRTH`, `SECRET`, and two
level 2 labels for indirect identifiers: `PERSON_L2` (a surname with a title, a nickname, initials) and `URL_L2` (public
profile or page URLs). Pass `labels: PIILabel.level1` to leave level 2 visible.

## API

```swift
try await PIIRedactor(
  size: PIISize = .medium,          // .nano, .small, .medium, .large
  variant: PIIVariant? = nil,       // .q4 or .q4e; default q4e for large/medium, q4 for small/nano
  sensitivity: Double = 0,          // > 0 masks more, < 0 masks less (about -1...1); NaN or ±infinity throws
  labels: Set<PIILabel> = PIILabel.all,
  regex: Bool = false,              // also mask a few patterns (email, URL, card/account, phone, Korean resident number);
                                    // default false (model only): almost no extra coverage, double the over-masking
  keepEmoji: Bool = false,          // true: the model also reads emoji (1.0 behaviour); default: never read or masked
  wholeWords: Bool = true,          // true: a span that ends inside a word covers the whole word
  strictShortNames: Bool = false,   // true: short texts (≤ 8 tokens) need stronger evidence to be read as names
  allow: [PIIAllowEntry] = [],      // values that are not PII in your data (see Lists); since 1.4.0
  block: [PIIBlockEntry] = [],      // values that are PII in your data (see Lists); since 1.4.0
  listsId: String? = nil,           // your name for the lists, shown in info.lists.id; since 1.4.0
  modelDirectory: URL? = nil)       // folder with the model files; nil: download once into Caches

try await redactor.detect(text)                  // [PIISpan], sorted, non-overlapping
try await redactor.redact(text, mode: .tag)      // (text, spans); .tag → [EMAIL], .mask → *****, .mask(with: "•"),
                                                 // .blank → removed, .custom { span, original in ... }
try await redactor.detectTable(text)             // table mode (see Tables)
try await redactor.redactTable(text, mode: .tag) // (text, spans)
redactor.sensitivity = 0.3                       // changes the threshold without reloading; after NaN or ±infinity,
                                                 // detecting calls throw until a finite value is set
PIIRedactor.applyRedaction(to: text, spans: spans, mode: .tag)
PIIRegex.spans(in: text)                         // the pattern layer on its own
```

`PIISpan` has `range` (`Range<String.Index>` in the text it was detected in), `utf16Range` (NSString / NSRange offsets,
the npm package's `start` and `end`), `scalarRange` (Unicode scalars, Python's offsets), `label` and `source`
(`.model`, `.regex`, `.modelAndRegex`, `.table`, `.block`). Spans are widened to whole grapheme clusters (UAX #29, as the C core
implements it), so an emoji, flag or combining sequence is masked whole or kept whole. Slice with
`text.unicodeScalars[span.range]` or `utf16Range`, as `redact` does. `.mask` writes one mask character per Unicode scalar,
like the npm package. By default emoji are taken out of the text the model reads, so the model does not read them as PII (offsets still refer
to the input; an emoji inside a span splits it); `keepEmoji: true` gives the model the text as given (1.0 behaviour).
By default (`wholeWords`, since 1.3.0), a span that starts or ends inside a word is widened to the whole word ("R23" → `[ID_NUMBER]`, not `[ID_NUMBER]23`); letters of scripts written without spaces (Chinese, Japanese, Thai, Khmer, …) never extend a span, and a word ends where Hangul meets digits or Latin letters (「010-1234-5678입니다」 → `[PHONE]입니다`), and Korean particles after a Hangul span are left as they are (「홍길동님께」 → `[PERSON]님께`). Since 1.7.4 the widening stops before a possessive "'s" (an apostrophe ' or ’ and one s or S that ends the word) for PERSON, PERSON_L2, EMAIL and PHONE: "Kim's car" → "[PERSON]'s car"; other labels and a value too short to be found again on its own keep it ("McDonald's", "St Mary's", "Al's"). It changes where a span ends, not what is masked: a short value the model misreads as a name, such as 「경기도」, becomes `[PERSON]` rather than `[PERSON]기도`; `strictShortNames` leaves such values alone. `wholeWords: false` gives the 1.2 spans. With `strictShortNames: true`, a text the model reads as at most 8 tokens (a survey answer, a table cell) needs stronger evidence to be read as a person's name: 「경기」, 「남성」 and 「네이버」 are left alone, while 「김민지」 and "Maria Lopez" are still found. With large, short survey items without personal information are masked 4.3% of the time instead of 7.9%, and 96.5% of lone names are found instead of 98.9%. Longer texts are unchanged. `redactor.version` is the model release (1.1.0); `redactor.info` adds the package
version (`PIIRedactor.packageVersion`), size, variant, the two checked model files (`PIIModelFile`: path, bytes, SHA-256)
and the lists (`PIIListsInfo`, see Lists). The figures of `strictShortNames` above were measured for release 1.3.0.

**Span edges** (since 1.7.4): `redact` and `redactTable` mask a span without what its edges hold that is not part of the value, as the vault learns it: white space, sentence punctuation (not the "." that ends an ORG, "Tiffany & Co."), a bracket or quotation mark whose partner is not in the span, a pair of them around the whole value, and the "b'" of a bytes literal. "He lives at 12 Main St." → "He lives at [ADDRESS].", "(CLM-IND-98271)" → "([ID_NUMBER])". The spans returned and those a `.custom` replacement gets are the cleaned ones. A SECRET is masked as marked (a password can end with "!"), a DATE_OF_BIRTH keeps the time of a timestamp, a value of one or two characters keeps its punctuation ("I met Al." → "I met [PERSON]"), and an edge never parts a character from its accents or a CR from its LF. `detect`, `detectTable` and `PIIRedactor.applyRedaction(to:spans:mode:)` give and take the spans as the model marked them (after whole words). `allow` is compared with the span after the stop before "'s": with `allow` ["Kim"], "Kim's" stays as written. The model can mark the "'s" as well (in the sentences we tried, nano did at times, small rarely, medium and large in none): it is then masked with the name, and "Kim" in `allow` does not keep it, though an entry "Kim's" can.

**Threads.** `PIIRedactor` is `Sendable` and needs no locking: any number of tasks may call `detect` on one instance at
once. The async methods run the model on a detached task, never on the caller's actor, so calling them from the main
actor keeps the UI responsive. Synchronous `detect` and `redact` overloads (used from non-async code, and by Swift from
top-level code in `main.swift`) block the calling thread. Speed per text on one core: about 10 ms for a
short text with medium on Apple M5 Pro (the C core, measured for release 1.5.0; phones are slower).

**Debug builds are slow.** Xcode compiles package C code without optimization in the Debug configuration, which makes
the model many times slower. Measure speed in a Release build; Release compiles the core at `-Os`, as fast as `-O3`.

## Putting the values back (vault)

Since 1.7.2. A vault keeps a local map from numbered placeholders to the values they replace, so a model's answer can get
the values back. Nothing in it is sent anywhere.

```swift
let vault = PIIVault()   // one per user or conversation
let masked = try await redactor.redact("Call Kim Minsu on 010-1234-5678", vault: vault).text  // "Call [PERSON_1] on [PHONE_1]"
vault.restore("I called [PERSON_1].")                                                        // "I called Kim Minsu."
```

The same value always gets the same placeholder in a vault, and a value the vault holds is masked again where it
reappears, in the same text or a later one, also where the model would miss it there (source `vault`). What the
model finds is learned without the white space, sentence punctuation, brackets and quotation marks its span took from
around the value, and a date of birth without the time of its ISO timestamp.
Placeholder-like text already in the input is sent as "［PERSON_1]" and never restored. A restorer undoes a streamed
answer; `bindings` takes a snapshot of values for one model call; `entries` keeps a vault between requests (they hold
the original values). If a vault is cleared while a text is being masked, `redact` throws `PIIVaultError.cleared` and nothing is
written into the emptied vault. Several threads can share a vault: each of its steps is locked, and a restorer keeps the values it had when it was
made. **Never share a vault between users.**

How a known value is found, the same in all six packages (shared cases in `python/tests/vault_cases.json`):

- 3 characters or more; 2 when one of them is in a script written without spaces (Han, kana, Thai, Lao, Khmer,
  Myanmar, Tai Tham, Balinese, Javanese) or both are Hangul syllables. A shorter value the model found is given back in
  answers but not looked for elsewhere; one the application tags is found where `hideValue` meets it as a whole string.
- At word edges. A vowel sign or another mark after a value belongs to it (`สม` is not found in `สมัคร`). Korean
  particles may follow a Hangul value, and Hangul right before it is not an edge. After a value of two Hangul
  syllables, only particles, the honorifics 님 and 씨 or the copula may follow in the same word (`지원님께` is the name,
  `지원금` another word). Letters glued to a name (an Arabic prefix, a case ending) make another word.
- An e-mail address, a user name and a value of two or more words match in any ASCII case, a URL's scheme and host in
  any case, and any value in capitals: its full Unicode uppercase (`WEISS` for `Weiß`), and as Turkish and Azerbaijani
  (`EMİNE`), Greek (without accents and breathings: `ΝΙΚΟΣ` for `Νίκος`) and German (`WEIẞ` for `Weiß`) write
  capitals. A one-word value in another case is another word (`Will` and `will`).
- A value found takes in the combining marks, variation selectors and joiners right after it, so its span never ends
  inside a grapheme cluster.
- Hangul written as conjoining jamo (NFD) is read as syllables, and full-width ASCII and U+3000 as ASCII. A value found
  this way keeps the known value's placeholder.
- A dot between digits joins them: a value that starts or ends with a digit is not found where a dot joins it to more
  digits (4524 in 4524.7, also `12 Main St` in `Unit 4.12 Main St`). An exponent joins only numbers: 4524 is not found
  in 1e+4524, while an address after `4E+` is found.
- What the model marks is learned without the white space, punctuation, brackets and quotation marks at its edges that
  are not part of the value (`Kim Minsu.`, `"Kim Minsu"` and `(Kim Minsu` are learned as `Kim Minsu`, and those
  characters stay in the text), unless what is left is too short to be found (then only the white space goes). A
  bracket whose partner is in the value stays (`(02) 1234-5678`), and so do a `.` at the start of a value and the `.`
  at the end of an ORG (`Tiffany & Co.`); a SECRET loses only its white space.

Otherwise a value is found as it is written. White space written another way, numbers in another spelling, dates,
escapes and URL encodings are read only by the npm and Python packages, which also have middlewares that restore
answers and allowed tool calls ([js/README.md](../js/README.md#how-a-known-value-is-found-again)). Placeholders are
`[<FAMILY>_<n>]` (a family of up to 32 characters, 1 to 12 digits); a family that has used its numbers goes on as
`[PERSON__1]`, and an empty value gets no placeholder. Word characters come from the system's Unicode data.

## Lists

Since 1.4.0 you can tell the redactor what you already know about your data:

```swift
let redactor = try await PIIRedactor(
  allow: ["제주", "배민", PIIAllowEntry(text: "경기", label: .person)],  // a string literal allows any label
  block: [PIIBlockEntry(text: "박지훈", label: .person), PIIBlockEntry(text: "새솔고등학교", label: .org)],
  listsId: "survey-2026-11 v3")
let (text, _) = try await redactor.redact("제주, 박지훈".precomposedStringWithCanonicalMapping)
// text: "제주, [PERSON]" (without the lists, the medium model gives "[PERSON], [PERSON]")
```

- `block`: every occurrence of an entry that starts and ends on a word boundary is masked with the entry's label (source
  `.block`), also where the model finds nothing and whatever `labels` enables. A Hangul entry also matches before Korean
  particles (「박지훈님께」 → 「[PERSON]님께」); "Kim" does not match inside "Kimberly" or "Kim-Lee" (apostrophes and hyphens join words, as in `wholeWords`), but an entry of PERSON, PERSON_L2, EMAIL or PHONE also matches before a possessive: "Kim's", "Kim’s", "Kim'S" and "Kim’S" give "[PERSON]'s" (since 1.7.4); in scripts written without spaces any occurrence matches. A
  region with a block match takes the block label and is never allowed.
- `allow`: a span whose whole text is an entry is not masked; with `label`, only spans of that label family (`.person`
  covers `.personL2`, `.url` covers `.urlL2`). The test is on the whole span, so it depends on where the model ends a span:
  a span 「제주도」 is not allowed by "제주"; list both forms when both occur.
- Matching folds ASCII letters only (`KIM` = `kim`); nothing else is normalized (unlike Swift's `==`, which treats
  canonically equivalent strings as equal). Pass NFC text and entries: files exported on macOS or copied from PDFs may hold
  NFD Hangul, which never matches (`text.precomposedStringWithCanonicalMapping`).
- Exact forms only: 「박 지훈」 and 「박지훈」 are separate entries. A one-syllable entry such as 「김」 also masks every
  word that is 김 plus particles (「김은」, 「김도」).
- In table mode, block entries match inside each cell and do not vote; allowed spans leave before the column vote.
- Up to 10,000 entries per list, 1 to 64 Unicode scalars each, no line breaks, no leading or trailing white space. Invalid
  lists throw `PIIListError` (`list`: `.allow`, `.block` or `.meta` for `listsId`; `index`, nil for `listsId`; `reason`, a
  `PIIListError.Reason` whose raw values are `bad_shape`, `too_long`, `bad_text`, `empty`, `edge_space`, `unknown_label`,
  `too_many`, `label_conflict`, `in_both`, `bad_lists_id`) before any model file is downloaded or loaded. The error never
  holds an entry's text.
- `info.lists` (`allow`, `block`, `id`) gives the entry counts after merging duplicates and your `listsId`, for audit
  records; nothing derived from the entries' text. The lists are freed with the redactor (its `deinit`).

## Tables

```swift
try await redactor.detectTable(_ text: String, delimiter: PIITableDelimiter = .auto, header: Bool = true,
                               vote: Bool = true, context: PIITableContext = .none) -> [PIISpan]
try await redactor.redactTable(_ text: String, delimiter: PIITableDelimiter = .auto, header: Bool = true,
                               vote: Bool = true, context: PIITableContext = .none,
                               mode: PIIRedactionMode = .tag) -> (text: String, spans: [PIISpan])
```

Table mode reads a CSV, TSV, semicolon-separated or markdown pipe table as one text and clips every span to a cell value:
delimiters, quotes and line breaks are never masked, so the output is still a valid table. `PIITableDelimiter` is `.auto`
(detected), `.comma`, `.tab`, `.semicolon` or `.markdown`; quoted fields follow RFC 4180. With `vote`, a column of short
values is masked whole when the model finds names, emails, phone numbers or usernames in at least 80% of its non-empty cells
(and at least 4; columns with fewer than 5 non-empty cells do not vote); those spans have source `.table`. Free-text columns
(median value over 40 characters or 4 words) do not vote, placeholders (`N/A`, `-`, `none`, `null`, `없음`) are skipped, an
email column needs `@` and a phone column 6 or more digits. With `header`, the first row is masked where the model finds PII
but never voted on. With `context: .header` (`PIITableContext`; default `.none`) and a header row, each non-empty data cell
of a column whose non-empty values are at least 80% distinct is also read on its own as "<header>: <value>" and those spans
are added: fewer misses on name, contact and ID columns, more PII-free cells masked, one more model call per such cell.
Text that is not a table gives exactly the spans of `detect`. A `.custom` replacement must not insert
the delimiter, a quote or a line break. Synchronous overloads block the calling thread, as for `detect`.

```swift
let csv = "name,email,plan\nKim Minsu,kim@example.com,Pro\nLee Jiwon,lee@example.com,Free"
let (masked, _) = try await redactor.redactTable(csv)
// "name,email,plan\n[PERSON],[EMAIL],Pro\n[PERSON],[EMAIL],Free"
let (tsvMasked, _) = try await redactor.redactTable(tsv, delimiter: .tab, vote: false, mode: .mask)
```

On survey and form exports, table mode misses many names split into first and last name columns. `context: .header` cuts the
misses to about a quarter, at 2.3 to 3.7 more points of PII-free cells masked; for recall first, use it. Measurements (SDK 1.2):
[repository README](https://github.com/newmean-ai/pii#tables-csv-tsv).

## Development

```bash
swift build
swift test -c release           # release: the C core is slow at -O0
xcodebuild -scheme NewmeanPII -destination 'generic/platform=iOS' build
xcodebuild -scheme NewmeanPII -destination 'generic/platform=iOS Simulator' build
```

`Package.swift` sits at the repository root so the repository URL can be added as a package. The C target `CNewmeanPII`
(`swift/Sources/CNewmeanPII`) compiles `native/core/src` through one-line shims (`api.c` includes
`native/core/src/api.c`, ...) and exposes only `pii.h` through its module map; a test checks that every core file has a
shim. The Swift sources are in `swift/Sources/NewmeanPII`, the tests in `swift/Tests/NewmeanPIITests`.

The parity tests read the private fixtures and model copies in place (`PII_FIXTURES`, default `js/test/fixtures`;
`PII_MODELS`, default `js/test/models` with folders `pii-<size>` in the Hugging Face layout) and skip without them.
`PII_SIZES=nano,medium` limits the sizes; `PII_DOWNLOAD=1` adds a real download of nano (3.4 MB) from Hugging Face.

| Test | Checks |
|---|---|
| tokenizer | ids and offsets of `tokenize()` vs Hugging Face tokenizers on `tokenize.jsonl` (3,273 rows; ids all, offsets all but 3 rows at most, as the npm test) |
| prediction | spans of `detect()` vs the Python evaluator on every run of `js/test/predict.test.ts` (412 rows each, ≥ 99%) |
| regex | `PIIRegex` vs the Python baseline on `regex.jsonl` (3,273 rows); JavaScript `\s` cases |
| redaction, offsets | modes of `js/test/combine.test.ts`; emoji, ZWJ sequences, flags and combining marks; bridged NSString |
| options, threads, files | labels, sensitivity, regex merging; 4 × 48 concurrent calls; damaged and missing model files |
| package | a shim for every `native/core/src/*.c`; the default kernel build (`neon+fma` on arm64); all 12 pins equal `js/src/models.ts` |

## License

[Apache-2.0](LICENSE), for the package code and the model weights; third-party notices in [NOTICE](NOTICE). If you use them
in a product, we would appreciate a "Powered by newmean.ai" mention in your docs or an about or licenses screen (a request,
not a license condition). Made by [newmean.ai](https://newmean.ai).
