[English](README.md) | **한국어**

# Unity Asset Text Searcher

Unity 에셋과 번들의 `TextAsset`·`MonoBehaviour`, 관리형 .NET DLL에서 텍스트를 찾습니다.

## 실행

[Windows x64 ZIP](https://github.com/snowyegret23/Unity_Asset_Text_Searcher/releases)의 압축을 전부 풀고 PowerShell에서 `Unity_Searcher.exe`를 실행하세요. DLL 검색에 필요한 .NET 10이 들어 있어 별도 설치가 필요 없습니다.

소스에서 실행하려면 Python 3.11 이상을 사용하세요. 소스에서 DLL을 검색하려면 .NET 10이 필요하며, 에셋 검색에는 필요하지 않습니다.

```bash
python -m pip install -r requirements.txt
python Unity_searcher.py --help
```

## 검색

```text
.\Unity_Searcher.exe [-d <폴더|에셋 파일|DLL>] [-s <검색어>] [--output-dir <폴더>]
```

```powershell
.\Unity_Searcher.exe -d "C:\Games\MyGame" -s "안녕하세요" --no-dll
.\Unity_Searcher.exe -d ".\Assembly-CSharp.dll" --regex -s "quests\.\w+"
```

경로를 생략하면 도구가 있는 폴더를 검색합니다. 대화형 터미널에서 검색어를 생략하면 입력을 요청합니다. 기본 검색은 대소문자를 구분하지 않습니다.

- `--regex`: 정규식으로 검색합니다. 대소문자를 구분하려면 `--case-sensitive`를 쓰세요.
- `--no-dll` / `--no-assets`: 각각 관리형 DLL / Unity 에셋 검색을 건너뜁니다.
- `--output-dir <폴더>`: 결과 저장 위치를 지정합니다. 기본값은 검색한 폴더 또는 입력 파일이 있는 폴더입니다.
- `-v <Unity 버전>`: 버전 정보가 제거된 에셋에 사용할 버전을 지정합니다. 예: `2022.3.15f1`.
- `--scan-all`: 헤더로 식별되지 않는 파일도 검색을 시도합니다. 분할 에셋은 `.split0` 파일을 지정하세요.
- `--verbose`: 일치 항목과 읽기 오류를 콘솔에 바로 표시합니다.

## 결과

UTF-8 CSV에는 에셋의 파일 경로, Path ID, 필드, 미리보기 또는 DLL의 클래스, 메서드 시그니처, IL 오프셋이 표시됩니다. 에셋 오브젝트는 하나당 한 번 표시하며, `raw`는 일치한 필드를 식별하지 못했다는 뜻입니다. 읽기 오류는 TXT 보고서에 기록됩니다. 입력 파일은 수정하지 않습니다.

## 라이선스

[Apache-2.0](LICENSE) · [Mono.Cecil 라이선스](Mono.Cecil.LICENSE.txt)

## 면책 조항

이 프로젝트는 Unity Technologies 및 그 계열사의 후원을 받지 않으며 이들과 제휴 관계가 없습니다. Unity는 Unity Technologies 또는 그 계열사의 상표 또는 등록상표입니다. 이 소프트웨어는 보증 없이 있는 그대로 제공됩니다. 관계 법령이 허용하는 범위에서 사용자 본인의 책임으로 사용하세요.
