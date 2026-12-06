import pytest

from pyxcp.recorder.rekorder import _PyXcpLogFileReader, _PyXcpLogFileWriter


def test_writer_rejects_payload_larger_than_format_length(tmp_path):
    writer = _PyXcpLogFileWriter(str(tmp_path / "oversized"), 1, 1, "")

    with pytest.raises(ValueError, match="16-bit length field"):
        writer.add_frame(1, 0, 0, 65536, b"x" * 65536)

    writer.finalize()


@pytest.mark.parametrize("count", [1, 1000, 10000])
def test_finalize_drains_queued_frames(tmp_path, count):
    filename = str(tmp_path / f"drain_{count}")
    writer = _PyXcpLogFileWriter(filename, 1, 1, "")
    for index in range(count):
        payload = index.to_bytes(4, "little")
        writer.add_frame(6, index, index, len(payload), payload)
    writer.finalize()
    writer.finalize()

    reader = _PyXcpLogFileReader(filename + ".xmraw")
    frames = []
    while (block := reader.next_block()) is not None:
        frames.extend(block)
    assert len(frames) == count
    for index, (category, counter, timestamp, length, payload) in enumerate(frames):
        assert (category, counter, timestamp, length, bytes(payload)) == (6, index, index, 4, index.to_bytes(4, "little"))

    with pytest.raises(RuntimeError, match="finalized"):
        writer.add_frame(6, 0, 0, 0, b"")
