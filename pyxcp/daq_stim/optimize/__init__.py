#!/usr/bin/env python
"""Optimize data-structures like memory sections."""

from itertools import groupby
from operator import attrgetter
from typing import List

from pyxcp.cpp_ext.cpp_ext import McObject


def make_continuous_blocks(chunks: list[McObject], upper_bound=None, upper_bound_initial=None) -> list[McObject]:
    """Try to make continous blocks from a list of small, unordered `chunks`.

    Parameters
    ----------
    chunks: list of `McObject`

    Returns
    -------
    sorted list of `McObject`
    """

    def key_func(x):
        return (x.ext, x.address, x.name)

    values = []
    # 1. Groupy by address and name.
    for _key, value in groupby(sorted(chunks, key=key_func), key=key_func):
        # 2. Pick the largest one.
        values.append(max(value, key=attrgetter("length")))
    if upper_bound and upper_bound_initial:
        upper_bound = upper_bound_initial
    result_sections = []
    open_sections = {}  # (ext, end address) -> section
    # 3. Merge adjacent chunks. An overlapping chunk gets its own section, because the components
    # of a section are decoded one after the other.
    for chunk in values:
        section = open_sections.pop((chunk.ext, chunk.address), None)
        if section and not (upper_bound and section.length + chunk.length > upper_bound):
            section.length += chunk.length
            section.add_component(chunk)
        else:
            section = McObject(name="", address=chunk.address, ext=chunk.ext, length=chunk.length, components=[chunk])
            result_sections.append(section)
        open_sections[(chunk.ext, chunk.address + chunk.length)] = section
    return result_sections
