# QRStream

Transfer a PDF offline using QR codes. Encode it as an H.264 MP4 or a folder of PNGs, then recover the original bytes from the files or a camera recording.

<p align="center">
  <a href="BENCHMARKS.md#decode-the-demo"><img src="docs/qrstream-1mib.gif" width="384" alt="A 4 by 3 grid of changing QR codes carrying a complete 1 MiB sample PDF"></a>
  <br>
  <sub>One complete PDF at ⅕ speed · <a href="BENCHMARKS.md#decode-the-demo">Decode this GIF</a></sub>
</p>

**1 MiB in 48.53 seconds of MP4 playback.** Reading the 1080p video directly, QRStream recovered all 5,827 packets in one pass and verified the file byte for byte. [See the benchmarks](BENCHMARKS.md).

## Run

QRStream uses Python 3.12, Segno, Pillow, PyAV (FFmpeg) and ZXing-C++. From this folder, create an environment if needed, then install or update the dependencies.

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

The MP4 alone is sufficient for recovery. By default each 1040 × 1040 frame contains one new QR code at exactly 24 fps. The first frame carries metadata. Each subsequent frame carries up to 180 PDF bytes. Each module is 16 × 16 pixels. The four-module white margin is part of the symbol. H.264 uses CRF 12 and yuv420p.

For a camera test, play full screen at normal speed and record at 24 fps with the entire white margin visible. Matching rates do not synchronize camera exposures with frame changes. Record several loops in one MP4 or MOV so the decoder can collect missing packets across passes. Decode the recording with the same command as above.

For standalone PNGs use a directory as the destination.

```sh
.venv/bin/python -m qrstream encode input.pdf -o frames
.venv/bin/python -m qrstream decode frames -o restored.pdf
cmp input.pdf restored.pdf
.venv/bin/python -m unittest discover -s tests -v
```

For directory transfers, only the PNGs are needed to decode. Filenames and order are irrelevant. Keep one transfer per folder. Each PNG holds raw binary data and may look like gibberish to a phone's text scanner. Treat videos and images as private as the PDF itself.

## Grid videos and benchmarks

For a 1920 × 1080 video with 12 codes per grid and 10 distinct grids per second, run

```sh
.venv/bin/python -m qrstream encode input.pdf -o grid.mp4 \
  --grid 4x3 --resolution 1080p --fps 30 --hold 3
.venv/bin/python -m qrstream decode grid.mp4 -o restored-grid.pdf --workers 4
cmp input.pdf restored-grid.pdf
```

The encoder fills cells left to right, then top to bottom, leaving any unused cells white. Each QR has a four-module margin and an integer scale. The MP4 comment records the grid so the decoder can crop each cell at native resolution. If that tag is lost, supply `decode --grid 4x3` for an aligned, full-frame video. Camera footage with skew or extra surroundings still needs perspective correction for reliable grid cropping.

Use `benchmark` to compare settings on the same PDF. Video settings and `--workers` accept multiple values. Start with a small file because each combination of video settings generates a temporary MP4. Worker counts reuse that file.

```sh
.venv/bin/python -m qrstream benchmark input.pdf --resolution 1080p 4k \
  --grid 1x1 2x2 4x3 6x4 8x5 --workers 1 4 -o grids.csv
.venv/bin/python -m qrstream benchmark input.pdf --resolution 1080p --grid 4x3 \
  --version 8 10 12 --payload 90 180 --error M Q --fps 24 30 -o profiles.csv
.venv/bin/python -m qrstream benchmark input.pdf --resolution 1080p --grid 4x3 \
  --fps 30 --hold 1 3 --drop-rate 0.2 --seed 42 --loops 4 -o loss.csv
```

Omit `-o` to print CSV. The benchmark scans at native resolution until it has every packet or reaches the loop limit. It checks the digest and compares the restored bytes with the input. Rows report `verified`, `incomplete` or `invalid` with a reason for unsupported settings. The command exits nonzero if no run verifies the PDF.

- `playback_s` counts displayed frames through the last required frame or the end of the trial, including simulated drops. `useful_Bps` divides unique PDF bytes by this time.
- `first_pass_missing` and `missing_packets` include metadata. `loops` counts passes started, including a partial final pass. The same seed reproduces frame skips across worker counts.
- `encode_s` and `decode_s` measure local wall time. `cpu_s` covers the decoding process including FFmpeg. Each fully occupied core contributes 100% to `cpu_pct`. Workers scan different cells of the same grid concurrently, so a single code uses one scanner.

See [benchmark results](BENCHMARKS.md) for the 1 MiB experiment and the limits of these measurements.

## Wire format

All integers are big-endian. Each packet contains a 22-byte header (QS, protocol version, kind, first 8 SHA-256 bytes, 32-bit zero-based index, 32-bit data chunk count, 16-bit payload length), a 4-byte CRC32 over the header and payload, then the payload.

- Kind 0 carries the 64-bit file size, 32-byte SHA-256 digest and UTF-8 filename. With the default 180-byte chunks, protocol v1 is unchanged. Names over 140 bytes fall back to document.pdf. The decoder always uses the explicit output path.
- Other `--payload` values select protocol v2, which inserts a 16-bit chunk size between the digest and filename. Long names fall back to document.pdf if the metadata exceeds the smaller of 180 bytes or the chosen chunk size. Both the metadata and a full data packet must fit the selected QR version and error correction level. Older v1 receivers need an update to read v2.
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

Segno encodes the raw packet in byte mode and selects the mask. QR version 10-M is the default. ZXing-C++ reads the binary payload and handles QR error correction. The CLI expects one readable QR per PNG. The PDF check is a header check. File contents are held in memory. The decoder scans each video frame for readable QR codes. It can recover a missed code from another frame if that packet appears again. If no valid packet is found in a frame or grid cell, the receiver retries with a fixed grayscale threshold of 160. Both passes require a valid packet CRC. Two independent 1080p iPhone recordings at approximately 60 fps each restored the same 15,328-byte PDF from single-code 24 fps playback. The shorter recording improved from 83 to 87 unique packets with the retry. Live webcam capture, 24 fps camera recording and grid camera transfers remain unverified.
