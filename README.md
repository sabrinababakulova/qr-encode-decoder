# QRStream

Transfer a PDF through a local H.264 MP4 or a directory of QR PNGs. Python 3.12 uses Segno to generate QR codes, Pillow to load images, PyAV (FFmpeg) to write and read video, and ZXing-C++ to recover raw packets.

## Run

From this folder, create an environment if needed, then install or update the dependencies.

```sh
test -d .venv || uv venv --python 3.12
uv pip install -r requirements.txt
```

Choose a new destination. Existing outputs are protected. An output ending in `.mp4` selects video.

```sh
.venv/bin/python -m qrstream encode input.pdf -o transfer.mp4
.venv/bin/python -m qrstream decode transfer.mp4 -o recovered.pdf
cmp input.pdf recovered.pdf
```

The MP4 alone is sufficient for recovery. Each 1040 × 1040 frame contains one new QR code at exactly 24 fps. The first frame carries metadata. Each subsequent frame carries up to 180 PDF bytes. Each module is 16 × 16 pixels. The four-module white margin is part of the symbol. H.264 uses CRF 12 and yuv420p.

For a camera test, play full screen at normal speed and record at 24 fps with the entire white margin visible. Matching rates do not synchronize camera exposures with frame changes. Record several loops in one MP4 or MOV so the decoder can collect missing packets across passes. Decode the recording with the same command as above.

For standalone PNGs use a directory as the destination.

```sh
.venv/bin/python -m qrstream encode input.pdf -o frames
.venv/bin/python -m qrstream decode frames -o restored.pdf
cmp input.pdf restored.pdf
.venv/bin/python -m unittest discover -s tests -v
```

For directory transfers, only the PNGs are needed to decode. Filenames and order are irrelevant. Keep one transfer per folder. Each PNG holds raw binary data and may look like gibberish to a phone's text scanner. Treat videos and images as private as the PDF itself.

## Wire format

All integers are big-endian. Each packet contains a 22-byte header (QS, version 1, kind, first 8 SHA-256 bytes, 32-bit zero-based index, 32-bit data chunk count, 16-bit payload length), a 4-byte CRC32 over the header and payload, then at most 180 payload bytes.

- Kind 0 carries the 64-bit file size, 32-byte SHA-256 digest and UTF-8 filename. Names over 140 bytes fall back to document.pdf. The decoder always uses the explicit output path.
- Kind 1 carries the original bytes. Identical duplicates are accepted. Missing, conflicting or corrupt packets abort decoding before any output is created.

## Scope

Segno encodes the raw packet in QR version 10-M byte mode and selects the mask. ZXing-C++ reads the binary payload and handles QR error correction. The CLI expects one readable QR per PNG. The PDF check is a header check. File contents are held in memory. The decoder scans each video frame for readable QR codes. It can recover a missed code from another frame if that packet appears again. Live camera capture and reliability on recordings of a screen remain untested.
