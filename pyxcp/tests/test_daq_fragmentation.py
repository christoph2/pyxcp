import struct

import pytest

from pyxcp.cpp_ext.cpp_ext import McObject
from pyxcp.daq_stim.optimize.fragmentation import SamplingConsistency, plan_fragments
from pyxcp.recorder.rekorder import data_types


MULTIBYTE_TYPES = [
    (name, size, fmt)
    for name, size, fmt in [
        ("U16", 2, "H"),
        ("I16", 2, "h"),
        ("F16", 2, "e"),
        ("BF16", 2, None),
        ("U32", 4, "I"),
        ("I32", 4, "i"),
        ("F32", 4, "f"),
        ("U64", 8, "Q"),
        ("I64", 8, "q"),
        ("F64", 8, "d"),
    ]
    if name in data_types()
]


@pytest.mark.parametrize(("data_type", "size", "fmt"), MULTIBYTE_TYPES)
@pytest.mark.parametrize("byte_order", ["<", ">"])
def test_fragment_plan_covers_all_bytes_of_every_multibyte_scalar(data_type, size, fmt, byte_order):
    measurements = [McObject(f"value{i}", 0x1000 + i * 0x10, 0, 0, data_type) for i in range(3)]
    odts = plan_fragments(
        measurements,
        consistency=SamplingConsistency.DAQ,
        max_entry_size=size,
        odt_capacity=size + size // 2,
        first_odt_capacity=size + size // 2,
    )

    assert len(odts) == 2
    assert all(odt.residual_capacity == 0 for odt in odts)
    values = [1, 2, 3]
    source = [
        struct.pack(byte_order + fmt, value) if fmt is not None else value.to_bytes(size, "little" if byte_order == "<" else "big")
        for value in values
    ]
    reconstructed = [bytearray(size) for _ in measurements]
    coverage = [bytearray(size) for _ in measurements]
    for odt in odts:
        for fragment in odt.entries:
            assert fragment.address == measurements[fragment.measurement_index].address + fragment.offset
            start = fragment.offset
            end = start + fragment.length
            reconstructed[fragment.measurement_index][start:end] = source[fragment.measurement_index][start:end]
            for byte_index in range(start, end):
                coverage[fragment.measurement_index][byte_index] += 1
    assert coverage == [bytearray(b"\x01" * size) for _ in measurements]
    assert reconstructed == source
    if fmt is not None:
        assert [struct.unpack(byte_order + fmt, item)[0] for item in reconstructed] == values
    assert any(fragment.offset != 0 for odt in odts for fragment in odt.entries)


@pytest.mark.parametrize("consistency", [SamplingConsistency.UNKNOWN, SamplingConsistency.NONE])
def test_unproven_consistency_never_splits_values(consistency):
    measurements = [McObject(f"v{i}", 0x1000 + i * 8, 0, 0, "U32") for i in range(3)]
    odts = plan_fragments(measurements, consistency=consistency, max_entry_size=4, odt_capacity=6, first_odt_capacity=6)
    assert len(odts) == 3
    assert all(fragment.length == 4 and fragment.offset == 0 for odt in odts for fragment in odt.entries)
    with pytest.raises(ValueError, match="single entry"):
        plan_fragments(measurements, consistency=consistency, max_entry_size=2, odt_capacity=6, first_odt_capacity=6)


def test_odt_consistency_only_splits_a_value_within_same_odt():
    measurements = [McObject("v", 0x1000, 0, 0, "U64")]
    odts = plan_fragments(measurements, consistency=SamplingConsistency.ODT, max_entry_size=3, odt_capacity=8, first_odt_capacity=8)
    assert [(entry.offset, entry.length) for entry in odts[0].entries] == [(0, 3), (3, 3), (6, 2)]
    with pytest.raises(ValueError, match="one ODT"):
        plan_fragments(measurements, consistency=SamplingConsistency.ODT, max_entry_size=3, odt_capacity=7, first_odt_capacity=7)


@pytest.mark.parametrize("consistency", [SamplingConsistency.DAQ, SamplingConsistency.EVENT])
def test_daq_and_event_consistency_can_split_across_odts(consistency):
    measurements = [McObject("v", 0x1000, 4, 0, "U64")]
    odts = plan_fragments(measurements, consistency=consistency, max_entry_size=4, odt_capacity=5, first_odt_capacity=1)
    assert [(entry.offset, entry.length, entry.address_extension) for odt in odts for entry in odt.entries] == [
        (0, 1, 4),
        (1, 4, 4),
        (5, 1, 4),
        (6, 2, 4),
    ]
    assert [odt.residual_capacity for odt in odts] == [0, 0, 3]


def test_overlaps_are_not_silently_discarded():
    measurements = [McObject("a", 0x1000, 0, 0, "U32"), McObject("b", 0x1002, 0, 0, "U16")]
    with pytest.raises(ValueError, match="Overlapping"):
        plan_fragments(measurements, consistency=SamplingConsistency.DAQ, max_entry_size=4, odt_capacity=6, first_odt_capacity=6)


def test_same_address_in_distinct_extensions_is_not_overlapping():
    measurements = [McObject("a", 0x1000, 0, 0, "U16"), McObject("b", 0x1000, 1, 0, "U16")]
    odts = plan_fragments(measurements, consistency=SamplingConsistency.DAQ, max_entry_size=2, odt_capacity=4, first_odt_capacity=4)
    assert {fragment.address_extension for fragment in odts[0].entries} == {0, 1}


@pytest.mark.parametrize("first_capacity", [-1, 7])
def test_rejects_invalid_first_odt_capacity(first_capacity):
    with pytest.raises(ValueError, match="capacity"):
        plan_fragments([], consistency=SamplingConsistency.DAQ, max_entry_size=4, odt_capacity=6, first_odt_capacity=first_capacity)
