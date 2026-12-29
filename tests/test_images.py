import unittest
from pathlib import Path
from tempfile import TemporaryDirectory

from PIL import Image

from qrstream import qr
from qrstream.__main__ import decode, encode


class ImageTests(unittest.TestCase):
    def test_binary_packet_rotated(self):
        with TemporaryDirectory() as tmp:
            path = Path(tmp) / "packet.png"
            packet = bytes(range(206))
            qr.write(packet, path)
            with Image.open(path) as image:
                rotated = image.transpose(Image.Transpose.ROTATE_90)
            rotated.save(path)
            self.assertEqual(qr.read(path), packet)

    def test_pdf_and_damaged_png(self):
        with TemporaryDirectory() as tmp:
            source = Path(tmp) / "input.pdf"
            target = Path(tmp) / "output.pdf"
            folder = Path(tmp) / "frames"
            Image.new("RGB", (10, 10), "white").save(source)
            encode(source, folder)
            first = folder / "00000000.png"
            first.rename(folder / "last.png")
            decode(folder, target)
            self.assertEqual(target.read_bytes(), source.read_bytes())
            with self.assertRaises(FileExistsError):
                decode(folder, target)
            damaged = folder / "00000001.png"
            # A one-module error can be repaired by ZXing. Erase the whole symbol.
            Image.new("L", (520, 520), "white").save(damaged)
            failed = Path(tmp) / "failed.pdf"
            with self.assertRaisesRegex(ValueError, "expected one readable QR"):
                decode(folder, failed)
            self.assertFalse(failed.exists())
