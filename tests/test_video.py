from fractions import Fraction
import random
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory

from qrstream import protocol, video
from qrstream.__main__ import decode, encode


class VideoTests(unittest.TestCase):
    data = b"%PDF-1.7\n" + random.Random(42).randbytes(24 * protocol.CHUNK)

    def test_full_frame(self):
        packet = next(protocol.packets(self.data, "in.pdf"))
        image = video.render(packet).convert("L")
        self.assertEqual(image.size, (1040, 1040))
        self.assertEqual(image.point(lambda x: 255 - x).getbbox(), (64, 64, 976, 976))
        self.assertEqual(list(video.scan(image)), [packet])

    def test_mp4_round_trip(self):
        import av

        with TemporaryDirectory() as tmp:
            source = Path(tmp) / "in.pdf"
            target = Path(tmp) / "video.mp4"
            restored = Path(tmp) / "out.pdf"
            source.write_bytes(self.data)
            encode(source, target)
            with self.assertRaises(FileExistsError):
                encode(source, target)

            packets = list(protocol.packets(self.data, source.name))
            with av.open(str(target)) as movie:
                self.assertEqual(movie.streams.video[0].average_rate, 24)
                for i, (frame, packet) in enumerate(zip(movie.decode(video=0), packets, strict=True)):
                    self.assertEqual(frame.pts * frame.time_base, Fraction(i, 24))
                    self.assertEqual((frame.width, frame.height), (1040, 1040))
                    self.assertEqual(list(video.scan(frame.to_image().convert("L"))), [packet])
            decode(target, restored)
            self.assertEqual(restored.read_bytes(), self.data)
