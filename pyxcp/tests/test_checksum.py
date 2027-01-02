import pytest
from unittest import mock

from pyxcp import checksum, types
from pyxcp.master import Master
from pyxcp.tests.test_master import create_config


"""
XCP_ADD_11          0x10        0x10
XCP_ADD_12          0x0F10      0x0F10
XCP_ADD_14          0x00000F10  0x00000F10
XCP_ADD_22          0x1800      0x0710
XCP_ADD_24          0x00071800  0x00080710
XCP_ADD_44          0x140C03F8  0xFC040B10

XCP_CRC_16          0xC76A      0xC76A
XCP_CRC_16_CITT     0x9D50      0x9D50
XCP_CRC_32          0x89CD97CE  0x89CD97CE
"""

TEST = bytes(
    (
        0x01,
        0x02,
        0x03,
        0x04,
        0x05,
        0x06,
        0x07,
        0x08,
        0x09,
        0x0A,
        0x0B,
        0x0C,
        0x0D,
        0x0E,
        0x0F,
        0x10,
        0xF1,
        0xF2,
        0xF3,
        0xF4,
        0xF5,
        0xF6,
        0xF7,
        0xF8,
        0xF9,
        0xFA,
        0xFB,
        0xFC,
        0xFD,
        0xFE,
        0xFF,
        0x00,
    )
)


def testAdd11():
    assert checksum.check(TEST, "XCP_ADD_11") == 0x10


def testAdd12():
    assert checksum.check(TEST, "XCP_ADD_12") == 0x0F10


def testAdd14():
    assert checksum.check(TEST, "XCP_ADD_14") == 0x00000F10


def testAdd22():
    assert checksum.check(TEST, "XCP_ADD_22") == 0x1800


def testAdd24():
    assert checksum.check(TEST, "XCP_ADD_24") == 0x00071800


def testAdd44():
    assert checksum.check(TEST, "XCP_ADD_44") == 0x140C03F8


def testCrc16():
    assert checksum.check(TEST, "XCP_CRC_16") == 0xC76A


def testCrc16Ccitt():
    assert checksum.check(TEST, "XCP_CRC_16_CITT") == 0x9D50


def testCrc32():
    assert checksum.check(TEST, "XCP_CRC_32") == 0x89CD97CE


def testUserDefined():
    with pytest.raises(ValueError, match="User defined checksum requires a master instance for configuration."):
        checksum.check(TEST, "XCP_USER_DEFINED")

    mock_master = mock.Mock()
    mock_master.checksum_dll = None
    with pytest.raises(ValueError, match="User defined checksum selected, but no DLL specified in configuration."):
        checksum.check(TEST, "XCP_USER_DEFINED", master=mock_master)


@pytest.mark.parametrize(
    "algo, intel, motorola",
    [("XCP_ADD_22", 0x1800, 0x0710), ("XCP_ADD_24", 0x00071800, 0x00080710), ("XCP_ADD_44", 0x140C03F8, 0xFC040B10)],
)
def testWordSumByteOrder(algo, intel, motorola):
    master = mock.Mock()
    master.slaveProperties.bytesPerElement = 1
    for byte_order, expected in ((types.ByteOrder.INTEL, intel), (types.ByteOrder.MOTOROLA, motorola)):
        master.slaveProperties.byteOrder = byte_order
        response = mock.Mock(checksum=expected, checksumType=algo, master=master)
        assert checksum.check(TEST, algo, master=master) == expected
        assert checksum.validate_checksum(TEST, response)
        assert checksum.validate_checksum(TEST, response, master=master)
        master.buildChecksum.return_value = response
        master.fetch.return_value = TEST
        assert Master.verify(master, 0x100, len(TEST))


def testVerifyMotorolaWordSum():
    xm = Master("eth", config=create_config())
    xm.slaveProperties.byteOrder = types.ByteOrder.MOTOROLA
    xm.slaveProperties.bytesPerElement = 1
    response = mock.Mock(checksum=0xFC040B10, checksumType="XCP_ADD_44")
    try:
        with (
            mock.patch.object(xm, "setMta"),
            mock.patch.object(xm, "buildChecksum", return_value=response),
            mock.patch.object(xm, "fetch", return_value=TEST),
        ):
            assert xm.verify(0x100, len(TEST))
    finally:
        xm.close()


def test_verify_passes_master_for_user_defined_checksum():
    master = mock.Mock()
    master.checksum_dll = "checksum.dll"
    master.slaveProperties.bytesPerElement = 1
    master.buildChecksum.return_value = mock.Mock(checksum=42, checksumType="XCP_USER_DEFINED")
    master.fetch.return_value = TEST
    with mock.patch.object(checksum.dllif, "calcChecksum", return_value=(True, b"\x2a")):
        assert Master.verify(master, 0x100, len(TEST))


@pytest.mark.parametrize("algo", ["XCP_NONE", "XCP_FOO"])
def testUnknownAlgorithm(algo):
    with pytest.raises(NotImplementedError, match=f"Invalid algorithm '{algo}'"):
        checksum.check(TEST, algo)


def testValidateChecksumTypeNone():
    response = types.BuildChecksumResponse.parse(bytes(7), byteOrder=types.ByteOrder.INTEL)
    assert response.checksumType == "XCP_NONE"
    with pytest.raises(NotImplementedError, match="Invalid algorithm 'XCP_NONE'"):
        checksum.validate_checksum(TEST, response)
