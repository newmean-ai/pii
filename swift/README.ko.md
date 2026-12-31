[English](README.md) | 한국어

# NewmeanPII (Swift)

텍스트 속 개인정보를 iOS와 macOS **기기 안에서** 찾아 가립니다. npm 패키지 [`@newmean-ai/pii`](../js)와 같은 다국어
모델(`newmean-pii-<size>`, 54개 언어)로 같은 구간을 찾으며, 앱에 함께 컴파일되는 작은 C 코어([`native/core`](../native/core))가
실행합니다. 모델 파일이 기기에 있으면 실행 중 네트워크를 쓰지 않고, 아무것도 밖으로 보내지 않습니다.

## 설치

Swift Package Manager: Xcode에서 File › Add Package Dependencies… › `https://github.com/newmean-ai/pii`, 제품
`NewmeanPII`. 또는 `Package.swift`에:

```swift
.package(url: "https://github.com/newmean-ai/pii", from: "1.7.4"),
// target: .product(name: "NewmeanPII", package: "pii")
```

iOS 15 이상, macOS 12 이상. 의존성이 없고, 앱 코드 크기는 약 395 KB 늘어납니다(macOS의 arm64 릴리스 빌드에서 기호를 뺀 크기, 1.7.3 출시 기준).

## 빠른 시작

```swift
import NewmeanPII

let redactor = try await PIIRedactor(size: .medium)
let (text, spans) = try await redactor.redact("제 메일은 kim@example.com, 전화는 010-1234-5678입니다")
// text: "제 메일은 [EMAIL], 전화는 [PHONE]입니다"
```

## 모델

| 크기 | 파일 | 비고 |
|---|---|---|
| `.nano` | 2.6 MB | 공유 층 하나를 4번 적용, 임베딩 rank 32 |
| `.small` | 7.1 MB | 4층, 임베딩 rank 64 |
| `.medium` (기본) | 11.3 MB | 6층, 임베딩 rank 192 |
| `.large` | 15.5 MB | 6층, 임베딩 축소 없음(가지친 어휘) |

여기에 토크나이저 0.8 MB(모든 크기 공용)가 더해집니다. 기본 가중치 파일은 npm 패키지와 같이 large·medium은 `q4e`,
small·nano는 `q4`입니다. 모든 파일은 쓰기 전에 패키지에 고정된 크기와 SHA-256으로 확인합니다.

**앱에 포함(권장).** Hugging Face(`https://huggingface.co/newmean-ai/pii-<size>/resolve/v1.1.0/`)에서 한 크기의 파일 두 개,
`tokenizer.web.json`과 `onnx/model_<variant>.onnx`를 받아 앱 타깃에 넣고(폴더 참조로 넣으면 `onnx/` 폴더가 유지되고, 파일만
넣어 나란히 놓여도 됩니다) 그 폴더를 넘깁니다.

```swift
let redactor = try await PIIRedactor(size: .medium, modelDirectory: Bundle.main.resourceURL!)
```

**한 번 내려받기.** `modelDirectory`를 주지 않으면 처음 쓸 때 Hugging Face에서
`Caches/newmean-pii/v1.1.0/pii-<size>/`로 내려받고, 불러올 때마다 다시 확인합니다. 시스템이 Caches를 비우면 다시
내려받습니다. 미리 받거나 다른 폴더를 쓰거나 파일을 직접 제공하려면:

```swift
let store = PIIModelStore(directory: appSupportURL.appendingPathComponent("newmean-pii"))
let dir = try await store.download(.medium, from: URL(string: "https://example.com/pii-medium/"))  // 기본: Hugging Face
let redactor = try await PIIRedactor(size: .medium, modelDirectory: dir)
```

모든 개인정보를 찾는 모델은 없습니다. 기술 보고서에 언어·데이터셋별 놓침과 과잉 가림 비율이 있으니, 결과는 보장이 아니라
강력한 1차 처리로 다뤄 주세요. 결과: [저장소 README](https://github.com/newmean-ai/pii#results).

## 라벨

`PERSON`, `EMAIL`, `PHONE`, `ADDRESS`, `ID_NUMBER`, `FINANCIAL`, `ORG`, `USERNAME`, `URL`, `DATE_OF_BIRTH`, `SECRET`, 그리고
간접 식별자인 2단계 라벨 두 개: `PERSON_L2`(직함이 붙은 성, 별명, 이니셜)와 `URL_L2`(공개 프로필·페이지 URL).
2단계를 보이게 두려면 `labels: PIILabel.level1`을 넘깁니다.

## API

```swift
try await PIIRedactor(
  size: PIISize = .medium,          // .nano, .small, .medium, .large
  variant: PIIVariant? = nil,       // .q4 또는 .q4e; 기본 large/medium은 q4e, small/nano는 q4
  sensitivity: Double = 0,          // > 0 더 많이 가림, < 0 덜 가림 (약 -1...1); NaN이나 ±무한대면 오류
  labels: Set<PIILabel> = PIILabel.all,
  regex: Bool = false,              // 몇 가지 패턴(이메일, URL, 카드·계좌, 전화, 주민등록번호)도 가림;
                                    // 기본 false(모델만): 추가로 찾는 것은 거의 없고 과잉 가림이 두 배
  keepEmoji: Bool = false,          // true: 모델이 이모지도 읽음(1.0 동작); 기본: 이모지는 읽지도 가리지도 않음
  wholeWords: Bool = true,          // true: 낱말 중간에서 끝나는 구간을 낱말 전체로 넓힘
  strictShortNames: Bool = false,   // true: 8토큰 이하의 짧은 글은 근거가 더 있어야 이름으로 봄
  allow: [PIIAllowEntry] = [],      // 데이터에서 개인정보가 아닌 값(아래 '목록' 참고); 1.4.0부터
  block: [PIIBlockEntry] = [],      // 데이터에서 개인정보인 값(아래 '목록' 참고); 1.4.0부터
  listsId: String? = nil,           // 목록에 붙이는 이름, info.lists.id에 나옴; 1.4.0부터
  modelDirectory: URL? = nil)       // 모델 파일 폴더; nil이면 Caches로 한 번 내려받음

try await redactor.detect(text)                  // [PIISpan], 정렬, 겹침 없음
try await redactor.redact(text, mode: .tag)      // (text, spans); .tag → [EMAIL], .mask → *****, .mask(with: "•"),
                                                 // .blank → 삭제, .custom { span, original in ... }
try await redactor.detectTable(text)             // 표 모드(아래 '표' 참고)
try await redactor.redactTable(text, mode: .tag) // (text, spans)
redactor.sensitivity = 0.3                       // 모델을 다시 불러오지 않고 임계값 변경; NaN이나 ±무한대를 넣으면
                                                 // 유한한 값으로 바꿀 때까지 탐지 호출이 오류를 던짐
PIIRedactor.applyRedaction(to: text, spans: spans, mode: .tag)
PIIRegex.spans(in: text)                         // 패턴 층만 따로
```

`PIISpan`에는 `range`(찾은 텍스트의 `Range<String.Index>`), `utf16Range`(NSString·NSRange 오프셋, npm 패키지의 `start`·`end`),
`scalarRange`(유니코드 스칼라, Python 오프셋), `label`, `source`(`.model`, `.regex`, `.modelAndRegex`, `.table`, `.block`)가 있습니다.
구간은 문자소 클러스터 단위(UAX #29, C 코어 구현 기준)로 넓혀지므로 이모지, 국기, 결합 문자열은 통째로 가려지거나 통째로 남습니다.
자를 때는 `redact`처럼 `text.unicodeScalars[span.range]`나 `utf16Range`를 쓰세요. `.mask`는 npm 패키지처럼 유니코드 스칼라마다
가림 문자 하나를 씁니다. 기본으로 이모지는 모델이 읽는 텍스트에서 빠지므로 모델이 이모지를 개인정보로 읽지 않습니다(오프셋은 입력 기준 그대로, 구간 안의
이모지는 구간을 나눔). `keepEmoji: true`면 모델이 텍스트를 그대로 읽습니다(1.0 동작).
기본으로(`wholeWords`, 1.3.0부터) 낱말 중간에서 시작하거나 끝나는 구간을 낱말 전체로 넓힙니다("R23" → `[ID_NUMBER]23`이 아니라 `[ID_NUMBER]`). 띄어쓰기 없이 쓰는 문자(중국어, 일본어, 태국어, 크메르어 등)는 구간을 넓히지 않으며, 한글과 숫자·라틴 문자가 만나는 곳에서 낱말이 끝납니다(「010-1234-5678입니다」 → `[PHONE]입니다`), 한글 구간 뒤에 붙은 조사는 그대로 둡니다(「홍길동님께」 → `[PERSON]님께`). 1.7.4부터 PERSON, PERSON_L2, EMAIL, PHONE은 소유격 "'s"(아포스트로피 ' 또는 ’ 뒤에 낱말을 끝내는 s나 S 하나) 앞에서 넓히기를 멈춥니다("Kim's car" → "[PERSON]'s car"). 다른 라벨과 혼자서는 다시 찾기에 너무 짧은 값은 그대로 넓힙니다("McDonald's", "St Mary's", "Al's"). 구간이 끝나는 곳만 바꿀 뿐 무엇을 가릴지는 바꾸지 않습니다. 모델이 이름으로 잘못 읽은 짧은 값(「경기도」 등)은 `[PERSON]기도`가 아니라 `[PERSON]`이 되며, 이런 값을 그대로 두려면 `strictShortNames`를 씁니다. `wholeWords: false`면 1.2와 같은 구간을 받습니다. `strictShortNames: true`면 모델이 8토큰 이하로 읽는 글(설문 응답, 표 칸)은 근거가 더 있어야 사람 이름으로 봅니다. 「경기」, 「남성」, 「네이버」는 그대로 두고 「김민지」, "Maria Lopez"는 여전히 찾습니다. large에서 개인정보 없는 짧은 설문 항목을 가린 비율은 7.9%에서 4.3%로 줄고, 단독 이름을 찾은 비율은 98.9%에서 96.5%로 줄어듭니다. 긴 글은 그대로입니다. `redactor.version`은 모델 버전(1.1.0)이고, `redactor.info`에는 패키지 버전
(`PIIRedactor.packageVersion`), 크기, 종류, 검사한 두 모델 파일(`PIIModelFile`: 경로, 크기, SHA-256), 목록(`PIIListsInfo`,
아래 '목록' 참고)이 더해집니다. 위의 `strictShortNames` 수치는 1.3.0 출시 때 잰 값입니다.

**구간 가장자리**(1.7.4부터): `redact`와 `redactTable`은 vault가 값을 배울 때처럼 구간 가장자리에서 값이 아닌 것을 빼고 가립니다. 공백, 문장 부호(ORG 끝의 "."는 빼지 않음: "Tiffany & Co."), 짝이 구간 안에 없는 괄호나 따옴표, 값 전체를 감싼 한 쌍, 바이트 문자열의 "b'"입니다. "He lives at 12 Main St." → "He lives at [ADDRESS].", "(CLM-IND-98271)" → "([ID_NUMBER])". 돌려주는 구간과 `.custom` 바꾸기가 받는 구간도 이렇게 다듬은 구간입니다. SECRET은 표시된 그대로 가리고(비밀번호는 "!"로 끝날 수 있음), DATE_OF_BIRTH는 타임스탬프의 시각까지 가리며, 한두 글자 값은 문장 부호를 함께 가리고("I met Al." → "I met [PERSON]"), 가장자리가 글자와 그 악센트, CR과 LF를 떼어 놓지 않습니다. 모델이 표시한 구간(낱말 넓힘 뒤)을 그대로 주고받는 것은 `detect`, `detectTable`, `PIIRedactor.applyRedaction(to:spans:mode:)`입니다. `allow`는 "'s" 앞에서 멈춘 구간과 비교합니다. `allow`에 "Kim"이 있으면 "Kim's"는 그대로 둡니다. 모델이 "'s"까지 표시할 때도 있습니다(시험한 문장에서 nano는 가끔, small은 드물게, medium과 large는 한 번도 없음). 그러면 이름과 함께 가려지고 `allow`의 "Kim"으로는 남지 않지만, "Kim's"라는 항목은 남길 수 있습니다.

**스레드.** `PIIRedactor`는 `Sendable`이고 잠글 필요가 없습니다. 여러 작업이 한 인스턴스의 `detect`를 동시에 불러도 됩니다.
async 메서드는 모델을 분리된 작업(detached task)에서 실행하고 호출한 액터에서 돌리지 않으므로, 메인 액터에서 불러도 UI가
멈추지 않습니다. async가 아닌 코드(그리고 Swift가 `main.swift`의 최상위 코드)에서 쓰는 동기 `detect`·`redact` 오버로드는
호출한 스레드를 막습니다. 한 코어 기준 속도는 Apple M5 Pro에서 medium으로 짧은 텍스트 하나에 약 10 ms입니다
(C 코어, 1.5.0 출시 때 측정, 휴대폰은 더 느림).

**Debug 빌드는 느립니다.** Xcode는 Debug 구성에서 패키지의 C 코드를 최적화 없이 컴파일하므로 모델이 여러 배
느려집니다. 속도는 Release 빌드에서 재세요. Release는 코어를 `-Os`로 컴파일하며
`-O3`과 속도가 같습니다.

## 값 되돌리기 (vault)

1.7.2부터. vault는 번호가 붙은 자리표시와 원래 값의 대응표를 이 기기 안에만 둡니다. 그래서 모델 답변에서 원래 값을 되돌릴 수
있습니다. 대응표는 어디로도 보내지 않습니다.

```swift
let vault = PIIVault()   // one per user or conversation
let masked = try await redactor.redact("Call Kim Minsu on 010-1234-5678", vault: vault).text  // "Call [PERSON_1] on [PHONE_1]"
vault.restore("I called [PERSON_1].")                                                        // "I called Kim Minsu."
```

한 vault 안에서 같은 값에는 늘 같은 자리표시가 붙고, vault에 있는 값은 같은 글이든 뒤의 글이든 다시 나오면 모델이 그 자리에서
놓치더라도 다시 가립니다(출처 `vault`). 모델이 찾은 값은 구간이 값 둘레에서 함께 잡은 공백, 문장 부호,
괄호, 따옴표를 빼고 배우며, 생년월일은 ISO 타임스탬프의 시각을 빼고 배웁니다. 입력에 원래 있던 자리표시 같은 글은 "［PERSON_1]"로 바꿔 보내고 되돌리지 않습니다.
restorer는 스트리밍 답변을 되돌리고, `bindings`는 모델 호출 한 번의 값을 스냅숏으로 잡으며, `entries`로 요청 사이에 vault를 이어
씁니다(원래 값이 들어 있음). 글을 가리는 도중에 vault를 비우면 `redact`가 `PIIVaultError.cleared`를 던지고 비워진 vault에는 아무것도 쓰지 않습니다. 여러 스레드가 vault 하나를 함께 써도 됩니다. 각 단계는 잠겨 있고, restorer는 만들어질 때의 값을 끝까지 씁니다. **vault를 여러 사용자가 함께 쓰면 안 됩니다.**

아는 값을 찾는 법은 여섯 패키지가 같습니다(공유 사례: `python/tests/vault_cases.json`).

- 3자 이상입니다. 띄어 쓰지 않는 문자 체계(한자, 가나, 태국 문자, 라오, 크메르, 미얀마, 타이 탐, 발리, 자와) 글자가 하나라도
  있거나 두 글자가 모두 한글 음절이면 2자도 찾습니다. 그보다 짧은 값은 모델이 찾은 것이면 답에서 되돌리되 다른 곳에서 찾지
  않고, 애플리케이션이 넣은 것이면 `hideValue`가 문자열 전체로 만날 때 찾습니다.
- 단어 경계에서 찾습니다. 값 뒤의 모음 기호 같은 결합 기호는 값에 속합니다(`สมัคร`에서 `สม`을 찾지 않음). 한글 값 뒤에는
  조사가 붙어도 되고, 바로 앞의 한글은 경계가 아닙니다. 한글 두 음절인 값 뒤에는 같은 단어 안에 조사, 높임의 「님」·「씨」,
  서술격 조사만 올 수 있습니다(`지원님께`는 이름, `지원금`은 다른 단어). 이름에 붙은 글자(아랍어 접두어, 격어미)는 다른
  단어입니다.
- 이메일 주소, 사용자 이름, 두 단어 이상인 값은 ASCII 대소문자를 가리지 않고, URL의 scheme과 호스트도 그렇습니다. 모든 값은
  대문자로 쓴 것도 찾습니다. 대문자는 유니코드 전체 대문자 변환이고(`Weiß`에 대한 `WEISS`), 터키어·아제르바이잔어(`EMİNE`),
  그리스어(강세와 숨표 없이 `Νίκος`에 대한 `ΝΙΚΟΣ`), 독일어(`Weiß`에 대한 `WEIẞ`)가 쓰는 대문자도 찾습니다. 한 단어인 값을
  다른 대소문자로 쓰면 다른 단어입니다(`Will`과 `will`).
- 찾은 값은 바로 뒤의 결합 부호, 이체자 선택자, 결합자까지 포함하므로 그 구간은 문자소 클러스터 중간에서 끝나지 않습니다.
- 자모를 풀어 쓴 한글(NFD)은 음절로, 전각 ASCII와 U+3000은 ASCII로 읽습니다. 이렇게 찾은 값은 아는 값의 자리표시를 씁니다.
- 숫자 사이의 점은 숫자를 잇습니다. 숫자로 시작하거나 끝나는 값은 점이 그 값을 다른 숫자와 이어 주는 곳에서 찾지 않습니다
  (4524.7의 4524, `Unit 4.12 Main St`의 `12 Main St`도). 지수는 숫자만 잇습니다. 1e+4524에서 4524는 찾지 않지만, `4E+` 뒤의
  주소는 찾습니다.
- 모델이 표시한 값은 가장자리에 붙은, 값이 아닌 공백, 구두점, 괄호, 따옴표를 빼고 배웁니다(`Kim Minsu.`, `"Kim Minsu"`,
  `(Kim Minsu`는 `Kim Minsu`로 배우고, 뺀 글자는 글에 남습니다). 남는 값이 너무 짧아 다시 찾을 수 없으면 공백만 뺍니다.
  짝이 값 안에 있는 괄호는 남기고(`(02) 1234-5678`), 값 앞의 `.`과 ORG 끝의 `.`(`Tiffany & Co.`)도 남기며, SECRET은
  공백만 뺍니다.

그 밖에는 쓰인 그대로 찾습니다. 다르게 쓴 공백, 다른 표기의 숫자, 날짜, 이스케이프, URL 인코딩은 npm·Python 패키지만 읽으며,
두 패키지에는 답변과 허용한 도구 호출을 되돌리는 미들웨어도 있습니다([js/README.ko.md](../js/README.ko.md#아는-값을-다시-찾는-법)).
자리표시는 `[<계열>_<번호>]`(계열 32자까지, 번호 1~12자리)입니다. 번호를 다 쓴 계열은 `[PERSON__1]`로 이어지고, 빈 값에는
자리표시를 붙이지 않습니다. 단어 글자는 시스템의 유니코드 데이터를 씁니다.

## 목록

1.4.0부터 데이터에 대해 이미 아는 것을 알려 줄 수 있습니다.

```swift
let redactor = try await PIIRedactor(
  allow: ["제주", "배민", PIIAllowEntry(text: "경기", label: .person)],  // 문자열 리터럴은 모든 라벨을 허용
  block: [PIIBlockEntry(text: "박지훈", label: .person), PIIBlockEntry(text: "새솔고등학교", label: .org)],
  listsId: "survey-2026-11 v3")
let (text, _) = try await redactor.redact("제주, 박지훈".precomposedStringWithCanonicalMapping)
// text: "제주, [PERSON]" (목록이 없으면 medium 모델은 "[PERSON], [PERSON]")
```

- `block`: 낱말 경계에서 시작하고 끝나는 항목은 모두 그 항목의 라벨로 가립니다(출처 `.block`). 모델이 찾지 못한 곳도,
  `labels`로 끈 라벨도 가립니다. 한글 항목은 조사 앞에서도 맞습니다(「박지훈님께」 → 「[PERSON]님께」). "Kim"은 "Kimberly"나 "Kim-Lee" 안에서 맞지 않습니다(`wholeWords`처럼 아포스트로피와 하이픈이 낱말을 잇습니다). 다만 PERSON, PERSON_L2, EMAIL, PHONE 항목은 소유격 앞에서도 맞아 "Kim's", "Kim’s", "Kim'S", "Kim’S"는 "[PERSON]'s"가 됩니다(1.7.4부터). 띄어쓰기 없이 쓰는 문자는 어디서든 맞습니다. block이 맞은 영역은 block 라벨을 쓰고 allow로 빠지지 않습니다.
- `allow`: 구간 글 전체가 항목과 같으면 가리지 않습니다. `label`이 있으면 그 라벨 계열의 구간만 허용합니다(`.person`은
  `.personL2`, `.url`은 `.urlL2` 포함). 구간 전체를 비교하므로 모델이 구간을 어디서 끝내느냐에 달려 있습니다. 「제주도」
  구간은 "제주"로 허용되지 않으니, 두 형태가 다 나오면 둘 다 넣으세요.
- ASCII 영문자만 대소문자를 무시하고(`KIM` = `kim`) 그 밖은 정규화하지 않습니다(정준 등가인 문자열을 같다고 보는 Swift의
  `==`와 다릅니다). 글과 항목을 NFC로 넘기세요. macOS에서 내보낸 파일이나 PDF에서 복사한 글은 NFD 한글일 수 있고, 그러면
  맞지 않습니다(`text.precomposedStringWithCanonicalMapping`).
- 정확한 형태만 맞습니다. 「박 지훈」과 「박지훈」은 다른 항목입니다. 「김」 같은 한 글자 항목은 김에 조사가 붙은
  낱말(「김은」, 「김도」)도 모두 가립니다.
- 표 모드에서 block 항목은 칸마다 맞추고 열 투표에 참여하지 않습니다. 허용된 구간은 열 투표 전에 빠집니다.
- 목록마다 항목 10,000개까지, 항목마다 유니코드 스칼라 1~64개, 줄바꿈과 앞뒤 공백은 안 됩니다. 잘못된 목록은 모델 파일을
  내려받거나 불러오기 전에 `PIIListError`를 던집니다(`list`: `.allow`, `.block`, `listsId`는 `.meta`; `index`, `listsId`는
  nil; `reason`은 원시값이 `bad_shape`, `too_long`, `bad_text`, `empty`, `edge_space`, `unknown_label`, `too_many`,
  `label_conflict`, `in_both`, `bad_lists_id`인 `PIIListError.Reason`). 오류에는 항목 글이 들어가지 않습니다.
- `info.lists`(`allow`, `block`, `id`)에는 감사 기록용으로 중복을 합친 뒤의 항목 수와 `listsId`가 들어 있습니다. 항목
  글에서 만든 값은 없습니다. 목록은 redactor와 함께(`deinit`에서) 해제됩니다.

## 표

```swift
try await redactor.detectTable(_ text: String, delimiter: PIITableDelimiter = .auto, header: Bool = true,
                               vote: Bool = true, context: PIITableContext = .none) -> [PIISpan]
try await redactor.redactTable(_ text: String, delimiter: PIITableDelimiter = .auto, header: Bool = true,
                               vote: Bool = true, context: PIITableContext = .none,
                               mode: PIIRedactionMode = .tag) -> (text: String, spans: [PIISpan])
```

표 모드는 CSV, TSV, 세미콜론 구분, 마크다운 파이프 표를 한 텍스트로 읽고 모든 구간을 칸 값 안으로 자릅니다. 구분자, 따옴표,
줄바꿈은 가리지 않으므로 결과도 올바른 표입니다. `PIITableDelimiter`는 `.auto`(자동 감지), `.comma`, `.tab`, `.semicolon`,
`.markdown`이고, 따옴표 필드는 RFC 4180을 따릅니다. `vote`가 켜져 있으면, 짧은 값으로 된 열에서 모델이 비어 있지 않은 칸의 80%
이상(4칸 이상; 비어 있지 않은 칸이 5개 미만인 열은 투표하지 않음)을 이름, 이메일, 전화번호, 사용자 이름으로 찾을 때 그 열 전체를
가립니다. 이 구간의 source는 `.table`입니다. 긴 글 열(값의 중앙값이 40자 또는 4단어 초과)은 투표하지 않고, 자리 표시 값(`N/A`,
`-`, `none`, `null`, `없음`)은 건너뛰며, 이메일 열은 `@`, 전화 열은 숫자 6개 이상이 있는 값만 가립니다. `header`가 켜져 있으면
첫 행은 모델이 찾은 개인정보만 가리고 투표에는 넣지 않습니다. `context: .header`(`PIITableContext`; 기본 `.none`)이고 머리 행이
있으면, 비어 있지 않은 값의 80% 이상이 서로 다른 열의 비어 있지 않은 데이터 칸을 "<머리글>: <값>"으로 한 번 더 따로 읽어 그
구간을 더합니다. 이름·연락처·ID 열을 덜 놓치는 대신 개인정보가 없는 칸을 더 가리고, 그런 칸마다 모델을 한 번 더 부릅니다. 표가
아닌 텍스트는 `detect`와 똑같은 구간을 냅니다. `.custom`
치환은 구분자, 따옴표, 줄바꿈을 넣으면 안 됩니다. 동기 오버로드는 `detect`처럼 호출한 스레드를 막습니다.

```swift
let csv = "name,email,plan\nKim Minsu,kim@example.com,Pro\nLee Jiwon,lee@example.com,Free"
let (masked, _) = try await redactor.redactTable(csv)
// "name,email,plan\n[PERSON],[EMAIL],Pro\n[PERSON],[EMAIL],Free"
let (tsvMasked, _) = try await redactor.redactTable(tsv, delimiter: .tab, vote: false, mode: .mask)
```

설문·양식 내보내기에서 표 모드는 이름·성이 나뉜 열의 이름을 많이 놓칩니다. `context: .header`를 쓰면 놓침이 약 4분의 1로
줄고, 개인정보가 없는 칸은 2.3~3.7점 더 가립니다. 재현율이 먼저라면 이 옵션을 쓰세요. 측정값(SDK 1.2):
[저장소 README](https://github.com/newmean-ai/pii/blob/main/README.ko.md#표csv-tsv).

## 개발

```bash
swift build
swift test -c release           # release: -O0에서는 C 코어가 느림
xcodebuild -scheme NewmeanPII -destination 'generic/platform=iOS' build
xcodebuild -scheme NewmeanPII -destination 'generic/platform=iOS Simulator' build
```

저장소 URL을 패키지로 추가할 수 있도록 `Package.swift`는 저장소 루트에 있습니다. C 타깃 `CNewmeanPII`
(`swift/Sources/CNewmeanPII`)는 한 줄짜리 심 파일(`api.c`가 `native/core/src/api.c`를 include하는 식)로 `native/core/src`를
컴파일하고, 모듈 맵으로 `pii.h`만 노출합니다. 모든 코어 파일에 심이 있는지는 테스트가 확인합니다. Swift 소스는
`swift/Sources/NewmeanPII`, 테스트는 `swift/Tests/NewmeanPIITests`에 있습니다.

동등성 테스트는 비공개 픽스처와 모델 사본을 제자리에서 읽고(`PII_FIXTURES`, 기본 `js/test/fixtures`; `PII_MODELS`, 기본
`js/test/models`, Hugging Face 구조의 `pii-<size>` 폴더) 없으면 건너뜁니다. `PII_SIZES=nano,medium`으로 크기를 줄이고,
`PII_DOWNLOAD=1`이면 Hugging Face에서 nano(3.4 MB)를 실제로 내려받는 테스트를 더합니다.

| 테스트 | 확인 내용 |
|---|---|
| 토크나이저 | `tokenize()`의 id·오프셋 vs Hugging Face tokenizers, `tokenize.jsonl`(3,273행; id는 전부, 오프셋은 npm 테스트처럼 많아야 3행까지 다를 수 있음) |
| 예측 | `detect()` 구간 vs Python 평가기, `js/test/predict.test.ts`의 모든 실행(각 412행, 99% 이상) |
| 정규식 | `PIIRegex` vs Python 기준선, `regex.jsonl`(3,273행); JavaScript `\s` 사례 |
| 가림·오프셋 | `js/test/combine.test.ts`의 모드; 이모지, ZWJ 시퀀스, 국기, 결합 문자; 브리지된 NSString |
| 옵션·스레드·파일 | 라벨, 민감도, 정규식 병합; 동시 호출 4 × 48; 손상·누락된 모델 파일 |
| 패키지 | 모든 `native/core/src/*.c`의 심; 기본 커널 빌드(arm64에서 `neon+fma`); 핀 12개가 `js/src/models.ts`와 같음 |

## 라이선스

패키지 코드와 모델 가중치 모두 [Apache-2.0](LICENSE)이며, 제3자 고지는 [NOTICE](NOTICE)에 있습니다. 제품에 쓰신다면 문서나
정보·라이선스 화면에 "Powered by newmean.ai"를 적어 주시면 감사하겠습니다(라이선스 조건이 아닌 요청입니다).
[newmean.ai](https://newmean.ai)가 만들었습니다.
