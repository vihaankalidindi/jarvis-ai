import argparse
import shutil
from pathlib import Path
from tempfile import NamedTemporaryFile
from urllib.request import urlopen

PIPER = "https://huggingface.co/rhasspy/piper-voices/resolve/main/en/en_US/lessac/medium/en_US-lessac-medium"
WAKE = "https://github.com/dscripka/openWakeWord/releases/download/v0.5.1"


def download(url: str, destination: Path) -> None:
    if destination.is_file():
        return
    destination.parent.mkdir(parents=True, exist_ok=True)
    with urlopen(url, timeout=45) as remote, NamedTemporaryFile(dir=destination.parent, delete=False) as output:
        shutil.copyfileobj(remote, output)
    Path(output.name).replace(destination)
    print(f"Installed {destination}")


def main() -> None:
    parser = argparse.ArgumentParser(description="Download public files for offline speech.")
    parser.add_argument("directory", type=Path)
    parser.add_argument("--whisper", choices=("tiny.en", "base.en"), default="base.en")
    parser.add_argument("--wake-features", action="store_true")
    parser.add_argument("--amy", action="store_true")
    args = parser.parse_args()
    for filename in ("model.bin", "config.json", "tokenizer.json", "vocabulary.txt"):
        url = f"https://huggingface.co/Systran/faster-whisper-{args.whisper}/resolve/main/{filename}"
        download(url, args.directory / "whisper" / filename)
    for extension in ("onnx", "onnx.json"):
        download(f"{PIPER}.{extension}", args.directory / f"voice.{extension}")
        if args.amy:
            amy = PIPER.replace("/lessac/", "/amy/").replace("-lessac-", "-amy-")
            download(f"{amy}.{extension}", args.directory / f"amy.{extension}")
    if args.wake_features:
        for filename in ("melspectrogram.onnx", "embedding_model.onnx"):
            download(f"{WAKE}/{filename}", args.directory / filename)


if __name__ == "__main__":
    main()
