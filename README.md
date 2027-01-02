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
- Kind 1 carries the original bytes. Identical duplicates are accepted. Camera and video scans discard invalid packets so later passes can replace them. PNG decoding remains strict. Incomplete or conflicting transfers fail before any PDF is written.

## Camera transfer

Play the QR video on a separate screen. For the local demo, `demo/camera-test.mp4` contains six passes of the 87-frame sample at 24 fps. Record in normal video mode, keeping the full white border in view. Start partway through playback to test collection across passes. Copy the original recording to the project, then run:

```sh
.venv/bin/python -m qrstream decode demo/recording.MOV -o demo/from-camera.pdf
cmp demo/original.pdf demo/from-camera.pdf
```

For a live macOS camera that supports 24 fps, point it at a separate display and use:

```sh
.venv/bin/python -m qrstream scan --camera 0 -o live.pdf
```

PyAV opens the selected AVFoundation video device without audio. Allow camera access if macOS prompts. Live scanning stops when the transfer is complete. Ctrl+C ends an unfinished scan. The scan keeps packets in memory only.

Progress counts the metadata packet plus all file chunks. Missing chunk indexes start at zero. Rejected packets are readable symbols that fail protocol validation. Frames with no readable QR contribute no packets. Useful B/s counts unique PDF bytes divided by recording time or live elapsed time. Recording analysis scans the entire clip. New chunks per pass are estimates based on decreases in frame index. Skipped loops and out-of-order frames can affect these estimates.

## Scope

Segno encodes the raw packet in QR version 10-M byte mode and selects the mask. ZXing-C++ reads the binary payload and handles QR error correction. The CLI expects one readable QR per PNG. The PDF check is a header check. File contents are held in memory. The decoder scans each video frame for readable QR codes. It can recover a missed code from another frame if that packet appears again. If no valid packet is found, the receiver retries with a fixed grayscale threshold of 160. Both passes require a valid packet CRC. Two independent 1080p iPhone recordings at approximately 60 fps each restored the same 15,328-byte PDF from 24 fps playback. The shorter recording improved from 83 to 87 unique packets with the retry. Live webcam capture and 24 fps camera recording remain unverified.
