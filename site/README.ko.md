[English](README.md) | 한국어

# pii.newmean.ai

정적 자산(`public/`)과 D1 데이터베이스(`pii-site`)를 쓰는 Cloudflare Worker입니다.

- `/`: 데모(`js/playground`). `public/demo/`를 `<base href="/demo/">`와 함께 제공해 상대 경로가 그대로 풀립니다. 데모는
  기본 모델 파일 네 개를 `public/demo/models/`(페이지와 같은 CDN)에서 받고, 실패하면 Hugging Face에서 받습니다.
  `/demo/`(데모의 옛 주소)는 `/`로 영구 이동(301)하고, `/demo/` 아래 파일은 그대로 제공합니다.
- 공개 트리에 넣지 않는 배포 파일: Bing 웹마스터 도구 소유 확인 파일과 pii.newmean.ai의 IndexNow 키 파일은 둘 다
  루트에서 제공합니다(키는 공개가 전제입니다: 검색엔진이 사이트에서 키를 읽어 제출이 이 사이트에서 왔는지 확인합니다).
  정적 자산의 헤더 규칙은 정적 자산이 내보내는 HTML 쪽, `.txt`, `.xml`의 `Content-Type`에 `charset=utf-8`을 붙입니다.
  이 규칙은 Worker가 만드는 응답에는 닿지 않아서 `/`는 `src/worker.ts`가 붙입니다.
- `/robots.txt`, `/sitemap.xml`, `/llms.txt`(`public/`): 검색엔진과 AI 크롤러를 가리지 않고 `/api/` 말고는 모두 읽을 수
  있습니다. sitemap에는 `/`, `/results/`와 방법 글이 있고(`/mobile-bench/`는 `noindex`), 저마다 `<lastmod>`에
  내용이 마지막으로 바뀐 날을 적습니다(`/`는 데모가 쓰는 출시 버전의 날). `llms.txt`와 데모 끝 부분의 영어 소개 단락과 질문
  (`js/playground/index.html`, 자바스크립트 없이 읽히도록 HTML에 있음)에는 npm·PyPI에 나간 릴리스의 사실만 README에서 가져와
  적고, 별·다운로드 수는 넣지 않습니다. 릴리스마다 README와 맞춰 보고, 그 릴리스가 새로 공개하는 것을 보탭니다.
- `/mobile-bench/?k=<공유 코드>`: 휴대폰 벤치마크(`js/experiments/phone-bench`). `/mobile-bench/models/` 아래 모델 파일과
  결과 API `/api/bench`에는 공유 코드(Worker 시크릿 `BENCH_KEY`)가 필요합니다. 끝난 실행은 D1 테이블 `bench_runs`
  (`schema.sql`)에 저장되며, 저장하는 값은 브라우저가 알려 주는 기기 정보와 측정값뿐이고 IP 주소나 다른 요청 메타데이터는
  저장하지 않습니다. 결과는 기기 모델별로만 공개하며(페이지에 적혀 있음), 실행 한 건씩은 공개하지 않습니다.
- `/results/`: 배포한 v1.1 모델의 놓침 %와 과잉 가림 %를 크기마다 언어별, 라벨별로 보여 주는 정적 페이지(`public/results/`).
  빌드 단계가 없고 `data.json` 말고는 요청하지 않으며, 페이지가 보내는 것은 없습니다. 데모와 같은 언어로 나오고,
  고른 언어는 데모와 같은 브라우저 키(`pii-demo-lang`)에 둡니다. `data.json`은 `training/scripts/results_by_language.py --json`이 쓰고, 같은 스크립트가
  `docs/results/models-v1.1-by-language-label.md`의 표도 찍으므로 둘을 함께 다시 만듭니다.
- `/guides/<이름>/`: 질문 하나에 쪽 하나(`public/guides/`: 영어 정적 HTML, 스크립트도 요청도 없음). 쪽마다 canonical 주소와
  `TechArticle` JSON-LD가 있고, `sitemap.xml`과 `llms.txt`에 올립니다. 코드는 패키지의 실제 API이며 쪽을 넣기 전에 돌려
  보았고, 문장은 패키지 README보다 더 말하지 않습니다. `/guides/mask-pii-openai-nodejs/`: Node.js·TypeScript에서 OpenAI를
  부르기 전에 프롬프트를 가리고 답을 되돌리기.
- `/api/demo`: 데모의 속도 숫자. pii.newmean.ai에서 데모는 페이지를 숨기거나 닫을 때 실행·모델 로딩마다 모델 크기, 엔진,
  시간(실행에는 토큰 수도)과 대략적인 기기 종류(OS, 브라우저, 폰 여부, CPU 코어, 메모리), 화면 언어, SDK 버전, 샘플 글인지 여부,
  모델을 받은 곳(`site` 또는 `hf`), 누른 링크·버튼의 고정 이름(`index.html`의 `data-t`, 예: `star-top`, `install:js`),
  그리고 페이지를 열 때마다 새로 만드는 무작위 번호(브라우저에 저장하지 않아 새로 고치면 바뀜, 한 방문의 기록을 묶는 용도)를
  보냅니다. 입력한 글이나 찾은 결과는 보내지 않으며, 데모 제목 아래 문구가 방문에 대해 기록하는 항목을 알리고 이 목록으로 링크합니다. `?team=1`로 한 번 연 브라우저는 숫자에 팀 표시가 붙어
  (`?team=0`으로 해제) 집계에서 뺄 수 있습니다. Worker는 사건마다 Workers Analytics Engine 데이터셋
  `pii_demo_runs`(바인딩 `DEMO`)에 Cloudflare가 알려 주는 나라와 함께 한 줄씩 쓰고, IP 주소는 저장하지 않습니다. 읽기는
  Analytics Engine SQL API(Account Analytics: Read 권한 API 토큰)로 합니다. 숫자는 데모 제목 아래 문구대로 통계(모델 크기·기기
  종류별 중앙값)로만 공개하고, 나라·세션·실행 한 건씩은 공개하지 않습니다.

## 준비(한 번)

```bash
wrangler d1 create pii-site                                    # 출력된 database_id를 wrangler.jsonc에 넣기
wrangler d1 execute pii-site --remote --file schema.sql        # bench_runs 생성
wrangler secret put BENCH_KEY                                  # 휴대폰 벤치마크 공유 코드
```

`wrangler.jsonc`는 사용자 지정 도메인 `pii.newmean.ai`에 연결됩니다. 직접 배포할 때는 `routes`를 바꾸거나 지우세요.

## 빌드와 배포

먼저 `js/`에서 `npm install`을 실행합니다. 두 빌드 스크립트 모두 그곳의 esbuild와 onnxruntime-web을 씁니다.

```bash
node ../js/playground/build.mjs public/demo                                         # 데모 페이지, 번들, ORT wasm, 모델 파일(Hugging Face에서 받아 SHA-256 확인)
node ../js/experiments/phone-bench/build.mjs public/mobile-bench <모델 폴더>        # 벤치 페이지, 번들, ORT wasm, 모델 파일
wrangler deploy
```

`<모델 폴더>`에는 Hugging Face 모델 저장소 네 개(`pii-nano/`, `pii-small/`, `pii-medium/`, `pii-large/`)의 로컬 사본을
둡니다. `public/demo/`와 `public/mobile-bench/`는 빌드 결과물이라 git에 넣지 않습니다.

**새 쪽을 검색엔진에 알리기(IndexNow).** 쪽을 더하거나 고친 배포 뒤, 키 파일이 200과 키를 돌려주는지 확인하고 새로 생기거나
바뀐 주소만 제출합니다(바뀌지 않은 주소를 다시 내면 스팸으로 볼 수 있음). 200이나 202면 접수된 것이고, Bing·Yandex 등
IndexNow를 쓰는 검색엔진이 함께 받습니다.

```bash
curl -s https://pii.newmean.ai/46183b9c898c89e9d7c8901bbc5ea5e6.txt     # 키가 나와야 함
curl -s -X POST https://api.indexnow.org/indexnow -H "Content-Type: application/json; charset=utf-8" -d '{
  "host": "pii.newmean.ai", "key": "46183b9c898c89e9d7c8901bbc5ea5e6",
  "keyLocation": "https://pii.newmean.ai/46183b9c898c89e9d7c8901bbc5ea5e6.txt",
  "urlList": ["https://pii.newmean.ai/guides/mask-pii-openai-nodejs/", "https://pii.newmean.ai/sitemap.xml"]}' -w "%{http_code}\n"
```

저장된 실행 보기:

```bash
wrangler d1 execute pii-site --remote --command "SELECT created_at, device, size, engine, data FROM bench_runs ORDER BY id"
```

각 실행의 `data`에는 측정한 페이지의 SDK 버전(`sdk`)이 들어 있어 릴리스별로 속도를 비교할 수 있습니다(1.5.0 전의 실행에는
없음).

```bash
wrangler d1 execute pii-site --remote --command "SELECT json_extract(data, '$.sdk') AS sdk, size, engine, count(*) AS runs FROM bench_runs GROUP BY 1, 2, 3"
```

데모의 속도 수치에도 들어 있습니다(`pii_demo_runs`의 `blob9`).
