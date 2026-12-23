#!/usr/bin/env python3
"""The Bone Standard: one 1024x1024 picture, written to /output/entry.png.

A red Shiba Inu stands on a wooden step stool behind the café counter
because the counter was not built for a dog his size.  The teal apron
is a size too big, the squint is total, and the milk leaves the steel
pitcher in one thin, unbroken thread.  He is not pouring a heart.
He is not pouring a rosetta.  He is pouring the only shape a Shiba
barista would sign his work with: a bone, drawn big in the foam of a
teal ceramic cup, landing exactly where the stream touches down.

The picture is committed as entry.png beside this file (rendered at
build time and palette-quantised to sit well under the 1 MiB gate).
This program is standard library only.  It walks the PNG chunk by
chunk checking CRCs, reads the IHDR for dimensions, refuses anything
over the gate limits, then publishes the bytes atomically to the
output directory and reads them back to confirm the hash survived.
No image library is needed at run time.
"""

import binascii
import hashlib
import os
import struct
import tempfile

SIGNATURE = b"\x89PNG\r\n\x1a\n"
MAX_BYTES = 1024 * 1024
MAX_SIDE = 1024
EXPECTED = (1024, 1024)


def inspect_png(data):
    """Return (width, height) if data is a whole, gate-legal PNG."""
    if len(data) > MAX_BYTES:
        raise ValueError(f"picture is {len(data)} bytes, over the 1 MiB gate")
    if not data.startswith(SIGNATURE):
        raise ValueError("picture does not start with the PNG signature")
    pos = len(SIGNATURE)
    width = height = None
    seen_idat = False
    seen_iend = False
    while pos < len(data):
        if pos + 8 > len(data):
            raise ValueError("truncated chunk header")
        (length,) = struct.unpack(">I", data[pos:pos + 4])
        kind = data[pos + 4:pos + 8]
        end = pos + 8 + length
        if end + 4 > len(data):
            raise ValueError(f"truncated {kind!r} chunk")
        payload = data[pos + 8:end]
        (stored_crc,) = struct.unpack(">I", data[end:end + 4])
        if binascii.crc32(kind + payload) & 0xFFFFFFFF != stored_crc:
            raise ValueError(f"CRC mismatch in {kind!r} chunk")
        if kind == b"IHDR":
            if length != 13:
                raise ValueError("IHDR is not 13 bytes")
            width, height = struct.unpack(">II", payload[:8])
        elif kind == b"IDAT":
            seen_idat = True
        elif kind == b"IEND":
            seen_iend = True
            pos = end + 4
            break
        pos = end + 4
    if seen_iend and pos != len(data):
        raise ValueError("trailing bytes after IEND; not a whole PNG")
    if width is None or not seen_idat or not seen_iend:
        raise ValueError("picture is missing IHDR, IDAT or IEND")
    if (width, height) != EXPECTED:
        raise ValueError(
            f"picture is {width}x{height}, expected "
            f"{EXPECTED[0]}x{EXPECTED[1]} within the {MAX_SIDE}px gate")
    return width, height


def publish(destination, data):
    """Write data to destination atomically; return its sha256 hex."""
    folder = os.path.dirname(destination) or "."
    os.makedirs(folder, exist_ok=True)
    fd, tmp = tempfile.mkstemp(dir=folder, prefix=".entry-", suffix=".tmp")
    try:
        with os.fdopen(fd, "wb") as handle:
            handle.write(data)
            handle.flush()
            os.fsync(handle.fileno())
        # mkstemp makes the temp file 0600; the judge may read the
        # output as another user, so publish it world-readable.
        os.chmod(tmp, 0o644)
        os.replace(tmp, destination)
    except BaseException:
        try:
            os.unlink(tmp)
        except OSError:
            pass
        raise
    with open(destination, "rb") as handle:
        back = handle.read()
    if back != data:
        raise IOError(
            f"read-back mismatch: {len(back)} of {len(data)} bytes on disk")
    return hashlib.sha256(data).hexdigest()


def main():
    here = os.path.dirname(os.path.abspath(__file__))
    source = os.path.join(here, "entry.png")
    try:
        with open(source, "rb") as handle:
            data = handle.read()
    except FileNotFoundError:
        raise SystemExit(f"missing committed picture: {source}")
    try:
        width, height = inspect_png(data)
    except ValueError as error:
        raise SystemExit(f"refusing to ship a bad picture: {error}")
    out_dir = os.environ.get("OUTPUT_DIR", "/output")
    destination = os.path.join(out_dir, "entry.png")
    digest = publish(destination, data)
    print(f"wrote {destination} ({len(data)} bytes, {width}x{height}, "
          f"sha256 {digest[:16]}...)")


if __name__ == "__main__":
    main()
