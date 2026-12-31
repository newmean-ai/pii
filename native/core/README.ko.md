[English](README.md) | 한국어

# newmean-pii 네이티브 코어

모든 네이티브 패키지(Python, Android, iOS, Flutter)가 함께 컴파일하는 C 라이브러리입니다. 공개된
`newmean-pii-<size>` 모델 파일을 읽어 토큰화하고 모델을 실행해 가릴 구간(span)을 돌려줍니다. 결과는 npm 패키지
[`@newmean-ai/pii`](../../js)의 `detect()`(`regex: false`)와 같습니다(토큰 id와 오프셋이 같고 로짓이 비트 단위로 같음).
순수 C11이며 의존성, 네트워크 통신, 전역 상태가 없습니다.

## 구성

| 경로 | 원본 | 내용 |
|---|---|---|
| `pii.h` | | 공개 API (패키지가 포함하는 유일한 헤더) |
| `src/engine.c`, `src/simd.h` | `js/engine/pii.c` | 추론: 같은 커널, 같은 부동소수점 연산 순서 |
| `src/onnx.c` | `js/src/engines/onnx-weights.ts` | 최소 protobuf 리더. `model_<variant>.onnx`를 엔진 배치로 변환 (검사 항목 동일) |
| `src/tokenizer.c`, `src/unicode_tables.h` | `js/src/tokenizer.ts` | `tokenizer.web.json`을 읽는 Unigram 토크나이저 (Precompiled 정규화, WhitespaceSplit, Metaspace, Viterbi) |
| `src/api.c` | `js/src/decode.ts`, `js/src/redactor.ts`의 `combine` | 윈도, 토큰별 최고 태그, BIO 구간, 병합, 라벨 필터 |
| `src/util.c` | | JSON·base64 리더, 오프셋 표를 만드는 UTF-8 디코딩, 정렬 메모리 |
| `src/sha256.c`, `src/models.c` | `js/src/models.ts` | SHA-256과 고정된 파일 크기·해시 (생성 파일) |
| `scripts/` | | `gen_models.py`(`js/src/models.ts`에서 고정값 생성), `gen_unicode.py`(문자소 표) |
| `tests/` | | `pii_cli.c`(테스트 CLI), `run_tests.py`(일치 테스트), `js_detect.mjs`(비교용 npm 엔진 실행) |

## API

> **C API를 직접 쓸 때.** 코어는 패키지(npm, Python, Swift, Android, Flutter)를 통해 쓰는 것이 기본입니다. 패키지는 같은
> 릴리스의 코어를 함께 묶어 배포하고 그 코어로 시험합니다. C API는 소스 호환만 약속하므로, 링크하는 코어의 `pii.h`로
> 컴파일하고 릴리스마다 다시 빌드해야 합니다. 릴리스가 다른 바이너리는 호환되지 않습니다. 1.4.0부터 다른 릴리스 헤더의 옵션
> 구조체는 `PII_ERR_ARG`로 거절되며(`struct_size`가 `pii_options_size()` / `pii_table_options_size()`와 같아야 함), 공유
> 라이브러리는 내지 않습니다.

```c
#include "pii.h"

// 파일: https://huggingface.co/newmean-ai/pii-<size>/resolve/v1.1.0/{onnx/model_<variant>.onnx, tokenizer.web.json}
if (pii_verify_file(onnx, onnx_len, "medium", "q4e") || pii_verify_file(tok, tok_len, "medium", "tokenizer")) { /* 거부 */ }
char err[256];
pii_model *m = pii_model_load(onnx, onnx_len, tok, tok_len, err, sizeof err);  // 이후 입력 버퍼는 해제해도 됨

pii_options o;
pii_options_init(&o);         // 민감도 0, 모든 라벨
o.sensitivity = 0.3;          // > 0 더 많이 가림, < 0 덜 가림 (npm `sensitivity`)
o.labels = PII_LABELS_LEVEL1; // npm LEVEL1_LABELS, 또는 PII_LABEL_BIT(PII_EMAIL) | ...
o.keep_emoji = 0;             // 기본: 이모지는 읽지도 가리지도 않음(npm `keepEmoji`)
o.whole_words = 1;            // 기본 1: 낱말 중간에서 끝나는 구간을 낱말 전체로 넓힘, 0: 1.2 구간(npm `wholeWords`)
o.strict_short_names = 0;     // 1: 8토큰 이하의 짧은 글은 근거가 더 있어야 이름으로 봄(npm `strictShortNames`)

// 사용자 목록(1.4.0): 한 번 검사하고, 핸들은 호출과 스레드가 함께 쓰며, 마지막 호출 뒤에 해제
const pii_term allow[] = {{"제주", strlen("제주"), -1}, {"경기", strlen("경기"), PII_PERSON}};  // -1: 모든 라벨
const pii_term block[] = {{"박지훈", strlen("박지훈"), PII_PERSON}};
pii_lists *lists;
pii_list_error lerr;          // 목록, 번호, 사유(PII_LIST_ERR_*); 글은 담지 않음
if (pii_lists_create(allow, 2, block, 1, &lists, &lerr) != PII_OK) { /* lerr를 알리고, 목록 없이 detect하지 않음 */ }
o.lists = lists;

pii_span *spans;
size_t n;
if (pii_detect(m, text, strlen(text), &o, &spans, &n) == PII_OK) {
  for (size_t i = 0; i < n; i++)  // 정렬됨, 겹치지 않음
    printf("%s [%zu, %zu)\n", spans[i].label_name, spans[i].byte_start, spans[i].byte_end);
  pii_spans_free(spans);
}

pii_table_options t;
pii_table_options_init(&t);   // 구분자 자동 감지, 머리글 행, 열 투표 켬
t.delimiter = ',';            // 0(자동), ',', '\t', ';', '|'(마크다운 파이프 표)
t.context = PII_TABLE_CONTEXT_HEADER;  // 값이 서로 다른 열의 칸을 "<머리글>: <값>"으로도 읽음
if (pii_detect_table(m, csv, strlen(csv), &o, &t, &spans, &n) == PII_OK) pii_spans_free(spans);
pii_lists_free(lists);         // 빌려 쓰는 호출이 모두 끝난 뒤
pii_model_free(m);
```

- **구간**은 `[start, end)`를 UTF-8 바이트, 코드 포인트(Python `str`), UTF-16 단위(JavaScript, Java/Kotlin, Dart,
  `NSString`) 세 가지로 모두 담으므로 래퍼가 변환할 필요가 없습니다. 잘못된 UTF-8 바이트는 하나당 코드 포인트 하나로 셉니다.
  구간 오프셋은 입력 전체의 확장 문자소 클러스터 경계(UAX #29)로 넓혀지므로, 구간이 이모지 ZWJ 연쇄, 국기, 피부색,
  키캡, 결합 문자열을 쪼개지 않습니다. 토큰 오프셋은 코드 포인트 경계에만 놓입니다. 자를 때는 코드 포인트나 UTF-16 단위를
  쓰고 Swift `Character` 인덱스는 쓰지 않습니다. 입력은 표준 UTF-8로 넘깁니다. JVM에서는
  `String.getBytes(UTF_8)`을 쓰고 JNI `GetStringUTFChars`는 쓰지 않습니다(수정 UTF-8은 이모지를 서로게이트로, NUL을 두 바이트로
  나눠 토큰과 오프셋이 달라짐). Python에서는 `str.encode("utf-8", "surrogatepass")`를 씁니다.
- **오류**: 함수는 `PII_OK`나 `PII_ERR_*` 코드를 돌려줍니다(`pii_strerror`가 메시지를 줌). `pii_model_load`는 이유를 `err`에
  씁니다. 잘리거나 손상된 모델·토크나이저 파일은 메시지와 함께 실패하며 멈추지 않습니다. 돌려받은 배열은 호출한 쪽이
  소유하며 `pii_spans_free` / `pii_tokens_free`로 해제합니다(Windows에서는 `free`가 다른 C 런타임 것일 수 있음). 글은
  `INT32_MAX` 바이트까지이며, 작업 메모리는 글 길이에 따라 늘고 윈도 하나분이 더해집니다(1.7.3 출시 기준으로 1~4 MB 글에서 시험용 CLI 프로세스의 최대 메모리가 입력 1바이트당 53~54바이트 늘었고, CLI가 따로 가진 글의 사본도 포함한 값입니다).
  1.4.0부터는 결과를 바꿀 메모리 실패(낱말 넓힘, block 일치)가 `PII_ERR_NOMEM`을 돌려줍니다. 1.3은 낱말 넓힘을 건너뛰고 덜 가린 결과를 돌려줬습니다.
- **옵션**은 npm 패키지와 같습니다. `sensitivity`(O 로짓에 `-sensitivity`를 더함. 1.4.1부터 NaN이나 무한대는
  `PII_ERR_ARG`), `labels`(비트 집합, 기본은 13개 전부).
  `extra`는 래퍼의 패턴 계층이 찾은 구간을 받아 npm `combine`과 똑같이 병합합니다(모델 라벨 우선, 같은 계열의 모델
  라벨이 덮지 않는 곳에서만 패턴 라벨 사용). 그래서 패턴 계층은 각 언어에 둘 수 있습니다.
  `keep_emoji`(기본 0)는 이모지를 모델이 읽는 텍스트에서 빼므로 모델이 이모지를 개인정보로 읽지 않습니다. 구간은 입력 기준 오프셋을 그대로
  쓰고, 구간 안의 이모지는 구간을 나누며, 키캡은 바탕 문자로 읽습니다(그 문자를 덮는 구간은 키캡 전체를 덮음). 1이면 모델이
  텍스트를 그대로 읽습니다(1.0 동작). `whole_words`(1.3.0부터 기본 1, 0이면 1.2와 같은 구간)가 1이면 낱말 중간에서 시작하거나 끝나는 구간을 낱말 전체로 넓힙니다("R23" → `[ID_NUMBER]23`이 아니라 `[ID_NUMBER]`). 띄어쓰기 없이 쓰는 문자(중국어, 일본어, 태국어, 크메르어 등)는 구간을 넓히지 않습니다(표 모드에서는 칸 안에서만). 한글과 숫자·라틴 문자가 만나는 곳에서 낱말이 끝납니다(「010-1234-5678입니다」 → `[PHONE]입니다`), 한글 구간 뒤에 붙은 조사는 그대로 둡니다(「홍길동님께」 → `[PERSON]님께`). 1.7.4부터 PERSON, PERSON_L2, EMAIL, PHONE은 소유격 "'s"(아포스트로피 ' 또는 ’ 뒤에 낱말을 끝내는 s나 S 하나) 앞에서 넓히기를 멈춥니다("Kim's car" → "[PERSON]'s car"). 다른 라벨과 혼자서는 다시 찾기에 너무 짧은 값은 그대로 넓힙니다("McDonald's", "St Mary's", "Al's"). 구간이 끝나는 곳만 바꿀 뿐 무엇을 가릴지는 바꾸지 않습니다. 모델이 이름으로 잘못 읽은 짧은 값(「경기도」 등)은 `[PERSON]기도`가 아니라 `[PERSON]`이 되며, 이런 값을 그대로 두려면 `strict_short_names`를 씁니다. 낱말 표
  `src/word_tables.h`와 `js/src/word_tables.ts`는 `node scripts/gen_words.mjs`가 함께 쓰므로(Unicode 17.0 데이터 고정) 두 패키지가 같은 글자를 씁니다.
  `strict_short_names`(기본 0)가 1이면 모델이 8토큰 이하로 읽는 글(설문 응답, 표 칸)의 PERSON·PERSON_L2 로짓에 −3을 더해
  「경기」, 「남성」, 「네이버」는 그대로 두고 「김민지」는 여전히 찾습니다(large, 1.3.0 출시 때 잰 값: 개인정보 없는 짧은 설문 항목을 가린 비율 7.9% →
  4.3%, 단독 이름을 찾은 비율 98.9% → 96.5%). 긴 글은 그대로입니다.
- **고정값과 기본값**: `pii_model_file(size, file)`은 공개 파일별 경로, 크기, SHA-256을, `pii_default_variant(size)`는 npm
  기본값(large·medium은 `q4e`, small·nano는 `q4`)을 돌려줍니다. 기본 크기는 `PII_DEFAULT_SIZE`(`medium`)입니다.
- **표 모드**: `pii_detect_table(model, utf8, len, options, table, &out, &n)`은 CSV, TSV, 세미콜론 구분, 마크다운 파이프
  표(RFC 4180 필드)를 `pii_detect`로 읽고, 모든 구간을 칸 값 안으로 자릅니다(구분자, 따옴표, 줄바꿈, 구분선은 가리지 않으므로
  이것들을 넣지 않는 마스킹은 표를 올바르게 유지). `table->vote`가 켜져 있으면 짧은 값으로 된 열(비어 있지 않은 데이터 칸 5개
  이상, 중앙값 40 코드 포인트 이하·4단어 이하)에서 4칸 이상이면서 80% 이상의 칸이 PERSON, EMAIL, PHONE, USERNAME이면 그 열을
  가립니다(source `PII_SOURCE_TABLE`; `N/A` 같은 자리 표시 값, `@`가 없는 EMAIL 값, 숫자가 6개 미만인 PHONE 값은 건너뜀).
  머리글 행(`table->header`, 기본 1)은 투표에 넣지 않습니다. 문자소 넓히기는 칸 값의 경계에서 멈춥니다. 표가 아닌 텍스트는
  `pii_detect`와 똑같은 구간을 내고, `table`은 NULL(기본값)이어도 되며, 모르는 구분자는 `PII_ERR_ARG`입니다.
  `table->context = PII_TABLE_CONTEXT_HEADER`(기본 `PII_TABLE_CONTEXT_NONE`)이고 머리글 행이 있으면, 비어 있지 않은 값의 80%
  이상이 서로 다른 열의 비어 있지 않은 데이터 칸을 "<머리글>: <값>"으로 한 번 더 따로 읽어 그 구간을 더합니다. 이름·연락처·ID
  열을 덜 놓치는 대신 개인정보가 없는 칸을 더 가리고, 그런 칸마다 모델을 한 번 더 부릅니다.
- **구간 가장자리**(1.7.4부터): `pii_detect`와 `pii_detect_table`은 모델이 표시한 구간(낱말 넓힘 뒤)을 그대로 줍니다. 각 패키지의 `redact`와 `redactTable`이 vault처럼 가장자리에서 값이 아닌 것(공백, 문장 부호, 짝 없는 괄호와 따옴표: "12 Main St." → "[ADDRESS].")을 빼고 가립니다. allow 목록은 "'s" 앞에서 멈춘 구간과 비교합니다. PERSON, PERSON_L2, EMAIL, PHONE의 block 항목은 소유격 앞에서도 맞습니다("Kim's", "Kim’s", "Kim'S", "Kim’S").
- **사용자 목록**(1.4.0, `pii_options.lists`, npm 옵션 `allow`와 `block`): `block` 항목은 낱말 경계에서 시작하고 끝나는 곳마다
  (`whole_words` 규칙, 한글 항목은 조사 앞에서도) 항목의 라벨과 출처 `PII_SOURCE_BLOCK`으로 가립니다. 모델이 찾지 못한 곳도,
  `labels`로 끈 라벨도 가리며, block이 맞은 영역은 block 라벨을 씁니다. 구간 글 전체가 라벨 계열이 맞는 `allow` 항목이면 그
  구간을 뺍니다(표 모드에서는 열 투표 전에도). ASCII 영문자만 대소문자를 무시하고 그 밖은 정규화하지 않으니 NFC 글을
  넘기세요(macOS에서 내보낸 NFD 한글은 NFC 항목과 맞지 않습니다). `pii_lists_create`는 항목마다 검사하고(엄격한 UTF-8,
  1~64글자, NUL과 줄바꿈 없음, 앞뒤 공백 없음, 알려진 라벨, 목록마다 10,000개 이하, 두 목록에 같은 형태 없음, block 형태마다
  라벨 하나) 처음 걸린 것을 목록, 번호, 사유로 알려 줍니다.
- **구조체 크기**: `pii_options`와 `pii_table_options`는 같은 릴리스의 헤더에서 와야 합니다. 1.4.0부터 `struct_size`가
  라이브러리의 값(`pii_options_size()`, `pii_table_options_size()`)과 다르면 `PII_ERR_ARG`입니다(이전 릴리스는 예전 앞부분을
  받았습니다. 1.0과 1.2 배치는 크기가 같을 수 있어 해석하지 않습니다). C API는 소스 호환만 약속하며, 패키지는 코어를 함께
  묶어 배포하고 공유 라이브러리는 내지 않습니다.
- **스레드**: `pii_model`과 `pii_lists`는 만든 뒤 바뀌지 않습니다. 여러 스레드가 한 모델(과 한 목록 핸들)로 동시에 `pii_detect` / `pii_detect_table` /
  `pii_tokenize`를 불러도 됩니다. 호출마다 작업 메모리를 따로 잡습니다(256토큰 윈도 하나에 약 4.5 MB, 1.0.0 출시 때 잰 값. 짧은 글은 더 적음).
  행렬 커널이 필요한 첫 호출(`pii_build_info()` 포함)이 그 프로세스의 커널을 정합니다(x86-64, [커널](#빌드) 참고).
- `pii_tokenize`는 토큰 id와 오프셋(`<s>`, `</s>` 제외)을, `pii_model_get_info`는 모델 형태를, `pii_build_info`는 그
  프로세스가 쓰는 행렬 커널을 돌려줍니다.

각 언어에 남긴 부분(작고 언어마다 관용이 다름): 정규식 계층(`js/src/regex.ts`, npm처럼 기본 꺼짐)과 `applyRedaction`의
마스킹 방식(`tag` → `[계열]`, `PERSON_L2` → `PERSON`, `URL_L2` → `URL`; `mask` → 코드 포인트마다 마스크 문자 하나; `blank`).

## 빌드

```bash
make                 # build/libpii.a, build/libpii.{dylib,so}, build/pii_cli
make FMA=1           # 융합 곱셈-덧셈 커널을 기본으로 (x86-64: FMA3 필요, -mfma 추가; arm64는 원래 기본)
make NOFMA=1         # 융합 커널 없음 (arm64: 융합하지 않는 커널)
make CFLAGS=-DPII_NO_AVX2   # x86-64: 4폭 커널만
make asan            # AddressSanitizer + UndefinedBehaviorSanitizer로 build/asan/pii_cli
make tsan            # ThreadSanitizer로 build/tsan/pii_cli (pii_cli race: 커널 선택의 첫 호출 16개를 동시에)

cmake -S native/core -B build && cmake --build build      # 타깃 newmean::pii (정적), newmean::pii_shared
#   -DPII_FMA=ON  -DPII_NO_FMA=ON  -DPII_BUILD_SHARED=OFF  -DPII_BUILD_TESTS=ON  -DPII_SANITIZE=ON
```

C11, `-O3 -Wall -Wextra -Wshadow`. SIMD 계층(`src/simd.h`)은 GCC/Clang 벡터 확장을 써서 arm64에서는 NEON, x86-64에서는
SSE로 컴파일됩니다. 그 밖의 컴파일러(MSVC)는 같은 IEEE 연산을 하는 스칼라 경로를 씁니다(`-DPII_SCALAR`로 강제 가능).
`-ffp-contract=off`(MSVC는 `/fp:precise`)는 빌드의 일부입니다. WebAssembly 엔진처럼 곱셈과 덧셈을 따로 계산하게 합니다.
리틀 엔디언 대상만 지원합니다(모델 파일이 리틀 엔디언).

**커널.** `pii_build_info()`는 그 프로세스가 쓰는 행렬 커널의 이름입니다. `+fma`가 없는 커널은 모두 곱셈과 덧셈을 따로
하므로 어느 CPU에서나 서로 로짓이 비트 단위로 같고, npm 패키지의 기본(SIMD128) WebAssembly 빌드와도 같습니다. `+fma`
커널은 곱셈과 덧셈을 융합하며 서로 로짓이 같고, relaxed-SIMD 빌드가 융합하는 곳(예: arm64의 Chrome)에서는 그 빌드와도
같습니다. 두 종류의 로짓은 마지막 비트에서 다르지만, 확인한 모든 픽스처 행에서 구간은 같았습니다.

- arm64: `neon+fma`, 출력 16열씩, 1.5.0부터 기본(Apple M5에서 융합하지 않는 커널보다 약 1.5배 빠름). `PII_NO_FMA`
  빌드는 `neon`.
- GCC나 Clang으로 만든 x86-64(1.7.2부터, 그전에는 `sse`): 커널이 필요한 첫 호출(모델 실행이나 `pii_build_info()`)이
  CPUID leaf 1과 7, 그리고 OSXSAVE가 있을 때만 XGETBV를 읽어 프로세스마다 한 번 정합니다(가장 높은 leaf보다 위의
  leaf는 0으로 봄). CPU에 AVX와 AVX2가 있고 운영체제가 XMM·YMM 레지스터를 저장하면 `avx2`(벡터 하나에 8열), 아니면 `sse`(4열)입니다. 그 첫 호출 전에
  환경 변수 `NEWMEAN_PII_KERNEL`로 다른 커널을 고를 수 있습니다: `avx2+fma`(FMA3도 필요), `avx2`, `sse`. 모르는 이름이나
  CPU 또는 빌드에 없는 커널이면 기본을 쓰고, 나중에 바꿔도 효과가 없습니다. `PII_FMA` 빌드(`-mfma`)는 융합 커널이
  기본입니다(`avx2+fma`, 안 되면 `sse+fma`이며 `NEWMEAN_PII_KERNEL=sse+fma`로도 고름). `PII_NO_FMA` 빌드에는 융합 커널이
  없고, `-DPII_NO_AVX2`는 4폭 커널만 컴파일합니다. AVX2·FMA 명령은 target 속성을 단 8폭 커널 안에만 있으므로, 기본
  x86-64용 빌드는 어느 x86-64 CPU에서나 돕니다.
- MSVC(Windows): `scalar`. 그 밖의 컴파일러와 대상: `vector`나 `scalar`.

## 테스트

```bash
make && make asan && python3 tests/run_tests.py [--only pins,selftest,tokenizer,offsets,predict,js,threads,asan,fuzz] [--bench]
```

Python 표준 라이브러리만 씁니다. 픽스처와 모델 사본은 비공개(검증용 텍스트)이므로 복사하지 않고 제자리에서 읽습니다:
`PII_FIXTURES`(기본 `js/test/fixtures`), `PII_MODELS`(기본 `js/test/models`). 없으면 모든 테스트를 건너뜁니다.
`PII_SIZES=nano,medium`으로 크기를 줄일 수 있습니다. `fuzz`는 이름을 지정할 때만 돕니다(`PII_FUZZ=N`으로 규모 지정).

| 테스트 | 확인 내용 | 목표 |
|---|---|---|
| pins | 모델 파일이 고정된 크기·SHA-256과 일치 | 전부 |
| selftest | `js/test/combine.test.ts`의 `combine` 사례; 인자, 라벨 필터, UTF-16 단위 `extra` 구간, 잘못된 UTF-8, 긴 글; 잘리거나 변조된 모델·토크나이저 파일이 오류로 끝남; 이름 붙인 CPU와 CPUID 경계 사례에서 x86-64 커널 선택 | 전부 |
| tokenizer | `tokenize.jsonl`(3,273행)에서 npm 패키지의 `Tokenizer`(node + `js/dist`), Hugging Face `tokenizers`와 id·오프셋 비교 | npm: 100%; Hugging Face: id 100%, 오프셋은 많아야 3행까지 다를 수 있음(npm 테스트와 같음) |
| offsets | 까다로운 글에서 UTF-8·코드 포인트·UTF-16 오프셋을 Python과 비교: 이모지와 ZWJ 연쇄, 국기, 결합 문자, CJK, RTL과 양방향 제어 문자, 폭 없는 문자, CRLF, NUL, 짝 없는 서로게이트, 잘못된 UTF-8, 빈 글과 공백뿐인 글, 특수 토큰 문자열, 10,000토큰 이상; 구간이 정렬되고 글 안에 있음 | 전부 |
| predict | `js/test/predict.test.ts`의 모든 실행(각 412행)에서 Python 평가기와 구간 비교 | npm 테스트처럼 99% 이상 |
| js | npm 패키지 자체 WebAssembly 엔진(`node`, `js/dist`, `tests/js_detect.mjs`)과 구간 비교; `PII_JS=all`이면 모든 실행 | 100% |
| threads | 4개 스레드가 한 모델 공유(nano, medium; 짧은 글과 여러 윈도 글)해도 단일 스레드 결과와 같음 | 동일 |
| asan | ASan + UBSan에서 selftest, 토크나이저 600행, offsets, nano 60행, 3개 스레드 | 오류 없음 |
| fuzz | `pii_cli fuzz`: 잘리거나 비트가 바뀐 모델 파일 N개, 변조한 토크나이저 파일 N / 2개, 무작위 바이트열 2N개(빌드돼 있으면 ASan + UBSan) | 로드되거나 메시지와 함께 실패; 구간은 입력 안 |

1.7.3 출시 기준 Apple M5 Pro(macOS, Apple clang 21, 기본 빌드) 결과, 2026-12-17:

| 테스트 | 결과 |
|---|---|
| pins | 12/12 파일 (4개 크기 × q4, q4e, tokenizer) |
| selftest | 통과 (기본 빌드, ASan + UBSan) |
| tokenizer | ids 3,273/3,273; offsets는 npm 패키지와 3,273/3,273, Hugging Face와 3,272/3,273 |
| predict large q4e, medium q4e bias −0.5 | 각 412/412 (100%) |
| predict large q4, medium q4e, medium q4, small q4, small q4e | 각 411/412 (99.76%) |
| predict nano q4 | 410/412 (99.51%) |
| predict nano q4e | 409/412 (99.27%) |
| predict nano q4 bias 1 | 408/412 (99.03%) |
| js (predict의 열 가지 실행 모두) | 각 412/412: arm64 기본 빌드(`neon+fma`)를 relaxed-SIMD 빌드와 비교 |
| threads | nano q4, medium q4e, 203개 글 × 4개 스레드: 차이 0; 153개 글 × 8개 스레드: 차이 0 |
| asan | 보고 없음 |
| offsets | 까다로운 글 24개(최대 13,996토큰): UTF-8·코드 포인트·UTF-16 오프셋이 모두 Python과 같음 |
| fuzz (ASan + UBSan) | nano q4와 nano q4e 각각: 변조한 모델 파일 800개와 토크나이저 파일 400개가 모두 로드되거나 메시지와 함께 실패; 무작위 바이트열 1,600개에서 구간과 토큰이 입력 안; 보고 없음. 메모리 누수 없음(`leaks --atExit`, nano q4: 모델 파일 600개, 토크나이저 파일 300개, 바이트열 1,200개 추가) |
| 다른 빌드(1.0.0 출시, 2026-10-31) | GCC 16(NEON, `-DPII_SCALAR`)이 nano q4 412행 모두에서 Apple clang과 바이트 단위로 같은 출력; x86-64(`-target x86_64-apple-macos12`, `-mfma -DPII_FMA` 유무)는 경고 없이 컴파일되나 실행하지 않음 |
| x86-64 커널(1.7.2 출시, 2026-11-25) | 여기서는 컴파일만: Apple clang 21, LLVM 23, GCC 16이 모든 플래그 조합에서 `-Werror`로 통과; AVX2·FMA 명령은 8폭 커널 안에만 있고 `avx2`에는 융합 곱셈-덧셈이 없음. x86-64 GitHub Actions 러너에서는 `python-wheels.yml`의 커널 게이트로 실행: 로짓 다이제스트가 변경 전 코드와 같고, `avx2`가 `sse`보다 약 1.8~2.3배 빠름 |

Python 평가기와 다른 행은 npm 패키지에서도 다릅니다. 그런 행마다 평가기의 구간이 문자소 클러스터(벵골 문자, 텔루구
문자, 또는 힌디어와 마라티어를 적는 문자) 안에서 시작하거나 끝나고, `detect()`는 두 패키지 모두 그 구간을 클러스터 전체로 넓히기 때문입니다.

1.5.0 출시 때 잰 속도, Apple M5 Pro 단일 스레드, 기본 빌드(`neon+fma`, `--bench`; 괄호 안은 융합하지 않는 커널
`make NOFMA=1`; 다른 프로그램이 돌고 있는 상태에서 2회 중 빠른 값):

| 모델 | 짧은 글 (64토큰 이하) | 픽스처 글 | 1,062토큰 글 |
|---|---|---|---|
| medium q4e (기본) | 10.2 ms (14.4 ms) | 38.9 ms (57.7 ms) | 349 ms (523 ms) |

1.5.0 전에는 모든 빌드가 8열 타일의 융합하지 않는 커널을 썼습니다(medium: 14.9 / 59.7 / 550 ms).

## `js/engine/pii.c`와의 관계

`src/engine.c`는 같은 엔진에 기계적인 변경 세 가지만 한 것입니다. wasm SIMD128 인트린식을 `src/simd.h`의 `v_*` 함수로
바꿨고(인트린식 하나에 함수 하나, 레인별 IEEE 연산 동일), 범프 할당자를 `malloc`으로, 전역 모델 상태를 바뀌지 않는
`pii_engine`과 호출별 작업 메모리(`pii_ws`)로 바꿨습니다. 커널, `.piiw` 배치, 4비트 패널 형식, exp/erf 근사, 모든 합의
순서는 그대로이며 `js/engine/pii.c`는 건드리지 않았습니다. 엔진을 고칠 때는 두 파일을 함께 고치고 `js` 테스트로 확인합니다.

npm 패키지가 Hugging Face나 코드 포인트 수와 다르게 하는 곳에서는 토크나이저와 `combine`도 npm을 따릅니다.

- 정규화가 문자소를 바꿀 때(예: `e` + U+0301 → `é`) 새 문자를 모두 문자소 전체에 맞춥니다(`tokenizer.ts`와 같음).
  Hugging Face는 각 문자를 원문 문자 하나에 맞춥니다(`NormalizedString::transform`). 그래서 토큰 오프셋은 3,273행 모두
  npm 패키지와 같고, Hugging Face와는 3,272행이 같습니다(1.7.3 출시 기준. `e\u0301cole`: `[0, 1]`이 아니라 `[0, 2]`). 구간이 글자와,
  정규화가 그 글자에 합친 결합 문자 사이에서 끝나는 일은 없습니다.
- 겹친 모델 구간을 한 영역으로 합칠 때 가장 긴 구간의 라벨을 쓰며, 길이는 `redactor.ts`처럼 UTF-16 단위로 셉니다(이모지는 2).

## 라이선스

Apache-2.0 ([LICENSE](LICENSE), [NOTICE](NOTICE)).
