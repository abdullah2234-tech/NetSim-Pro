"""Rebuild with 64-bit CPython 3.12, PySide6 Essentials 6.12, .NET Framework 4.8."""

import os
import subprocess
import sys
from pathlib import Path
from zipfile import ZIP_DEFLATED, ZipFile

base = Path(sys.base_prefix)
src = Path(__file__).resolve().parent
if sys.platform != "win32" or sys.version_info[:2] != (3, 12) or sys.maxsize <= 2**32:
    raise SystemExit("Build on Windows with 64-bit CPython 3.12.")
os.chdir(src)
out = src / "build"
out.mkdir(exist_ok=True)
lib = base / "Lib"
site = Path(sys.prefix) / "Lib" / "site-packages"
runtime = out / "runtime.zip"
if not runtime.exists() or "--full" in sys.argv:
    with ZipFile(out / "python312.zip", "w", ZIP_DEFLATED, compresslevel=5) as z:
        for path in lib.rglob("*.py"):
            relative = path.relative_to(lib)
            if relative.parts[0] not in [
                "site-packages",
                "idlelib",
                "turtledemo",
                "tkinter",
                "test",
                "venv",
                "ensurepip",
                "lib2to3",
            ]:
                z.write(path, relative.as_posix())
    with ZipFile(runtime, "w", ZIP_DEFLATED, compresslevel=5) as z:
        z.write(out / "python312.zip", "python312.zip")
        for name in "python.exe python312.dll python3.dll vcruntime140.dll vcruntime140_1.dll LICENSE.txt".split():
            z.write(base / name, name)
        for (
            name
        ) in "_bz2 _lzma _socket _decimal _queue select unicodedata _elementtree pyexpat".split():
            z.write(base / "DLLs" / (name + ".pyd"), name + ".pyd")
        for name in ["PySide6", "shiboken6"]:
            for path in (site / name).glob("*.py"):
                z.write(path, path.relative_to(site).as_posix())
        for name in (
            "QtCore.pyd QtGui.pyd QtWidgets.pyd Qt6Core.dll Qt6Gui.dll Qt6Widgets.dll "
            "pyside6.abi3.dll msvcp140.dll msvcp140_1.dll msvcp140_2.dll msvcp140_codecvt_ids.dll "
            "plugins/imageformats/qico.dll plugins/platforms/qwindows.dll plugins/styles/qmodernwindowsstyle.dll"
        ).split():
            z.write(site / "PySide6" / name, "PySide6/" + name)
        for name in "Shiboken.pyd shiboken6.abi3.dll msvcp140.dll".split():
            z.write(site / "shiboken6" / name, "shiboken6/" + name)
with ZipFile(out / "project.zip", "w", ZIP_DEFLATED) as z:
    for path in [
        "art.py",
        "team.py",
        "projects.py",
        "engine.py",
        "gui.py",
        "start.py",
        "tests.py",
        "NetSim.ico",
        "NOTICE.txt",
        "LICENSE",
        "GPL-3.txt",
        "LGPL-3.txt",
    ]:
        if (src / path).exists():
            z.write(src / path, path)
compiler = Path(os.environ["WINDIR"]) / "Microsoft.NET/Framework64/v4.0.30319/csc.exe"
subprocess.run(
    [
        str(compiler),
        "/nologo",
        "/target:winexe",
        "/platform:x64",
        "/optimize+",
        "/r:System.IO.Compression.dll",
        "/r:System.IO.Compression.FileSystem.dll",
        "/r:System.Windows.Forms.dll",
        "/out:build/NetSim-Pro-3.exe",
        "/resource:build/runtime.zip,runtime",
        "/resource:build/project.zip,project",
        "/win32icon:NetSim.ico",
        "Launcher.cs",
    ],
    check=True,
)
print(out / "NetSim-Pro-3.exe")
