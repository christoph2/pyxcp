import logging
from copy import deepcopy

import pytest

from pyxcp.cpp_ext.cpp_ext import DaqList, McObject
from pyxcp.daq_stim import DaqProcessor, EntryConsistencyMetadata
from pyxcp.daq_stim.consistency import validate_protected_ranges
from pyxcp.recorder.rekorder import DaqOnlinePolicy, data_types
from pyxcp.tests.test_daq_odt_packing import DAQ_INFO, MockMaster
from pyxcp.transport.transport_ext import FrameCategory


@pytest.mark.parametrize(
    ("data_type", "keyword", "size"),
    [
        ("U8", "ALIGNMENT_BYTE", 1),
        ("I8", "ALIGNMENT_BYTE", 1),
        ("U16", "ALIGNMENT_WORD", 2),
        ("I16", "ALIGNMENT_WORD", 2),
        ("U32", "ALIGNMENT_LONG", 4),
        ("I32", "ALIGNMENT_LONG", 4),
        ("U64", "ALIGNMENT_INT64", 8),
        ("I64", "ALIGNMENT_INT64", 8),
        ("F16", "ALIGNMENT_FLOAT16_IEEE", 2),
        ("F32", "ALIGNMENT_FLOAT32_IEEE", 4),
        ("F64", "ALIGNMENT_FLOAT64_IEEE", 8),
    ],
)
def test_entry_guarantee_checks_type_alignment_and_data_size(data_type, keyword, size):
    if data_type not in data_types():
        pytest.skip(f"{data_type} not available in native build")
    item = McObject("value", 0x1000, 0, 0, data_type)
    assert EntryConsistencyMetadata(size * 8, {keyword: 8}).guarantees_scalar_entry(item)
    assert not EntryConsistencyMetadata(size * 8 - 1, {keyword: 8}).guarantees_scalar_entry(item)
    assert not EntryConsistencyMetadata(None, {keyword: 8}).guarantees_scalar_entry(item)
    assert not EntryConsistencyMetadata(size * 8, {}).guarantees_scalar_entry(item)
    item.address += 1
    assert not EntryConsistencyMetadata(size * 8, {keyword: 8}).guarantees_scalar_entry(item)


@pytest.mark.parametrize(
    ("size", "alignments", "error"),
    [
        (0, {}, ValueError),
        (True, {}, ValueError),
        (-1, {}, ValueError),
        (8, [], TypeError),
        (8, {"ALIGNMENT_WORD": 0}, ValueError),
        (8, {"ALIGNMENT_WORD": True}, ValueError),
        (8, {"ALIGNMENT_UNKNOWN": 1}, ValueError),
    ],
)
def test_invalid_metadata(size, alignments, error):
    with pytest.raises(error):
        EntryConsistencyMetadata(size, alignments)


def test_metadata_copies_and_freezes_alignment_values():
    alignments = {"ALIGNMENT_WORD": 2}
    metadata = EntryConsistencyMetadata(16, alignments)
    alignments["ALIGNMENT_WORD"] = 4
    assert metadata.alignments["ALIGNMENT_WORD"] == 2
    with pytest.raises(TypeError):
        metadata.alignments["ALIGNMENT_WORD"] = 8


@pytest.mark.parametrize(
    ("addresses", "protected", "overlap"),
    [
        ([0x1000, 0x1002, 0x1004], {1}, False),
        ([0x1000, 0x1001, 0x1004], {1}, True),
        ([0x1000, 0x1001, 0x1004], {0}, True),
        ([0x1000, 0x1001, 0x1004], {2}, False),
    ],
)
def test_overlap_validation_only_rejects_protected_ranges(addresses, protected, overlap):
    measurements = [McObject(str(i), address, 0, 0, "U16") for i, address in enumerate(addresses)]
    if overlap:
        with pytest.raises(ValueError, match="overlap"):
            validate_protected_ranges(measurements, protected)
    else:
        validate_protected_ranges(measurements, protected)


def setup_entries(measurements, metadata=None, *, granularity="BYTE", consistency="CONSISTENCY_NONE", entry_limit=4):
    info = deepcopy(DAQ_INFO)
    info["resolution"]["maxOdtEntrySizeDaq"] = entry_limit
    info["channels"] = [{"event_num": 0, "properties": {"consistency": consistency, "daq": True}}]
    daq_list = DaqList("event", 0, False, False, measurements)
    daq = DaqProcessor([daq_list], logger=logging.getLogger("test.daq"))
    daq.pid_off = False
    master = MockMaster()
    master.slaveProperties["maxDto"] = 9
    master.slaveProperties["addressGranularity"] = granularity
    master.getDaqInfo = lambda **kwargs: info
    writes = []
    master.writeDaq = lambda *args: writes.append(args)
    daq.xcp_master = master
    daq.set_parameters = lambda *args: None
    daq.setup(entry_consistency=metadata)
    return daq, daq_list, writes


def test_guaranteed_scalar_entries_are_not_coalesced():
    measurements = [("a", 0x1000, 0, "U16"), ("b", 0x1002, 0, "U16")]
    _, _, baseline = setup_entries(measurements)
    daq, daq_list, protected = setup_entries(measurements, EntryConsistencyMetadata(16, {"ALIGNMENT_WORD": 2}))
    assert baseline == [(0xFF, 4, 0, 0x1000)]
    assert protected == [(0xFF, 2, 0, 0x1000), (0xFF, 2, 0, 0x1002)]
    assert daq_list.headers == [("a", "U16"), ("b", "U16")]

    class Capture(DaqOnlinePolicy):
        def __init__(self):
            super().__init__()
            self.values = []

        def on_daq_list(self, daq_list_num, timestamp0, timestamp1, measurement):
            self.values.append(measurement)

    policy = Capture()
    policy.set_parameters(daq.measurement_params)
    policy.feed(int(FrameCategory.DAQ), 0, 1, b"\x00\x01\x00\x02\x00")
    assert policy.values == [[1, 2]]


def test_short_daq_frame_is_dropped_without_terminating_process():
    measurements = [("a", 0x1000, 0, "U16"), ("b", 0x1002, 0, "U16")]
    daq, _, _ = setup_entries(measurements)

    class Capture(DaqOnlinePolicy):
        def __init__(self):
            super().__init__()
            self.values = []

        def on_daq_list(self, daq_list_num, timestamp0, timestamp1, measurement):
            self.values.append(measurement)

    policy = Capture()
    policy.set_parameters(daq.measurement_params)
    policy.feed(int(FrameCategory.DAQ), 0, 1, b"\x00\x01\x00\x02\x00")
    policy.feed(int(FrameCategory.DAQ), 0, 2, b"\x00\x01\x00\x02")

    assert policy.values == [[1, 2]]


@pytest.mark.parametrize(
    ("metadata", "granularity", "expected"),
    [
        (EntryConsistencyMetadata(8, {"ALIGNMENT_WORD": 2}), "BYTE", [(0xFF, 4, 0, 0x1002)]),
        (EntryConsistencyMetadata(16, {}), "BYTE", [(0xFF, 4, 0, 0x1002)]),
        (EntryConsistencyMetadata(16, {"ALIGNMENT_WORD": 4}), "BYTE", [(0xFF, 2, 0, 0x1002), (0xFF, 2, 0, 0x1004)]),
        (EntryConsistencyMetadata(16, {"ALIGNMENT_WORD": 2}), "WORD", [(0xFF, 4, 0, 0x1002)]),
        (EntryConsistencyMetadata(16, {"ALIGNMENT_WORD": 2}), None, [(0xFF, 4, 0, 0x1002)]),
    ],
)
def test_unknown_or_unproven_entries_do_not_gain_a_guarantee(metadata, granularity, expected):
    # One value is aligned and one isn't when ALIGNMENT_WORD is four.
    measurements = [("a", 0x1002, 0, "U16"), ("b", 0x1004, 0, "U16")]
    _, _, writes = setup_entries(measurements, metadata, granularity=granularity)
    assert writes == expected
    assert not metadata.guarantees_scalar_entry(McObject("a", 0x1002, 0, 0, "U16")) or granularity != "BYTE"


def test_entry_guarantee_does_not_authorize_splitting():
    metadata = EntryConsistencyMetadata(64, {"ALIGNMENT_INT64": 8})
    with pytest.raises(ValueError, match="safe fragmentation"):
        setup_entries([("value", 0x1000, 0, "U64")], metadata, entry_limit=4)


def test_protected_overlapping_measurements_rejected_before_free_daq():
    measurements = [("a", 0x1000, 0, "U32"), ("b", 0x1002, 0, "U16")]
    info = deepcopy(DAQ_INFO)
    info["channels"] = [{"event_num": 0, "properties": {"consistency": "CONSISTENCY_NONE", "daq": True}}]
    daq = DaqProcessor([DaqList("event", 0, False, False, measurements)], logger=logging.getLogger("test.daq"))
    daq.pid_off = False
    master = MockMaster()
    master.slaveProperties["addressGranularity"] = "BYTE"
    master.getDaqInfo = lambda **kwargs: info
    freed = []
    master.freeDaq = lambda: freed.append(True)
    daq.xcp_master = master
    with pytest.raises(ValueError, match="overlap"):
        daq.setup(entry_consistency=EntryConsistencyMetadata(32, {"ALIGNMENT_LONG": 4}))
    assert not freed


@pytest.mark.parametrize(
    ("section", "key", "value"),
    [
        ("keyByte", "addressExtension", "AE_SAME_FOR_ALL_ODT"),
        ("keyByte", "optimisationType", "OM_ODT_TYPE_16"),
        ("resolution", "granularityOdtEntrySizeDaq", 2),
    ],
)
def test_unsupported_entry_constraints_rejected_before_allocation(section, key, value):
    info = deepcopy(DAQ_INFO)
    target = info["processor"]["keyByte"] if section == "keyByte" else info["resolution"]
    target[key] = value
    daq = DaqProcessor([DaqList("event", 0, False, False, [("value", 0x1000, 0, "U16")])], logger=logging.getLogger("test.daq"))
    daq.pid_off = False
    master = MockMaster()
    master.slaveProperties["addressGranularity"] = "BYTE"
    master.getDaqInfo = lambda **kwargs: info
    freed = []
    master.freeDaq = lambda: freed.append(True)
    daq.xcp_master = master
    with pytest.raises(ValueError, match="cannot preserve scalar entry consistency"):
        daq.setup(entry_consistency=EntryConsistencyMetadata(16, {"ALIGNMENT_WORD": 2}))
    assert not freed


def test_protected_entries_do_not_exceed_odt_entry_count():
    info = deepcopy(DAQ_INFO)
    daq = DaqProcessor(
        [DaqList("event", 0, False, False, [(f"m{i}", 0x1000 + i, 0, "U8") for i in range(256)])],
        logger=logging.getLogger("test.daq"),
    )
    daq.pid_off = False
    master = MockMaster()
    master.slaveProperties["addressGranularity"] = "BYTE"
    master.slaveProperties["maxDto"] = 257
    master.getDaqInfo = lambda **kwargs: info
    daq.xcp_master = master
    daq.set_parameters = lambda *args: None
    daq.setup(entry_consistency=EntryConsistencyMetadata(8, {"ALIGNMENT_BYTE": 1}))
    assert [len(odt.entries) for odt in daq.daq_lists[0].measurements_opt] == [255, 1]
