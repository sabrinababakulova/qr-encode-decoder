"""Collect packets across incomplete passes of a looping QR video."""
from itertools import islice
from time import monotonic

from .protocol import DATA, MANIFEST, restore, unpack
from .video import scan


class Receiver:
    def __init__(self):
        self.packets = {}
        self.session = None
        self.duplicates = self.rejected = self.payload_bytes = 0
        self.last_position = None
        self.pass_counts = [0]

    def add(self, packet):
        try:
            kind, transfer, index, total, payload = unpack(packet)
        except ValueError:
            # Unrelated QR codes and damaged packets may appear in camera footage.
            self.rejected += 1
            return False
        if self.session is None:
            self.session = (transfer, total)
        elif self.session != (transfer, total):
            raise ValueError("Mixed transfers")

        # Frame zero is the manifest. A backwards jump suggests a loop boundary.
        position = index + 1 if kind == DATA else 0
        if self.last_position is not None and position < self.last_position:
            self.pass_counts.append(0)
        self.last_position = position
        if position in self.packets:
            if self.packets[position] != packet:
                raise ValueError(f"Conflicting packet at frame {position}")
            self.duplicates += 1
            return True
        self.packets[position] = packet
        if kind != MANIFEST:
            self.payload_bytes += len(payload)
            self.pass_counts[-1] += 1
        return True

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


def receive(frames, *, live=False, progress=None):
    receiver = Receiver()
    started = monotonic()
    last_report = -1
    seconds = 0
    for image, elapsed in frames:
        found = False
        for packet in scan(image):
            found |= receiver.add(packet)
        if not found:
            # During display transitions a dark module can appear gray.
            # Retry with a higher white threshold, still checking every CRC.
            for packet in scan(image.point(lambda value: 255 if value > 160 else 0)):
                receiver.add(packet)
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
