"""QRStream v1. All integers are big-endian."""
import hashlib
import struct
import zlib

CHUNK = 180
HEADER = struct.Struct(">2sBB8sIIH")
CHECK = struct.Struct(">I")
META = struct.Struct(">Q32s")
MANIFEST, DATA = 0, 1


def pack(kind, transfer, index, total, payload):
    header = HEADER.pack(b"QS", 1, kind, transfer, index, total, len(payload))
    return header + CHECK.pack(zlib.crc32(header + payload)) + payload


def unpack(packet):
    if len(packet) < HEADER.size + CHECK.size:
        raise ValueError("Truncated packet")
    magic, version, kind, transfer, index, total, size = HEADER.unpack_from(packet)
    payload = packet[HEADER.size + CHECK.size:]
    if magic != b"QS" or version != 1 or kind not in (MANIFEST, DATA):
        raise ValueError("Unknown protocol")
    if not 0 < size <= CHUNK or len(payload) != size or index >= total:
        raise ValueError("Invalid packet dimensions")
    if kind == MANIFEST and (index != 0 or size < META.size):
        raise ValueError("Invalid manifest")
    if zlib.crc32(packet[:HEADER.size] + payload) != CHECK.unpack_from(packet, HEADER.size)[0]:
        raise ValueError("CRC mismatch")
    return kind, transfer, index, total, payload


def packets(data, name):
    if not data.startswith(b"%PDF-"):
        raise ValueError("Expected a PDF header")
    digest = hashlib.sha256(data).digest()
    transfer = digest[:8]
    total = (len(data) + CHUNK - 1) // CHUNK
    filename = name.encode("utf-8")
    if len(filename) > CHUNK - META.size:
        filename = b"document.pdf"
    yield pack(MANIFEST, transfer, 0, total, META.pack(len(data), digest) + filename)
    for index in range(total):
        start = index * CHUNK
        yield pack(DATA, transfer, index, total, data[start:start + CHUNK])


def restore(stream):
    chunks = {}
    session = manifest = None
    for packet in stream:
        kind, transfer, index, total, payload = unpack(packet)
        if session is None:
            session = transfer, total
        elif session != (transfer, total):
            raise ValueError("Mixed transfers")
        if kind == MANIFEST:
            if manifest is not None and manifest != payload:
                raise ValueError("Conflicting metadata")
            manifest = payload
        elif chunks.setdefault(index, payload) != payload:
            raise ValueError(f"Conflicting chunk {index}")

    if manifest is None:
        raise ValueError("Missing metadata QR")
    size, digest = META.unpack_from(manifest)
    if transfer != digest[:8] or total != (size + CHUNK - 1) // CHUNK:
        raise ValueError("Inconsistent metadata")
    if len(chunks) != total:
        raise ValueError(f"Missing {total - len(chunks)} of {total} chunks")
    data = b"".join(chunks[i] for i in range(total))
    if len(data) != size or hashlib.sha256(data).digest() != digest:
        raise ValueError("File integrity check failed")
    if not data.startswith(b"%PDF-"):
        raise ValueError("Expected a PDF header")
    return data
