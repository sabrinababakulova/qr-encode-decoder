"""Render one full-frame QR packet at a time and recover binary packets from MP4."""
from io import BytesIO

import zxingcpp
from PIL import Image

from . import qr

FPS = 24
SCALE = 16
BORDER = 4
# Version 10 has 57 modules, plus the quiet zone on each side.
SIDE = (57 + 2 * BORDER) * SCALE


def render(packet):
    buffer = BytesIO()
    qr.symbol(packet).save(buffer, kind="png", scale=SCALE, border=BORDER)
    with Image.open(buffer) as image:
        return image.convert("RGB")


def write(packets, target):
    import av

    with target.open("xb") as output:
        try:
            with av.open(output, "w", format="mp4") as movie:
                track = movie.add_stream("libx264", rate=FPS)
                codec = track.codec_context
                codec.width, codec.height = SIDE, SIDE
                codec.pix_fmt = "yuv420p"
                codec.options = {"crf": "12", "preset": "fast", "tune": "stillimage"}
                count = 0
                for packet in packets:
                    frame = av.VideoFrame.from_image(render(packet))
                    movie.mux(track.encode(frame))
                    count += 1
                movie.mux(track.encode())
        except BaseException:
            target.unlink(missing_ok=True)
            raise
    return count


def scan(image):
    for code in zxingcpp.read_barcodes(image, formats=zxingcpp.BarcodeFormat.QRCode):
        yield code.bytes


def frames(movie):
    if not movie.streams.video:
        raise ValueError("No video track")
    start = None
    for frame in movie.decode(video=0):
        # Limit the cost of scanning 4K recordings without changing aspect ratio.
        scale = min(1, 1920 / max(frame.width, frame.height))
        gray = frame.reformat(width=int(frame.width * scale), height=int(frame.height * scale),
                              format="gray")
        plane = gray.planes[0]
        image = Image.frombytes("L", (gray.width, gray.height), bytes(plane),
                                "raw", "L", plane.line_size, 1)
        elapsed = None
        if frame.pts is not None:
            if start is None:
                start = frame.pts
            elapsed = float((frame.pts - start + (getattr(frame, "duration", 0) or 0)) * frame.time_base)
        yield image, elapsed


def camera(index):
    import av

    if index < 0 or "avfoundation" not in av.formats_available:
        raise ValueError("Live scan needs macOS AVFoundation and a nonnegative camera index")
    try:
        return av.open(f"{index}:none", format="avfoundation", mode="r",
                       options={"framerate": str(FPS)})
    except av.FFmpegError as error:
        raise ValueError(f"Cannot open camera {index} at {FPS} fps. Check camera permission "
                         f"and device support. {error}") from error


def read(source):
    import av

    with av.open(str(source)) as movie:
        for image, _ in frames(movie):
            yield from scan(image)
