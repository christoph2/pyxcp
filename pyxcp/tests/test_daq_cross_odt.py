import logging
import struct
from copy import deepcopy

import pytest

from pyxcp.cpp_ext.cpp_ext import DaqList
from pyxcp.daq_stim import DaqProcessor
from pyxcp.recorder.rekorder import DaqOnlinePolicy, Deserializer, XcpLogFileDecoder, _PyXcpLogFileWriter, data_types
from pyxcp.tests.test_daq_odt_packing import DAQ_INFO, MockMaster
from pyxcp.transport.transport_ext import FrameCategory


FORMATS = [
    (name, fmt)
    for name, fmt in [
        ("U16", "H"),
        ("I16", "h"),
        ("F16", "e"),
        ("U32", "I"),
        ("I32", "i"),
        ("F32", "f"),
        ("U64", "Q"),
        ("I64", "q"),
        ("F64", "d"),
    ]
    if name in data_types()
]


class Capture(DaqOnlinePolicy):
    def __init__(self):
        super().__init__()
        self.values = []

    def on_daq_list(self, daq_list_num, timestamp0, timestamp1, measurement):
        self.values.append(measurement)


def setup_cross_odt(
    data_type, size, consistency="CONSISTENCY_DAQ", byte_order="INTEL", reliable_counter=True, measurement_consistency=None
):
    info = deepcopy(DAQ_INFO)
    info["resolution"]["maxOdtEntrySizeDaq"] = size
    info["channels"] = [{"event_num": 0, "properties": {"consistency": consistency, "daq": True}}]
    measurements = [(f"m{i}", 0x1000 + 0x10 * i, 0, data_type) for i in range(3)]
    daq_list = DaqList("event_0", 0, False, False, measurements)
    daq = DaqProcessor([daq_list], logger=logging.getLogger("test.daq"))
    daq.pid_off = False
    master = MockMaster()
    master.slaveProperties["maxDto"] = 1 + size + size // 2
    master.slaveProperties["addressGranularity"] = "BYTE"
    master.slaveProperties["byteOrder"] = byte_order
    master.getDaqInfo = lambda **kwargs: info
    writes = []
    master.writeDaq = lambda *args: writes.append(args)
    daq.xcp_master = master
    daq.set_parameters = lambda *args: None
    daq.setup(reliable_daq_counter=reliable_counter, measurement_consistency=measurement_consistency)
    return daq, daq_list, writes


def make_frames(daq_list, fmt, prefix, values):
    memory = {}
    for measurement, value in zip(daq_list.measurements, values, strict=True):
        raw = struct.pack(prefix + fmt, value)
        memory.update({measurement.address + offset: byte for offset, byte in enumerate(raw)})
    return [
        bytes([index]) + bytes(memory[entry.address + offset] for entry in odt.entries for offset in range(entry.length))
        for index, odt in enumerate(daq_list.measurements_opt)
    ]


@pytest.mark.parametrize(("data_type", "fmt"), FORMATS)
@pytest.mark.parametrize(("byte_order", "prefix"), [("INTEL", "<"), ("MOTOROLA", ">")])
@pytest.mark.parametrize("consistency", ["CONSISTENCY_DAQ", "CONSISTENCY_EVENTCHANNEL"])
def test_cross_odt_fragmentation_and_decode(data_type, fmt, byte_order, prefix, consistency):
    size = struct.calcsize(fmt)
    daq, daq_list, writes = setup_cross_odt(data_type, size, consistency, byte_order)
    assert len(daq_list.measurements_opt) == 2
    assert sum(entry.length for odt in daq_list.measurements_opt for entry in odt.entries) == size * 3
    assert len(writes) == sum(len(odt.entries) for odt in daq_list.measurements_opt)
    assert daq_list.headers == [(f"m{i}", data_type) for i in range(3)]
    frames = make_frames(daq_list, fmt, prefix, [1, 2, 3])
    assert [len(frame) for frame in frames] == [1 + size + size // 2] * 2
    params = daq.measurement_params
    for current in (params, Deserializer(params.dumps()[8:]).run()):
        policy = Capture()
        policy.set_parameters(current)
        for index, frame in enumerate(frames):
            policy.feed(int(FrameCategory.DAQ), index, index + 1, frame)
        assert policy.values == [[1, 2, 3]]


def test_cross_odt_discards_incomplete_and_duplicate_cycles():
    daq, daq_list, _ = setup_cross_odt("U32", 4)
    frames1 = make_frames(daq_list, "I", "<", [10, 20, 30])
    frames2 = make_frames(daq_list, "I", "<", [40, 50, 60])
    policy = Capture()
    policy.set_parameters(daq.measurement_params)
    # A new first ODT supersedes an incomplete cycle.
    for index, frame in enumerate([frames1[0], frames2[0], frames2[1]]):
        policy.feed(int(FrameCategory.DAQ), index, index + 1, frame)
    assert policy.values == [[40, 50, 60]]
    # A truncated frame must invalidate the partial cycle.
    for index, frame in enumerate([frames1[0], frames1[1][:-1], frames2[1], frames2[0], frames2[1]]):
        policy.feed(int(FrameCategory.DAQ), index, index + 5, frame)
    assert policy.values == [[40, 50, 60], [40, 50, 60]]
    # Missing the last ODT of one cycle and the first ODT of the next must
    # not combine fragments even though their ODT numbers appear consecutive.
    policy.feed(int(FrameCategory.DAQ), 10, 10, frames1[0])
    policy.feed(int(FrameCategory.DAQ), 13, 13, frames2[1])
    assert policy.values == [[40, 50, 60], [40, 50, 60]]
    policy.feed(int(FrameCategory.DAQ), 0xFFFF, 14, frames1[0])
    policy.feed(int(FrameCategory.DAQ), 0, 15, frames1[1])
    assert policy.values[-1] == [10, 20, 30]
    policy.feed(int(FrameCategory.DAQ), 1, 16, frames1[0])
    policy.feed(int(FrameCategory.DAQ), 2, 17, b"")
    policy.feed(int(FrameCategory.DAQ), 3, 18, frames2[1])
    assert len(policy.values) == 3


@pytest.mark.parametrize(("consistency", "metadata"), [("CONSISTENCY_DAQ", None), ("CONSISTENCY_NONE", {(0, 2): [0]})])
def test_cross_odt_xmraw_round_trip_immediate_finalize(tmp_path, consistency, metadata):
    daq, daq_list, _ = setup_cross_odt("U32", 4, consistency, measurement_consistency=metadata)
    frames = make_frames(daq_list, "I", "<", [10, 20, 30])
    later_frames = make_frames(daq_list, "I", "<", [40, 50, 60])
    filename = str(tmp_path / "fragmented")
    writer = _PyXcpLogFileWriter(filename, 1, 1, daq.measurement_params.dumps())
    for counter, frame in [(0, frames[0]), (3, later_frames[1]), (4, later_frames[0]), (5, later_frames[1])]:
        writer.add_frame(int(FrameCategory.DAQ), counter, counter + 1, len(frame), frame)
    writer.finalize()

    class Decoder(XcpLogFileDecoder):
        def __init__(self, path):
            super().__init__(path)
            self.values = []

        def on_daq_list(self, daq_list_num, timestamp0, timestamp1, measurement):
            self.values.append(measurement)

    decoder = Decoder(filename + ".xmraw")
    decoder.run()
    assert decoder.values == [[40, 50, 60]]


@pytest.mark.parametrize("consistency", ["CONSISTENCY_ODT", "CONSISTENCY_NONE", None])
def test_cross_odt_disabled_without_daq_level_consistency(consistency):
    daq, daq_list, _ = setup_cross_odt("U32", 4, consistency)
    assert len(daq_list.measurements_opt) == 3
    frames = make_frames(daq_list, "I", "<", [10, 20, 30])
    policy = Capture()
    policy.set_parameters(daq.measurement_params)
    for index, frame in enumerate(frames):
        policy.feed(int(FrameCategory.DAQ), index, index + 1, frame)
    assert policy.values == [[10, 20, 30]]


def test_cross_odt_disabled_without_reliable_counter():
    _, daq_list, _ = setup_cross_odt("U32", 4, reliable_counter=False)
    assert len(daq_list.measurements_opt) == 3


@pytest.mark.parametrize("consistency", ["CONSISTENCY_NONE", "CONSISTENCY_ODT", None])
@pytest.mark.parametrize(("data_type", "fmt"), FORMATS)
@pytest.mark.parametrize(("byte_order", "prefix"), [("INTEL", "<"), ("MOTOROLA", ">")])
def test_measurement_event_guarantee_allows_only_member_to_span_odts(consistency, data_type, fmt, byte_order, prefix):
    size = struct.calcsize(fmt)
    daq, daq_list, _ = setup_cross_odt(data_type, size, consistency, byte_order, measurement_consistency={(0, 2): [0]})
    assert len(daq_list.measurements_opt) == 2
    addresses = [[(entry.address, entry.length) for entry in odt.entries] for odt in daq_list.measurements_opt]
    assert addresses == [
        [(0x1000, size), (0x1020, size // 2)],
        [(0x1010, size), (0x1020 + size // 2, size // 2)],
    ]
    policy = Capture()
    policy.set_parameters(daq.measurement_params)
    for counter, frame in enumerate(make_frames(daq_list, fmt, prefix, [10, 20, 30])):
        policy.feed(int(FrameCategory.DAQ), counter, counter, frame)
    assert policy.values == [[10, 20, 30]]


def test_measurement_guarantee_is_event_specific_and_requires_counter():
    for metadata, counter in [({(0, 2): [1]}, True), ({(0, 2): [0]}, False), ({}, True)]:
        _, daq_list, _ = setup_cross_odt("U32", 4, "CONSISTENCY_NONE", reliable_counter=counter, measurement_consistency=metadata)
        assert len(daq_list.measurements_opt) == 3


def test_measurement_guarantee_is_scoped_per_list_and_event():
    info = deepcopy(DAQ_INFO)
    info["channels"] = [{"event_num": event, "properties": {"consistency": "CONSISTENCY_NONE", "daq": True}} for event in (0, 1)]
    lists = [
        DaqList(f"list{i}", event, False, False, [(f"m{j}", 0x1000 + i * 0x100 + j * 0x10, 0, "U32") for j in range(3)])
        for i, event in enumerate((0, 0, 1))
    ]
    daq = DaqProcessor(lists, logger=logging.getLogger("test.daq"))
    daq.pid_off = False
    master = MockMaster()
    master.slaveProperties["maxDto"] = 7
    master.slaveProperties["addressGranularity"] = "BYTE"
    master.getDaqInfo = lambda **kwargs: info
    daq.xcp_master = master
    daq.set_parameters = lambda *args: None
    daq.setup(reliable_daq_counter=True, measurement_consistency={(0, 2): [0], (1, 2): [0], (2, 2): [0]})
    assert [len(daq_list.measurements_opt) for daq_list in lists] == [2, 2, 3]


@pytest.mark.parametrize("event_properties", [{}, {"daq": False, "consistency": "CONSISTENCY_NONE"}])
def test_measurement_guarantee_requires_proven_daq_capability(event_properties):
    info = deepcopy(DAQ_INFO)
    info["channels"] = [{"event_num": 0, "properties": event_properties}]
    daq_list = DaqList("event_0", 0, False, False, [(f"m{i}", 0x1000 + i * 16, 0, "U32") for i in range(3)])
    daq = DaqProcessor([daq_list], logger=logging.getLogger("test.daq"))
    daq.pid_off = False
    master = MockMaster()
    master.slaveProperties["maxDto"] = 7
    master.slaveProperties["addressGranularity"] = "BYTE"
    master.getDaqInfo = lambda **kwargs: info
    daq.xcp_master = master
    daq.set_parameters = lambda *args: None
    daq.setup(reliable_daq_counter=True, measurement_consistency={(0, 2): [0]})
    assert len(daq_list.measurements_opt) == 3


@pytest.mark.parametrize(
    ("metadata", "error"),
    [
        ([], TypeError),
        ({"m": [0]}, TypeError),
        ({(0, 0): 0}, TypeError),
        ({(0, 0): [True]}, ValueError),
        ({(0, 0): [-1]}, ValueError),
        ({(1, 0): [0]}, ValueError),
        ({(0, 3): [0]}, ValueError),
    ],
)
def test_invalid_measurement_consistency_rejected_before_free_daq(metadata, error):
    daq = DaqProcessor([DaqList("event_0", 0, False, False, [("value", 0x1000, 0, "U32")])], logger=logging.getLogger("test.daq"))
    daq.pid_off = False
    master = MockMaster()
    freed = []
    master.freeDaq = lambda: freed.append(True)
    daq.xcp_master = master
    with pytest.raises(error):
        daq.setup(measurement_consistency=metadata)
    assert not freed


def test_measurement_event_guarantee_can_split_one_value_inside_one_odt_without_counter():
    info = deepcopy(DAQ_INFO)
    info["channels"] = [{"event_num": 0, "properties": {"consistency": "CONSISTENCY_NONE", "daq": True}}]
    daq_list = DaqList("event_0", 0, False, False, [("value", 0x1000, 0, "U64")])
    daq = DaqProcessor([daq_list], logger=logging.getLogger("test.daq"))
    daq.pid_off = False
    master = MockMaster()
    master.slaveProperties["maxDto"] = 9
    master.slaveProperties["addressGranularity"] = "BYTE"
    master.getDaqInfo = lambda **kwargs: info
    writes = []
    master.writeDaq = lambda *args: writes.append(args)
    daq.xcp_master = master
    daq.set_parameters = lambda *args: None
    daq.setup(measurement_consistency={(0, 0): [0]})
    assert writes == [(0xFF, 4, 0, 0x1000), (0xFF, 4, 0, 0x1004)]
    policy = Capture()
    policy.set_parameters(daq.measurement_params)
    policy.feed(int(FrameCategory.DAQ), 0, 1, bytes([0]) + struct.pack("<Q", 123456))
    assert policy.values == [[123456]]


def test_unlisted_oversized_measurement_is_rejected_despite_group_guarantee():
    info = deepcopy(DAQ_INFO)
    info["channels"] = [{"event_num": 0, "properties": {"consistency": "CONSISTENCY_NONE", "daq": True}}]
    daq_list = DaqList("event_0", 0, False, False, [("grouped", 0x1000, 0, "U64"), ("other", 0x2000, 0, "U64")])
    daq = DaqProcessor([daq_list], logger=logging.getLogger("test.daq"))
    daq.pid_off = False
    master = MockMaster()
    master.slaveProperties["maxDto"] = 9
    master.slaveProperties["addressGranularity"] = "BYTE"
    master.getDaqInfo = lambda **kwargs: info
    freed = []
    master.freeDaq = lambda: freed.append(True)
    daq.xcp_master = master
    with pytest.raises(ValueError, match="other.*safe fragmentation"):
        daq.setup(measurement_consistency={(0, 0): [0]}, reliable_daq_counter=True)
    assert not freed


def test_oversized_value_rejected_without_reliable_counter_before_allocation():
    info = deepcopy(DAQ_INFO)
    info["resolution"]["maxOdtEntrySizeDaq"] = 4
    info["channels"] = [{"event_num": 0, "properties": {"consistency": "CONSISTENCY_DAQ", "daq": True}}]
    daq = DaqProcessor([DaqList("event_0", 0, False, False, [("value", 0x1000, 0, "U64")])], logger=logging.getLogger("test.daq"))
    daq.pid_off = False
    master = MockMaster()
    master.slaveProperties["maxDto"] = 5
    master.slaveProperties["addressGranularity"] = "BYTE"
    master.getDaqInfo = lambda **kwargs: info
    freed = []
    master.freeDaq = lambda: freed.append(True)
    daq.xcp_master = master
    with pytest.raises(ValueError):
        daq.setup()
    assert not freed


@pytest.mark.parametrize(
    "layout",
    [
        [(4, [(0, 0, 3)])],
        [(4, [(0, 0, 2), (0, 1, 2)]), (4, [(0, 3, 1)])],
        [(4, [(1, 0, 4)])],
        [(3, [(0, 0, 4)])],
    ],
)
def test_fragment_layout_rejects_invalid_byte_coverage(layout):
    daq_list = DaqList("event_0", 0, False, False, [("value", 0x1000, 0, "U32")])
    with pytest.raises(ValueError):
        daq_list.set_fragment_layout(layout)


def test_cross_odt_with_reduced_first_timestamp_capacity():
    info = deepcopy(DAQ_INFO)
    info["processor"]["properties"]["timestampSupported"] = True
    info["resolution"]["maxOdtEntrySizeDaq"] = 4
    info["resolution"]["timestampMode"] = {"fixed": True, "size": "S4", "unit": "DAQ_TIMESTAMP_UNIT_1MS"}
    info["resolution"]["timestampTicks"] = 1
    info["channels"] = [{"event_num": 0, "properties": {"consistency": "CONSISTENCY_DAQ", "daq": True}}]
    daq_list = DaqList("event_0", 0, False, True, [(f"m{i}", 0x1000 + i * 0x10, 0, "U32") for i in range(3)])
    daq = DaqProcessor([daq_list], logger=logging.getLogger("test.daq"))
    daq.pid_off = False
    master = MockMaster()
    master.slaveProperties["maxDto"] = 7
    master.slaveProperties["addressGranularity"] = "BYTE"
    master.getDaqInfo = lambda **kwargs: info
    daq.xcp_master = master
    daq.set_parameters = lambda *args: None
    daq.setup(reliable_daq_counter=True)

    frames = make_frames(daq_list, "I", "<", [10, 20, 30])
    assert [len(frame) for frame in frames] == [3, 7, 5]
    frames[0] = frames[0][:1] + struct.pack("<I", 12) + frames[0][1:]
    policy = Capture()
    policy.set_parameters(daq.measurement_params)
    for index, frame in enumerate(frames):
        policy.feed(int(FrameCategory.DAQ), index, index + 1, frame)
    assert policy.values == [[10, 20, 30]]
