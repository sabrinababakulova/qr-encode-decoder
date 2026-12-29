import argparse
import hashlib
from pathlib import Path

from . import qr, video
from .protocol import packets, restore


def encode(source, target):
    data = source.read_bytes()
    if not data.startswith(b"%PDF-"):
        raise ValueError("Expected a PDF header")
    if target.suffix.lower() == ".mp4":
        count = video.write(packets(data, source.name), target)
        return f"Wrote {count} QR frames at {video.FPS} fps to {target}"
    target.mkdir(parents=True, exist_ok=False)
    for i, packet in enumerate(packets(data, source.name)):
        qr.write(packet, target / f"{i:08d}.png")
    return f"Wrote {i + 1} QR images to {target}"


def decode(source, target):
    if source.is_dir():
        stream = (qr.read(p) for p in source.glob("*.png"))
    elif source.suffix.lower() in (".mp4", ".mov"):
        stream = video.read(source)
    else:
        raise ValueError("Expected an MP4, MOV or directory of QR images")
    data = restore(stream)
    with target.open("xb") as output:
        output.write(data)
    return f"Restored {len(data)} bytes to {target}\nVerified SHA-256 {hashlib.sha256(data).hexdigest()}"


def main():
    parser = argparse.ArgumentParser(description="Transfer PDFs using QR images or video")
    commands = parser.add_subparsers(required=True)
    for action, description in [(encode, "PDF to new MP4 or PNG directory"), (decode, "MP4, MOV or PNG directory to new PDF")]:
        command = commands.add_parser(action.__name__, help=description)
        command.add_argument("source", type=Path)
        command.add_argument("-o", "--output", type=Path, required=True)
        command.set_defaults(action=action)
    args = parser.parse_args()
    try:
        print(args.action(args.source, args.output))
    except (ValueError, OSError) as error:
        parser.exit(1, f"qrstream: {error}\n")


if __name__ == "__main__":
    main()
