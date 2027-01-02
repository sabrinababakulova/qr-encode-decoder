"""Measure recovery from real, temporary H.264 transfers."""
import csv
from concurrent.futures import ThreadPoolExecutor
from dataclasses import asdict
from pathlib import Path
from random import Random
from tempfile import TemporaryDirectory
from time import perf_counter, process_time

import av

from . import protocol, video
from .receiver import Receiver


FIELDS = [
    *asdict(video.Settings()), "workers", "loop_limit", "drop_rate", "seed",
    "input_bytes", "mp4_bytes", "encode_s", "total_packets", "first_pass_missing", "missing_packets",
    "loops", "dropped_frames", "playback_s", "useful_Bps", "decode_s", "cpu_s",
    "cpu_pct", "status", "message",
]


def measure(path, data, settings, workers, loops, drop_rate, seed):
    """Scan until verified or out of passes. Dropped frames still cost playback time."""
    receiver = Receiver(settings.grid)
    rng = Random(seed)
    seen = dropped = 0
    total = 1 + (len(data) + settings.payload - 1) // settings.payload
    start = perf_counter()
    cpu_start = process_time()
    with ThreadPoolExecutor(max_workers=workers) as pool:
        for attempt in range(1, loops + 1):
            with av.open(str(path)) as movie:
                for image, _ in video.frames(movie, native=True):
                    seen += 1
                    if drop_rate and rng.random() < drop_rate:
                        dropped += 1
                        continue
                    receiver.add_frame(image, pool.map if workers > 1 else map)
                    if receiver.complete:
                        break
            if attempt == 1:
                first_pass_missing = total - len(receiver.packets)
            if receiver.complete:
                break

    status = "incomplete"
    if receiver.complete:
        if receiver.finish() != data:
            raise ValueError("Restored bytes differ from input")
        status = "verified"
    cpu = process_time() - cpu_start
    elapsed = perf_counter() - start
    playback = seen / settings.fps
    return dict(total_packets=total, first_pass_missing=first_pass_missing,
                missing_packets=total - len(receiver.packets),
                loops=attempt, dropped_frames=dropped, playback_s=round(playback, 6),
                useful_Bps=round(receiver.payload_bytes / playback, 2),
                decode_s=round(elapsed, 6), cpu_s=round(cpu, 6),
                cpu_pct=round(100 * cpu / elapsed, 1), status=status)


def run(data, name, output, settings, workers, *, loops=1, drop_rate=0, seed=0):
    if loops < 1 or min(workers) < 1 or not 0 <= drop_rate <= 1:
        raise ValueError("Loops and workers must be positive and drop rate must be in [0, 1]")
    writer = csv.DictWriter(output, fieldnames=FIELDS)
    writer.writeheader()
    verified = 0
    for config in settings:
        row = dict(**asdict(config), loop_limit=loops, drop_rate=drop_rate, seed=seed,
                   input_bytes=len(data))
        with TemporaryDirectory() as temp:
            path = Path(temp) / "transfer.mp4"
            start = perf_counter()
            try:
                video.write(protocol.packets(data, name, config.payload), path, config)
            except ValueError as error:
                # A matrix can include combinations beyond a QR version's capacity.
                writer.writerow(dict(row, status="invalid", message=str(error)))
                continue
            row.update(encode_s=round(perf_counter() - start, 6), mp4_bytes=path.stat().st_size)
            for count in workers:
                result = measure(path, data, config, count, loops, drop_rate, seed)
                verified += result["status"] == "verified"
                writer.writerow(dict(row, workers=count, **result))
                output.flush()
    return verified
