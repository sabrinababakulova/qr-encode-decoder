import argparse
import hashlib
import sys
from contextlib import nullcontext
from dataclasses import asdict
from itertools import product
from pathlib import Path

import av

from . import benchmark, qr, video
from .receiver import receive
from .protocol import packets, restore


def read_pdf(source):
    data = source.read_bytes()
    if not data.startswith(b"%PDF-"):
        raise ValueError("Expected a PDF header")
    return data


def encode(source, target, settings=video.Settings()):
    data = read_pdf(source)
    if target.suffix.lower() == ".mp4":
        count = video.write(packets(data, source.name, settings.payload), target, settings)
        return f"Wrote {count} QR frames at {settings.fps} fps to {target}"
    if settings != video.Settings():
        raise ValueError("Video options require an MP4 destination")
    target.mkdir(parents=True, exist_ok=False)
    for i, packet in enumerate(packets(data, source.name)):
        qr.write(packet, target / f"{i:08d}.png")
    return f"Wrote {i + 1} QR images to {target}"


def decode(source, target, progress=None, *, grid=None, workers=1):
    if source.is_dir():
        if grid or workers != 1:
            raise ValueError("Grid and worker options require an MP4, MOV or GIF")
        data = restore(qr.read(p) for p in source.glob("*.png"))
    elif source.suffix.lower() in (".mp4", ".mov", ".gif"):
        with av.open(str(source)) as movie:
            grid = grid or video.movie_grid(movie)
            frames = video.frames(movie, native=grid != "1x1")
            data = receive(frames, progress=progress, grid=grid, workers=workers)
    else:
        raise ValueError("Expected an MP4, MOV, GIF or directory of QR images")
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


def positive_int(value):
    number = int(value)
    if number < 1:
        raise argparse.ArgumentTypeError("Expected a positive integer")
    return number


def probability(value):
    number = float(value)
    if not 0 <= number <= 1:
        raise argparse.ArgumentTypeError("Expected a probability between 0 and 1")
    return number


def video_options(parser, *, sweep=False):
    defaults = asdict(video.Settings())

    def option(name, **kwargs):
        default = defaults[name]
        parser.add_argument("--" + name, nargs="+" if sweep else None,
                            default=[default] if sweep else default, **kwargs)

    option("version", type=int, help="QR version (1–40)")
    option("error", type=str.upper, choices=("L", "M", "Q", "H"), help="QR error correction")
    option("payload", type=int, help="PDF bytes per data packet")
    option("fps", type=int, help="MP4 frame rate")
    option("hold", type=int, help="Frames per distinct grid")
    option("grid", choices=video.GRIDS, help="Columns x rows")
    option("resolution", type=str.lower, choices=video.RESOLUTIONS, help="Frame dimensions")


def run_benchmark(args, options):
    data = read_pdf(args.source)
    settings = (video.Settings(**dict(zip(options, values)))
                for values in product(*options.values()))
    destination = args.output.open("x", newline="") if args.output else nullcontext(sys.stdout)
    with destination as output:
        return benchmark.run(data, args.source.name, output, settings, args.workers,
                             loops=args.loops, drop_rate=args.drop_rate, seed=args.seed)


def main():
    parser = argparse.ArgumentParser(prog="qrstream", description="Transfer PDFs using QR images or video")
    commands = parser.add_subparsers(dest="command", required=True)
    sender = commands.add_parser("encode", help="PDF to new MP4 or PNG directory")
    reader = commands.add_parser("decode", help="MP4, MOV, GIF or PNG directory to new PDF")
    camera = commands.add_parser("scan", help="Receive from a live macOS camera at 24 fps")
    bench = commands.add_parser("benchmark", help="Compare MP4 settings and write CSV results")
    for command in (sender, reader, bench):
        command.add_argument("source", type=Path)
    for command in (sender, reader, camera, bench):
        command.add_argument("-o", "--output", type=Path, required=command is not bench)
    video_options(sender)
    video_options(bench, sweep=True)
    reader.add_argument("--grid", choices=video.GRIDS, help="Specify the grid or override the MP4 tag")
    reader.add_argument("--workers", type=positive_int, default=1, help="Parallel grid cell scans")
    camera.add_argument("--camera", type=int, default=0)
    bench.add_argument("--workers", nargs="+", type=positive_int, default=[1], help="Grid cell worker counts")
    bench.add_argument("--loops", type=positive_int, default=1, help="Maximum playback passes")
    bench.add_argument("--drop-rate", type=probability, default=0, help="Probability of skipping each frame")
    bench.add_argument("--seed", type=int, default=0, help="Seed for reproducible frame loss")
    args = parser.parse_args()
    try:
        if args.command == "decode":
            print(decode(args.source, args.output, sys.stderr, grid=args.grid, workers=args.workers))
        elif args.command == "scan":
            print(scan(args.camera, args.output))
        else:
            options = {key: getattr(args, key) for key in asdict(video.Settings())}
            if args.command == "encode":
                print(encode(args.source, args.output, video.Settings(**options)))
            elif not run_benchmark(args, options):
                parser.exit(1, "qrstream: No benchmark run verified the PDF\n")
    except KeyboardInterrupt:
        parser.exit(130, "\nStopped.\n")
    except (ValueError, OSError, av.FFmpegError) as error:
        parser.exit(1, f"qrstream: {error}\n")


if __name__ == "__main__":
    main()
