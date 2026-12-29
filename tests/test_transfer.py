import unittest

from qrstream.protocol import pack, packets, restore, unpack


class TransferTests(unittest.TestCase):
    data = b"%PDF-1.7\n" + bytes(range(256)) * 2

    def setUp(self):
        self.frames = list(packets(self.data, "résumé.pdf"))

    def test_packet_boundaries(self):
        for size in (179, 180, 181, 360, 361):
            data = self.data[:size]
            self.assertEqual(restore(packets(data, "a.pdf")), data)

    def test_reordered_duplicates(self):
        self.assertEqual(restore(reversed(self.frames * 2)), self.data)

    def test_incomplete(self):
        for subset in (self.frames[1:], self.frames[:-1], []):
            with self.assertRaisesRegex(ValueError, "Missing"):
                restore(subset)

    def test_mixed(self):
        with self.assertRaisesRegex(ValueError, "Mixed"):
            restore(self.frames + list(packets(self.data[:-1], "b.pdf")))

    def test_crc(self):
        broken = bytearray(self.frames[1])
        broken[-1] ^= 1
        with self.assertRaisesRegex(ValueError, "CRC"):
            unpack(broken)

    def test_sha_even_when_crc_valid(self):
        *header, payload = unpack(self.frames[1])
        self.frames[1] = pack(*header, payload[:-1] + b"!")
        with self.assertRaisesRegex(ValueError, "integrity"):
            restore(self.frames)
