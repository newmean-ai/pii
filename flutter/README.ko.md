[English](README.md) | 한국어

# newmean_pii

Flutter·Dart 앱에서 텍스트 속 개인정보를 **기기 안에서** 찾아 가립니다. 작은 다국어 토큰 분류 모델(54개 언어)이
`dart:ffi`로 C 엔진에서 돌고, 어디로도 아무것도 보내지 않습니다. 모델·옵션·스팬은 npm 패키지
[`@newmean-ai/pii`](https://www.npmjs.com/package/@newmean-ai/pii)와 같습니다.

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

Android(arm64-v8a, armeabi-v7a, x86_64), iOS(기기·시뮬레이터), macOS, Linux, Windows. Flutter 3.38 또는 Dart 3.10
이상이 필요합니다. 패키지의 빌드 훅이 각 대상의 C 컴파일러(Xcode, Android NDK, clang·gcc, MSVC)로 엔진을 컴파일하므로
미리 빌드한 바이너리도, 플러그인 설정도 없습니다. 웹에서는 npm 패키지를 쓰세요.

## 모델

| size | 파일 | 비고 |
|---|---|---|
| `nano` | 2.6 MB | 공유 레이어 1개를 4번 적용, rank-32 임베딩 |
| `small` | 7.1 MB | 4 레이어, rank-64 임베딩 |
| `medium` (기본) | 11.3 MB | 6 레이어, rank-192 임베딩 |
| `large` | 15.5 MB | 6 레이어, 전체(어휘 축소) 임베딩 |

여기에 모든 크기가 함께 쓰는 0.8 MB 토크나이저가 더해집니다. 어디서 읽든 모든 파일은 쓰기 전에 패키지에 고정된 크기와
SHA-256으로 검사합니다.

- **한 번 내려받기**(기본): Hugging Face(`newmean-ai/pii-<size>`, 태그 `v1.1.0`)에서 `cacheDir`로 받습니다. 기본 위치는
  iOS·macOS `~/Library/Caches/newmean-pii`, Linux `~/.cache/newmean-pii`, Windows `%LOCALAPPDATA%\newmean-pii`,
  Android는 앱의 임시 디렉터리입니다. 다른 곳에 두려면 `cacheDir`(예: `path_provider`의
  `getApplicationSupportDirectory()`)를 넘기세요. `modelUrl`은 직접 호스팅하는 모델 폴더를 가리킵니다. Android 앱은
  내려받기에 `INTERNET` 권한이 필요합니다.
- **앱에 포함**: Flutter 에셋으로 넣고 `readFile`로 읽습니다.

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

- **로컬 폴더**(Hugging Face와 같은 구조, `modelDir`) 또는 이미 가진 바이트(`NewmeanPii.fromBytes`).

어떤 모델도 개인정보를 빠짐없이 찾지는 못합니다. 언어·데이터셋별 놓침·과잉 마스킹 비율은 기술 보고서에 있습니다.
결과는 강력한 1차 처리로 쓰고, 보장으로 여기지 마세요.

## 레이블

`PERSON`, `EMAIL`, `PHONE`, `ADDRESS`, `ID_NUMBER`, `FINANCIAL`, `ORG`, `USERNAME`, `URL`, `DATE_OF_BIRTH`, `SECRET`, 그리고
간접 식별자를 위한 2단계 레이블 두 개: `PERSON_L2`(직함을 붙인 성, 별명, 이니셜)와 `URL_L2`(공개 프로필·페이지 URL).
2단계를 가리지 않으려면 `labels: level1Labels`를 넘기세요. `labels`에 레이블이 아닌 이름이 있으면 npm 패키지처럼
무시합니다(Python·Kotlin 패키지는 오류를 냅니다).

## API

```dart
NewmeanPii.create({
  String size = 'medium',      // nano, small, medium, large
  String? variant,             // 'q4' 또는 'q4e'; 기본 large/medium은 q4e, small/nano는 q4
  double sensitivity = 0,      // > 0이면 더 가리고, < 0이면 덜 가림 (대략 −1..1); NaN·±무한대는 오류
  Iterable<String>? labels,    // 가릴 레이블; 기본 전체 (piiLabels)
  bool regex = false,          // 몇 가지 패턴(이메일, URL, 카드·계좌, 전화, 주민등록번호)도 가림;
                               // 기본 false(모델만): 더 찾는 것은 거의 없고 과잉 마스킹은 두 배
  bool keepEmoji = false,      // true: 모델이 이모지도 읽음(1.0 동작); 기본: 이모지는 읽지도 가리지도 않음
  bool wholeWords = true,      // true: 낱말 중간에서 끝나는 구간을 낱말 전체로 넓힘
  bool strictShortNames = false, // true: 8토큰 이하의 짧은 글은 근거가 더 있어야 이름으로 봄
  Iterable<PiiAllowEntry>? allow,  // 데이터에서 개인정보가 아닌 값(아래 '목록' 참고); 1.4.0부터
  Iterable<PiiBlockEntry>? block,  // 데이터에서 개인정보인 값(아래 '목록' 참고); 1.4.0부터
  String? listsId,             // 목록에 붙이는 이름, info.lists.id에 나옴; 1.4.0부터
  String? modelDir,            // 로컬 폴더: tokenizer.web.json, onnx/model_<variant>.onnx
  Future<Uint8List> Function(String path)? readFile,  // 예: Flutter 에셋
  Uri? modelUrl,               // 직접 호스팅하는 모델 폴더("/"로 끝남); 기본 Hugging Face
  String? cacheDir,            // 내려받은 파일을 둘 곳
  bool cache = true,           // 내려받은 파일 보관
  bool verify = true,          // 모든 파일의 크기와 SHA-256 검사
  void Function(PiiProgress)? onProgress,
}) → Future<NewmeanPii>
NewmeanPii.fromBytes(onnx: ..., tokenizer: ..., size: ..., variant: ..., allow: ..., block: ..., listsId: ...) → Future<NewmeanPii>

pii.detect(text)              // → Future<List<PiiSpan>> {start, end, label, source}, 정렬·겹침 없음
pii.redact(text, mode: RedactMode.tag)  // tag → [EMAIL], mask → *****, blank → 삭제; 또는 replace: (span, original) => ...
                                        // → Future<PiiRedaction> {text, spans}
pii.detectSync(text), pii.redactSync(text)  // 같은 일을 호출한 isolate에서
pii.detectTable(text), pii.redactTable(text) // 표 모드(아래 '표' 참고); detectTableSync, redactTableSync
pii.sensitivity = 0.3          // 또는 setSensitivity(0.3); 다시 로드하지 않음
pii.info                       // packageVersion, modelVersion, size, variant, 모델·토크나이저 고정값, build, 목록
pii.dispose()

regexSpans(text), applyRedaction(text, spans, mode: ...)  // 패턴 레이어와 마스킹 방식만 따로
modelFile(size, file)          // 'q4', 'q4e', 'tokenizer'의 공개 경로·크기·SHA-256
```

- **오프셋**은 UTF-16 코드 유닛, 곧 Dart `String`의 인덱스입니다: `text.substring(span.start, span.end)`. 구간은 문자소
  클러스터 단위로 넓혀지므로 이모지, 국기, 결합 문자열은 통째로 가려지거나 통째로 남습니다. `source`는 `"model"`, `"regex"`,
  `"model+regex"`, `"table"`, `"block"` 중 하나입니다. `mask`는 코드 포인트마다 마스크 문자 하나를 씁니다.
- **이모지**: 기본으로 이모지는 모델이 읽는 텍스트에서 빠지므로 모델이 이모지를 개인정보로 읽지 않습니다. 오프셋은 그대로 입력 기준이고, 구간 안의
  이모지는 구간을 둘로 나눕니다. `keepEmoji: true`면 모델이 텍스트를 그대로 읽습니다(1.0 동작).
- **낱말 단위**: 기본으로(1.3.0부터) 낱말 중간에서 시작하거나 끝나는 구간을 낱말 전체로 넓힙니다("R23" → `[ID_NUMBER]23`이 아니라 `[ID_NUMBER]`). 띄어쓰기 없이 쓰는 문자(중국어, 일본어, 태국어, 크메르어 등)는 구간을 넓히지 않으며, 한글과 숫자·라틴 문자가 만나는 곳에서 낱말이 끝납니다(「010-1234-5678입니다」 → `[PHONE]입니다`), 한글 구간 뒤에 붙은 조사는 그대로 둡니다(「홍길동님께」 → `[PERSON]님께`). 1.7.4부터 PERSON, PERSON_L2, EMAIL, PHONE은 소유격 "'s"(아포스트로피 ' 또는 ’ 뒤에 낱말을 끝내는 s나 S 하나) 앞에서 넓히기를 멈춥니다("Kim's car" → "[PERSON]'s car"). 다른 라벨과 혼자서는 다시 찾기에 너무 짧은 값은 그대로 넓힙니다("McDonald's", "St Mary's", "Al's"). 구간이 끝나는 곳만 바꿀 뿐 무엇을 가릴지는 바꾸지 않습니다. 모델이 이름으로 잘못 읽은 짧은 값(「경기도」 등)은 `[PERSON]기도`가 아니라 `[PERSON]`이 되며, 이런 값을 그대로 두려면 `strictShortNames`를 씁니다. `wholeWords: false`면 1.2와 같은 구간을 받습니다.

- **구간 가장자리**(1.7.4부터): `redact`와 `redactTable`은 vault가 값을 배울 때처럼 구간 가장자리에서 값이 아닌 것을 빼고 가립니다. 공백, 문장 부호(ORG 끝의 "."는 빼지 않음: "Tiffany & Co."), 짝이 구간 안에 없는 괄호나 따옴표, 값 전체를 감싼 한 쌍, 바이트 문자열의 "b'"입니다. "He lives at 12 Main St." → "He lives at [ADDRESS].", "(CLM-IND-98271)" → "([ID_NUMBER])". 돌려주는 구간과 `replace`가 받는 구간도 이렇게 다듬은 구간입니다. SECRET은 표시된 그대로 가리고(비밀번호는 "!"로 끝날 수 있음), DATE_OF_BIRTH는 타임스탬프의 시각까지 가리며, 한두 글자 값은 문장 부호를 함께 가리고("I met Al." → "I met [PERSON]"), 가장자리가 글자와 그 악센트, CR과 LF를 떼어 놓지 않습니다. 모델이 표시한 구간(낱말 넓힘 뒤)을 그대로 주고받는 것은 `detect`, `detectTable`, `applyRedaction`입니다. `allow`는 "'s" 앞에서 멈춘 구간과 비교합니다. `allow`에 "Kim"이 있으면 "Kim's"는 그대로 둡니다. 모델이 "'s"까지 표시할 때도 있습니다(시험한 문장에서 nano는 가끔, small은 드물게, medium과 large는 한 번도 없음). 그러면 이름과 함께 가려지고 `allow`의 "Kim"으로는 남지 않지만, "Kim's"라는 항목은 남길 수 있습니다.
- **짧은 값**: `strictShortNames: true`면 모델이 8토큰 이하로 읽는 글(설문 응답, 표 칸)은 근거가 더 있어야 사람 이름으로 봅니다. 「경기」, 「남성」, 「네이버」는 그대로 두고 「김민지」, "Maria Lopez"는 여전히 찾습니다. large에서 개인정보 없는 짧은 설문 항목을 가린 비율은 7.9%에서 4.3%로 줄고, 단독 이름을 찾은 비율은 98.9%에서 96.5%로 줄어듭니다. 긴 글은 그대로입니다.
  이 수치는 1.3.0 출시 때 잰 값입니다.
- **버전**: `pii.version`은 모델 버전(1.1.0)이고 패키지 버전은 `pii.info.packageVersion`(= `nativeVersion`)입니다.
- **Isolate**: `detect`와 `redact`는 모델을 백그라운드 isolate(`Isolate.run`)에서 돌리므로 UI가 멈추지 않습니다. 호출당
  추가 비용은 작습니다. 로드한 모델 하나를 모든 호출이 함께 쓰고, 호출이 겹쳐도 됩니다. `detect`를 여러 번
  동시에 부르면 여러 코어에서 병렬로 돕니다. 직접 만든 백그라운드 isolate 안에서는 `detectSync`로 한 단계를 줄일 수
  있습니다.
- **메모리**: 로드한 모델은 대략 파일 크기에 토크나이저를 더한 만큼 차지합니다. `dispose()`는 실행 중인 호출이 끝난 뒤
  모델과 목록을 해제합니다(부르지 않으면 객체가 가비지 컬렉션될 때 해제).

## 값 되돌리기 (vault)

1.7.2부터. vault는 번호가 붙은 자리표시와 원래 값의 대응표를 이 기기 안에만 둡니다. 그래서 모델 답변에서 원래 값을 되돌릴 수
있습니다. 대응표는 어디로도 보내지 않습니다.

```dart
final vault = PiiVault();   // one per user or conversation
final masked = (await pii.redactVault('Call Kim Minsu on 010-1234-5678', vault)).text;  // 'Call [PERSON_1] on [PHONE_1]'
vault.restore('I called [PERSON_1].');                                                 // 'I called Kim Minsu.'
```

한 vault 안에서 같은 값에는 늘 같은 자리표시가 붙고, vault에 있는 값은 같은 글이든 뒤의 글이든 다시 나오면 모델이 그 자리에서
놓치더라도 다시 가립니다(출처 `vault`). 모델이 찾은 값은 구간이 값 둘레에서 함께 잡은 공백, 문장 부호,
괄호, 따옴표를 빼고 배우며, 생년월일은 ISO 타임스탬프의 시각을 빼고 배웁니다. 입력에 원래 있던 자리표시 같은 글은 "［PERSON_1]"로 바꿔 보내고 되돌리지 않습니다.
restorer는 스트리밍 답변을 되돌리고, `bindings`는 모델 호출 한 번의 값을 스냅숏으로 잡으며, `entries`로 요청 사이에 vault를 이어
씁니다(원래 값이 들어 있음). 글을 가리는 도중에 vault를 비우면 `redactVault`가 `StateError`를 던지고 비워진 vault에는 아무것도 쓰지 않습니다. **vault를 여러 사용자가 함께 쓰면 안 됩니다.**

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
자리표시를 붙이지 않습니다. 단어 글자는 Dart 런타임의 유니코드 데이터를 씁니다.

## 목록

1.4.0부터 데이터에 대해 이미 아는 것을 알려 줄 수 있습니다(`create`와 `fromBytes` 모두).

```dart
final pii = await NewmeanPii.create(
  allow: [PiiAllowEntry('제주'), PiiAllowEntry('배민'), PiiAllowEntry('경기', label: 'PERSON')],  // 레이블이 없으면 모든 레이블
  block: [PiiBlockEntry('박지훈', 'PERSON'), PiiBlockEntry('새솔고등학교', 'ORG')],
  listsId: 'survey-2026-11 v3',
);
final r = await pii.redact('제주, 박지훈');  // NFC 텍스트
// r.text: "제주, [PERSON]" (목록이 없으면 medium 모델은 "[PERSON], [PERSON]")
```

- `block`: 낱말 경계에서 시작하고 끝나는 항목은 모두 그 항목의 레이블로 가립니다(출처 `"block"`). 모델이 찾지 못한 곳도,
  `labels`로 끈 레이블도 가립니다. 한글 항목은 조사 앞에서도 맞습니다(「박지훈님께」 → 「[PERSON]님께」). "Kim"은 "Kimberly"나 "Kim-Lee" 안에서 맞지 않습니다(`wholeWords`처럼 아포스트로피와 하이픈이 낱말을 잇습니다). 다만 PERSON, PERSON_L2, EMAIL, PHONE 항목은 소유격 앞에서도 맞아 "Kim's", "Kim’s", "Kim'S", "Kim’S"는 "[PERSON]'s"가 됩니다(1.7.4부터). 띄어쓰기 없이 쓰는 문자는 어디서든 맞습니다. block이 맞은 영역은 block 레이블을 쓰고 allow로 빠지지 않습니다.
- `allow`: 구간 글 전체가 항목과 같으면 가리지 않습니다. `label`이 있으면 그 레이블 계열의 구간만 허용합니다(PERSON은
  PERSON_L2, URL은 URL_L2 포함). 구간 전체를 비교하므로 모델이 구간을 어디서 끝내느냐에 달려 있습니다. 「제주도」 구간은
  "제주"로 허용되지 않으니, 두 형태가 다 나오면 둘 다 넣으세요.
- ASCII 영문자만 대소문자를 무시하고(`KIM` = `kim`) 그 밖은 정규화하지 않습니다. 글과 항목을 NFC로 넘기세요. macOS에서
  내보낸 파일이나 PDF에서 복사한 글은 NFD 한글일 수 있고, 그러면 맞지 않습니다. Dart에는 정규화 기능이 내장되어 있지 않으니
  `unorm_dart` 같은 패키지로 미리 NFC로 정규화해서 넘기세요.
- 정확한 형태만 맞습니다. 「박 지훈」과 「박지훈」은 다른 항목입니다. 「김」 같은 한 글자 항목은 김에 조사가 붙은
  낱말(「김은」, 「김도」)도 모두 가립니다.
- 표 모드에서 block 항목은 칸마다 맞추고 열 투표에 참여하지 않습니다. 허용된 구간은 열 투표 전에 빠집니다.
- 목록마다 항목 10,000개까지, 항목마다 1~64글자, 줄바꿈과 앞뒤 공백은 안 됩니다. 잘못된 목록은 모델 파일을 읽기 전에
  `PiiListException`을 던집니다(`list`: "allow", "block", `listsId`는 "meta"; `index`, `listsId`는 null; `reason`:
  `bad_shape`, `too_long`, `bad_text`, `empty`, `edge_space`, `unknown_label`, `too_many`, `label_conflict`, `in_both`,
  `bad_lists_id`). 예외에는 항목 글이 들어가지 않습니다.
- `info.lists`(`PiiListsInfo`: `allow`, `block`, `id`)에는 감사 기록용으로 중복을 합친 뒤의 항목 수와 `listsId`가 들어
  있습니다. 항목 글에서 만든 값은 없습니다.

## 표

```dart
pii.detectTable(String text, {String delimiter = 'auto', bool header = true, bool vote = true,
    String context = 'none'})
    → Future<List<PiiSpan>>
pii.redactTable(String text, {String delimiter = 'auto', bool header = true, bool vote = true, String context = 'none',
    RedactMode mode = RedactMode.tag, String maskChar = '*', String Function(PiiSpan span, String original)? replace})
    → Future<PiiRedaction>
pii.detectTableSync(...), pii.redactTableSync(...)  // 같은 일을 호출한 isolate에서
```

표 모드는 CSV, TSV, 세미콜론 구분, 마크다운 파이프 표를 한 텍스트로 읽고 모든 구간을 칸 값 안으로 자릅니다. 구분자, 따옴표,
줄바꿈은 가리지 않으므로 결과도 올바른 표입니다. `delimiter`는 `'auto'`(자동 감지), `','`, `'\t'`, `';'`, `'markdown'`이고(그 밖의
값은 `ArgumentError`), 따옴표 필드는 RFC 4180을 따릅니다. `vote`가 켜져 있으면, 짧은 값으로 된 열에서 모델이 비어 있지 않은 칸의
80% 이상(4칸 이상; 비어 있지 않은 칸이 5개 미만인 열은 투표하지 않음)을 이름, 이메일, 전화번호, 사용자 이름으로 찾을 때 그 열
전체를 가립니다. 이 구간의 source는 `"table"`입니다. 긴 글 열(값의 중앙값이 40자 또는 4단어 초과)은 투표하지 않고, 자리 표시
값(`N/A`, `-`, `none`, `null`, `없음`)은 건너뛰며, 이메일 열은 `@`, 전화 열은 숫자 6개 이상이 있는 값만 가립니다. `header`가
켜져 있으면 첫 행은 모델이 찾은 개인정보만 가리고 투표에는 넣지 않습니다. `context: 'header'`(기본 `'none'`; 그 밖의 값은
`ArgumentError`)이고 머리 행이 있으면, 비어 있지 않은 값의 80% 이상이 서로 다른 열의 비어 있지 않은 데이터 칸을
"<머리글>: <값>"으로 한 번 더 따로 읽어 그 구간을 더합니다. 이름·연락처·ID 열을 덜 놓치는 대신 개인정보가 없는 칸을 더 가리고,
그런 칸마다 모델을 한 번 더 부릅니다. 표가 아닌 텍스트는 `detect`와 똑같은 구간을 냅니다.
직접 만든 `replace`는 구분자, 따옴표, 줄바꿈을 넣으면 안 됩니다.

```dart
const csv = 'name,email,plan\nKim Minsu,kim@example.com,Pro\nLee Jiwon,lee@example.com,Free';
final r = await pii.redactTable(csv);
// r.text: "name,email,plan\n[PERSON],[EMAIL],Pro\n[PERSON],[EMAIL],Free"
await pii.redactTable(tsv, delimiter: '\t', vote: false, mode: RedactMode.mask);
```

설문·양식 내보내기에서 표 모드는 이름·성이 나뉜 열의 이름을 많이 놓칩니다. `context: 'header'`를 쓰면 놓침이 약 4분의 1로
줄고, 개인정보가 없는 칸은 2.3~3.7점 더 가립니다. 재현율이 먼저라면 이 옵션을 쓰세요. 측정값(SDK 1.2):
[저장소 README](https://github.com/newmean-ai/pii/blob/main/README.ko.md#표csv-tsv).

## 결과

이 패키지를 거친 스팬은 같은 모델 파일에서 Python 평가기와 같습니다(실행마다 검증 텍스트 412개, npm 패키지의 일치
테스트. 1.7.3 출시 기준 macOS에서 잰 값): large q4e와 sensitivity 0.5의 medium q4e는 412/412, large q4·medium(q4, q4e)·small(q4,
q4e)은 411/412, nano q4는 410/412, nano q4e는 409/412, sensitivity −1의 nano q4는 408/412. 다른 행에서는 평가기의 스팬이 문자소 클러스터(벵골 문자, 텔루구 문자,
또는 힌디어와 마라티어를 적는 문자) 중간에서 시작하거나 끝나고, `detect`는 npm 패키지처럼 스팬을 클러스터 전체로 넓힙니다. 이모지, 국기, 결합 문자, CRLF, NUL, 짝 없는 서로게이트를 섞은 합성 텍스트(nano·medium, `regex` 켜고
끈 경우)에서도 1.0.0 출시 때 스팬, source, 세 가지 가림 모드 결과가 모두 npm 패키지와 같았습니다.

휴대폰은 노트북보다 느립니다. 웹 패키지의 휴대폰 측정은 기술 보고서를 보세요.

54개 언어 정확도와 다른 탐지기 비교: [저장소 README](https://github.com/newmean-ai/pii#results)와 기술 보고서, 주간
점수는 [리더보드](https://huggingface.co/spaces/newmean-ai/pii-leaderboard).

## 동작 방식

이 패키지는 저장소의 `native/core`를 컴파일합니다. Python·Android·iOS·Flutter 패키지가 함께 쓰는 C 라이브러리
하나입니다. 공개된 ONNX 파일을 직접 읽고(ONNX Runtime 없음), npm 패키지와 똑같이 토큰화하며(토큰 id와 오프셋이 같음), 로짓은 npm
패키지의 WebAssembly 엔진과 비트 단위로 같습니다. 패턴 레이어(`regexSpans`, npm 패키지 `regex.ts`의 포팅)와 마스킹
방식은 Dart로 되어 있고, 패턴 스팬은 npm 패키지의 `combine`과 같은 규칙으로 C 코어에서 모델 스팬과 합쳐집니다. arm64에서는
행렬 커널이 곱셈과 덧셈을 합칩니다(fuse; 1.5.0부터, 약 1.5배 빠르고 npm 패키지의 relaxed-SIMD 빌드와 같음). 그 밖의 빌드는
합치지 않으므로 그런 CPU끼리는 결과가 같고, 같은 이유로 32비트 ARM은 엔진의 스칼라 경로를 씁니다.

## 개발

```bash
cd flutter
dart pub get
dart analyze
dart test                       # 호스트용 C 코어를 빌드한 뒤 테스트 실행
cd example && flutter build apk --debug && flutter build ios --simulator --no-codesign
```

| 테스트 | 확인 내용 |
|---|---|
| `predict_test.dart` | Dart API를 거친 스팬 vs Python 평가기, npm 일치 테스트의 모든 실행(행의 99% 이상) |
| `regex_test.dart` | `regex.jsonl`(3,273행)에서 `regexSpans` vs Python 기준; 이모지 오프셋; 유니코드 숫자와 경계 |
| `api_test.dart` | 이모지, BMP 밖 문자, 결합 문자, RTL, NUL, 짝 없는 서로게이트 주변의 UTF-16 오프셋; 마스킹 방식; 레이블; sensitivity; regex 병합; 동시·동기 호출; 긴 텍스트; 고정값; dispose |
| `loader_test.dart` | 로컬 서버에서 내려받기, SHA-256 거부, 캐시 재사용과 복구; `PII_DOWNLOAD=1`이면 Hugging Face에서 nano를 내려받음 |
| `redaction_test.dart` | npm 패키지의 `applyRedaction` 사례 |

픽스처와 모델 사본은 비공개(검증 텍스트)이며 복사하지 않고 제자리에서 읽습니다: `PII_FIXTURES`(기본
`../js/test/fixtures`), `PII_MODELS`(기본 `../js/test/models`, 폴더 `pii-<size>/`). 이것이 필요한 테스트는 없으면
건너뜁니다. `PII_SIZES=nano,medium`은 일치 테스트 크기를 제한하고, `PII_CONCURRENCY`(기본 4)는 동시에 돌리는 호출 수를
정합니다.

**배포.** 빌드 훅은 `../native/core`가 있으면(저장소) 그것을, 없으면(pub.dev에서 받은 패키지) `third_party/native_core`를
컴파일합니다. `dart pub publish` 전에 `dart run tool/vendor_core.dart`로 이 사본을 만듭니다(git은 무시하고 `.pubignore`로
배포에는 포함). `--clean`으로 지웁니다. 릴리스는 `flutter-v<version>` 태그로
`.github/workflows/flutter-publish.yml`이 올립니다(pub.dev 자동 배포, 관리자 승인 후).

## 라이선스

[Apache-2.0](LICENSE)(패키지 코드와 모델 가중치), 제3자 고지는 [NOTICE](NOTICE). 제품에 쓰신다면 문서나 정보·라이선스 화면에 "Powered by newmean.ai"를 표시해 주시면 감사하겠습니다(라이선스 조건이 아닌 요청입니다). [newmean.ai](https://newmean.ai)
