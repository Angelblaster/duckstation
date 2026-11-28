## Installation

To use it put the switch folder from the 7z file onto the root of your SD card, so that there is a `duckstation` folder inside the `switch` folder.

Alternatively you can also put the duckstation folder wherever you like.

## Building

Requires devkitA64, libnx, deko3D, [my uam fork](https://github.com/RSDuck/uam/tree/library-target) which allows compiling shaders at runtime and the Switch CMake package. Also a bunch of portlibs package I forgot to write down. Install them as errors pop up.

```bash
$ /opt/devkitpro/portlibs/switch/bin/aarch64-none-elf-cmake -G "Ninja" -DBUILD_NOGUI_FRONTEND=ON -DBUILD_QT_FRONTEND=OFF -DENABLE_OPENGL=OFF -DENABLE_VULKAN=OFF -DENABLE_CUBEB=OFF -DCMAKE_DISABLE_PRECOMPILE_HEADERS=ON  ../..
```

## 한국어 빌드 (Korean build)

이 포크는 스위치판 빅픽처 UI를 한국어로 표시합니다.

- 번역 파일: `data/resources/translations/ko.tsv` (NRO의 RomFS에 포함)
  - 형식: `컨텍스트<TAB>원문<TAB>번역<TAB>메모` / 메모 `new` = 이 포크에서 새로 번역, `fix` = 기존 번역 수정
  - 원본 번역: DuckStation 공식 한국어 번역(Hackjjang 님, `duckstation-qt_ko.ts`, GPL-3.0 시점)
  - 재빌드 없이 고치기: 수정한 파일을 SD의 `switch/duckstation/resources/translations/ko.tsv`에 두면 RomFS보다 우선 적용됩니다.
  - `{}`, `{0}`, `%s`, `%d` 같은 자리표시자는 원문과 똑같이 유지해야 합니다(`%` 계열은 순서까지). 틀리면 실행 중 멈출 수 있습니다.
  - 검사: `python3 scripts/switch-translation/tsvtool.py check data/resources/translations/ko.tsv --root .`
- 폰트: `data/resources/fonts/NotoSansKR-Regular.otf` (Noto Sans KR 서브셋, KS X 1001 한글 2,350자 포함, SIL OFL 1.1)
  - SD의 `switch/duckstation/resources/fonts/NotoSansKR-Regular.otf`에 다른 폰트를 두면 그 폰트를 씁니다.
- `settings.ini`의 `[Main]` 설정
  - `Language = ko` (기본값) / `en` 으로 바꾸면 영어 UI와 기본 폰트
  - `FontGlyphSet = font` (기본값, 폰트에 든 한글 전부) / `translation` (번역에 쓰인 글자만, 폰트 텍스처가 가장 작음)
- 빌드: GitHub Actions의 `Switch build (Korean)` 워크플로가 libnx 4.10.0 이상으로 빌드하고, 결과 NRO에 LNY2 표식(펌웨어 21.0.0 이상 대응)과 번역·폰트 포함 여부를 검사합니다.
