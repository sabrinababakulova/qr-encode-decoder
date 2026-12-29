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


def read(source):
    import av

    with av.open(str(source)) as movie:
        if not movie.streams.video:
            raise ValueError("MP4 contains no video track")
        for frame in movie.decode(video=0):
            yield from scan(frame.to_image().convert("L"))
