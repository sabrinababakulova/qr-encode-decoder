from fractions import Fraction
import hashlib
from io import StringIO
import random
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory

from qrstream import protocol, video
from qrstream.__main__ import decode, encode


class VideoTests(unittest.TestCase):
    data = b"%PDF-1.7\n" + random.Random(42).randbytes(24 * protocol.CHUNK)

    def test_readme_gif_restores_benchmark_pdf(self):
        demo = Path(__file__).resolve().parents[1] / "docs" / "qrstream-1mib.gif"
        with TemporaryDirectory() as tmp:
            restored = Path(tmp) / "sample.pdf"
            decode(demo, restored, grid="4x3")
            self.assertEqual(restored.stat().st_size, 1024 * 1024)
            self.assertEqual(hashlib.sha256(restored.read_bytes()).hexdigest(),
                             "c39f71c7e7e97b3879bd7c62cd962f23e68a0f351dd16c75e0cb4e7db3cfd127")

    def test_full_frame(self):
        packet = next(protocol.packets(self.data, "in.pdf"))
        image = video.render(packet).convert("L")
        self.assertEqual(image.size, (1040, 1040))
        self.assertEqual(image.point(lambda x: 255 - x).getbbox(), (64, 64, 976, 976))
        self.assertEqual(list(video.scan(image)), [packet])

    def test_grid_tag_timing_and_automatic_decode(self):
        import av

        settings = video.Settings(grid="4x3", resolution="1080p", fps=30, hold=3,
                                  version=12, error="M", payload=240)
        with TemporaryDirectory() as tmp:
            source = Path(tmp) / "in.pdf"
            target = Path(tmp) / "out.mp4"
            restored = Path(tmp) / "restored.pdf"
            source.write_bytes(self.data)  # 20 packets, 2 grids with 4 blank cells.
            encode(source, target, settings)
            with av.open(str(target)) as movie:
                self.assertEqual(video.movie_grid(movie), "4x3")
                self.assertEqual(movie.streams.video[0].average_rate, 30)
                frames = list(movie.decode(video=0))
                self.assertEqual(len(frames), 6)
                for i, frame in enumerate(frames):
                    self.assertEqual(frame.pts * frame.time_base, Fraction(i, 30))
                    self.assertEqual((frame.width, frame.height), (1920, 1080))
            log = StringIO()
            decode(target, restored, log, workers=3)
            self.assertEqual(restored.read_bytes(), self.data)
            self.assertIn("40 duplicates", log.getvalue())
            self.assertIn("inferred pass: 19\n", log.getvalue())

    def test_4k_dense_grid(self):
        with TemporaryDirectory() as tmp:
            source = Path(tmp) / "in.pdf"
            source.write_bytes(self.data * 2)
            movie = Path(tmp) / "dense.mp4"
            output = Path(tmp) / "restored.pdf"
            encode(source, movie, video.Settings(grid="8x5", resolution="4k"))
            decode(movie, output)
            self.assertEqual(output.read_bytes(), source.read_bytes())

    def test_invalid_profile_leaves_no_output(self):
        with TemporaryDirectory() as tmp:
            source = Path(tmp) / "short.pdf"
            source.write_bytes(b"%PDF-")
            movie = Path(tmp) / "invalid.mp4"
            for settings in (video.Settings(error="H"), video.Settings(fps=0),
                             video.Settings(version=41), video.Settings(hold=-1),
                             video.Settings(version=1, payload=1)):
                with self.subTest(settings=settings), self.assertRaises(ValueError):
                    encode(source, movie, settings)
                self.assertFalse(movie.exists())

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
