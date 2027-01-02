import argparse
import hashlib
import sys
from pathlib import Path

import av

from . import qr, video
from .receiver import receive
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


def decode(source, target, progress=None):
    if source.is_dir():
        data = restore(qr.read(p) for p in source.glob("*.png"))
    elif source.suffix.lower() in (".mp4", ".mov"):
        with av.open(str(source)) as movie:
            data = receive(video.frames(movie), progress=progress)
    else:
        raise ValueError("Expected an MP4, MOV or directory of QR images")
    return save(data, target)


def scan(source, target):
    if target.exists():
        raise FileExistsError(f"Output already exists: {target}")
    with video.camera(source) as movie:
        data = receive(video.frames(movie), live=True, progress=sys.stderr)
    return save(data, target)


def save(data, target):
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
    camera = commands.add_parser("scan", help="Receive from a live macOS camera at 24 fps")
    camera.add_argument("--camera", type=int, default=0, dest="source")
    camera.add_argument("-o", "--output", type=Path, required=True)
    camera.set_defaults(action=scan)
    args = parser.parse_args()
    try:
        if args.action is decode:
            print(decode(args.source, args.output, progress=sys.stderr))
        else:
            print(args.action(args.source, args.output))
    except KeyboardInterrupt:
        parser.exit(130, "\nScan stopped.\n")
    except (ValueError, OSError, av.FFmpegError) as error:
        parser.exit(1, f"qrstream: {error}\n")


if __name__ == "__main__":
    main()
