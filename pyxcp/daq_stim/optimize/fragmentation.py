"""Plan physical DAQ fragments without changing the recorder layout."""

from dataclasses import dataclass
from enum import Enum
from itertools import pairwise

from pyxcp.cpp_ext.cpp_ext import McObject


class SamplingConsistency(Enum):
    UNKNOWN = "unknown"
    NONE = "none"
    ODT = "odt"
    DAQ = "daq"
    EVENT = "event"


@dataclass(frozen=True)
class MeasurementFragment:
    measurement_index: int
    address: int
    address_extension: int
    offset: int
    length: int


@dataclass(frozen=True)
class FragmentOdt:
    capacity: int
    entries: tuple[MeasurementFragment, ...]

    @property
    def residual_capacity(self) -> int:
        return self.capacity - sum(entry.length for entry in self.entries)


def validate_measurement_ranges(measurements: list[McObject]) -> None:
    """Reject ambiguous byte ownership and address overflow."""
    intervals: dict[int, list[tuple[int, int]]] = {}
    for measurement in measurements:
        start = measurement.address
        end = start + measurement.length
        if measurement.length <= 0 or end > 0x100000000:
            raise ValueError(f"Invalid address range for measurement {measurement.name!r}")
        intervals.setdefault(measurement.ext, []).append((start, end))
    for ranges in intervals.values():
        ranges.sort()
        if any(end > next_start for (_, end), (next_start, _) in pairwise(ranges)):
            raise ValueError("Overlapping measurement address ranges cannot be fragmented")


def plan_fragments(
    measurements: list[McObject],
    *,
    consistency: SamplingConsistency,
    max_entry_size: int,
    odt_capacity: int,
    first_odt_capacity: int,
    measurement_consistency: dict[int, SamplingConsistency] | None = None,
) -> tuple[FragmentOdt, ...]:
    """Create a byte-granular candidate; callers must validate ECU capabilities.

    Measurement indices refer to the original input order. ODT-level sampling
    permits multiple entries for a measurement only within one ODT; DAQ- and
    event-level sampling also permit fragments in different ODTs of this list.
    """
    if not isinstance(consistency, SamplingConsistency):
        raise TypeError("consistency must be a SamplingConsistency")
    if measurement_consistency is not None:
        for index, value in measurement_consistency.items():
            if type(index) is not int or not 0 <= index < len(measurements) or not isinstance(value, SamplingConsistency):
                raise ValueError("Invalid measurement consistency override")
    if max_entry_size <= 0 or odt_capacity <= 0 or not 0 <= first_odt_capacity <= odt_capacity:
        raise ValueError("Invalid ODT or entry capacity")
    if max_entry_size > 255 or odt_capacity > 65535:
        raise ValueError("ODT or entry capacity exceeds the supported representation")
    validate_measurement_ranges(measurements)

    bins: list[tuple[int, list[MeasurementFragment]]] = [(first_odt_capacity, [])]

    def remaining(bin_index: int) -> int:
        capacity, entries = bins[bin_index]
        return capacity - sum(entry.length for entry in entries)

    def add_fragment(bin_index: int, measurement_index: int, offset: int, length: int) -> None:
        measurement = measurements[measurement_index]
        entries = bins[bin_index][1]
        if len(entries) >= 255:
            raise ValueError("ODT entry count exceeds 255")
        entries.append(MeasurementFragment(measurement_index, measurement.address + offset, measurement.ext, offset, length))

    def add_bin() -> int:
        if len(bins) >= 255:
            raise ValueError("ODT count exceeds 255")
        bins.append((odt_capacity, []))
        return len(bins) - 1

    order = sorted(range(len(measurements)), key=lambda index: (-measurements[index].length, index))
    for index in order:
        length = measurements[index].length
        effective = measurement_consistency.get(index, consistency) if measurement_consistency is not None else consistency
        if effective in (SamplingConsistency.UNKNOWN, SamplingConsistency.NONE):
            if length > max_entry_size or length > odt_capacity:
                raise ValueError(f"Measurement {measurements[index].name!r} cannot be sampled as a single entry")
            bin_index = next((idx for idx in range(len(bins)) if remaining(idx) >= length and len(bins[idx][1]) < 255), None)
            if bin_index is None:
                bin_index = add_bin()
            add_fragment(bin_index, index, 0, length)
        elif effective == SamplingConsistency.ODT:
            if length > odt_capacity:
                raise ValueError(f"Measurement {measurements[index].name!r} cannot fit in one ODT")
            count = (length + max_entry_size - 1) // max_entry_size
            bin_index = next(
                (idx for idx in range(len(bins)) if remaining(idx) >= length and len(bins[idx][1]) + count <= 255), None
            )
            if bin_index is None:
                bin_index = add_bin()
            for offset in range(0, length, max_entry_size):
                add_fragment(bin_index, index, offset, min(max_entry_size, length - offset))
        else:
            offset = 0
            while offset < length:
                amount = min(max_entry_size, length - offset)
                bin_index = next((idx for idx in range(len(bins)) if remaining(idx) >= amount and len(bins[idx][1]) < 255), None)
                if bin_index is None:
                    bin_index = next((idx for idx in range(len(bins)) if remaining(idx) > 0 and len(bins[idx][1]) < 255), None)
                if bin_index is None:
                    bin_index = add_bin()
                amount = min(amount, remaining(bin_index))
                add_fragment(bin_index, index, offset, amount)
                offset += amount

    return tuple(FragmentOdt(capacity, tuple(entries)) for capacity, entries in bins)
