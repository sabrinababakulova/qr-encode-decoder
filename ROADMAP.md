# QRStream roadmap

Transfer a PDF offline from a display to a camera. The receiver should be able to join a looping video at any point, collect packets across passes and save a byte-for-byte copy of the original PDF.

See [README.md](README.md) for setup, CLI commands and the current packet format. Checked tasks have been implemented. Physical camera validation is tracked separately.

## Transmission design

The original proposal used 24 QR codes per frame in a 6 × 4 grid. The camera-tested default remains **one full-screen QR code per frame at 24 fps**. Configurable grids are available for direct MP4 benchmarks.

1. Read the PDF as bytes and compute its SHA-256 digest.
2. Split it into chunks of 180 bytes by default. Add a transfer ID, chunk index, total count, payload length and CRC32 to each packet alongside the protocol signature, version and packet type.
3. Send the filename, file size and digest in a metadata packet. Repeat it on each loop. Consider more frequent metadata and a MIME type for future formats.
4. Encode raw packets with Segno. Preserve the white margin and use whole pixels for each QR module. Write an H.264 MP4 with PyAV.
5. Read video frames with PyAV and decode QR symbols with ZXing-C++. Validate packets, group them by transfer ID and ignore identical duplicates.
6. Reassemble chunks in index order. Verify size and SHA-256 before saving the file.

## Phase 1 — PDF to QR images and back

- [x] Set up Python and dependencies with uv.
- [x] Read PDF bytes, split chunks and serialize packets.
- [x] Generate and decode QR PNGs.
- [x] Reassemble the PDF and verify its digest.
- [x] Test round trips, shuffled packets, duplicates, corruption and missing chunks.

**Done when** the receiver restores the exact PDF using only the PNGs and rejects incomplete transfers.

## Phase 2 — Video generation and decoding

- [x] Render full-screen QR frames and compile them into an MP4.
- [x] Decode packets directly from video without the source images.
- [x] Handle duplicate and out-of-order packets across loops.
- [x] Report progress and missing chunks.
- [x] Add configurable grids for the original multi-code experiment.

**Done when** the MP4 alone is enough to recover the original PDF byte for byte.

## Phase 3 — Physical camera transmission

- [ ] Play the video full screen on a MacBook and record several loops on an iPhone at 24 fps. Keep the entire white margin visible.
- [x] Decode the recording and measure how many unique chunks each pass adds.
- [x] Start recording mid-loop and verify recovery across passes.
- [x] Add continuous macOS camera capture using PyAV and AVFoundation.
- [x] Show completion percentage, missing packets, duplicates and useful bytes per second.
- [ ] Test multiple QR codes per frame with a physical camera.

**Done when** the receiver restores a verified PDF from a recording of a separate screen. Matching frame rates alone do not synchronize exposure with display changes.

**Physical test passed.** Two 1080p iPhone recordings at about 60 fps independently recovered all 87 packets from 24 fps playback. The longer recording collected all 86 data chunks in one pass. The shorter recording collected 84 then 2 across a loop boundary. Both results matched the source PDF byte for byte. A matched 24 fps capture remains a separate experiment.

## Phase 4 — Performance and recovery

- [x] Benchmark QR versions, payload sizes, error correction levels and frame rates.
- [x] Compare 1 × 1, 2 × 2, 4 × 3, 6 × 4 and 8 × 5 layouts at 1080p and 4K.
- [x] Crop individual cells for aligned grid videos.
- [ ] Detect corner markers and correct perspective in camera recordings before cropping.
- [x] Benchmark parallel decoding and measure CPU usage.
- [x] Simulate dropped frames with repeatable loss across playback passes.
- [ ] Test glare, motion blur, autofocus changes and compression.
- [ ] Add Reed–Solomon recovery using an existing library. Try 100 data packets plus 20 recovery packets per group.
- [ ] Compare recovery against simple looping under identical capture conditions.

**Benchmark goal** for the grid experiment is a verified 1 MiB transfer in under a minute. Record time to completion, useful throughput, missed packets and loop count.

**Direct MP4 result.** A 1080p 4 × 3 grid at 30 fps with three frames per grid recovered 1 MiB in 48.53 seconds of playback. All 5,827 packets arrived in one pass at 21,605 useful B/s. A physical screen-to-camera grid test is still outstanding. See [measurements and reproduction steps](BENCHMARKS.md).

### Theoretical throughput

Each QR carries up to 180 file bytes. Rates exclude metadata, recovery packets and missed scans. A grid held for three frames at 30 fps gives 10 distinct grids per second.

| Codes per frame | Distinct frames/s | Payload kB/s | Approximate time for 1 MiB |
| ---: | ---: | ---: | ---: |
| 1 | 5 | 0.90 | 19 min 25 s |
| 1 | 24 | 4.32 | 4 min 3 s |
| 4 | 5 | 3.60 | 4 min 51 s |
| 12 | 10 | 21.60 | 49 s |
| 24 | 10 | 43.20 | 24 s |
| 24 | 15 | 64.80 | 16 s |
| 24 | 30 | 129.60 | 8 s |

## Phase 5 — User interface

- [ ] Add drag-and-drop PDF input, video preview and MP4 download.
- [ ] Build a mobile browser scanner with live transfer statistics.
- [ ] Offer the verified file for download.
- [ ] Support offline use as a progressive web app.
- [ ] Evaluate TypeScript, React and WebAssembly for browser decoding.

**Done when** a user can send and receive a PDF offline without a terminal.

## Phase 6 — Advanced features

- [ ] Support arbitrary file types and multiple files per transfer.
- [ ] Add optional encryption and adaptive compression.
- [ ] Persist incomplete sessions so scanning can resume later.
- [ ] Evaluate fountain codes such as LT or RaptorQ for recovery from different subsets of packets.
- [ ] Compare custom visual encodings with the QR baseline.
