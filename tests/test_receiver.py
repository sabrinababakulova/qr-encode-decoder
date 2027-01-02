from io import StringIO
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

import av
from PIL import Image, ImageFilter

from qrstream import protocol, video
from qrstream.__main__ import decode, scan
from qrstream.receiver import Receiver, receive


class ReceiverTests(unittest.TestCase):
    data = b"%PDF-1.7\n" + bytes(range(256)) * 2

    def setUp(self):
        self.packets = list(protocol.packets(self.data, "demo.pdf"))

    def test_threshold_retry_after_unreadable_frame(self):
        frames = [(video.render(packet).convert("L"), None) for packet in self.packets]
        frames[1][0].putpixel((0, 0), 150)
        def detector(image):
            if image.getpixel((0, 0)) == 150:
                return []
            return video.scan(image)

        with patch("qrstream.receiver.scan", side_effect=detector) as scanner:
            self.assertEqual(receive(frames), self.data)
            self.assertEqual(scanner.call_count, len(frames) + 1)
            self.assertEqual(scanner.call_args_list[2].args[0].getpixel((0, 0)), 0)

    def test_noise_and_corruption(self):
        rx = Receiver()
        rx.add(b"https://example.org")
        rx.add(self.packets[1][:-1] + b"x")
        self.assertEqual(rx.rejected, 2)
        with self.assertRaisesRegex(ValueError, "No readable"):
            rx.finish()
        for packet in self.packets:
            rx.add(packet)
        self.assertEqual(rx.finish(), self.data)

    def test_conflict_and_mixed_files(self):
        rx = Receiver()
        rx.add(self.packets[1])
        *header, payload = protocol.unpack(self.packets[1])
        with self.assertRaisesRegex(ValueError, "Conflicting"):
            rx.add(protocol.pack(*header, payload[:-1] + b"!"))
        with self.assertRaisesRegex(ValueError, "Mixed"):
            rx.add(next(protocol.packets(self.data + b"!", "other.pdf")))

    def recording(self, path, sequence):
        with av.open(str(path), "w") as movie:
            track = movie.add_stream("libx264", rate=24, width=960, height=540)
            for i in sequence:
                image = Image.new("RGB", (960, 540), "#292929")
                if i is not None:
                    tile = video.render(self.packets[i]).resize((420, 420))
                    tile = tile.rotate(6, expand=True, fillcolor="#292929")
                    image.paste(tile, (204, 28))
                    image = image.filter(ImageFilter.GaussianBlur(0.8))
                movie.mux(track.encode(av.VideoFrame.from_image(image)))
            movie.mux(track.encode())

    def test_recording_mid_loop_and_missing_frames(self):
        with TemporaryDirectory() as tmp:
            src = Path(tmp) / "camera.MOV"
            out = Path(tmp) / "restored.pdf"
            log = StringIO()
            self.recording(src, [2, None, 0, 1, 2])
            with self.assertRaisesRegex(ValueError, "chunk indexes: 2"):
                decode(src, out, progress=log)
            self.assertFalse(out.exists())
            self.recording(src, [2, None, 0, 1, 2, 3])
            decode(src, out, progress=log)
            self.assertEqual(out.read_bytes(), self.data)
            self.assertIn("inferred pass: 1 2", log.getvalue())
            self.assertIn("1 duplicates", log.getvalue())

    def test_live_stops_on_completion(self):
        with TemporaryDirectory() as tmp:
            src = Path(tmp) / "camera.mov"
            out = Path(tmp) / "restored.pdf"
            self.recording(src, [2, 3, 0, 1, 2])
            with patch("qrstream.video.camera", return_value=av.open(str(src))) as camera:
                with patch("sys.stderr", new_callable=StringIO) as log:
                    scan(0, out)
                camera.assert_called_once_with(0)
                self.assertIn("0 duplicates", log.getvalue())
                self.assertNotIn("1 duplicates", log.getvalue())
            self.assertEqual(out.read_bytes(), self.data)
