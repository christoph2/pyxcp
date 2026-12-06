"""Normalized ECU metadata for scalar ODT-entry consistency."""

from collections.abc import Mapping
from dataclasses import dataclass
from types import MappingProxyType

from pyxcp.cpp_ext.cpp_ext import McObject

_TYPE_ALIGNMENT = {
    "U8": ("ALIGNMENT_BYTE", 1),
    "I8": ("ALIGNMENT_BYTE", 1),
    "U16": ("ALIGNMENT_WORD", 2),
    "I16": ("ALIGNMENT_WORD", 2),
    "U32": ("ALIGNMENT_LONG", 4),
    "I32": ("ALIGNMENT_LONG", 4),
    "U64": ("ALIGNMENT_INT64", 8),
    "I64": ("ALIGNMENT_INT64", 8),
    "F16": ("ALIGNMENT_FLOAT16_IEEE", 2),
    "F32": ("ALIGNMENT_FLOAT32_IEEE", 4),
    "F64": ("ALIGNMENT_FLOAT64_IEEE", 8),
}
_ALIGNMENT_KEYS = frozenset(key for key, _ in _TYPE_ALIGNMENT.values())


@dataclass(frozen=True)
class EntryConsistencyMetadata:
    """Trusted MOD_COMMON values normalized to bits and byte alignment."""

    data_size_bits: int | None
    alignments: Mapping[str, int]

    def __post_init__(self):
        if self.data_size_bits is not None and (type(self.data_size_bits) is not int or self.data_size_bits <= 0):
            raise ValueError("data_size_bits must be a positive integer or None")
        if not isinstance(self.alignments, Mapping):
            raise TypeError("alignments must be a mapping")
        for key, value in self.alignments.items():
            if key not in _ALIGNMENT_KEYS:
                raise ValueError(f"Unsupported alignment keyword: {key!r}")
            if type(value) is not int or value <= 0:
                raise ValueError(f"{key} must be a positive integer in bytes")
        object.__setattr__(self, "alignments", MappingProxyType(dict(self.alignments)))

    def guarantees_scalar_entry(self, measurement: McObject) -> bool:
        """Return whether the given scalar, when written as one entry, is guaranteed consistent."""
        key, size = _TYPE_ALIGNMENT.get(measurement.data_type.upper(), (None, None))
        alignment = self.alignments.get(key)
        return (
            self.data_size_bits is not None
            and alignment is not None
            and measurement.length == size
            and measurement.length * 8 <= self.data_size_bits
            and measurement.address % alignment == 0
        )


def validate_protected_ranges(measurements: list[McObject], protected_indices: set[int]) -> None:
    """Reject overlaps involving entries whose scalar guarantee must be preserved."""
    ranges = sorted((item.ext, item.address, item.address + item.length, index) for index, item in enumerate(measurements))
    last_ext = None
    max_end = max_protected_end = 0
    max_index = max_protected_index = None
    for ext, start, end, index in ranges:
        if ext != last_ext:
            last_ext = ext
            max_end = max_protected_end = 0
            max_index = max_protected_index = None
        other_index = max_index if index in protected_indices and start < max_end else None
        if other_index is None and start < max_protected_end:
            other_index = max_protected_index
        if other_index is not None:
            raise ValueError(
                f"DAQ measurements {measurements[index].name!r} and {measurements[other_index].name!r} overlap; "
                "cannot preserve the guaranteed scalar entry"
            )
        if end > max_end:
            max_end, max_index = end, index
        if index in protected_indices and end > max_protected_end:
            max_protected_end, max_protected_index = end, index
