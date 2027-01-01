"""Whole-source reads. Only an operator-controlled manifest can select a path."""

import array
import json
import os
import re
import shutil
import stat
import tempfile
from contextlib import contextmanager
from pathlib import Path

from .db import DATA


def sources(cid):
    config = os.getenv("MEDIA_MANIFEST")
    if not config or os.getenv("DEMO_LOGIN") == "true":
        return {}
    entries = json.loads(Path(config).read_text())
    return {
        k: v
        for k, v in entries.items()
        if re.fullmatch(r"[a-zA-Z0-9_-]{1,60}", k)
        and v.get("case_id") == cid
        and v.get("serial")
    }


def selected(d):
    record = sources(d.case_id).get(d.resource)
    if not record or record["serial"] != d.identifier:
        raise ValueError(
            "Choose an operator-approved source and enter its matching serial."
        )
    return record


@contextmanager
def open_source(record):
    if record is None:
        with tempfile.TemporaryFile() as src:
            for n in range(2048):
                src.write(
                    f"TRACEVAULT SIMULATED SECTOR {n:08d}".encode().ljust(512, b"\x00")
                )
            src.seek(0)
            yield src, 1048576, 512, "Synthetic medium"
        return
    import fcntl

    path = Path(record["path"])
    if not path.is_absolute():
        raise ValueError("Media mapping must be absolute")
    with os.fdopen(
        os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK), "rb", buffering=0
    ) as src:
        st = os.fstat(src.fileno())
        if not stat.S_ISBLK(st.st_mode):
            raise ValueError("Expected a read-only block device")

        def query(request, kind):
            buf = array.array(kind, [0])
            fcntl.ioctl(src.fileno(), request, buf, True)
            return buf[0]

        if query(0x125E, "i") != 1:
            raise ValueError("Operating system reports a writable source")
        length = query(0x80081272, "Q")
        sector = query(0x1268, "i")
        if length != record["bytes"] or length <= 0 or sector < 512 or length % sector:
            raise ValueError("Media geometry does not match the approved device")
        yield src, length, sector, "Linux read-only block device"


def read_all(src, length):
    remaining = length
    while remaining:
        block = src.read(min(4 * 1024 * 1024, remaining))
        if not block:
            raise ValueError("Incomplete read")
        remaining -= len(block)
        yield block
    if src.read(1):
        raise ValueError("Source larger than declared size")


def image(record, metadata):
    with open_source(record) as (src, length, sector, medium):
        if length > int(os.getenv("MAX_IMAGE_GIB", "64")) * 1024**3:
            raise ValueError("Imaging size policy exceeded")
        if shutil.disk_usage(DATA).free < length * 2 + 64 * 1024**2:
            raise ValueError("Insufficient working space")
        metadata.update(
            medium=medium,
            expected_bytes=length,
            sector_bytes=sector,
            sectors=length // sector,
            source_serial=record["serial"] if record else "SIM-RAW",
            read_errors=0,
        )
        yield from read_all(src, length)
