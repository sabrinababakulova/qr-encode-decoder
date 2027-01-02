"""Render and scan full-frame or tiled QR video."""
from dataclasses import dataclass
from itertools import batched

import av
import zxingcpp
from PIL import Image, ImageOps

from . import protocol, qr

FPS = 24
BORDER = 4
SIDE = 1040
GRIDS = {"1x1": (1, 1), "2x2": (2, 2), "4x3": (4, 3), "6x4": (6, 4), "8x5": (8, 5)}
RESOLUTIONS = {"square": (SIDE, SIDE), "1080p": (1920, 1080), "4k": (3840, 2160)}
GRID_TAG = "QRStream grid "


def cells(size, grid):
    """Use the same row-major pixel boundaries for rendering and scanning."""
    width, height = size
    columns, rows = GRIDS[grid]
    for y in range(rows):
        for x in range(columns):
            yield (x * width // columns, y * height // rows,
                   (x + 1) * width // columns, (y + 1) * height // rows)


def tiles(image, grid):
    if grid == "1x1":
        yield image
    else:
        for box in cells(image.size, grid):
            yield image.crop(box)


@dataclass(frozen=True)
class Settings:
    version: int = 10
    error: str = "M"
    payload: int = protocol.CHUNK
    fps: int = FPS
    hold: int = 1
    grid: str = "1x1"
    resolution: str = "square"

    @property
    def size(self):
        return RESOLUTIONS[self.resolution]

    @property
    def scale(self):
        columns, rows = GRIDS[self.grid]
        modules = 17 + 4 * self.version + 2 * BORDER
        return min(self.size[0] // columns, self.size[1] // rows) // modules

    def validate(self):
        if self.grid not in GRIDS or self.resolution not in RESOLUTIONS:
            raise ValueError("Unsupported video grid or resolution")
        if not 1 <= self.version <= 40 or self.error not in ("L", "M", "Q", "H"):
            raise ValueError("Expected QR version 1–40 and error correction L, M, Q or H")
        if self.fps < 1 or self.hold < 1:
            raise ValueError("Frame rate and hold must be positive")
        if not 1 <= self.payload <= protocol.MAX_CHUNK:
            raise ValueError(f"Payload must be between 1 and {protocol.MAX_CHUNK} bytes")
        if self.scale < 1:
            raise ValueError("Grid cells are too small for the QR version and quiet zone")
        # Even a short input must fit the requested full data packet.
        try:
            qr.symbol(bytes(protocol.OVERHEAD + self.payload), self.version, self.error)
        except ValueError as error:
            raise ValueError(f"QR {self.version}-{self.error} cannot fit {self.payload} "
                             f"payload bytes plus {protocol.OVERHEAD} packet bytes") from error


def render(packet, settings=Settings()):
    symbol = qr.symbol(packet, settings.version, settings.error)
    side = len(symbol.matrix)
    modules = Image.frombytes("L", (side, side), b"".join(symbol.matrix))
    tile = ImageOps.expand(modules.point(lambda bit: 0 if bit else 255), BORDER, fill=255)
    pixels = tile.width * settings.scale
    return tile.resize((pixels, pixels), Image.Resampling.NEAREST).convert("RGB")


def layout(batch, settings):
    image = Image.new("RGB", settings.size, "white")
    for packet, (left, top, right, bottom) in zip(batch, cells(settings.size, settings.grid)):
        tile = render(packet, settings)
        image.paste(tile, ((left + right - tile.width) // 2, (top + bottom - tile.height) // 2))
    return image


def write(packets, target, settings=Settings()):
    settings.validate()
    columns, rows = GRIDS[settings.grid]
    with target.open("xb") as output:
        try:
            with av.open(output, "w", format="mp4") as movie:
                if settings.grid != "1x1":
                    movie.metadata["comment"] = GRID_TAG + settings.grid
                track = movie.add_stream("libx264", rate=settings.fps)
                codec = track.codec_context
                codec.width, codec.height = settings.size
                codec.pix_fmt = "yuv420p"
                codec.options = {"crf": "12", "preset": "fast", "tune": "stillimage"}
                count = 0
                for batch in batched(packets, columns * rows):
                    frame = av.VideoFrame.from_image(layout(batch, settings))
                    for _ in range(settings.hold):
                        frame.pts = count
                        movie.mux(track.encode(frame))
                        count += 1
                movie.mux(track.encode())
        except BaseException:
            target.unlink(missing_ok=True)
            raise
    return count


def movie_grid(movie):
    comment = movie.metadata.get("comment", "")
    grid = comment.removeprefix(GRID_TAG)
    return grid if comment.startswith(GRID_TAG) and grid in GRIDS else "1x1"


def scan(image):
    for code in zxingcpp.read_barcodes(image, formats=zxingcpp.BarcodeFormat.QRCode):
        yield code.bytes


def frames(movie, *, native=False):
    if not movie.streams.video:
        raise ValueError("No video track")
    start = None
    for frame in movie.decode(video=0):
        # Limit the cost of scanning 4K recordings without changing aspect ratio.
        scale = 1 if native else min(1, 1920 / max(frame.width, frame.height))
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
    if index < 0 or "avfoundation" not in av.formats_available:
        raise ValueError("Live scan needs macOS AVFoundation and a nonnegative camera index")
    try:
        return av.open(f"{index}:none", format="avfoundation", mode="r",
                       options={"framerate": str(FPS)})
    except av.FFmpegError as error:
        raise ValueError(f"Cannot open camera {index} at {FPS} fps. Check camera permission "
                         f"and device support. {error}") from error


def read(source):
    with av.open(str(source)) as movie:
        grid = movie_grid(movie)
        for image, _ in frames(movie, native=grid != "1x1"):
            for cell in tiles(image, grid):
                yield from scan(cell)
