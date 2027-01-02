# Phase 4 benchmarks

## Decode the demo

![A 4 by 3 QR grid carrying all 5,827 packets of the sample PDF](docs/qrstream-1mib.gif)

The GIF contains the entire 1 MiB test PDF. It shows all 486 distinct grids from the benchmark MP4 at two grids per second, one fifth of the original speed. The synthetic PDF contains a single page of random pixels.

After [installing QRStream's dependencies](README.md#run), decode the GIF directly from the checkout and check the printed SHA-256 digest.

```sh
.venv/bin/python -m qrstream decode docs/qrstream-1mib.gif --grid 4x3 -o sample.pdf
```

Expected SHA-256 is `c39f71c7e7e97b3879bd7c62cd962f23e68a0f351dd16c75e0cb4e7db3cfd127`.

## 1 MiB playback target

**The receiver recovered 1 MiB after 48.53 seconds of MP4 playback.** It verified all 5,827 packets in one pass and matched the input byte for byte. Useful throughput was 21,605 B/s. This measures a pre-generated video decoded directly from disk. A display and camera may introduce additional losses.

The 1080p video used a 4 × 3 grid, QR version 10-M and 180-byte chunks. At 30 fps, holding each grid for three frames gives ten distinct grids per second. Recovery finished on the first frame of the final grid. Generating the MP4 took 39.76 seconds before playback.

| Cell workers | Decode wall time | Process CPU time | Average CPU | Missing packets |
| ---: | ---: | ---: | ---: | ---: |
| 1 | 5.32 s | 13.97 s | 263% | 0 |
| 4 | 2.93 s | 14.35 s | 489% | 0 |

Four workers finished scanning about 1.8 times faster with slightly more total CPU time. FFmpeg also uses multiple cores. These are individual measurements on an Apple M4 with Python 3.12.12, Segno 1.6.6, Pillow 12.3.0, PyAV 19.1.0 and ZXing-C++ 3.2.3.

[View the raw CSV](docs/benchmarks.csv) for the 1 MiB trial, layout comparison, QR settings and frame loss tests.

### Reproduce the 1 MiB trial

Use any 1,048,576-byte PDF or create the seeded sample below. This produces a one-page image PDF and adds whitespace before the final cross-reference pointer to reach the target size.

```sh
mkdir -p .build
.venv/bin/python - <<'PY'
from io import BytesIO
from random import Random
from PIL import Image

size = 1024 * 1024
image = Image.frombytes("RGB", (1024, 1024), Random(42).randbytes(3 * size))
buffer = BytesIO()
image.save(buffer, format="PDF", quality=90, creationDate=None, modDate=None)
pdf = buffer.getvalue()
assert len(pdf) <= size
offset = pdf.rindex(b"startxref")
with open(".build/sample.pdf", "xb") as output:
    output.write(pdf[:offset] + b"\n" * (size - len(pdf)) + pdf[offset:])
PY
.venv/bin/python -m qrstream benchmark .build/sample.pdf --resolution 1080p \
  --grid 4x3 --fps 30 --hold 3 --workers 1 4
```

## Layout comparison

All five layouts recovered the 15,328-byte demo PDF in one pass at both resolutions with zero missing packets. Each video used 24 fps, one frame per grid and QR version 10-M. Times below use one cell worker. Native resolution affects scanning work and module size. For a fixed layout, playback time is the same at both resolutions.

| Grid | Pixels per module at 1080p / 4K | Playback | Useful B/s | 1080p decode | 4K decode |
| --- | ---: | ---: | ---: | ---: | ---: |
| 1 × 1 | 16 / 33 | 3.625 s | 4,228 | 202 ms | 744 ms |
| 2 × 2 | 8 / 16 | 0.917 s | 16,721 | 78 ms | 229 ms |
| 4 × 3 | 5 / 11 | 0.333 s | 45,984 | 55 ms | 134 ms |
| 6 × 4 | 4 / 8 | 0.167 s | 91,968 | 67 ms | 84 ms |
| 8 × 5 | 3 / 6 | 0.125 s | 122,624 | 63 ms | 124 ms |

The 8 × 5 layout has only three pixels per module at 1080p before any camera scaling. Start physical tests with 4 × 3 since it met the playback target with larger modules and three chances to capture each grid.

## QR settings and frame loss

At 1080p with a 4 × 3 grid, the [profile sweep](README.md#grid-videos-and-benchmarks) tried versions 8, 10 and 12, correction levels M and Q, payloads of 90 and 180 bytes, and rates of 24 and 30 fps. All 14 combinations with enough capacity verified the demo PDF. The other 10 could not fit a full packet. At 30 fps the 90-byte configurations took 0.50 seconds of playback and the 180-byte configurations took 0.27 seconds.

In a separate 30 fps trial, the receiver skipped each frame with probability 0.2 using seed 42. With a one-frame hold, it missed 15 packets on the first pass and completed during pass three at 0.60 seconds. With a three-frame hold it completed on pass one at 0.73 seconds. This single loss sequence illustrates why both pass count and playback time matter. It does not simulate focus, glare, perspective or exposure timing.
