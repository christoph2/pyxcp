import logging
from unittest.mock import Mock

from pyxcp import types
from pyxcp.daq_stim import get_event_channel
from pyxcp.master import Master


class AttrDict(dict):
    __getattr__ = dict.__getitem__


def test_get_daq_info_preserves_event_numbers_after_failed_query():
    master = Mock()
    master.logger = logging.getLogger("test.daq")
    master.fetch.return_value = b""
    processor = AttrDict(
        minDaq=0,
        maxDaq=2,
        maxEventChannel=3,
        daqProperties={
            "daqConfigType": "DYNAMIC",
            "overloadEvent": False,
            "overloadMsb": False,
            "prescalerSupported": False,
            "pidOffSupported": False,
            "timestampSupported": False,
            "bitStimSupported": False,
            "resumeSupported": False,
        },
        daqKeyByte={
            "Identification_Field": "IDF_ABS_ODT_NUMBER",
            "Address_Extension": "AE_DIFFERENT_WITHIN_ODT",
            "Optimisation_Type": "OM_DEFAULT",
        },
    )
    resolution = {
        "timestampTicks": 0,
        "maxOdtEntrySizeDaq": 8,
        "maxOdtEntrySizeStim": 8,
        "granularityOdtEntrySizeDaq": 1,
        "granularityOdtEntrySizeStim": 1,
        "timestampMode": {"unit": "DAQ_TIMESTAMP_UNIT_1NS", "fixed": False, "size": "NO_TIME_STAMP"},
    }

    def event(consistency):
        return AttrDict(
            eventChannelTimeCycle=1,
            maxDaqList=1,
            eventChannelPriority=0,
            eventChannelTimeUnit="EVENT_CHANNEL_TIME_UNIT_1MS",
            eventChannelNameLength=0,
            daqEventProperties={"consistency": consistency, "daq": True, "stim": False, "packed": False},
        )

    master.try_command.side_effect = [
        (types.TryCommandResult.OK, processor),
        (types.TryCommandResult.OK, resolution),
        (types.TryCommandResult.OK, event("CONSISTENCY_ODT")),
        (types.TryCommandResult.XCP_ERROR, "unavailable"),
        (types.TryCommandResult.OK, event("CONSISTENCY_DAQ")),
    ]

    info = Master.getDaqInfo(master)

    assert not info["valid"]["events"]
    assert [channel["event_num"] for channel in info["channels"]] == [0, 2]
    assert get_event_channel(info, 1) is None
    assert get_event_channel(info, 2)["properties"]["consistency"] == "CONSISTENCY_DAQ"
