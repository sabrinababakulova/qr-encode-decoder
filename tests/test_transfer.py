import unittest

from qrstream.protocol import MAX_CHUNK, META_V2, pack, packets, restore, unpack


class TransferTests(unittest.TestCase):
    data = b"%PDF-1.7\n" + bytes(range(256)) * 2

    def setUp(self):
        self.frames = list(packets(self.data, "résumé.pdf"))

    def test_packet_boundaries(self):
        for size in (179, 180, 181, 360, 361):
            data = self.data[:size]
            self.assertEqual(restore(packets(data, "a.pdf")), data)

    def test_alternate_payload_sizes(self):
        self.assertTrue(all(p[2] == 1 for p in self.frames))
        for chunk_size in (1, 80, 181, 256, MAX_CHUNK):
            with self.subTest(chunk_size=chunk_size):
                stream = list(packets(self.data, "résumé.pdf", chunk_size))
                self.assertTrue(all(p[2] == 2 for p in stream))
                self.assertEqual(META_V2.unpack_from(unpack(stream[0])[-1])[2], chunk_size)
                self.assertEqual(restore(reversed(stream * 2)), self.data)
        for chunk_size in (0, MAX_CHUNK + 1):
            with self.assertRaisesRegex(ValueError, "Payload"):
                next(packets(self.data, "test.pdf", chunk_size))

    def test_mixed_versions_and_wrong_chunk_size(self):
        stream = list(packets(self.data, "résumé.pdf", 181))
        with self.assertRaisesRegex(ValueError, "Mixed"):
            restore([self.frames[0], *stream[1:]])
        *header, payload = unpack(stream[0])
        size, digest, _ = META_V2.unpack_from(payload)
        # Same chunk count and file hash, but the claimed boundaries are wrong.
        stream[0] = pack(*header, META_V2.pack(size, digest, 182), version=2)
        with self.assertRaisesRegex(ValueError, "chunk size"):
            restore(stream)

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
