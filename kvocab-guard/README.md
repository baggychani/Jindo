# 진도 개발 및 빌드

[사용 안내](../README.md) · [화면과 분석 엔진 연결](kvocab-ui/README.md)

## Windows에서 소스 실행

Python 3.11 이상이 필요하며 Node.js는 22.12 이상을 권장합니다. 데스크톱 창을 빌드하려면 Rust stable(MSVC), Visual Studio C++ 빌드 도구와 Windows SDK가 필요합니다. 창을 띄울 때는 Microsoft Edge WebView2 런타임을 사용합니다.

저장소 루트에서 PowerShell로 실행합니다.

```powershell
Set-Location .\kvocab-guard
.\run.bat
```

`run.bat`, `run.ps1`, `python app.py`는 모두 `run.py`를 거칩니다. 처음 실행할 때 `.venv`가 없으면 Python 가상 환경을 만들고 패키지를 설치합니다. 런처는 Vite가 없을 때 `npm ci`를 실행하고, 기본값으로 Tauri 개발 창을 엽니다.

| 명령 | 용도 |
| --- | --- |
| `.\run.bat --browser` | 브라우저에서 같은 로컬 분석 엔진으로 검사 |
| `.\run.bat --smoke` | 창을 열지 않고 Kiwi 분석과 엔진 응답 확인 |
| `.\run.bat --sidecar` | 표준 입출력으로 한 줄에 하나씩 JSON 요청 처리 |

## 개발 환경과 테스트

이하 명령은 `kvocab-guard`에서 실행합니다. 처음부터 수동으로 설정하면 먼저 `python -m venv .venv`로 가상 환경을 만듭니다.

```powershell
.\.venv\Scripts\python.exe -m pip install -e ".[dev]"
.\.venv\Scripts\python.exe -m pytest tests -q
.\.venv\Scripts\python.exe scripts/sync_version.py --check
```

앱은 처음 열 때 빈 DB에 [기본 어휘](data/seed/vocabulary_database.xlsx)를 채웁니다. `kvocab.db`와 `prefs.json`은 소스 실행 시 `data`에, Windows 패키지 실행 시 기본적으로 `%LOCALAPPDATA%\KVocabGuard`에 저장됩니다. 테스트 데이터를 따로 관리하려면 실행 전에 `KVOCAB_DATA_DIR`을 별도 폴더로 지정하세요.

## Windows 패키지 만들기

```powershell
.\.venv\Scripts\python.exe scripts/build_windows.py
```

스크립트는 `npm ci`, Tauri 빌드, PyInstaller 분석 엔진 패키징을 수행합니다. 임시 데이터 폴더에서 엔진 응답, 기본 어휘 로딩, 한국어 분석과 창을 통한 DB 초기화를 확인합니다. 화면을 열 수 없는 환경에서는 `--skip-window-smoke`로 창 검사만 생략할 수 있습니다.

결과물은 `dist\KVocabGuard` 아래의 `KVocabGuard.exe`, `KVocabUpdate.exe`, `engine` 폴더입니다. 기존 결과물은 `dist` 아래에 날짜와 시간을 붙여 보관합니다. `--smoke-only`로 이미 만든 패키지를 재검사할 수 있습니다.

## 새 버전 배포하기

평소에는 버전을 그대로 둔 채 작업합니다. 정식 배포를 하기로 했을 때만 아래 순서로 진행합니다.

1. `python scripts/sync_version.py --set 1.0.1`처럼 버전을 올립니다.
2. [`whats-new.json`](kvocab-ui/src/whats-new.json) 맨 위에 새 버전과 바뀐 점을 적습니다. 업데이트한 뒤 뜨는 '새로워진 점' 창과 릴리스 설명에 함께 쓰입니다.
3. 이번 버전에 담을 다른 변경이 모두 `main`에 있는지 확인한 뒤, 버전을 올린 변경을 마지막으로 합칩니다. 합치면 바로 배포가 시작됩니다.

[시험과 배포 워크플로](../.github/workflows/release.yml)가 테스트, 빌드, 설치 시험, 게시를 하고, 게시한 파일을 고정 링크로 다시 받아 확인합니다. 하나라도 실패하면 게시하지 않으며, 게시한 뒤의 확인에 실패하면 릴리스를 초안으로 내립니다. PR에서는 게시만 빼고 똑같이 시험하고, 만든 설치 파일은 실행 결과의 `Jindo`에서 7일 동안 받을 수 있습니다.

릴리스가 하나도 없을 때의 첫 배포만 Actions에서 **Run workflow**로 직접 시작합니다. 같은 버전의 태그가 다른 커밋에 있으면 배포하지 않습니다.

[설치 시험](scripts/check_setup.py)은 직전 버전을 설치하고 창을 켜 둔 채 업데이트해 새 버전이 켜지는지, 허용어와 진도가 남는지, 실패했을 때 쓰던 버전으로 돌아오는지 확인합니다. 관리자 권한으로 설치하던 예전 설치판 위에도 설치합니다.

## 자동 업데이트

앱은 켤 때와 한 시간마다 고정된 GitHub 저장소의 최신 정식 릴리스를 확인하고, GitHub가 제공하는 크기와 SHA-256으로 받은 파일을 검증합니다.

| 배포 방식 | 파일 이름 | 동작 |
| --- | --- | --- |
| 설치형 | `Jindo-Setup.exe` | 설치 프로그램이 만든 `installed.marker`가 있을 때 기존 경로에 설치. 관리자 권한은 필요 없음 |
| 포터블 | `Jindo-portable.zip` | ZIP 루트의 두 실행 파일과 `engine` 폴더를 교체 |

[업데이트 도우미](scripts/windows_update.py)는 기존 창의 종료를 기다리고 파일을 다시 검증합니다. 설치가 끝날 때까지 이전 버전을 보관하고, 실패하면 되돌린 뒤 이유를 보여 줍니다. '지금 업데이트'를 눌렀을 때만 앱을 다시 엽니다. 로컬 개발 환경은 업데이트하지 않습니다.
