"""Regression tests for actual TextAsset input, CLI behavior, and report locations."""
import csv
import importlib.util
import os
from pathlib import Path
import shutil
import struct
import subprocess
import sys
import tempfile
import unittest

import Unity_searcher as searcher

ROOT = Path(__file__).resolve().parents[1]
HAS_UNITY = importlib.util.find_spec("UnityPy") is not None


def align(data, boundary):
    return data + bytes(-len(data) % boundary)


def text_asset(payload):
    # SerializedFile v17, little-endian metadata, stripped type tree, TextAsset (49).
    body = align(struct.pack("<I", 4) + b"test" + struct.pack("<I", len(payload)) + payload, 4)
    metadata = b"2020.3.0f1\0" + struct.pack("<I?Ii?H", 19, False, 1, 49, False, 0xffff)
    metadata += bytes(16) + struct.pack("<I", 1)
    metadata = align(metadata, 4) + struct.pack("<qIIiII", 42, 0, len(body), 0, 0, 0) + b"\0"
    offset = (20 + len(metadata) + 15) & -16
    header = struct.pack(">4I", len(metadata), offset + len(body), 17, offset) + bytes(4)
    return align(header + metadata, 16) + body


def bundle(asset):
    name = b"dialogue.assets\0"
    blocks = bytes(16) + struct.pack(">IIIHIQQI", 1, len(asset), len(asset), 0, 1, 0, len(asset), 4) + name
    prefix = b"UnityFS\0" + struct.pack(">I", 6) + b"5.x.x\0" + b"2020.3.0f1\0"
    return prefix + struct.pack(">QIII", len(prefix) + 20 + len(blocks) + len(asset),
                                len(blocks), len(blocks), 0x40) + blocks + asset


class SearcherTests(unittest.TestCase):
    def cli(self, *args):
        exe = os.getenv("SEARCHER_TEST_EXE")
        cmd = [exe] if exe else [sys.executable, str(ROOT / "Unity_searcher.py")]
        return subprocess.run([*cmd, *map(str, args)],
                              capture_output=True, text=True, encoding="utf-8",
                              env={**os.environ, "PYTHONIOENCODING": "utf-8"}, timeout=30, input="")

    def test_invalid_regex_fails_without_prompt(self):
        result = self.cli("--regex", "-s", "[")
        self.assertEqual(result.returncode, 2)
        self.assertIn("Invalid search", result.stderr)

    def test_missing_search_fails_without_prompt(self):
        self.assertEqual(self.cli().returncode, 2)

    def test_header_detection_and_split_members(self):
        with tempfile.TemporaryDirectory() as base:
            root = Path(base)
            (root / "unknown").write_bytes(text_asset(b"example"))
            (root / "large.split0").write_bytes(b"\0" * 128)
            (root / "large.split1").write_bytes(b"\0" * 128)
            (root / "native.dll").write_bytes(b"MZ" + bytes(512))
            (root / "notes.txt").write_bytes(b"not an asset" * 200)
            err = []
            files = searcher.collect_files(root, True, True, False, lambda *exc: err.append(exc))
            self.assertEqual([path.name for path in files["Asset"]], ["large.split0", "unknown"])
            self.assertEqual(files["DLL"], [])
            self.assertFalse(err)
            files = searcher.collect_files(root, True, True, True, lambda *exc: err.append(exc))
            self.assertEqual([path.name for path in files["Asset"]], ["large.split0", "notes.txt", "unknown"])

    @unittest.skipUnless(HAS_UNITY, "UnityPy integration dependency isn't installed")
    def test_real_serialized_asset_bundle_and_utf16(self):
        message = "한글 대사: Hello World"
        with tempfile.TemporaryDirectory() as base:
            root = Path(base)
            asset = text_asset(message.encode("utf-16"))
            inputs = [root / "custom-name", root / "dialogue.bundle", root / "chunked.split0"]
            inputs[0].write_bytes(asset)
            inputs[1].write_bytes(bundle(asset))
            inputs[2].write_bytes(asset[:64])
            inputs[2].with_name("chunked.split1").write_bytes(asset[64:])
            (root / "ignore.txt").write_text("Hello world", encoding="utf-8")
            output = root / "reports"
            result = self.cli("--no-dll", "--regex", "-s", r"한글.*hello world$", "-d", root,
                              "--output-dir", output)
            self.assertEqual(result.returncode, 0, result.stderr)
            self.assertIn("3 match(es) in 3 candidate file(s)", result.stdout)
            with next(output.glob("output_assets_*.csv")).open(newline="", encoding="utf-8-sig") as file:
                rows = list(csv.DictReader(file))
            self.assertEqual({Path(row["file_path"]).name for row in rows}, {path.name for path in inputs})
            self.assertTrue(all(row["path_id"] == "42" and row["field"] == "m_Script" and
                                row["preview"] == message for row in rows))

    @unittest.skipUnless(os.name == "nt" and importlib.util.find_spec("clr") and
                         (os.getenv("SEARCHER_TEST_DOTNET") or shutil.which("dotnet")),
                         "Windows, pythonnet and .NET 8 SDK are required")
    def test_real_managed_dll_nested_class_and_multiline_literal(self):
        with tempfile.TemporaryDirectory() as base:
            root = Path(base)
            (root / "Fixture.csproj").write_text(
                '<Project Sdk="Microsoft.NET.Sdk"><PropertyGroup><TargetFramework>net8.0</TargetFramework>'
                '<NuGetAudit>false</NuGetAudit></PropertyGroup></Project>', encoding="utf-8")
            (root / "Fixture.cs").write_text(
                'namespace Example; public class Outer { public class Inner { '
                'public string Method() => "first\\n한글"; public string Method(int value) => "fixture"; } }',
                encoding="utf-8")
            dotnet = os.getenv("SEARCHER_TEST_DOTNET") or "dotnet"
            build = subprocess.run([dotnet, "build", "-nologo", "-o", str(root / "out"), "-m:1",
                                    "--disable-build-servers"], cwd=root, capture_output=True, timeout=90)
            self.assertEqual(build.returncode, 0, build.stdout)
            dll = root / "out" / "Fixture.dll"
            self.assertTrue(searcher.is_managed_dll(dll))
            result = self.cli("--no-assets", "--regex", "-s", r"first\n한글", "-d", dll)
            self.assertEqual(result.returncode, 0, result.stderr)
            self.assertIn("1 match(es) in 1 candidate file(s)", result.stdout)
            with next(dll.parent.glob("output_dll_*.csv")).open(newline="", encoding="utf-8-sig") as file:
                row, = csv.DictReader(file)
            self.assertEqual(row["class_name"], "Example.Outer/Inner")
            self.assertEqual(row["text"], "first\n한글")
            self.assertIn("Method()", row["method_signature"])


if __name__ == "__main__":
    unittest.main()
