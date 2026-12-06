#!/usr/bin/env python
"""Tests for ODT packing in DaqProcessor.setup().

Verifies that `maxOdtEntrySizeDaq` only caps the size of a single ODT entry, while
the per-ODT container capacity is `MAX_DTO - overhead`. Measurements should pack up
to the full container capacity, and the resulting ODT count should grow only when
the data genuinely exceeds one ODT.
"""

import logging
import struct
from copy import deepcopy

import pytest

from pyxcp import types
from pyxcp.cpp_ext.cpp_ext import DaqList

from pyxcp.daq_stim import DaqProcessor
from pyxcp.recorder.rekorder import DaqOnlinePolicy, Deserializer, data_types
from pyxcp.transport.transport_ext import FrameCategory


class AttrDict(dict):
    def __getattr__(self, name):
        return self[name]


# tiny per-entry cap, large DTO.
DAQ_INFO = {
    "valid": {"processor": True, "resolution": True, "events": True},
    "processor": {
        "keyByte": {
            "addressExtension": "AE_DIFFERENT_WITHIN_ODT",
            "identificationField": "IDF_ABS_ODT_NUMBER",
            "optimisationType": "OM_DEFAULT",
        },
        "maxDaq": 2,
        "minDaq": 0,
        "properties": {
            "configType": "DYNAMIC",
            "pidOffSupported": False,
            "prescalerSupported": True,
            "resumeSupported": True,
            "timestampSupported": False,
        },
    },
    "resolution": {
        "granularityOdtEntrySizeDaq": 1,
        "maxOdtEntrySizeDaq": 4,
        "timestampMode": {"fixed": False, "size": "NO_TIME_STAMP", "unit": "DAQ_TIMESTAMP_UNIT_1MS"},
        "timestampTicks": 0,
    },
}

MAX_ODT = 16  # per A2L DAQ_LIST


class MockMaster:
    def __init__(self):
        self.slaveProperties = AttrDict({"maxDto": 255, "supportsDaq": True, "byteOrder": "INTEL", "interleavedMode": False})
        self.alloc_odt_calls = []

    def getDaqInfo(self, include_event_lists=False):
        return DAQ_INFO

    def freeDaq(self):
        pass

    def allocDaq(self, daq_count):
        pass

    def allocOdt(self, daq_num, odt_count):
        self.alloc_odt_calls.append((daq_num, odt_count))

    def allocOdtEntry(self, daq_num, odt_num, entry_count):
        pass

    def setDaqPtr(self, *a, **k):
        pass

    def writeDaq(self, *a, **k):
        pass

    def setDaqListMode(self, *a, **k):
        pass

    def startStopDaqList(self, *a, **k):
        return AttrDict({"firstPid": 0})


def _run_setup(measurements):
    daq_lists = [DaqList("event_1", 0, False, True, measurements)]
    daq = DaqProcessor(daq_lists, logger=logging.getLogger("test.daq"))
    daq.pid_off = False
    daq.xcp_master = MockMaster()
    daq.set_parameters = lambda *a, **k: None
    daq.setup()
    return daq.xcp_master.alloc_odt_calls


def test_small_max_odt_entry_size_does_not_inflate_odt_count():
    """100 non-contiguous 1-byte measurements must pack into a single ODT.

    The entries cannot be merged (addresses are spaced apart), so this exercises
    pure bin-packing. With a 255-byte DTO the container holds far more than 100
    one-byte entries, so a single ODT is expected.
    """
    measurements = [(f"m{i}", 0x1000 + i * 4, 0, "U8") for i in range(100)]
    alloc_odt_calls = _run_setup(measurements)

    assert len(alloc_odt_calls) == 1
    _daq_num, odt_count = alloc_odt_calls[0]
    assert odt_count == 1


def test_measurements_exceeding_one_odt_span_multiple_odts():
    """Measurements that exceed one ODT's capacity must spill into more ODTs.

    The per-ODT container holds MAX_DTO - overhead = 254 bytes, and each entry is
    capped at max_entry_size = min(maxOdtEntrySizeDaq=4, 254) = 4 bytes, so 63
    four-byte entries fit per ODT. Using one more than that (64) must produce a
    second ODT, confirming the ODT count grows only when the data genuinely
    outgrows a single ODT.
    """
    overhead = 1  # IDF_ABS_ODT_NUMBER, no timestamp, no PID_OFF
    container = 255 - overhead
    entry_size = 4
    entries_per_odt = container // entry_size  # 63

    n = entries_per_odt + 1

    measurements = [(f"m{i}", 0x2000 + i * 8, 0, "U32") for i in range(n)]
    alloc_odt_calls = _run_setup(measurements)

    assert len(alloc_odt_calls) == 1
    _daq_num, odt_count = alloc_odt_calls[0]
    expected = -(-n // entries_per_odt)  # ceil(64 / 63) == 2
    assert expected == 2
    assert odt_count == expected


def test_oversized_measurement_is_rejected_before_free_daq():
    daq = DaqProcessor([DaqList("event_1", 0, False, False, [("value", 0x1000, 0, "U64")])], logger=logging.getLogger("test.daq"))
    daq.pid_off = False
    daq.xcp_master = MockMaster()
    freed = []
    daq.xcp_master.freeDaq = lambda: freed.append(True)

    with pytest.raises(ValueError, match="value.*size 8.*ODT entry limit of 4"):
        daq.setup()

    assert not freed


@pytest.mark.parametrize(
    ("consistency", "expected_count"),
    [
        ("CONSISTENCY_DAQ", 2),
        ("CONSISTENCY_EVENTCHANNEL", 2),
        ("CONSISTENCY_ODT", 3),
        ("CONSISTENCY_NONE", 3),
        (None, 3),
    ],
)
def test_repacking_merged_entries_respects_event_consistency(consistency, expected_count):
    info = deepcopy(DAQ_INFO)
    info["resolution"]["maxOdtEntrySizeDaq"] = 5
    info["channels"] = [
        {"event_num": 2, "properties": {"consistency": consistency, "daq": True}},
    ]
    daq_list = DaqList(
        "event_2",
        2,
        False,
        False,
        [("a", 0x1000, 0, "U8"), ("b", 0x1001, 0, "U8"), ("c", 0x1010, 0, "F32"), ("d", 0x1020, 0, "U32")],
    )
    daq = DaqProcessor([daq_list], logger=logging.getLogger("test.daq"))
    daq.pid_off = False
    daq.xcp_master = MockMaster()
    daq.xcp_master.slaveProperties.maxDto = 6
    daq.xcp_master.getDaqInfo = lambda **kwargs: info
    writes = []
    daq.xcp_master.writeDaq = lambda *args: writes.append(args)
    daq.set_parameters = lambda *args: None
    daq.setup()

    assert daq.xcp_master.alloc_odt_calls == [(0, expected_count)]
    assert all(sum(entry.length for entry in odt.entries) <= 5 for odt in daq_list.measurements_opt)
    assert sorted(daq_list.headers) == [("a", "U8"), ("b", "U8"), ("c", "F32"), ("d", "U32")]
    if expected_count == 2:
        assert sorted((size, address) for _, size, _, address in writes) == [
            (1, 0x1000),
            (1, 0x1001),
            (4, 0x1010),
            (4, 0x1020),
        ]
    else:
        assert (0xFF, 2, 0, 0x1000) in writes


@pytest.mark.parametrize(
    ("change", "value"),
    [
        ("addressExtension", "AE_SAME_FOR_ALL_ODT"),
        ("optimisationType", "OM_ODT_TYPE_16"),
        ("granularityOdtEntrySizeDaq", 2),
    ],
)
def test_repacking_requires_supported_ecu_constraints(change, value):
    info = deepcopy(DAQ_INFO)
    info["resolution"]["maxOdtEntrySizeDaq"] = 5
    info["channels"] = [{"event_num": 0, "properties": {"consistency": "CONSISTENCY_DAQ", "daq": True}}]
    target = info["resolution"] if change == "granularityOdtEntrySizeDaq" else info["processor"]["keyByte"]
    target[change] = value
    measurements = [("a", 0x1000, 0, "U8"), ("b", 0x1001, 0, "U8"), ("c", 0x1010, 0, "F32"), ("d", 0x1020, 0, "U32")]
    daq_list = DaqList("event_0", 0, False, False, measurements)
    daq = DaqProcessor([daq_list], logger=logging.getLogger("test.daq"))
    daq.pid_off = False
    daq.xcp_master = MockMaster()
    daq.xcp_master.slaveProperties.maxDto = 6
    daq.xcp_master.getDaqInfo = lambda **kwargs: info
    daq.set_parameters = lambda *args: None
    daq.setup()

    assert daq.xcp_master.alloc_odt_calls == [(0, 3)]


@pytest.mark.parametrize(("byte_order", "format_prefix"), [("INTEL", "<"), ("MOTOROLA", ">")])
def test_repacked_layout_decodes_online_and_after_metadata_round_trip(byte_order, format_prefix):
    info = deepcopy(DAQ_INFO)
    info["resolution"]["maxOdtEntrySizeDaq"] = 5
    info["channels"] = [{"event_num": 0, "properties": {"consistency": "CONSISTENCY_DAQ", "daq": True}}]
    measurements = [("a", 0x1000, 0, "U8"), ("b", 0x1001, 0, "U8"), ("c", 0x1010, 0, "F32"), ("d", 0x1020, 0, "U32")]
    daq_list = DaqList("event_0", 0, False, False, measurements)
    daq = DaqProcessor([daq_list], logger=logging.getLogger("test.daq"))
    daq.pid_off = False
    daq.xcp_master = MockMaster()
    daq.xcp_master.slaveProperties.maxDto = 6
    daq.xcp_master.slaveProperties.byteOrder = byte_order
    daq.xcp_master.getDaqInfo = lambda **kwargs: info
    daq.set_parameters = lambda *args: None
    daq.setup()

    encoded = {
        "a": bytes([11]),
        "b": bytes([22]),
        "c": struct.pack(format_prefix + "f", 1.5),
        "d": struct.pack(format_prefix + "I", 0x12345678),
    }
    expected = {"a": 11, "b": 22, "c": 1.5, "d": 0x12345678}
    frames = [
        bytes([index]) + b"".join(encoded[item.name] for entry in odt.entries for item in entry.components)
        for index, odt in enumerate(daq_list.measurements_opt)
    ]

    class Capture(DaqOnlinePolicy):
        def __init__(self):
            super().__init__()
            self.values = []

        def on_daq_list(self, daq_list_num, timestamp0, timestamp1, measurement):
            self.values.append(measurement)

    params = daq.measurement_params
    for current in (params, Deserializer(params.dumps()[8:]).run()):
        policy = Capture()
        policy.set_parameters(current)
        for index, frame in enumerate(frames):
            policy.feed(int(FrameCategory.DAQ), index, index + 1, frame)
        assert len(policy.values) == 1
        assert dict(zip((name for name, _ in current.daq_lists[0].headers), policy.values[0], strict=True)) == expected


def test_repacking_keeps_original_layout_when_odt_count_is_unchanged():
    info = deepcopy(DAQ_INFO)
    info["resolution"]["maxOdtEntrySizeDaq"] = 5
    info["channels"] = [{"event_num": 0, "properties": {"consistency": "CONSISTENCY_DAQ", "daq": True}}]
    daq_list = DaqList("event_0", 0, False, False, [("a", 0x1000, 0, "U8"), ("b", 0x1001, 0, "U8")])
    daq = DaqProcessor([daq_list], logger=logging.getLogger("test.daq"))
    daq.pid_off = False
    daq.xcp_master = MockMaster()
    daq.xcp_master.slaveProperties.maxDto = 6
    daq.xcp_master.getDaqInfo = lambda **kwargs: info
    daq.set_parameters = lambda *args: None
    daq.setup()

    assert len(daq_list.measurements_opt) == 1
    assert [entry.length for entry in daq_list.measurements_opt[0].entries] == [2]


def test_repacking_preserves_first_odt_timestamp_capacity():
    info = deepcopy(DAQ_INFO)
    info["processor"]["properties"]["timestampSupported"] = True
    info["resolution"]["maxOdtEntrySizeDaq"] = 5
    info["resolution"]["timestampMode"] = {"fixed": True, "size": "S4", "unit": "DAQ_TIMESTAMP_UNIT_1MS"}
    info["resolution"]["timestampTicks"] = 1
    info["channels"] = [{"event_num": 0, "properties": {"consistency": "CONSISTENCY_DAQ", "daq": True}}]
    measurements = [("a", 0x1000, 0, "U8"), ("b", 0x1001, 0, "U8"), ("c", 0x1010, 0, "F32"), ("d", 0x1020, 0, "U32")]
    daq_list = DaqList("event_0", 0, False, True, measurements)
    daq = DaqProcessor([daq_list], logger=logging.getLogger("test.daq"))
    daq.pid_off = False
    daq.xcp_master = MockMaster()
    daq.xcp_master.slaveProperties.maxDto = 6
    daq.xcp_master.getDaqInfo = lambda **kwargs: info
    daq.set_parameters = lambda *args: None
    daq.setup()

    assert daq.xcp_master.alloc_odt_calls == [(0, 3)]
    assert [odt.size for odt in daq_list.measurements_opt] == [1, 5, 5]
    assert [sum(entry.length for entry in odt.entries) for odt in daq_list.measurements_opt] == [1, 5, 4]


def test_packed_daq_is_not_repacked():
    info = deepcopy(DAQ_INFO)
    info["resolution"]["maxOdtEntrySizeDaq"] = 5
    info["channels"] = [{"event_num": 0, "properties": {"consistency": "CONSISTENCY_DAQ", "daq": True}}]
    measurements = [("a", 0x1000, 0, "U8"), ("b", 0x1001, 0, "U8"), ("c", 0x1010, 0, "F32"), ("d", 0x1020, 0, "U32")]
    daq_list = DaqList("event_0", 0, False, False, measurements)
    daq_list.packed_mode = 1
    daq = DaqProcessor([daq_list], logger=logging.getLogger("test.daq"))
    daq.pid_off = False
    daq.xcp_master = MockMaster()
    daq.xcp_master.slaveProperties.maxDto = 6
    daq.xcp_master.getDaqInfo = lambda **kwargs: info
    daq.xcp_master.try_command = lambda *args, **kwargs: (types.TryCommandResult.NOT_IMPLEMENTED, None)
    daq.xcp_master.setDaqPackedMode = lambda **kwargs: None
    daq.set_parameters = lambda *args: None
    daq.setup()

    assert daq.xcp_master.alloc_odt_calls == [(0, 3)]


@pytest.mark.parametrize(
    ("data_type", "fmt"),
    [
        (name, fmt)
        for name, fmt in [
            ("U16", "H"),
            ("I16", "h"),
            ("F16", "e"),
            ("BF16", None),
            ("U32", "I"),
            ("I32", "i"),
            ("F32", "f"),
            ("U64", "Q"),
            ("I64", "q"),
            ("F64", "d"),
        ]
        if name in data_types()
    ],
)
@pytest.mark.parametrize(("byte_order", "format_prefix"), [("INTEL", "<"), ("MOTOROLA", ">")])
@pytest.mark.parametrize("consistency", ["CONSISTENCY_ODT", "CONSISTENCY_DAQ", "CONSISTENCY_EVENTCHANNEL"])
def test_multibyte_values_split_into_entries_and_decode(data_type, fmt, byte_order, format_prefix, consistency):
    info = deepcopy(DAQ_INFO)
    info["resolution"]["maxOdtEntrySizeDaq"] = 1
    info["channels"] = [{"event_num": 0, "properties": {"consistency": consistency, "daq": True}}]
    daq_list = DaqList("event_0", 0, False, False, [("value", 0x1000, 2, data_type)])
    daq = DaqProcessor([daq_list], logger=logging.getLogger("test.daq"))
    daq.pid_off = False
    master = MockMaster()
    master.slaveProperties.byteOrder = byte_order
    master.slaveProperties["addressGranularity"] = "BYTE"
    master.getDaqInfo = lambda **kwargs: info
    allocations = []
    master.allocOdtEntry = lambda *args: allocations.append(args)
    writes = []
    master.writeDaq = lambda *args: writes.append(args)
    daq.xcp_master = master
    daq.set_parameters = lambda *args: None
    daq.setup()

    size = struct.calcsize(fmt) if fmt is not None else 2
    assert allocations == [(0, 0, size)]
    assert writes == [(0xFF, 1, 2, 0x1000 + offset) for offset in range(size)]
    assert daq_list.headers == [("value", data_type)]
    assert daq_list.measurements_opt[0].entries[0].length == size

    class Capture(DaqOnlinePolicy):
        def __init__(self):
            super().__init__()
            self.values = []

        def on_daq_list(self, daq_list_num, timestamp0, timestamp1, measurement):
            self.values.append(measurement)

    params = daq.measurement_params
    for current in (params, Deserializer(params.dumps()[8:]).run()):
        policy = Capture()
        policy.set_parameters(current)
        payload = struct.pack(format_prefix + fmt, 42) if fmt is not None else struct.pack(format_prefix + "H", 0x4228)
        policy.feed(int(FrameCategory.DAQ), 0, 1, b"\x00" + payload)
        assert policy.values == [[42]]


@pytest.mark.parametrize(
    ("consistency", "address_granularity"),
    [
        ("CONSISTENCY_NONE", "BYTE"),
        (None, "BYTE"),
        ("CONSISTENCY_ODT", None),
        ("CONSISTENCY_DAQ", "WORD"),
    ],
)
def test_oversized_value_rejected_without_proven_safe_entry_splitting(consistency, address_granularity):
    info = deepcopy(DAQ_INFO)
    info["channels"] = [{"event_num": 0, "properties": {"consistency": consistency, "daq": True}}]
    daq_list = DaqList("event_0", 0, False, False, [("value", 0x1000, 0, "U64")])
    daq = DaqProcessor([daq_list], logger=logging.getLogger("test.daq"))
    daq.pid_off = False
    master = MockMaster()
    master.slaveProperties["addressGranularity"] = address_granularity
    master.getDaqInfo = lambda **kwargs: info
    freed = []
    master.freeDaq = lambda: freed.append(True)
    daq.xcp_master = master

    with pytest.raises(ValueError, match="safe fragmentation is not available"):
        daq.setup()
    assert not freed


def test_same_odt_fragmentation_rejects_overlapping_measurements_before_allocation():
    info = deepcopy(DAQ_INFO)
    info["channels"] = [{"event_num": 0, "properties": {"consistency": "CONSISTENCY_ODT", "daq": True}}]
    measurements = [("a", 0x1000, 0, "U64"), ("b", 0x1002, 0, "U16")]
    daq = DaqProcessor([DaqList("event_0", 0, False, False, measurements)], logger=logging.getLogger("test.daq"))
    daq.pid_off = False
    master = MockMaster()
    master.slaveProperties["addressGranularity"] = "BYTE"
    master.getDaqInfo = lambda **kwargs: info
    freed = []
    master.freeDaq = lambda: freed.append(True)
    daq.xcp_master = master

    with pytest.raises(ValueError, match="Overlapping measurement"):
        daq.setup()
    assert not freed


def test_value_larger_than_odt_is_not_split_with_only_odt_consistency():
    info = deepcopy(DAQ_INFO)
    info["channels"] = [{"event_num": 0, "properties": {"consistency": "CONSISTENCY_ODT", "daq": True}}]
    daq = DaqProcessor([DaqList("event_0", 0, False, False, [("value", 0x1000, 0, "U64")])], logger=logging.getLogger("test.daq"))
    daq.pid_off = False
    master = MockMaster()
    master.slaveProperties["addressGranularity"] = "BYTE"
    master.slaveProperties["maxDto"] = 6
    master.getDaqInfo = lambda **kwargs: info
    freed = []
    master.freeDaq = lambda: freed.append(True)
    daq.xcp_master = master

    with pytest.raises(ValueError, match="too large"):
        daq.setup()
    assert not freed
