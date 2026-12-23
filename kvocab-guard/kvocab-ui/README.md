# 진도 화면 개발

React와 TypeScript로 화면을 만들고, Tauri 또는 Vite를 통해 로컬 Python 분석 엔진을 호출합니다.

## 실행

[개발 환경](../README.md)을 준비한 뒤 `kvocab-guard`에서 `.\run.bat`으로 데스크톱 창을 열거나 `.\run.bat --browser`로 브라우저를 엽니다. 두 모드는 개발 서버 주소 `http://127.0.0.1:1420`을 공유하므로 전환할 때는 기존 서버를 먼저 종료하세요.

`kvocab-guard/kvocab-ui`에서 npm을 직접 사용한다면 처음에 `npm.cmd ci`로 의존성을 설치합니다.

| 명령 | 동작 |
| --- | --- |
| `npm.cmd run dev` | 브라우저용 로컬 개발 서버 시작 |
| `npm.cmd run tauri dev` | 개발 서버와 데스크톱 창 시작 |
| `npm.cmd run build` | TypeScript 검사 후 `dist`에 화면 빌드 |
| `cargo test --manifest-path src-tauri/Cargo.toml --locked -- --include-ignored` | Rust 통신 코드와 실제 Python 엔진 연결 검사 |

## 분석 요청이 전달되는 경로

[bridge.ts](src/bridge.ts)가 실행 환경에 따라 요청을 전달합니다.

- 데스크톱에서는 Tauri 명령 `kvocab_rpc`를 호출합니다. [engine.rs](src-tauri/src/engine.rs)가 분석 프로세스와 표준 입출력으로 JSON을 한 줄씩 주고받습니다.
- 브라우저 개발 모드에서는 [dev-engine.mjs](dev-engine.mjs)가 같은 출처의 `POST /_kvocab` 요청을 로컬 엔진에 전달합니다. 정적 빌드나 `npm run preview`에서는 이 경로를 사용할 수 없습니다.

개발 중에는 두 경로 모두 `KVOCAB_PYTHON` 또는 상위 폴더의 `.venv`로 `kvocab_core.cli_server`를 실행합니다. 브라우저에서 바꾼 허용어와 교재 데이터도 기본적으로 데스크톱 개발 창에 반영됩니다.

Windows 배포본은 실행 파일 옆의 `engine\kvocab-sidecar.exe`를 사용합니다. 화면과 엔진을 함께 묶으려면 [Windows 패키지 만들기](../README.md#windows-패키지-만들기)를 참고하세요.
