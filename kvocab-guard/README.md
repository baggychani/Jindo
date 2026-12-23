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

버전을 변경할 때는 `python scripts/sync_version.py --set 1.0.1`처럼 버전 번호를 지정합니다. [Release 워크플로](../.github/workflows/release.yml)는 수동 실행 시 테스트를 거쳐 Inno Setup 설치 파일과 포터블 ZIP을 만듭니다. `create_github_release`가 켜져 있으면 GitHub Releases에 게시합니다.

## 자동 업데이트 배포 조건

앱은 고정된 GitHub 저장소의 최신 정식 릴리스를 확인합니다. 기존 버전보다 큰 `vX.Y.Z` 태그를 사용하고 두 배포 파일을 모두 첨부하세요. GitHub가 제공하는 각 파일의 크기와 SHA-256 값이 필요합니다.

| 배포 방식 | 파일 이름 | 동작 |
| --- | --- | --- |
| 설치형 | `KVocabGuard_vX.Y.Z_Setup.exe` | 설치 프로그램이 만든 `installed.marker`가 있을 때 기존 경로에 설치 |
| 포터블 | `KVocabGuard-windows-x64-portable-vX.Y.Z.zip` | ZIP 루트의 두 실행 파일과 `engine` 폴더를 교체하고 오류 시 이전 파일 복구 |

[업데이트 도우미](scripts/windows_update.py)는 기존 창의 종료를 기다리고 파일을 다시 검증합니다. 자동 설치 시에는 창을 다시 열지 않고, 사용자가 즉시 설치를 선택했을 때만 앱을 다시 엽니다. 로컬 개발 환경은 버전 조회만 지원합니다.
