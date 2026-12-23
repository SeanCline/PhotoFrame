import importlib.util
import pathlib
import struct
import sys
import types

import pytest

PATH = pathlib.Path(__file__).parent.parent / "tools" / "update_c6.py"


def image(chip=13, desc=0xABCD5432, project=b"network_adapter", size=5000):
    head = bytearray(112)
    head[0] = 0xE9
    struct.pack_into("<H", head, 12, chip)
    struct.pack_into("<I", head, 32, desc)
    head[48:55] = b"2.12.13"
    head[80:80 + len(project)] = project
    return bytes(head) + bytes(i % 251 for i in range(size - 112))


@pytest.fixture
def update(monkeypatch, tmp_path):
    calls = []
    monkeypatch.setitem(sys.modules, "espidf", types.SimpleNamespace(
        hosted_ota_begin=lambda: calls.append("begin"),
        hosted_ota_write=lambda data: calls.append(bytes(data)),
        hosted_ota_end=lambda: calls.append("end")))
    monkeypatch.setitem(sys.modules, "microcontroller", types.SimpleNamespace(
        watchdog=types.SimpleNamespace(mode=1)))
    monkeypatch.setitem(sys.modules, "wifi", types.SimpleNamespace(
        radio=types.SimpleNamespace(version="esp32c6 ESP-Hosted 2.3.2")))
    spec = importlib.util.spec_from_file_location("update_c6", PATH)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    module.FILE = str(tmp_path / "c6.bin")
    module.time = types.SimpleNamespace(sleep=lambda s: None)
    module.calls = calls
    return module


def test_sends_the_whole_image(update):
    data = image()
    pathlib.Path(update.FILE).write_bytes(data)
    update.main()
    assert (update.calls[0], update.calls[-1]) == ("begin", "end")
    assert b"".join(update.calls[1:-1]) == data
    assert max(map(len, update.calls[1:-1])) <= 1500


@pytest.mark.parametrize("data", [
    b"PK\x03\x04" + bytes(200),
    image(chip=18),
    image(desc=0),  # the merged image, which starts with the bootloader
    image(project=b"other"),
])
def test_refuses_the_wrong_file_before_erasing(update, data):
    pathlib.Path(update.FILE).write_bytes(data)
    with pytest.raises(ValueError):
        update.main()
    assert update.calls == []
