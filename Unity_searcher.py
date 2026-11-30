"""Search Unity assets and managed assemblies without modifying either."""
import argparse
import csv
import ctypes
import hashlib
import os
from pathlib import Path
import re
import struct
import sys


ASSET_COLUMNS = ("file_path", "assets_name", "path_id", "type_name", "obj_name", "field", "preview")
DLL_COLUMNS = ("file_path", "class_name", "method_name", "text", "method_signature", "il_offset")
ASSET_TYPES = {"TextAsset", "MonoBehaviour"}
SPLIT = re.compile(r"\.split(\d+)$")
ASSET_SIGNATURES = (
    b"UnityFS\0", b"UnityRaw\0", b"UnityWeb\0", b"UnityWebData", b"TuanjieWebData",
    b"\xfa" * 8, b"PK\x03\x04", b"\x1f\x8b",
)


def script_dir():
    return Path(sys.executable if getattr(sys, "frozen", False) else __file__).resolve().parent


class Matcher:
    def __init__(self, query, regex=False, case_sensitive=False):
        self.regex = regex
        self.pattern = re.compile(query if regex else re.escape(query), 0 if case_sensitive else re.IGNORECASE)
        self.exact_bytes = query.encode("utf-8") if case_sensitive and not regex else None

    def find(self, text):
        return self.pattern.search(text)

    def raw_match(self, raw):
        if self.exact_bytes is not None and self.exact_bytes not in raw:
            return None
        text = raw.decode("utf-8", errors="replace")
        match = self.find(text)
        return preview(text, match) if match else None


def preview(text, match, width=120):
    start = max(0, match.start() - 30)
    end = min(len(text), start + width)
    snippet = text[start:end].replace("\x00", " ").replace("\r", "\\r").replace("\n", "\\n").replace("\t", "\\t")
    return ("…" if start else "") + snippet + ("…" if end < len(text) else "")


def decode_payload(payload):
    if isinstance(payload, str):
        # UnityPy uses surrogateescape for TextAsset payloads that are not UTF-8.
        payload = payload.encode("utf-8", errors="surrogateescape")
    if payload.startswith((b"\xff\xfe", b"\xfe\xff")):
        return payload.decode("utf-16", errors="replace")
    return payload.decode("utf-8-sig", errors="replace")


def string_fields(value, field=""):
    if isinstance(value, str):
        yield field, value
    elif isinstance(value, dict):
        for key, item in value.items():
            path = f"{field}.{key}" if field else str(key)
            yield from string_fields(item, path)
    elif isinstance(value, (list, tuple)):
        for index, item in enumerate(value):
            yield from string_fields(item, f"{field}[{index}]")


def has_asset_header(path):
    with path.open("rb") as stream:
        header = stream.read(48)
        size = os.fstat(stream.fileno()).st_size
    if header.startswith(ASSET_SIGNATURES) or header[32:38] == b"brotli":
        return True
    if len(header) < 20:
        return False
    metadata, declared, version, offset = struct.unpack_from(">4I", header)
    if not 1 <= version <= 100:
        return False
    if version >= 22:
        if len(header) < 48:
            return False
        metadata, declared, offset = struct.unpack_from(">IQQ", header, 20)
    return 0 < metadata <= declared <= size and 0 < offset <= declared


def is_managed_dll(path):
    with path.open("rb") as stream:
        header = stream.read(64)
        if len(header) < 64 or not header.startswith(b"MZ"):
            return False
        stream.seek(struct.unpack_from("<I", header, 60)[0])
        pe = stream.read(24)
        if len(pe) != 24 or not pe.startswith(b"PE\0\0"):
            return False
        optional = stream.read(struct.unpack_from("<H", pe, 20)[0])
    if len(optional) < 2:
        return False
    base = {b"\x0b\x01": 96, b"\x0b\x02": 112}.get(optional[:2])
    if base is None or len(optional) < base + 15 * 8:
        return False
    count = struct.unpack_from("<I", optional, base - 4)[0]
    return count >= 15 and all(struct.unpack_from("<II", optional, base + 14 * 8))


def collect_files(directory, assets, dlls, scan_all, report_error):
    found = {"Asset": [], "DLL": []}
    if directory.is_file():
        paths = iter((directory,))
    else:
        def walk():
            for root, dirs, names in os.walk(directory, onerror=lambda exc: report_error(directory, exc)):
                dirs[:] = sorted(name for name in dirs if name != ".git")
                for name in sorted(names):
                    yield Path(root, name)
        paths = walk()
    for path in paths:
        suffix = path.suffix.lower()
        try:
            if suffix == ".dll":
                if dlls and is_managed_dll(path):
                    found["DLL"].append(path)
            elif assets and not path.name.startswith(("output_assets_", "output_dll_", "output_")):
                split = SPLIT.search(path.name)
                if split and int(split[1]) != 0:
                    if directory.is_file():
                        raise ValueError("Select the .split0 file to search a split asset.")
                    continue
                if split or scan_all or directory.is_file() or has_asset_header(path):
                    found["Asset"].append(path)
        except (OSError, ValueError) as exc:
            report_error(path, exc)
    return found


def detect_version(root, unity, report_error):
    if root.is_file():
        root = root.parent
    folders = [root, *sorted(path for path in root.glob("*") if path.is_dir() and path.name.lower().endswith("_data"))]
    for folder in folders:
        for name in ("globalgamemanagers", "globalgamemanagers.assets", "data.unity3d",
                     "Resources/unity default resources"):
            path = folder / name
            if path.is_file():
                try:
                    env = unity.load(str(path))
                    first = next(iter(env.objects), None)
                    if first is not None:
                        return first.assets_file.unity_version
                except Exception as exc:
                    report_error(path, exc)
    return None


def asset_rows(path, unity, matcher, report_error):
    try:
        env = unity.load(str(path))
        objects = env.objects
    except Exception as exc:
        report_error(path, exc)
        return
    for obj in objects:
        kind = obj.type.name
        if kind not in ASSET_TYPES:
            continue
        try:
            raw_hit = None
            if kind == "MonoBehaviour" and not matcher.regex:
                raw_hit = matcher.raw_match(obj.get_raw_data())
                if raw_hit is None:
                    continue
            try:
                tree = obj.parse_as_dict()
                if kind == "TextAsset":
                    fields = (
                        ("m_Script", decode_payload(tree["m_Script"])),
                        ("m_Name", tree.get("m_Name", "")),
                    )
                else:
                    fields = string_fields(tree)
                hit = next(((field, preview(value, match)) for field, value in fields
                            if isinstance(value, str) and (match := matcher.find(value))), None)
            except Exception:
                tree = {}
                hit = None
            if hit is None:
                raw_hit = raw_hit if raw_hit is not None else matcher.raw_match(obj.get_raw_data())
                if raw_hit is None:
                    continue
                hit = ("raw", raw_hit)
            name = tree.get("m_Name")
            if not isinstance(name, str) or not name:
                try:
                    name = obj.peek_name() or "-"
                except Exception:
                    name = "-"
            yield (path, obj.assets_file.name, obj.path_id, kind, name, *hit)
        except Exception as exc:
            report_error(f"{path} (Path ID {obj.path_id})", exc)


def load_cecil():
    home = script_dir()
    bundled_config = home / "Unity_Searcher.runtimeconfig.json"
    if bundled_config.is_file():
        from pythonnet import load
        load("coreclr", dotnet_root=str(home / "dotnet"), runtime_config=str(bundled_config))
    else:
        os.environ.setdefault("PYTHONNET_RUNTIME", "coreclr")
    import clr
    if bundled_config.is_file():
        from System.Runtime.InteropServices import RuntimeEnvironment
        runtime_dir = Path(str(RuntimeEnvironment.GetRuntimeDirectory())).resolve()
        if not runtime_dir.is_relative_to((home / "dotnet").resolve()):
            raise RuntimeError(f"Expected the bundled .NET runtime, but loaded {runtime_dir}")
    clr.AddReference(str(home / "Mono.Cecil.dll"))
    from Mono.Cecil import AssemblyDefinition
    from Mono.Cecil.Cil import OpCodes
    return AssemblyDefinition, OpCodes.Ldstr


def dll_rows(path, cecil, matcher, report_error):
    reader, ldstr = cecil
    try:
        assembly = reader.ReadAssembly(str(path))
        try:
            for module in assembly.Modules:
                types = list(reversed(list(module.Types)))
                while types:
                    current = types.pop()
                    types.extend(reversed(list(current.NestedTypes)))
                    for method in current.Methods:
                        if not method.HasBody:
                            continue
                        for instruction in method.Body.Instructions:
                            if instruction.OpCode == ldstr:
                                value = str(instruction.Operand or "")
                                if matcher.find(value):
                                    yield (path, str(current.FullName), str(method.Name), value,
                                           str(method.FullName), f"0x{instruction.Offset:x}")
        finally:
            assembly.Dispose()
    except Exception as exc:
        report_error(path, exc)


def output_key(query, scope, regex=False, case_sensitive=False):
    prefix = re.sub(r"[^\w -]", "_", query, flags=re.UNICODE).strip()[:40] or "query"
    tail = hashlib.sha256(f"{scope}:{int(regex)}:{int(case_sensitive)}:{query}".encode("utf-8")).hexdigest()[:10]
    return f"{prefix}_{tail}"


def title(label):
    if os.name == "nt" and sys.stdout.isatty():
        ctypes.windll.kernel32.SetConsoleTitleW(label)


def parse_args(argv):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("-s", "--search", help="Text to search (prompts when omitted)")
    parser.add_argument("-d", "--directory", type=Path, default=script_dir(), metavar="PATH",
                        help="Game folder or single asset/DLL (default: tool directory)")
    parser.add_argument("-v", "--unity-version", help="Fallback Unity version for stripped assets")
    parser.add_argument("--no-dll", action="store_true", help="Skip managed DLL searching")
    parser.add_argument("--no-assets", action="store_true", help="Skip Unity asset searching")
    parser.add_argument("--regex", action="store_true", help="Treat the search text as a regular expression")
    parser.add_argument("--case-sensitive", action="store_true", help="Match letter case")
    parser.add_argument("--scan-all", action="store_true", help="Try all non-DLL files, without Unity header filtering")
    parser.add_argument("--output-dir", type=Path, help="Write reports here instead of the input folder")
    parser.add_argument("--verbose", action="store_true", help="Print matches and all read issues to the console")
    args = parser.parse_args(argv)
    if args.no_dll and args.no_assets:
        parser.error("--no-dll and --no-assets cannot be used together")
    if not args.directory.exists():
        parser.error(f"Input does not exist: {args.directory}")
    interactive = args.search is None and sys.stdin.isatty()
    if args.search is None:
        if not interactive:
            parser.error("--search is required when input is not interactive")
        try:
            args.search = input("Search text: ")
        except EOFError:
            parser.error("No search text was provided")
    if not args.search:
        parser.error("Search text cannot be empty")
    try:
        matcher = Matcher(args.search, args.regex, args.case_sensitive)
    except (re.error, UnicodeError) as exc:
        parser.error(f"Invalid search: {exc}")
    return args, matcher, interactive


def run(args, matcher):
    root = args.directory.resolve()
    output = args.output_dir or (root.parent if root.is_file() else root)
    output.mkdir(parents=True, exist_ok=True)
    scope = (root, args.no_assets, args.no_dll, args.scan_all, args.unity_version)
    key = output_key(args.search, scope, args.regex, args.case_sensitive)
    report_path = output / f"output_{key}.txt"
    csv_options = {"mode": "w", "encoding": "utf-8-sig", "newline": ""}
    with report_path.open("w", encoding="utf-8") as report:
        issue_count = 0
        report.write(f"Search: {args.search!r}\nInput: {root}\n\n")

        def report_error(path, exc):
            nonlocal issue_count
            issue_count += 1
            message = f"Read issue: {path}: {exc}"
            report.write(message + "\n")
            if args.verbose or issue_count <= 5:
                print(message, file=sys.stderr)

        collected = collect_files(root, not args.no_assets, not args.no_dll, args.scan_all, report_error)
        if collected["Asset"]:
            import UnityPy
            from UnityPy.helpers import TypeTreeHelper
            # Some malformed assets can crash the native typetree reader.
            TypeTreeHelper.read_typetree_boost = False
            version = args.unity_version or detect_version(root, UnityPy, report_error)
            if version:
                UnityPy.config.FALLBACK_UNITY_VERSION = version
                report.write(f"Fallback Unity version: {version}\n")
        cecil = None
        if collected["DLL"]:
            try:
                cecil = load_cecil()
            except Exception as exc:
                report_error("DLL search unavailable (extract the full ZIP, or install .NET 10 when running from source)", exc)

        counts = {}
        for kind, paths in collected.items():
            if (kind == "DLL" and args.no_dll) or (kind == "Asset" and args.no_assets):
                continue
            total = len(paths)
            count = 0
            csv_path = output / f"output_{'assets' if kind == 'Asset' else 'dll'}_{key}.csv"
            with csv_path.open(**csv_options) as csv_stream:
                writer = csv.writer(csv_stream)
                writer.writerow(ASSET_COLUMNS if kind == "Asset" else DLL_COLUMNS)
                report.write(f"\n[{kind} results]\n")
                if kind == "DLL" and paths and cecil is None:
                    continue
                for index, path in enumerate(paths, 1):
                    if index == 1 or index == total or index % 32 == 0:
                        title(f"[{index}/{total}] Searching {kind} files")
                    rows = (asset_rows(path, UnityPy, matcher, report_error) if kind == "Asset"
                            else dll_rows(path, cecil, matcher, report_error))
                    for row in rows:
                        writer.writerow(row)
                        detail = " | ".join(str(value).replace("\r", "\\r").replace("\n", "\\n") for value in row)
                        report.write(detail + "\n")
                        if args.verbose:
                            print(detail)
                        count += 1
            print(f"{kind}: {count} match(es) in {total} candidate file(s). {csv_path}")
            counts[kind] = count
        report.write(f"\nAsset hits: {counts.get('Asset', 0)}\nDLL hits: {counts.get('DLL', 0)}\nRead issues: {issue_count}\n")
    if not any(counts.values()):
        print("No matches found.")
    print(f"Read issues: {issue_count}. Report: {report_path}")
    if collected["DLL"] and cecil is None and not collected["Asset"]:
        return 1
    return 0


def main(argv=None):
    args, matcher, interactive = parse_args(argv)
    try:
        return run(args, matcher)
    except (OSError, ImportError) as exc:
        print(f"Search failed: {exc}", file=sys.stderr)
        return 1
    except KeyboardInterrupt:
        print("Search cancelled.", file=sys.stderr)
        return 130
    finally:
        title("Unity Asset Text Searcher")
        if interactive:
            try:
                input("Press Enter to exit...")
            except (EOFError, KeyboardInterrupt):
                pass


if __name__ == "__main__":
    for stream in (sys.stdout, sys.stderr):
        if not stream.isatty() and hasattr(stream, "reconfigure"):
            stream.reconfigure(encoding="utf-8", errors="backslashreplace")
    sys.exit(main())
