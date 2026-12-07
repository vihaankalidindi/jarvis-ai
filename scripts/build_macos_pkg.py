"""Build the Apple silicon Jarvis Setup installer without bundling model weights."""

import argparse
import plistlib
import shutil
import struct
import subprocess
import sys
import zlib
from pathlib import Path
from tempfile import TemporaryDirectory
from xml.etree.ElementTree import Element, SubElement, fromstring, tostring

ROOT = Path(__file__).resolve().parent.parent
SETUP = ROOT / "clients/macos/setup"
APP_NAME = "Jarvis Setup.app"
COMPONENT = "JarvisSetupComponent.pkg"
RUNTIME_FILES = {".py", ".swift", ".yml", ".md", ".plist", ".applescript"}


def stage_app(payload: Path) -> tuple[str, str]:
    contents = payload / APP_NAME / "Contents"
    sources = contents / "Resources" / "jarvis"
    sources.mkdir(parents=True)
    executable = contents / "MacOS" / "JarvisSetup"
    executable.parent.mkdir()
    shutil.copyfile(SETUP / "JarvisSetup", executable)
    executable.chmod(0o755)
    shutil.copyfile(SETUP / "Info.plist", contents / "Info.plist")
    for name in ("Setup.js", "bootstrap.sh", "setup_worker.py"):
        shutil.copyfile(SETUP / name, contents / "Resources" / name)
    for file in (ROOT / "README.md", *sorted(ROOT.glob("requirements*.txt"))):
        shutil.copyfile(file, sources / file.name)
    for folder in ("core", "server", "clients", "docs", "scripts"):
        for file in sorted((ROOT / folder).rglob("*")):
            relative = file.relative_to(ROOT)
            if not file.is_file() or file.suffix not in RUNTIME_FILES or file.is_relative_to(SETUP):
                continue
            if file == Path(__file__).resolve() or any(
                part.startswith(".") or part.endswith(".xcodeproj") for part in relative.parts
            ):
                continue
            destination = sources / relative
            destination.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(file, destination)
    dashboard = ROOT / "web" / "dist"
    if not (dashboard / "index.html").is_file():
        raise ValueError(
            "Build the dashboard first: npm --prefix web ci && npm --prefix web run build"
        )
    shutil.copytree(dashboard, sources / "web" / "dist")
    # Staging directories may inherit a restrictive umask. The installed app is readable by macOS accounts.
    for path in payload.rglob("*"):
        if path.is_dir():
            path.chmod(0o755)
        elif path != executable:
            path.chmod(0o644)
    info = plistlib.loads((SETUP / "Info.plist").read_bytes())
    return info["CFBundleIdentifier"], info["CFBundleShortVersionString"]


def distribution(target: Path, resources: Path, identifier: str, version: str) -> None:
    xml = Element("installer-gui-script", minSpecVersion="2")
    SubElement(xml, "title").text = "Jarvis Setup"
    SubElement(
        xml,
        "options",
        {"customize": "never", "require-scripts": "false", "hostArchitectures": "arm64"},
    )
    SubElement(
        xml,
        "domains",
        enable_anywhere="false",
        enable_currentUserHome="false",
        enable_localSystem="true",
    )
    SubElement(xml, "welcome", {"file": "Welcome.html", "mime-type": "text/html"})
    outline = SubElement(xml, "choices-outline")
    SubElement(outline, "line", choice=identifier)
    choice = SubElement(
        xml, "choice", id=identifier, title="Jarvis Setup", visible="false", start_selected="true"
    )
    SubElement(choice, "pkg-ref", id=identifier)
    SubElement(
        xml, "pkg-ref", id=identifier, version=version, auth="Root", onConclusion="none"
    ).text = COMPONENT
    target.write_bytes(tostring(xml, encoding="utf-8", xml_declaration=True))
    resources.mkdir()
    (resources / "Welcome.html").write_text(
        """<!doctype html>
<html lang="en"><meta charset="utf-8"><title>Jarvis Setup</title>
<h1>Install Jarvis Setup</h1>
<p>After installation, open <strong>Jarvis Setup</strong> in Applications.</p>
<p>Choose <strong>Set Up &amp; Start</strong> to prepare the local model, voice, and complete private dashboard. The first setup can download about 6 GB.</p>
<p>Jarvis runs on this Mac. The setup app is for Apple silicon and macOS 14 or later.</p>
</html>
""",
        encoding="utf-8",
    )


def apple_tools(payload: Path, work: Path, output: Path, identifier: str, version: str) -> None:
    subprocess.run(
        [
            "pkgbuild",
            "--root",
            str(payload),
            "--identifier",
            identifier,
            "--version",
            version,
            "--install-location",
            "/Applications",
            str(work / COMPONENT),
        ],
        check=True,
    )
    subprocess.run(
        [
            "productbuild",
            "--distribution",
            str(work / "Distribution"),
            "--resources",
            str(work / "Resources"),
            "--package-path",
            str(work),
            str(output),
        ],
        check=True,
    )


def linux_tools(payload: Path, work: Path, output: Path, identifier: str, version: str) -> None:
    tool = shutil.which("macospkg")
    if tool is None:
        raise RuntimeError("Put the macospkg command on PATH to build this installer on Linux.")
    subprocess.run(
        [
            tool,
            "build",
            str(payload),
            str(work / COMPONENT),
            "--identifier",
            identifier,
            "--version",
            version,
            "--install-location",
            "/Applications",
            "--compression",
            "gzip",
            "--no-bundle-relocation",
            "--xattrs",
            "none",
        ],
        check=True,
    )
    subprocess.run(
        [
            tool,
            "product",
            str(output),
            "--distribution",
            str(work / "Distribution"),
            "--resources",
            str(work / "Resources"),
            "--package-path",
            str(work),
        ],
        check=True,
    )


def check_payload(path: Path) -> None:
    """PackageKit reads the gzip stream directly at the Payload entry's offset."""
    with path.open("rb") as archive:
        magic, header_size, _, toc_size, _, _ = struct.unpack(">4sHHQQI", archive.read(28))
        if magic != b"xar!":
            raise ValueError("The installer is missing its XAR header.")
        archive.seek(header_size)
        toc = fromstring(zlib.decompress(archive.read(toc_size)))
        payloads = [
            entry.find("data") for entry in toc.iter("file") if entry.findtext("name") == "Payload"
        ]
        if len(payloads) != 1 or payloads[0] is None:
            raise ValueError("The installer must contain exactly one payload.")
        data = payloads[0]
        encoding = data.find("encoding")
        if encoding is None or encoding.get("style") != "application/octet-stream":
            raise ValueError("The gzip payload must be stored directly in the XAR archive.")
        archive.seek(header_size + toc_size + int(data.findtext("offset")))
        if archive.read(2) != b"\x1f\x8b":
            raise ValueError("Installer cannot read a gzip payload at the recorded offset.")


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", type=Path)
    output = parser.parse_args().output.resolve()
    if output.suffix != ".pkg" or output.exists():
        parser.error("Choose a new output path ending in .pkg.")
    with TemporaryDirectory(prefix="jarvis-pkg-") as temporary:
        work = Path(temporary)
        payload = work / "payload"
        identifier, version = stage_app(payload)
        distribution(work / "Distribution", work / "Resources", identifier, version)
        target = work / "Jarvis-Setup.pkg"
        if sys.platform == "darwin":
            apple_tools(payload, work, target, identifier, version)
        else:
            linux_tools(payload, work, target, identifier, version)
        check_payload(target)
        with target.open("rb") as package, output.open("xb") as destination:
            shutil.copyfileobj(package, destination)
    print(output)


if __name__ == "__main__":
    main()
