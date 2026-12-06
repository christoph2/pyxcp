#!/usr/bin/env python
"""Bin-packing algorithms."""

from pyxcp.cpp_ext.cpp_ext import Bin, McObject


def first_fit_decreasing(items, bin_size: int, initial_bin_size: int | None = None, *, max_entries: int | None = None) -> list[Bin]:
    """bin-packing with first-fit-decreasing algorithm.

    Parameters
    ----------
    items: list
        items that need to be stored/allocated.

    bin_size: int

    Returns
    -------
    list
        Resulting bins
    """
    if initial_bin_size is None:
        initial_bin_size = bin_size
    # bin_size = max(bin_size, initial_bin_size)
    bins = [Bin(size=initial_bin_size)]  # Initial bin
    for item in sorted(items, key=lambda x: x.length, reverse=True):
        if item.length > bin_size:
            raise ValueError(f"Item {item!r} is too large to fit in a {bin_size} byte sized bin.")
        for bin in bins:
            if bin.residual_capacity >= item.length and (max_entries is None or len(bin.entries) < max_entries):
                bin.append(item)
                bin.residual_capacity -= item.length
                break
        else:
            new_bin = Bin(size=bin_size)
            bins.append(new_bin)
            new_bin.append(item)
            new_bin.residual_capacity -= item.length
    return bins


def repack_at_measurement_boundaries(
    blocks: list[McObject], baseline: list[Bin], bin_size: int, initial_bin_size: int
) -> list[Bin]:
    """Split merged blocks on measurement boundaries if that reduces ODT count."""
    split_blocks = []
    for block in blocks:
        address = block.address
        for component in block.components:
            if component.ext != block.ext or component.address != address:
                return baseline
            address += component.length
        if not block.components or address != block.address + block.length:
            return baseline
        split_blocks.extend(
            McObject(name="", address=item.address, ext=item.ext, length=item.length, components=[item])
            for item in block.components
        )
    if len(split_blocks) == len(blocks):
        return baseline
    candidate = first_fit_decreasing(split_blocks, bin_size, initial_bin_size)
    if len(candidate) >= len(baseline) or len(candidate) > 255 or any(len(bin.entries) > 255 for bin in candidate):
        return baseline
    return candidate
