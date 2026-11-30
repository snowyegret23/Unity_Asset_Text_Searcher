**English** | [한국어](README_ko.md)

# Unity Asset Text Searcher

Find text in Unity `TextAsset` and `MonoBehaviour` objects, Unity bundles, and managed .NET DLLs.

## Run

Extract the entire [Windows x64 ZIP](https://github.com/snowyegret23/Unity_Asset_Text_Searcher/releases) and run `Unity_Searcher.exe` from PowerShell. The ZIP includes .NET 10 for DLL search; no separate installation is needed.

To run from source, use Python 3.11 or later. DLL search from source requires .NET 10; asset search does not.

```bash
python -m pip install -r requirements.txt
python Unity_searcher.py --help
```

## Search

```text
.\Unity_Searcher.exe [-d <folder|asset file|DLL>] [-s <text>] [--output-dir <folder>]
```

```powershell
.\Unity_Searcher.exe -d "C:\Games\MyGame" -s "Hello World" --no-dll
.\Unity_Searcher.exe -d ".\Assembly-CSharp.dll" --regex -s "quests\.\w+"
```

If no path is given, the tool searches its own folder. If no text is given, it prompts in an interactive terminal. Searches are case-insensitive by default.

- `--regex`: interpret the text as a regular expression. Use `--case-sensitive` to match letter case.
- `--no-dll` / `--no-assets`: skip managed DLLs / Unity assets.
- `--output-dir <folder>`: save reports elsewhere. By default, reports go in the searched folder or beside the selected file.
- `-v <Unity version>`: provide a fallback version for stripped assets (for example, `2022.3.15f1`).
- `--scan-all`: try files with unrecognized headers too. For split assets, select the `.split0` member.
- `--verbose`: print matches and read issues as they occur.

## Results

The UTF-8 CSV gives the file, Path ID, field and a preview for asset hits, or the class, method signature and IL offset for DLL hits. An asset is reported once; `raw` means the tool could not identify the matching field. The TXT report includes read issues. The input files are not changed.

## License

[Apache-2.0](LICENSE) · [Mono.Cecil license](Mono.Cecil.LICENSE.txt)

## Disclaimer

This project is not sponsored by or affiliated with Unity Technologies or its affiliates. Unity is a trademark or registered trademark of Unity Technologies or its affiliates. This software is provided as is, without warranty. To the extent permitted by applicable law, use it at your own risk.
