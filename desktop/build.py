"""Build the Windows x64 folder and single-file setup using local build inputs."""

import argparse
import os
import shutil
import sqlite3
import struct
import subprocess
import sys
import tempfile
from contextlib import closing
from pathlib import Path
from zipfile import ZIP_DEFLATED, ZipFile

DESKTOP = Path(__file__).resolve().parent
ROOT = DESKTOP.parent
SDK_FILES = ("Microsoft.Web.WebView2.Core.dll", "Microsoft.Web.WebView2.WinForms.dll", "WebView2Loader.dll")
SERVER_FILES = (
    "app.py", "storage.py", "schema.sql", "city_demo.py", "demo_data.py", "incremental.py", "migration.py",
    "offline.py", "offline_cache.py", "offline_sources.py", "offline_tiles.py", "osm_map.py", "private_data.py",
    "poi_exchange.py", "query_optimizer.py", "road_compression.py", "vault_crypto.py",
)
RUNTIME_INSTALLER = "MicrosoftEdgeWebView2RuntimeInstallerX64.exe"


def compile_windows(output, source, *flags):
    compiler = Path(os.environ["SystemRoot"]) / "Microsoft.NET/Framework64/v4.0.30319/csc.exe"
    subprocess.run([str(compiler), "/nologo", "/target:winexe", "/platform:x64", "/codepage:65001",
                    "/optimize+", f"/out:{output}", str(source), *flags], check=True)


def zip_tree(target, source):
    with ZipFile(target, "w", ZIP_DEFLATED, compresslevel=6) as archive:
        for item in sorted(source.rglob("*")):
            if item.is_file():
                archive.write(item, item.relative_to(source).as_posix())


def bundle_python(target):
    source = Path(sys.base_prefix)
    target.mkdir()
    for name in ("python.exe", "python3.dll", "python311.dll", "vcruntime140.dll", "vcruntime140_1.dll", "LICENSE.txt"):
        shutil.copy2(source / name, target)
    shutil.copytree(source / "DLLs", target / "DLLs")
    excluded = {"__pycache__", "site-packages", "test", "tests", "ensurepip", "idlelib", "tkinter", "turtledemo"}
    with ZipFile(target / "python311.zip", "w", ZIP_DEFLATED, compresslevel=6) as archive:
        for item in sorted((source / "Lib").rglob("*.py")):
            relative = item.relative_to(source / "Lib")
            if excluded.isdisjoint(relative.parts):
                archive.write(item, relative.as_posix())
    (target / "python311._pth").write_text("python311.zip\nDLLs\n../server\n", encoding="ascii")


def bundle_server(target):
    target.mkdir()
    for name in SERVER_FILES:
        shutil.copy2(ROOT / name, target)
    shutil.copy2(DESKTOP / "backend.py", target / "desktop_backend.py")
    for name in ("web", ".stage3-runtime"):
        shutil.copytree(ROOT / name, target / name, ignore=shutil.ignore_patterns("__pycache__", "*.pyc"))
    (target / "examples").mkdir()
    shutil.copy2(ROOT / "examples/osm-wuhan-pois.json", target / "examples")
    (target / "data").mkdir()
    with closing(sqlite3.connect((ROOT / "data/hubei-osm.sqlite").as_uri() + "?mode=ro", uri=True)) as source:
        with closing(sqlite3.connect(target / "data/hubei-osm.sqlite")) as snapshot:
            source.backup(snapshot)
            snapshot.execute("DELETE FROM user_data")
            if snapshot.execute("SELECT 1 FROM sqlite_schema WHERE name='nav_saved_queries'").fetchone():
                snapshot.execute("DELETE FROM nav_saved_queries")
            snapshot.commit()
            snapshot.execute("VACUUM")
    shutil.copy2(ROOT / "data/osm-raw/hubei/README.md", target / "data/湖北 OSM 数据来源与署名.md")


def build(args):
    if sys.platform != "win32" or sys.version_info[:2] != (3, 11) or struct.calcsize("P") != 8:
        raise SystemExit("Build with Windows x64 CPython 3.11.")
    output = args.output.resolve()
    output.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix="navstore-build-", dir=output) as temporary:
        workspace = Path(temporary)
        program = workspace / "NavStore"
        program.mkdir()
        for name in SDK_FILES:
            shutil.copy2(args.webview_sdk / name, program)
        compile_windows(program / "NavStore.exe", DESKTOP / "Window.cs",
                        f"/win32manifest:{DESKTOP / 'Window.manifest'}",
                        *(f"/reference:{program / name}" for name in SDK_FILES[:2]))
        bundle_python(program / "python")
        bundle_server(program / "server")
        subprocess.run([str(program / "python/python.exe"), "-c",
                        "import desktop_backend; assert desktop_backend.CIPHER_VERSION; print(desktop_backend.CIPHER_VERSION)"],
                       check=True, cwd=workspace)
        portable = workspace / "NavStore-Windows-x64.zip"
        zip_tree(portable, program)
        payload = portable
        if args.webview_runtime_installer is not None:
            installer = args.webview_runtime_installer.resolve()
            if installer.name != RUNTIME_INSTALLER:
                raise SystemExit(f"Expected Microsoft Evergreen Standalone x64 installer named {RUNTIME_INSTALLER}.")
            # Validate outside the bundle, with Windows trust verification.
            check = "$s=Get-AuthenticodeSignature -LiteralPath $env:NAVSTORE_RUNTIME_SIGNED; " \
                    "if ($s.Status -ne 'Valid' -or $s.SignerCertificate.Subject -notlike '*Microsoft Corporation*') {exit 1}"
            subprocess.run(["powershell.exe", "-NoProfile", "-NonInteractive", "-Command", check],
                           env={**os.environ, "NAVSTORE_RUNTIME_SIGNED": str(installer)}, check=True)
            shutil.copy2(installer, program)
            payload = workspace / "setup-payload.zip"
            zip_tree(payload, program)
        setup = workspace / "NavStore-Setup.exe"
        compile_windows(setup, DESKTOP / "Setup.cs", f"/resource:{payload},Payload",
                        "/reference:System.IO.Compression.dll", "/reference:System.IO.Compression.FileSystem.dll")
        for artifact in (portable, setup):
            artifact.replace(output / artifact.name)
            print(output / artifact.name)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--webview-sdk", type=Path, required=True, help="Directory with x64 WebView2 SDK DLLs")
    parser.add_argument("--webview-runtime-installer", type=Path)
    parser.add_argument("--output", type=Path, default=ROOT / "dist/windows-x64")
    build(parser.parse_args())
