"""Collect license texts for the packaged runtime and frozen Python code."""
import importlib.metadata as metadata
from pathlib import Path
import shutil
import sys

from PyInstaller.archive.readers import CArchiveReader

DISTRIBUTIONS = (
    "UnityPy", "pythonnet", "clr-loader", "cffi", "pycparser", "tpk_ar", "fsspec", "attrs",
    "lz4", "brotli", "Pillow", "texture2ddecoder", "etcpak", "astc-encoder-py", "archspec",
    "PyInstaller", "setuptools", "packaging",
)
EXCLUDED = ("fmod_toolkit", "pyfmodex", "fmod.dll", "typetreegeneratorapi")


def main(stage):
    archive = CArchiveReader(str(stage / "Unity_Searcher.exe"))
    modules = archive.open_embedded_archive("PYZ.pyz")
    unexpected = [n for n in (*archive.toc, *modules.toc) if any(x in n.lower() for x in EXCLUDED)]
    if unexpected:
        raise SystemExit(f"Unexpected optional components in executable: {unexpected}")
    output = stage / "third-party"
    output.mkdir()
    shutil.copy2(Path(sys.base_prefix) / "LICENSE.txt", output / "CPython-LICENSE.txt")
    index = [
        "Mono.Cecil: see Mono.Cecil.LICENSE.txt.",
        ".NET: see the license and third-party notices in dotnet/.",
        "CPython: see third-party/CPython-LICENSE.txt.",
        "",
    ]
    for name in DISTRIBUTIONS:
        try:
            dist = metadata.distribution(name)
        except metadata.PackageNotFoundError:
            # Packaging is optional when PyInstaller uses the vendored copy from setuptools.
            if name == "packaging":
                continue
            raise
        notices = [p for p in (dist.files or ()) if p.name.lower().startswith(("license", "notice", "copying"))
                   and any(part.endswith(".dist-info") for part in p.parts)]
        if not notices:
            raise SystemExit(f"Missing license notice for {name} {dist.version}")
        for notice in notices:
            if notice.is_absolute() or ".." in notice.parts:
                raise SystemExit(f"Unexpected notice path in {name}: {notice}")
            # Preserve distinct vendored-component license paths rather than clobbering same-named files.
            target = output / name / notice
            target.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(dist.locate_file(notice), target)
        index.append(f"{name} {dist.version}: third-party/{name}/")
    (stage / "THIRD-PARTY-NOTICES.txt").write_text("\n".join(index) + "\n", encoding="utf-8")


if __name__ == "__main__":
    main(Path(sys.argv[1]))
