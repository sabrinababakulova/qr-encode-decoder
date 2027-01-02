"""Collect packets across incomplete passes of a looping QR video."""
from concurrent.futures import ThreadPoolExecutor
from itertools import islice
from time import monotonic

from .protocol import DATA, MANIFEST, VERSION_OFFSET, restore, unpack
from .video import GRIDS, scan, tiles


def detect(cell):
    return cell, list(scan(cell))


class Receiver:
    def __init__(self, grid="1x1"):
        self.grid = grid
        columns, rows = GRIDS[grid]
        self.per_frame = columns * rows
        self.packets = {}
        self.session = None
        self.duplicates = self.rejected = self.payload_bytes = 0
        self.last_frame = None
        self.pass_counts = [0]

    def add(self, packet):
        try:
            kind, transfer, index, total, payload = unpack(packet)
        except ValueError:
            # Unrelated QR codes and damaged packets may appear in camera footage.
            self.rejected += 1
            return False
        session = transfer, total, packet[VERSION_OFFSET]
        if self.session is None:
            self.session = session
        elif self.session != session:
            raise ValueError("Mixed transfers")

        # Compare frame numbers so a repeated grid does not look like a new pass.
        position = index + 1 if kind == DATA else 0
        frame = position // self.per_frame
        if self.last_frame is not None and frame < self.last_frame:
            self.pass_counts.append(0)
        self.last_frame = frame
        if position in self.packets:
            if self.packets[position] != packet:
                raise ValueError(f"Conflicting packet at position {position}")
            self.duplicates += 1
            return True
        self.packets[position] = packet
        if kind != MANIFEST:
            self.payload_bytes += len(payload)
            self.pass_counts[-1] += 1
        return True

    def add_frame(self, image, map_cells=map):
        if self.per_frame == 1:
            map_cells = map
        # Keep packet accounting in display order even when scans run in parallel.
        for cell, packets in map_cells(detect, tiles(image, self.grid)):
            found = False
            for packet in packets:
                found |= self.add(packet)
            if not found:
                # During display transitions a dark module can appear gray.
                for packet in scan(cell.point(lambda value: 255 if value > 160 else 0)):
                    self.add(packet)

    @property
    def complete(self):
        return self.session is not None and len(self.packets) == self.session[1] + 1

    def status(self, seconds):
        if self.session is None:
            return f"Waiting for QRStream packets | {self.rejected} rejected"
        total = self.session[1] + 1
        count = len(self.packets)
        rate = self.payload_bytes / seconds if seconds > 0 else 0
        return (f"{count}/{total} packets ({count / total:.1%}) | {total-count} missing | "
                f"{self.duplicates} duplicates | {self.rejected} rejected | {rate:.0f} B/s")

    def finish(self):
        if self.session is None:
            raise ValueError("No readable QRStream packets")
        if not self.complete:
            total = self.session[1] + 1
            missing = (i for i in range(total) if i not in self.packets)
            labels = ["metadata" if i == 0 else str(i - 1) for i in islice(missing, 12)]
            suffix = ", ..." if total - len(self.packets) > len(labels) else ""
            raise ValueError(f"Missing metadata or chunk indexes: {', '.join(labels)}{suffix}")
        return restore(self.packets.values())


def receive(frames, *, live=False, progress=None, grid="1x1", workers=1):
    receiver = Receiver(grid)
    started = monotonic()
    last_report = -1
    seconds = 0
    with ThreadPoolExecutor(max_workers=workers) as pool:
        for image, elapsed in frames:
            receiver.add_frame(image, pool.map if workers > 1 else map)
            now = monotonic()
            seconds = now - started if live or elapsed is None else elapsed
            if progress and now - last_report >= 0.5:
                print("\r" + receiver.status(seconds), end="", flush=True, file=progress)
                last_report = now
            if live and receiver.complete:
                break
    if progress:
        print("\r" + receiver.status(seconds), file=progress)
        print("New data chunks per inferred pass:", *receiver.pass_counts, file=progress)
    return receiver.finish()
