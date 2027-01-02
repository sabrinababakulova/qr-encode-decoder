"""Encode one binary transfer packet per PNG and read its raw bytes."""

import segno
import zxingcpp
from PIL import Image


def symbol(packet, version=10, error="M"):
    try:
        return segno.make_qr(packet, mode="byte", version=version, error=error, boost_error=False)
    except segno.DataOverflowError as exc:
        raise ValueError(f"Packet of {len(packet)} bytes exceeds QR {version}-{error} capacity") from exc


def write(packet, path):
    symbol(packet).save(str(path), scale=8, border=4)


def read(path):
    with Image.open(path) as image:
        codes = zxingcpp.read_barcodes(image.convert("L"), formats=zxingcpp.BarcodeFormat.QRCode)
    if len(codes) != 1:
        raise ValueError(f"{path}: expected one readable QR code, found {len(codes)}")
    return codes[0].bytes
