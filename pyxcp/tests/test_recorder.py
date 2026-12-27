import logging
import sqlite3
import struct
import zipfile
from copy import deepcopy

import pytest

from pyxcp.cpp_ext.cpp_ext import DaqList
from pyxcp.daq_stim import DaqProcessor
from pyxcp.recorder import converter
from pyxcp.recorder.converter import SqliteConverter
from pyxcp.recorder.rekorder import _PyXcpLogFileReader, _PyXcpLogFileWriter
from pyxcp.tests.test_daq_odt_packing import DAQ_INFO, MockMaster
from pyxcp.transport.transport_ext import FrameCategory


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


def test_sqlite_converter_quotes_identifiers(tmp_path, monkeypatch):
    names = ["Engine.speed", "a[0]", "order"]
    info = deepcopy(DAQ_INFO)
    info["channels"] = [{"event_num": 0, "properties": {"consistency": "CONSISTENCY_DAQ", "daq": True}}]
    daq_list = DaqList("Engine.daq", 0, False, False, [(name, 0x1000 + 4 * i, 0, "U32") for i, name in enumerate(names)])
    daq = DaqProcessor([daq_list], logger=logging.getLogger("test.recorder"))
    daq.pid_off = False
    master = MockMaster()
    master.slaveProperties.update(maxDto=64, addressGranularity="BYTE", byteOrder="INTEL")
    master.getDaqInfo = lambda **kwargs: info
    master.writeDaq = lambda *args: None
    daq.xcp_master = master
    daq.set_parameters = lambda *args: None
    daq.setup()
    writer = _PyXcpLogFileWriter(str(tmp_path / "quoted"), 1, 1, daq.measurement_params.dumps())
    frame = struct.pack("<BIII", 0, 1, 2, 3)  # PID 0 and one value per signal
    writer.add_frame(int(FrameCategory.DAQ), 0, 1, len(frame), frame)
    writer.finalize()
    monkeypatch.chdir(tmp_path)  # the converter writes to the current directory

    SqliteConverter("quoted.xmraw").run()

    db = sqlite3.connect("quoted.sq3")
    cursor = db.execute('SELECT * FROM "Engine.daq"')
    assert [column[0] for column in cursor.description] == ["timestamp0", "timestamp1", *names]
    assert [row[2:] for row in cursor] == [(1, 2, 3)]
    db.close()


def test_excel_converter_writes_nan_and_inf(tmp_path, monkeypatch):
    pytest.importorskip("xlsxwriter")
    info = deepcopy(DAQ_INFO)
    info["channels"] = [{"event_num": 0, "properties": {"consistency": "CONSISTENCY_DAQ", "daq": True}}]
    daq_list = DaqList("floats", 0, False, False, [(name, 0x1000 + 4 * i, 0, "F32") for i, name in enumerate("abc")])
    daq = DaqProcessor([daq_list], logger=logging.getLogger("test.recorder"))
    daq.pid_off = False
    master = MockMaster()
    master.slaveProperties.update(maxDto=64, addressGranularity="BYTE", byteOrder="INTEL")
    master.getDaqInfo = lambda **kwargs: info
    master.writeDaq = lambda *args: None
    daq.xcp_master = master
    daq.set_parameters = lambda *args: None
    daq.setup()
    writer = _PyXcpLogFileWriter(str(tmp_path / "floats"), 1, 1, daq.measurement_params.dumps())
    frame = struct.pack("<Bfff", 0, float("nan"), float("inf"), 1.5)  # PID 0 and one value per signal
    writer.add_frame(int(FrameCategory.DAQ), 0, 1, len(frame), frame)
    writer.finalize()
    monkeypatch.chdir(tmp_path)  # the converter writes to the current directory

    converter.ExcelConverter("floats.xmraw").run()

    with zipfile.ZipFile("floats.xlsx") as workbook:
        sheet = workbook.read("xl/worksheets/sheet1.xml").decode()
    assert "#NUM!" in sheet  # NaN
    assert "1/0" in sheet  # infinity
    assert "<v>1.5</v>" in sheet
