"""QRStream packets. All integers are big-endian."""
import hashlib
import struct
import zlib

CHUNK = 180
HEADER = struct.Struct(">2sBB8sIIH")
VERSION_OFFSET = 2
CHECK = struct.Struct(">I")
META = struct.Struct(">Q32s")
META_V2 = struct.Struct(">Q32sH")
MANIFEST, DATA = 0, 1
# Version 40-L can carry at most 2,953 bytes in QR byte mode.
OVERHEAD = HEADER.size + CHECK.size
MAX_CHUNK = 2953 - OVERHEAD


def pack(kind, transfer, index, total, payload, *, version=1):
    header = HEADER.pack(b"QS", version, kind, transfer, index, total, len(payload))
    return header + CHECK.pack(zlib.crc32(header + payload)) + payload


def unpack(packet):
    if len(packet) < OVERHEAD:
        raise ValueError("Truncated packet")
    magic, version, kind, transfer, index, total, size = HEADER.unpack_from(packet)
    payload = packet[OVERHEAD:]
    if magic != b"QS" or version not in (1, 2) or kind not in (MANIFEST, DATA):
        raise ValueError("Unknown protocol")
    limit = CHUNK if version == 1 else MAX_CHUNK
    if not 0 < size <= limit or len(payload) != size or index >= total:
        raise ValueError("Invalid packet dimensions")
    metadata = META if version == 1 else META_V2
    if kind == MANIFEST and (index != 0 or size < metadata.size):
        raise ValueError("Invalid manifest")
    if zlib.crc32(packet[:HEADER.size] + payload) != CHECK.unpack_from(packet, HEADER.size)[0]:
        raise ValueError("CRC mismatch")
    return kind, transfer, index, total, payload


def packets(data, name, chunk_size=CHUNK):
    if not data.startswith(b"%PDF-"):
        raise ValueError("Expected a PDF header")
    if not 1 <= chunk_size <= MAX_CHUNK:
        raise ValueError(f"Payload must be between 1 and {MAX_CHUNK} bytes")
    digest = hashlib.sha256(data).digest()
    transfer = digest[:8]
    total = (len(data) + chunk_size - 1) // chunk_size
    if chunk_size == CHUNK:
        version, metadata = 1, META.pack(len(data), digest)
    else:
        version, metadata = 2, META_V2.pack(len(data), digest, chunk_size)
    filename = name.encode("utf-8")
    if len(metadata) + len(filename) > min(CHUNK, chunk_size):
        filename = b"document.pdf"
    yield pack(MANIFEST, transfer, 0, total, metadata + filename, version=version)
    for index in range(total):
        start = index * chunk_size
        yield pack(DATA, transfer, index, total, data[start:start + chunk_size], version=version)


def restore(stream):
    chunks = {}
    session = manifest = None
    for packet in stream:
        kind, transfer, index, total, payload = unpack(packet)
        version = packet[VERSION_OFFSET]
        if session is None:
            session = transfer, total, version
        elif session != (transfer, total, version):
            raise ValueError("Mixed transfers")
        if kind == MANIFEST:
            if manifest is not None and manifest != payload:
                raise ValueError("Conflicting metadata")
            manifest = payload
        elif chunks.setdefault(index, payload) != payload:
            raise ValueError(f"Conflicting chunk {index}")

    if manifest is None:
        raise ValueError("Missing metadata QR")
    if version == 1:
        size, digest = META.unpack_from(manifest)
        chunk_size = CHUNK
    else:
        size, digest, chunk_size = META_V2.unpack_from(manifest)
    if (not 1 <= chunk_size <= MAX_CHUNK or transfer != digest[:8]
            or total != (size + chunk_size - 1) // chunk_size):
        raise ValueError("Inconsistent metadata")
    if len(chunks) != total:
        raise ValueError(f"Missing {total - len(chunks)} of {total} chunks")
    if any(len(chunk) != min(chunk_size, size - index * chunk_size)
           for index, chunk in chunks.items()):
        raise ValueError("Inconsistent chunk size")
    data = b"".join(chunks[i] for i in range(total))
    if len(data) != size or hashlib.sha256(data).digest() != digest:
        raise ValueError("File integrity check failed")
    if not data.startswith(b"%PDF-"):
        raise ValueError("Expected a PDF header")
    return data
