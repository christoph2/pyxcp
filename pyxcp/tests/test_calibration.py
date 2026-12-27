from unittest.mock import MagicMock

import pytest

from pyxcp.master.calibration import Calibration, Page, Segment
from pyxcp.types import PagePropertiesInfo


def calibration(read, write):
    master = MagicMock()
    cal = Calibration(master)
    properties = PagePropertiesInfo(True, True, read, read, write, write)
    cal.segments[0] = Segment(0, 1, 0, 0, 0, 0, pages={0: Page(0, 0, properties)})
    cal._initialized = True
    return cal, master


def test_set_xcp_page_accepts_read_only_page():
    cal, master = calibration(read=True, write=False)
    cal.set_xcp_page(0, 0)
    master.setCalPage.assert_called_once_with(0x02, 0, 0)


def test_set_xcp_page_rejects_page_without_xcp_access():
    cal, master = calibration(read=False, write=False)
    with pytest.raises(PermissionError):
        cal.set_xcp_page(0, 0)
    master.setCalPage.assert_not_called()
