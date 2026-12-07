import argparse
import hashlib
import shutil
from pathlib import Path
from tempfile import NamedTemporaryFile
from urllib.request import urlopen

PIPER = "https://huggingface.co/rhasspy/piper-voices/resolve/main/en/en_US/lessac/medium/en_US-lessac-medium"
WAKE = "https://github.com/dscripka/openWakeWord/releases/download/v0.5.1"
KOKORO = "https://github.com/thewh1teagle/kokoro-onnx/releases/download/model-files-v1.1"
KOKORO_ASSETS = {
    "kokoro-v1.0.int8.onnx": "ae315a79b623f244700e4afb9246c46a26066782e049ba174bf3ba433970ee9c",
    "voices-v1.0.bin": "bca610b8308e8d99f32e6fe4197e7ec01679264efed0cac9140fe9c29f1fbf7d",
}


def download(url: str, destination: Path, sha256: str | None = None) -> None:
    if destination.is_file():
        if sha256 is None or hashlib.sha256(destination.read_bytes()).hexdigest() == sha256:
            return
    destination.parent.mkdir(parents=True, exist_ok=True)
    with (
        urlopen(url, timeout=45) as remote,
        NamedTemporaryFile(dir=destination.parent, delete=False) as output,
    ):
        shutil.copyfileobj(remote, output)
    if sha256 is not None and hashlib.sha256(Path(output.name).read_bytes()).hexdigest() != sha256:
        Path(output.name).unlink()
        raise ValueError(f"Downloaded speech asset failed checksum: {destination.name}")
    Path(output.name).replace(destination)
    print(f"Installed {destination}")


def main() -> None:
    parser = argparse.ArgumentParser(description="Download public files for offline speech.")
    parser.add_argument("directory", type=Path)
    parser.add_argument("--whisper", choices=("tiny.en", "base.en"), default="base.en")
    parser.add_argument("--wake-features", action="store_true")
    parser.add_argument("--amy", action="store_true")
    parser.add_argument("--no-kokoro", action="store_true", help="Skip the richer British voice.")
    args = parser.parse_args()
    for filename in ("model.bin", "config.json", "tokenizer.json", "vocabulary.txt"):
        url = (
            f"https://huggingface.co/Systran/faster-whisper-{args.whisper}/resolve/main/{filename}"
        )
        download(url, args.directory / "whisper" / filename)
    for extension in ("onnx", "onnx.json"):
        download(f"{PIPER}.{extension}", args.directory / f"voice.{extension}")
        if args.amy:
            amy = PIPER.replace("/lessac/", "/amy/").replace("-lessac-", "-amy-")
            download(f"{amy}.{extension}", args.directory / f"amy.{extension}")
    if not args.no_kokoro:
        for filename, digest in KOKORO_ASSETS.items():
            download(f"{KOKORO}/{filename}", args.directory / filename, digest)
    if args.wake_features:
        for filename in ("melspectrogram.onnx", "embedding_model.onnx"):
            download(f"{WAKE}/{filename}", args.directory / filename)


if __name__ == "__main__":
    main()
