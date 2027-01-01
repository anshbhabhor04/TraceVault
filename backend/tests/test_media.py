"""Exercise the Linux geometry decisions with regular fixtures and simulated kernel replies."""

import sys
from types import SimpleNamespace

import pytest
from app import media


@pytest.mark.skipif(sys.platform != "linux", reason="Uses Linux ioctl requests")
@pytest.mark.parametrize(
    "readonly,length,sector,problem",
    [
        (1, 1024, 512, None),
        (0, 1024, 512, "writable source"),
        (1, 2048, 512, "geometry"),
        (1, 1024, 256, "geometry"),
        (1, 1024, 768, "geometry"),
    ],
)
def test_geometry_decisions(tmp_path, monkeypatch, readonly, length, sector, problem):
    import fcntl

    path = tmp_path / "controlled.img"
    data = bytes(range(256)) * 4
    path.write_bytes(data)
    record = {"serial": "TEST", "bytes": len(data), "path": str(path)}
    answers = {0x125E: readonly, 0x80081272: length, 0x1268: sector}

    def ioctl(fd, request, result, mutate):
        assert mutate and fd >= 0
        result[0] = answers[request]

    with monkeypatch.context() as patch:
        patch.setattr(media.stat, "S_ISBLK", lambda _: True)
        patch.setattr(fcntl, "ioctl", ioctl)
        patch.setenv("MAX_IMAGE_GIB", "1")
        metadata = {}
        if problem:
            with pytest.raises(ValueError, match=problem):
                list(media.image(record, metadata))
        else:
            assert b"".join(media.image(record, metadata)) == data
            assert metadata["source_serial"] == "TEST" and metadata["sectors"] == 2
    assert path.read_bytes() == data


def test_imaging_resource_guards(monkeypatch):
    monkeypatch.setenv("MAX_IMAGE_GIB", "0")
    with pytest.raises(ValueError, match="size policy"):
        next(media.image(None, {}))
    monkeypatch.setenv("MAX_IMAGE_GIB", "1")
    monkeypatch.setattr(media.shutil, "disk_usage", lambda _: SimpleNamespace(free=1))
    with pytest.raises(ValueError, match="working space"):
        next(media.image(None, {}))
