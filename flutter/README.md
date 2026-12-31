English | [한국어](README.ko.md)

# newmean_pii

Detect and mask personal information in text **on the device**, in Flutter and Dart apps. A small multilingual
token-classification model (54 languages) runs in a C engine through `dart:ffi`; nothing is sent anywhere. Same models,
options and spans as the npm package [`@newmean-ai/pii`](https://www.npmjs.com/package/@newmean-ai/pii).

```yaml
dependencies:
  newmean_pii: ^1.7.4
```

```dart
import 'package:newmean_pii/newmean_pii.dart';

final pii = await NewmeanPii.create(size: 'medium');
final r = await pii.redact('제 메일은 kim@example.com, 전화는 010-1234-5678입니다');
// r.text: "제 메일은 [EMAIL], 전화는 [PHONE]입니다"
```

Android (arm64-v8a, armeabi-v7a, x86_64), iOS (device and simulator), macOS, Linux and Windows. Needs Flutter 3.38 or Dart
3.10 or later: the package's build hook compiles the engine for each target with the platform's C compiler (Xcode, the
Android NDK, clang or gcc, MSVC), so there is no prebuilt binary and no plugin setup. For the web, use the npm package.

## Models

| size | file | notes |
|---|---|---|
| `nano` | 2.6 MB | one shared layer applied 4 times, rank-32 embeddings |
| `small` | 7.1 MB | 4 layers, rank-64 embeddings |
| `medium` (default) | 11.3 MB | 6 layers, rank-192 embeddings |
| `large` | 15.5 MB | 6 layers, full (pruned-vocabulary) embeddings |

Plus a 0.8 MB tokenizer shared by all sizes. Every file is checked against the size and SHA-256 pinned in the package
before use, wherever it comes from:

- **Downloaded once** (default) from Hugging Face (`newmean-ai/pii-<size>`, tag `v1.1.0`) into `cacheDir`. The default is
  `~/Library/Caches/newmean-pii` on iOS and macOS, `~/.cache/newmean-pii` on Linux, `%LOCALAPPDATA%\newmean-pii` on
  Windows and the app's temporary directory on Android; pass `cacheDir` (for example `getApplicationSupportDirectory()`
  of `path_provider`) to keep the files elsewhere. `modelUrl` points at a self-hosted copy of the model folder. Android
  apps need the `INTERNET` permission for the download.
- **Bundled** as Flutter assets, read with `readFile`:

  ```yaml
  flutter:
    assets:
      - assets/pii-nano/tokenizer.web.json
      - assets/pii-nano/onnx/model_q4.onnx
  ```

  ```dart
  import 'package:flutter/services.dart' show rootBundle;

  final pii = await NewmeanPii.create(
    size: 'nano',
    readFile: (path) async => (await rootBundle.load('assets/pii-nano/$path')).buffer.asUint8List(),
  );
  ```

- **A local folder** with the Hugging Face layout (`modelDir`), or bytes you already hold (`NewmeanPii.fromBytes`).

No model finds every piece of personal information. The technical report lists miss and over-masking rates per language
and dataset; treat the output as a strong first pass, not a guarantee.

## Labels

`PERSON`, `EMAIL`, `PHONE`, `ADDRESS`, `ID_NUMBER`, `FINANCIAL`, `ORG`, `USERNAME`, `URL`, `DATE_OF_BIRTH`, `SECRET`, and two
level 2 labels for indirect identifiers: `PERSON_L2` (a surname with a title, a nickname, initials) and `URL_L2` (public
profile or page URLs). Pass `labels: level1Labels` to leave level 2 visible. Names in `labels` that are not labels are
ignored, as in the npm package (the Python and Kotlin packages raise an error).

## API

```dart
NewmeanPii.create({
  String size = 'medium',      // nano, small, medium, large
  String? variant,             // 'q4' or 'q4e'; default q4e for large/medium, q4 for small/nano
  double sensitivity = 0,      // > 0 masks more, < 0 masks less (about −1..1); NaN or ±infinity throws
  Iterable<String>? labels,    // labels to mask; default all (piiLabels)
  bool regex = false,          // also mask a few patterns (email, URL, card/account, phone, Korean resident number);
                               // default false (model only): almost no extra coverage, double the over-masking
  bool keepEmoji = false,      // true: the model also reads emoji (1.0 behaviour); default: never read or masked
  bool wholeWords = true,      // true: a span that ends inside a word covers the whole word
  bool strictShortNames = false, // true: short texts (≤ 8 tokens) need stronger evidence to be read as names
  Iterable<PiiAllowEntry>? allow,  // values that are not PII in your data (see Lists); since 1.4.0
  Iterable<PiiBlockEntry>? block,  // values that are PII in your data (see Lists); since 1.4.0
  String? listsId,             // your name for the lists, shown in info.lists.id; since 1.4.0
  String? modelDir,            // local folder: tokenizer.web.json, onnx/model_<variant>.onnx
  Future<Uint8List> Function(String path)? readFile,  // e.g. Flutter assets
  Uri? modelUrl,               // self-hosted model folder (ending with "/"); default Hugging Face
  String? cacheDir,            // where downloads are kept
  bool cache = true,           // keep downloaded files
  bool verify = true,          // check size and SHA-256 of every file
  void Function(PiiProgress)? onProgress,
}) → Future<NewmeanPii>
NewmeanPii.fromBytes(onnx: ..., tokenizer: ..., size: ..., variant: ..., allow: ..., block: ..., listsId: ...) → Future<NewmeanPii>

pii.detect(text)              // → Future<List<PiiSpan>> {start, end, label, source}, sorted, non-overlapping
pii.redact(text, mode: RedactMode.tag)  // tag → [EMAIL], mask → *****, blank → removed; or replace: (span, original) => ...
                                        // → Future<PiiRedaction> {text, spans}
pii.detectSync(text), pii.redactSync(text)  // the same on the calling isolate
pii.detectTable(text), pii.redactTable(text) // table mode (see Tables); detectTableSync, redactTableSync
pii.sensitivity = 0.3          // or setSensitivity(0.3); no reload
pii.info                       // packageVersion, modelVersion, size, variant, model and tokenizer pins, build, lists
pii.dispose()

regexSpans(text), applyRedaction(text, spans, mode: ...)  // the pattern layer and the redaction modes on their own
modelFile(size, file)          // published path, size and SHA-256 of 'q4', 'q4e' or 'tokenizer'
```

- **Offsets** are UTF-16 code units, the indices of Dart's `String`: `text.substring(span.start, span.end)`. Spans are
  widened to whole grapheme clusters, so an emoji, flag or combining sequence is masked whole or kept whole. `source` is
  `"model"`, `"regex"`, `"model+regex"`, `"table"` or `"block"`. `mask` writes one mask character per code point.
- **Emoji**: by default emoji are taken out of the text the model reads, so the model does not read them as PII; offsets still refer to the
  input, and an emoji inside a span splits it in two. `keepEmoji: true` gives the model the text as given (1.0 behaviour).
- **Whole words**: by default (since 1.3.0), a span that starts or ends inside a word is widened to the whole word ("R23" → `[ID_NUMBER]`, not `[ID_NUMBER]23`); letters of scripts written without spaces (Chinese, Japanese, Thai, Khmer, …) never extend a span, and a word ends where Hangul meets digits or Latin letters (「010-1234-5678입니다」 → `[PHONE]입니다`), and Korean particles after a Hangul span are left as they are (「홍길동님께」 → `[PERSON]님께`). Since 1.7.4 the widening stops before a possessive "'s" (an apostrophe ' or ’ and one s or S that ends the word) for PERSON, PERSON_L2, EMAIL and PHONE: "Kim's car" → "[PERSON]'s car"; other labels and a value too short to be found again on its own keep it ("McDonald's", "St Mary's", "Al's"). It changes where a span ends, not what is masked: a short value the model misreads as a name, such as 「경기도」, becomes `[PERSON]` rather than `[PERSON]기도`; `strictShortNames` leaves such values alone. `wholeWords: false` gives the 1.2 spans.

- **Span edges** (since 1.7.4): `redact` and `redactTable` mask a span without what its edges hold that is not part of the value, as the vault learns it: white space, sentence punctuation (not the "." that ends an ORG, "Tiffany & Co."), a bracket or quotation mark whose partner is not in the span, a pair of them around the whole value, and the "b'" of a bytes literal. "He lives at 12 Main St." → "He lives at [ADDRESS].", "(CLM-IND-98271)" → "([ID_NUMBER])". The spans returned and the arguments of `replace` are the cleaned ones. A SECRET is masked as marked (a password can end with "!"), a DATE_OF_BIRTH keeps the time of a timestamp, a value of one or two characters keeps its punctuation ("I met Al." → "I met [PERSON]"), and an edge never parts a character from its accents or a CR from its LF. `detect`, `detectTable` and `applyRedaction` give and take the spans as the model marked them (after whole words). `allow` is compared with the span after the stop before "'s": with `allow` ["Kim"], "Kim's" stays as written. The model can mark the "'s" as well (in the sentences we tried, nano did at times, small rarely, medium and large in none): it is then masked with the name, and "Kim" in `allow` does not keep it, though an entry "Kim's" can.
- **Short values**: with `strictShortNames: true`, a text the model reads as at most 8 tokens (a survey answer, a table cell) needs stronger evidence to be read as a person's name: 「경기」, 「남성」 and 「네이버」 are left alone, while 「김민지」 and "Maria Lopez" are still found. With large, short survey items without personal information are masked 4.3% of the time instead of 7.9%, and 96.5% of lone names are found instead of 98.9%. Longer texts are unchanged.
  These figures were measured for release 1.3.0.
- **Versions**: `pii.version` is the model release (1.1.0); `pii.info.packageVersion` (= `nativeVersion`) is the package
  version.
- **Isolates**: `detect` and `redact` run the model in a background isolate (`Isolate.run`), so the UI never blocks; the
  overhead per call is small. One loaded model is shared by all calls and calls may overlap: several `detect`
  calls at once run in parallel on different cores. Inside your own background isolate, `detectSync` avoids the hop.
- **Memory**: a loaded model takes about the size of its file plus the tokenizer; `dispose()` frees it and the lists after
  running calls finish (otherwise they are freed when the object is garbage collected).

## Putting the values back (vault)

Since 1.7.2. A vault keeps a local map from numbered placeholders to the values they replace, so a model's answer can get
the values back. Nothing in it is sent anywhere.

```dart
final vault = PiiVault();   // one per user or conversation
final masked = (await pii.redactVault('Call Kim Minsu on 010-1234-5678', vault)).text;  // 'Call [PERSON_1] on [PHONE_1]'
vault.restore('I called [PERSON_1].');                                                 // 'I called Kim Minsu.'
```

The same value always gets the same placeholder in a vault, and a value the vault holds is masked again where it
reappears, in the same text or a later one, also where the model would miss it there (source `vault`). What the
model finds is learned without the white space, sentence punctuation, brackets and quotation marks its span took from
around the value, and a date of birth without the time of its ISO timestamp.
Placeholder-like text already in the input is sent as "［PERSON_1]" and never restored. A restorer undoes a streamed
answer; `bindings` takes a snapshot of values for one model call; `entries` keeps a vault between requests (they hold
the original values). If a vault is cleared while a text is being masked, `redactVault` throws `StateError` and nothing is written
into the emptied vault. **Never share a vault between users.**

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
`[PERSON__1]`, and an empty value gets no placeholder. Word characters come from the Dart runtime's Unicode data.

## Lists

Since 1.4.0 you can tell the redactor what you already know about your data (`create` and `fromBytes` alike):

```dart
final pii = await NewmeanPii.create(
  allow: [PiiAllowEntry('제주'), PiiAllowEntry('배민'), PiiAllowEntry('경기', label: 'PERSON')],  // no label: any label
  block: [PiiBlockEntry('박지훈', 'PERSON'), PiiBlockEntry('새솔고등학교', 'ORG')],
  listsId: 'survey-2026-11 v3',
);
final r = await pii.redact('제주, 박지훈');  // NFC text
// r.text: "제주, [PERSON]" (without the lists, the medium model gives "[PERSON], [PERSON]")
```

- `block`: every occurrence of an entry that starts and ends on a word boundary is masked with the entry's label (source
  `"block"`), also where the model finds nothing and whatever `labels` enables. A Hangul entry also matches before Korean
  particles (「박지훈님께」 → 「[PERSON]님께」); "Kim" does not match inside "Kimberly" or "Kim-Lee" (apostrophes and hyphens join words, as in `wholeWords`), but an entry of PERSON, PERSON_L2, EMAIL or PHONE also matches before a possessive: "Kim's", "Kim’s", "Kim'S" and "Kim’S" give "[PERSON]'s" (since 1.7.4); in scripts written without spaces any occurrence matches. A
  region with a block match takes the block label and is never allowed.
- `allow`: a span whose whole text is an entry is not masked; with `label`, only spans of that label family (PERSON covers
  PERSON_L2, URL covers URL_L2). The test is on the whole span, so it depends on where the model ends a span: a span
  「제주도」 is not allowed by "제주"; list both forms when both occur.
- Matching folds ASCII letters only (`KIM` = `kim`); nothing else is normalized. Pass NFC text and entries: files exported on
  macOS or copied from PDFs may hold NFD Hangul, which never matches. Dart has no built-in normalization; normalize to NFC
  before calling, for example with the package `unorm_dart`.
- Exact forms only: 「박 지훈」 and 「박지훈」 are separate entries. A one-syllable entry such as 「김」 also masks every
  word that is 김 plus particles (「김은」, 「김도」).
- In table mode, block entries match inside each cell and do not vote; allowed spans leave before the column vote.
- Up to 10,000 entries per list, 1 to 64 code points each, no line breaks, no leading or trailing white space. Invalid lists
  throw `PiiListException` (`list`: "allow", "block" or "meta" for `listsId`; `index`, null for `listsId`; `reason`:
  `bad_shape`, `too_long`, `bad_text`, `empty`, `edge_space`, `unknown_label`, `too_many`, `label_conflict`, `in_both`,
  `bad_lists_id`) before any model file is read. The exception never holds an entry's text.
- `info.lists` (`PiiListsInfo`: `allow`, `block`, `id`) gives the entry counts after merging duplicates and your `listsId`,
  for audit records; nothing derived from the entries' text.

## Tables

```dart
pii.detectTable(String text, {String delimiter = 'auto', bool header = true, bool vote = true,
    String context = 'none'})
    → Future<List<PiiSpan>>
pii.redactTable(String text, {String delimiter = 'auto', bool header = true, bool vote = true, String context = 'none',
    RedactMode mode = RedactMode.tag, String maskChar = '*', String Function(PiiSpan span, String original)? replace})
    → Future<PiiRedaction>
pii.detectTableSync(...), pii.redactTableSync(...)  // the same on the calling isolate
```

Table mode reads a CSV, TSV, semicolon-separated or markdown pipe table as one text and clips every span to a cell value:
delimiters, quotes and line breaks are never masked, so the output is still a valid table. `delimiter` is `'auto'`
(detected), `','`, `'\t'`, `';'` or `'markdown'` (anything else throws `ArgumentError`); quoted fields follow RFC 4180.
With `vote`, a column of short values is masked whole when the model finds names, emails, phone numbers or usernames in at
least 80% of its non-empty cells (and at least 4; columns with fewer than 5 non-empty cells do not vote); those spans have
source `"table"`. Free-text columns (median value over 40 characters or 4 words) do not vote, placeholders (`N/A`, `-`,
`none`, `null`, `없음`) are skipped, an email column needs `@` and a phone column 6 or more digits. With `header`, the first
row is masked where the model finds PII but never voted on. With `context: 'header'` (default `'none'`; anything else throws
`ArgumentError`) and a header row, each non-empty data cell of a column whose non-empty values are at least 80% distinct
is also read on its own as "<header>: <value>" and those spans are added: fewer misses on name, contact and ID columns,
more PII-free cells masked, one more model call per such cell. Text that is not a table gives exactly the spans of `detect`. A
custom `replace` must not insert the delimiter, a quote or a line break.

```dart
const csv = 'name,email,plan\nKim Minsu,kim@example.com,Pro\nLee Jiwon,lee@example.com,Free';
final r = await pii.redactTable(csv);
// r.text: "name,email,plan\n[PERSON],[EMAIL],Pro\n[PERSON],[EMAIL],Free"
await pii.redactTable(tsv, delimiter: '\t', vote: false, mode: RedactMode.mask);
```

On survey and form exports, table mode misses many names split into first and last name columns. `context: 'header'` cuts
the misses to about a quarter, at 2.3 to 3.7 more points of PII-free cells masked; for recall first, use it. Measurements (SDK 1.2):
[repository README](https://github.com/newmean-ai/pii#tables-csv-tsv).

## Results

Through this package, spans equal the Python evaluator's on the same model files (412 validation texts per run, the
parity test of the npm package; measured on macOS at release 1.7.3): 412/412 for large q4e and for medium q4e at
sensitivity 0.5; 411/412 for large q4, medium (q4 and q4e) and small (q4 and q4e); 410/412 for nano q4, 409/412 for
nano q4e and 408/412 for nano q4 at sensitivity −1. In each differing row a span of the evaluator starts or ends inside
a grapheme cluster (in Bengali, in Telugu, or in the script of Hindi and Marathi), and `detect` widens it to the whole cluster, as the npm package does. On
synthetic texts with emoji, flags, combining marks, CRLF, NUL and lone surrogates mixed in (nano and medium, with and
without `regex`), spans, sources and all three redaction modes equalled the npm package's at release 1.0.0.

Phones are slower than a laptop; see the technical report for phone measurements of the web package.

Accuracy across 54 languages and against other detectors: the
[repository README](https://github.com/newmean-ai/pii#results) and the technical report; weekly scores on the
[leaderboard](https://huggingface.co/spaces/newmean-ai/pii-leaderboard).

## How it works

The package compiles `native/core` of the repository: one C library shared by the Python, Android, iOS and Flutter
packages. It reads the published ONNX files directly (no ONNX Runtime), tokenizes like the npm package (token ids and
offsets equal), and its logits are bit-identical to the npm package's WebAssembly engine. The pattern layer (`regexSpans`, a port of the npm
package's `regex.ts`) and the redaction modes are Dart; pattern spans are merged with the model's in the C core, by the
same rule as the npm package's `combine`. On arm64 the matrix kernel fuses multiply and add (since 1.5.0, about 1.5× as fast; equal to the npm package's
relaxed-SIMD build); other builds never fuse them, so their results are the same on every such CPU, and 32-bit ARM uses
the engine's scalar path for the same reason.

## Development

```bash
cd flutter
dart pub get
dart analyze
dart test                       # builds the C core for the host, then runs the tests
cd example && flutter build apk --debug && flutter build ios --simulator --no-codesign
```

| Test | Checks |
|---|---|
| `predict_test.dart` | spans through the Dart API vs the Python evaluator, every run of the npm parity test (≥ 99% of rows) |
| `regex_test.dart` | `regexSpans` vs the Python baseline on `regex.jsonl` (3,273 rows); emoji offsets; Unicode digits and boundaries |
| `api_test.dart` | UTF-16 offsets around emoji, astral characters, combining marks, RTL, NUL and lone surrogates; redaction modes; labels; sensitivity; regex merging; concurrent and sync calls; long texts; pins; dispose |
| `loader_test.dart` | download from a local server, SHA-256 refusal, cache reuse and repair; `PII_DOWNLOAD=1` downloads nano from Hugging Face |
| `redaction_test.dart` | `applyRedaction` cases of the npm package |

The fixtures and model copies are private (validation text) and are read in place, never copied: `PII_FIXTURES`
(default `../js/test/fixtures`) and `PII_MODELS` (default `../js/test/models`, folders `pii-<size>/`). Tests that need them
skip when they are absent. `PII_SIZES=nano,medium` limits the parity runs; `PII_CONCURRENCY` (default 4) sets how many
calls run at once.

**Publishing.** The build hook compiles `../native/core` when it exists (the repository) and `third_party/native_core`
otherwise (the package from pub.dev). `dart run tool/vendor_core.dart` makes that copy before `dart pub publish` (it is
ignored by git and published through `.pubignore`); `--clean` removes it. Releases are published from a `flutter-v<version>` tag by
`.github/workflows/flutter-publish.yml` (pub.dev automated publishing, after the maintainer's approval).

## License

[Apache-2.0](LICENSE), for the package code and the model weights; third-party notices in [NOTICE](NOTICE). If you use them in a product, we would appreciate a "Powered by newmean.ai" mention in your docs or an about or licenses screen (a request, not a license condition). Made by [newmean.ai](https://newmean.ai).
