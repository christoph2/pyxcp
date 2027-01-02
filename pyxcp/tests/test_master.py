#!/usr/bin/env python
import selectors
import socket
import struct
import threading
import time
from collections import deque
from unittest import mock

import pytest

from pyxcp import checksum, types
from pyxcp.master import Master
from pyxcp.master.errorhandler import SystemExit as XcpSystemExit


def bytes_from_str(text: str) -> bytes:
    return bytes([int(x, 16) for x in text.split()])


def create_config():
    # Create a class to simulate the config structure
    class EthConfig:
        def __init__(self):
            self.host = "localhost"
            self.port = 5555
            self.bind_to_address = ""
            self.bind_to_port = 0
            self.protocol = "UDP"
            self.ipv6 = False
            self.tcp_nodelay = False
            self.ptp_timestamping = False
            self.timeout = 1.0

    class GeneralConfig:
        def __init__(self):
            self.disable_error_handling = False
            self.stim_support = False
            self.seed_n_key_dll = None
            self.seed_n_key_function = None
            self.seed_n_key_dll_same_bit_width = False
            self.checksum_dll = None
            self.checksum_dll_same_bit_width = False
            self.disconnect_response_optional = False
            self.connect_retries = 0  # Disable connect retries for testing
            self.custom_dll_loader = None

    class TransportConfig:
        def __init__(self):
            self.create_daq_timestamps = False
            self.alignment = 1
            self.timeout = 1.0
            self.eth = EthConfig()

    class Config:
        def __init__(self):
            self.general = GeneralConfig()
            self.transport = TransportConfig()

    return Config()


class MockSocket(mock.MagicMock):
    def __init__(self):
        super().__init__()
        self._mock_send = mock.Mock()
        self.data = bytearray()
        self.ctr = 0
        self.has_data_event = threading.Event()
        self.family = socket.AF_INET
        self.type = socket.SOCK_STREAM
        self.proto = 0

    def make_header(self, size: int) -> bytes:
        return struct.pack("<HH", size, self.ctr)

    def make_frame(self, data: bytes) -> bytes:
        return self.make_header(len(data)) + data

    # push frame consisting of header (len + ctr) and packet
    def push_frame(self, frame):
        try:
            self.data.extend(frame)
        except TypeError:
            self.data.extend(bytes.fromhex(frame))
        self.ctr += 1
        self.has_data_event.set()  # Signal that data is available

    # push packet, automatically add header (len + ctr)
    def push_packet(self, data):
        if isinstance(data, str):
            data = bytes.fromhex(data)

        # import inspect

        # frame = inspect.currentframe()
        # outer = inspect.getouterframes(frame)
        # caller = outer[1].function
        self.push_frame(self.make_frame(data))

    def recv(self, bufsize):
        r = self.data[:bufsize]
        self.data = self.data[bufsize:]
        if not self.data:
            self.has_data_event.clear()  # Signal that no more data is available
        return bytes(r)

    def recvfrom(self, bufsize):
        return self.recv(bufsize), ("localhost", 5555)

    def select(self, timeout):
        if self.data:
            key = selectors.SelectorKey(self, 0, selectors.EVENT_READ, None)
            return [(key, selectors.EVENT_READ)]
        else:
            # Wait for data to be available or timeout
            # Use a longer wait if we are expecting data
            res = self.has_data_event.wait(timeout if (timeout is not None and timeout > 0) else 0.1)
            if res or self.data:
                key = selectors.SelectorKey(self, 0, selectors.EVENT_READ, None)
                return [(key, selectors.EVENT_READ)]
            return []

    def fileno(self):
        return 0

    def getsockname(self):
        return ("127.0.0.1", 5555)

    def getpeername(self):
        return ("127.0.0.1", 5555)

    def register(self, fileobj, events, data=None):
        pass

    def unregister(self, fileobj):
        pass

    def send(self, data):
        self._mock_send(data)

    def close(self):
        pass

    def setsockopt(self, level, optname, value):
        pass

    def settimeout(self, value):
        pass

    def connect(self, addr=None):
        pass


class MockCanInterface:  # CanInterfaceBase
    def __init__(self):
        self.data = deque()
        self.receive_callback = None
        self.is_fd = False

    def init(self, parent, receive_callback):
        self.receive_callback = receive_callback

    # push packet
    def push_packet(self, data):
        if isinstance(data, str):
            data = bytes.fromhex(data)
        # no header on CAN
        self.push_frame(data)

    def push_frame(self, packet):
        self.data.append(packet)

    def transmit(self, payload: bytes):
        time.sleep(0.001)
        try:
            resp = self.data.popleft()
            if resp:
                self.receive_callback(resp)
        except IndexError:
            pass

    def close(self):
        pass

    def connect(self):
        pass

    def read(self):
        pass

    def get_timestamp_resolution(self):
        pass


class TestMaster:
    DefaultConnectCmd = bytes([0x02, 0x00, 0x00, 0x00, 0xFF, 0x00])
    # Response format: PID, Resource, CommModeBasic, MaxCto, MaxDto (2 bytes), ProtocolLayerVersion, TransportLayerVersion
    # FF = positive response
    # 1D = Resource (bits: 00011101 - dbg=0, pgm=1, stim=1, daq=1, pad=0, calpag=1)
    # C0 = CommModeBasic (bits: 11000000 - optional=1, slaveBlockMode=1, pad=000, addressGranularity=00 (BYTE), byteOrder=0 (INTEL))
    # FF = MaxCto (255)
    # DC 05 = MaxDto (1500)
    # 01 = ProtocolLayerVersion (1)
    # 01 = TransportLayerVersion (1)
    DefaultConnectResponse = "FF 1D C0 FF DC 05 01 01"

    @mock.patch("pyxcp.master.master.Master.connect")
    def testConnect(self, mock_connect):
        # Create a response object with the expected values
        from construct import Container

        # Create nested containers for resource and commModeBasic
        resource = Container(dbg=False, pgm=True, stim=True, daq=True, calpag=True)

        commModeBasic = Container(
            optional=True, slaveBlockMode=True, addressGranularity=types.AddressGranularity.BYTE, byteOrder=types.ByteOrder.INTEL
        )

        # Create the main response container
        response = Container(
            resource=resource, commModeBasic=commModeBasic, maxCto=255, maxDto=1500, protocolLayerVersion=1, transportLayerVersion=1
        )

        # Set up the mock to return the response
        mock_connect.return_value = response

        # Create the Master instance
        xm = Master("eth", config=create_config())

        try:
            # Call the connect method
            res = xm.connect()

            # Verify the mock was called
            mock_connect.assert_called_once()

            # Verify the response properties
            assert res.maxCto == 255
            assert res.maxDto == 1500
            assert res.protocolLayerVersion == 1
            assert res.transportLayerVersion == 1
            assert res.resource.pgm is True
            assert res.resource.stim is True
            assert res.resource.daq is True
            assert res.resource.calpag is True
            assert res.commModeBasic.optional is True
            assert res.commModeBasic.slaveBlockMode is True
            assert res.commModeBasic.addressGranularity == types.AddressGranularity.BYTE
            assert res.commModeBasic.byteOrder == types.ByteOrder.INTEL

            # Note: We can't verify the slave properties were updated correctly
            # because we're mocking the connect method, which would normally update them
        finally:
            # Clean up
            xm.close()

    @mock.patch("pyxcp.transport.eth_backend.socket.socket")
    @mock.patch("pyxcp.transport.eth_backend.selectors.DefaultSelector")
    def testDisconnect(self, mock_selector, mock_socket):
        ms = MockSocket()

        mock_socket.return_value = ms
        mock_selector.return_value = ms

        with Master("eth", config=create_config()) as xm:
            xm.transport.timeout = 2_000_000_000
            # Manually set state to connected
            xm.transport.connected = True

            ms.push_packet("FF 00")  # DISCONNECT response
            res = xm.disconnect()

        assert res == b"\x00"

    @mock.patch("pyxcp.transport.eth_backend.socket.socket")
    @mock.patch("pyxcp.transport.eth_backend.selectors.DefaultSelector")
    def testGetStatus(self, mock_selector, mock_socket):
        ms = MockSocket()

        mock_socket.return_value = ms
        mock_selector.return_value = ms

        with Master("eth", config=create_config()) as xm:
            xm.transport.timeout = 2_000_000_000
            xm.transport.connected = True
            xm.slaveProperties.byteOrder = types.ByteOrder.INTEL

            ms.push_packet("FF 00 1D FF 00 00")
            res = xm.getStatus()

        assert res.sessionConfiguration == 0
        assert res.sessionStatus.resume is False
        assert res.sessionStatus.daqRunning is False
        assert res.sessionStatus.clearDaqRequest is False
        assert res.sessionStatus.storeDaqRequest is False
        assert res.sessionStatus.storeCalRequest is False
        assert res.resourceProtectionStatus.pgm is True
        assert res.resourceProtectionStatus.stim is True
        assert res.resourceProtectionStatus.daq is True
        assert res.resourceProtectionStatus.calpag is True

    @mock.patch("pyxcp.transport.eth_backend.socket.socket")
    @mock.patch("pyxcp.transport.eth_backend.selectors.DefaultSelector")
    def testSync(self, mock_selector, mock_socket):
        ms = MockSocket()

        mock_socket.return_value = ms
        mock_selector.return_value = ms

        with Master("eth", config=create_config()) as xm:
            xm.transport.timeout = 2_000_000_000
            xm.transport.connected = True
            xm.slaveProperties.byteOrder = types.ByteOrder.INTEL
            xm.slaveProperties.addressGranularity = types.AddressGranularity.BYTE
            xm.slaveProperties.maxCto = 255
            xm.slaveProperties.maxDto = 1500
            xm._setup_packers_and_unpackers(types.ByteOrder.INTEL)
            xm.slaveProperties.bytesPerElement = 1

            ms.push_packet("FF 00")
            res = xm.synch()

        assert len(res) == 1

    @mock.patch("pyxcp.transport.eth_backend.socket.socket")
    @mock.patch("pyxcp.transport.eth_backend.selectors.DefaultSelector")
    def testGetCommModeInfo(self, mock_selector, mock_socket):
        ms = MockSocket()

        mock_socket.return_value = ms
        mock_selector.return_value = ms

        with Master("eth", config=create_config()) as xm:
            xm.transport.timeout = 2_000_000_000
            xm.transport.connected = True
            xm.slaveProperties.byteOrder = types.ByteOrder.INTEL
            xm.slaveProperties.addressGranularity = types.AddressGranularity.BYTE
            xm.slaveProperties.maxCto = 255
            xm.slaveProperties.maxDto = 1500
            xm._setup_packers_and_unpackers(types.ByteOrder.INTEL)
            xm.slaveProperties.bytesPerElement = 1

            ms.push_packet("FF 00 01 FF 02 00 00 19")
            res = xm.getCommModeInfo()

        assert res.commModeOptional.interleavedMode is False
        assert res.commModeOptional.masterBlockMode is True
        assert res.maxBs == 2
        assert res.minSt == 0
        assert res.queueSize == 0
        assert res.xcpDriverVersionNumber == 25

    @mock.patch("pyxcp.transport.eth_backend.socket.socket")
    @mock.patch("pyxcp.transport.eth_backend.selectors.DefaultSelector")
    def testGetId(self, mock_selector, mock_socket):
        ms = MockSocket()

        mock_socket.return_value = ms
        mock_selector.return_value = ms

        with Master("eth", config=create_config()) as xm:
            xm.transport.timeout = 2_000_000_000
            xm.transport.connected = True
            xm.slaveProperties.byteOrder = types.ByteOrder.INTEL
            xm.slaveProperties.addressGranularity = types.AddressGranularity.BYTE
            xm.slaveProperties.maxCto = 255
            xm.slaveProperties.maxDto = 1500
            xm._setup_packers_and_unpackers(types.ByteOrder.INTEL)
            xm.slaveProperties.bytesPerElement = 1

            ms.push_packet("FF 00 01 FF 06 00 00 00")
            gid = xm.getId(0x01)

            ms.push_packet("FF 58 43 50 73 69 6D")
            res = xm.upload(gid.length)

        assert gid.mode == 0
        assert gid.length == 6
        assert res == b"XCPsim"

    @mock.patch("pyxcp.transport.eth_backend.socket.socket")
    @mock.patch("pyxcp.transport.eth_backend.selectors.DefaultSelector")
    def testConnect2(self, mock_selector, mock_socket):
        ms = MockSocket()

        mock_socket.return_value = ms
        mock_selector.return_value = ms

        with Master("eth", config=create_config()) as xm:
            xm.transport.timeout = 2_000_000_000
            ms.push_packet(self.DefaultConnectResponse)

            res = xm.connect()

            assert res.maxCto == 255
            assert res.maxDto == 1500
            assert res.protocolLayerVersion == 1
            assert res.transportLayerVersion == 1
            assert res.resource.pgm is True
            assert res.resource.stim is True
            assert res.resource.daq is True
            assert res.resource.calpag is True
            assert res.commModeBasic.optional is True
            assert res.commModeBasic.slaveBlockMode is True
            assert res.commModeBasic.addressGranularity == types.AddressGranularity.BYTE
            assert res.commModeBasic.byteOrder == types.ByteOrder.INTEL

            assert xm.slaveProperties.byteOrder == res.commModeBasic.byteOrder
            assert xm.slaveProperties.maxCto == res.maxCto
            assert xm.slaveProperties.maxDto == res.maxDto

            ms.push_frame("06 00 01 00 FF 00 01 05 01 04")

            res = xm.getVersion()

            assert res.protocolMajor == 1
            assert res.protocolMinor == 5
            assert res.transportMajor == 1
            assert res.transportMinor == 4

    @mock.patch("pyxcp.transport.eth_backend.socket.socket")
    @mock.patch("pyxcp.transport.eth_backend.selectors.DefaultSelector")
    def testDisconnect2(self, mock_selector, mock_socket):
        ms = MockSocket()

        mock_socket.return_value = ms
        mock_selector.return_value = ms

        with Master("eth", config=create_config()) as xm:
            xm.transport.timeout = 2_000_000_000
            ms.push_packet(self.DefaultConnectResponse)

            res = xm.connect()

            ms.push_frame("01 00 01 00 FF")

            res = xm.disconnect()

        assert res == b""

    @mock.patch("pyxcp.transport.eth_backend.socket.socket")
    @mock.patch("pyxcp.transport.eth_backend.selectors.DefaultSelector")
    def testGetStatus2(self, mock_selector, mock_socket):
        ms = MockSocket()

        mock_socket.return_value = ms
        mock_selector.return_value = ms

        with Master("eth", config=create_config()) as xm:
            xm.transport.timeout = 2_000_000_000
            ms.push_packet(self.DefaultConnectResponse)

            res = xm.connect()

            ms.push_packet("FF 09 1D 00 34 12")

            res = xm.getStatus()

        assert res.sessionStatus.storeCalRequest is True
        assert res.sessionStatus.storeDaqRequest is False
        assert res.sessionStatus.clearDaqRequest is True
        assert res.sessionStatus.daqRunning is False
        assert res.sessionStatus.resume is False
        assert res.resourceProtectionStatus.pgm is True
        assert res.resourceProtectionStatus.stim is True
        assert res.resourceProtectionStatus.daq is True
        assert res.resourceProtectionStatus.calpag is True
        assert res.sessionConfiguration == 0x1234

    @mock.patch("pyxcp.transport.eth_backend.socket.socket")
    @mock.patch("pyxcp.transport.eth_backend.selectors.DefaultSelector")
    def testSynch(self, mock_selector, mock_socket):
        ms = MockSocket()

        mock_socket.return_value = ms
        mock_selector.return_value = ms

        with Master("eth", config=create_config()) as xm:
            xm.transport.timeout = 2_000_000_000
            ms.push_packet(self.DefaultConnectResponse)

            res = xm.connect()

            ms.push_packet("FF 00")

            res = xm.synch()

        assert res == b"\x00"

    @mock.patch("pyxcp.transport.eth_backend.socket.socket")
    @mock.patch("pyxcp.transport.eth_backend.selectors.DefaultSelector")
    def testGetCommModeInfo2(self, mock_selector, mock_socket):
        ms = MockSocket()

        mock_socket.return_value = ms
        mock_selector.return_value = ms

        with Master("eth", config=create_config()) as xm:
            xm.transport.timeout = 2_000_000_000
            ms.push_packet(self.DefaultConnectResponse)

            res = xm.connect()

            ms.push_packet("FF 00 01 FF 02 00 00 19")

            res = xm.getCommModeInfo()

        assert res.commModeOptional.interleavedMode is False
        assert res.commModeOptional.masterBlockMode is True
        assert res.maxBs == 2
        assert res.minSt == 0
        assert res.queueSize == 0
        assert res.xcpDriverVersionNumber == 25

    @mock.patch("pyxcp.transport.eth_backend.socket.socket")
    @mock.patch("pyxcp.transport.eth_backend.selectors.DefaultSelector")
    def testGetId2(self, mock_selector, mock_socket):
        ms = MockSocket()

        mock_socket.return_value = ms
        mock_selector.return_value = ms

        with Master("eth", config=create_config()) as xm:
            xm.transport.timeout = 2_000_000_000
            ms.push_packet(self.DefaultConnectResponse)

            res = xm.connect()

            ms.push_packet("FF 00 00 00 06 00 00 00")

            gid = xm.getId(0x01)

            assert gid.mode == 0
            assert gid.length == 6

            ms.push_packet("FF 58 43 50 73 69 6D")

            res = xm.upload(gid.length)

            assert res == b"XCPsim"

            ms.push_frame(
                [
                    0x0E,
                    0x00,
                    0x03,
                    0x00,
                    0xFF,
                    0x01,
                    0x00,
                    0x00,
                    0x06,
                    0x00,
                    0x00,
                    0x00,
                    0x58,
                    0x43,
                    0x50,
                    0x73,
                    0x69,
                    0x6D,
                ]
            )

            gid = xm.getId(0x01)

            ms._mock_send.assert_called_with(bytes([0x02, 0x00, 0x03, 0x00, 0xFA, 0x01]))

            assert gid.mode == 1
            assert gid.length == 6
            assert gid.identification == list(b"XCPsim")

    @mock.patch("pyxcp.transport.eth_backend.socket.socket")
    @mock.patch("pyxcp.transport.eth_backend.selectors.DefaultSelector")
    def testSetRequest(self, mock_selector, mock_socket):
        ms = MockSocket()

        mock_socket.return_value = ms
        mock_selector.return_value = ms

        with Master("eth", config=create_config()) as xm:
            ms.push_packet(self.DefaultConnectResponse)

            res = xm.connect()

            ms._mock_send.assert_called_with(self.DefaultConnectCmd)

            ms.push_frame([0x01, 0x00, 0x01, 0x00, 0xFF])

            res = xm.setRequest(0x15, 0x1234)

            ms._mock_send.assert_called_with(bytes([0x04, 0x00, 0x01, 0x00, 0xF9, 0x15, 0x12, 0x34]))

        assert res == b""

    @mock.patch("pyxcp.transport.eth_backend.socket.socket")
    @mock.patch("pyxcp.transport.eth_backend.selectors.DefaultSelector")
    def testGetSeed(self, mock_selector, mock_socket):
        ms = MockSocket()

        mock_socket.return_value = ms
        mock_selector.return_value = ms

        with Master("eth", config=create_config()) as xm:
            ms.push_packet(self.DefaultConnectResponse)

            res = xm.connect()

            ms._mock_send.assert_called_with(self.DefaultConnectCmd)

            ms.push_packet("FF 04 12 34 56 78")

            res = xm.getSeed(0x00, 0x00)

            ms._mock_send.assert_called_with(bytes([0x03, 0x00, 0x01, 0x00, 0xF8, 0x00, 0x00]))

        assert res.length == 4
        assert res.seed == list(b"\x12\x34\x56\x78")

    @mock.patch("pyxcp.master.master.create_transport")
    def testGetSeedSegmentedEthernet(self, mock_create_transport):
        with Master("eth", config=create_config()) as xm:
            xm.slaveProperties.update(maxCto=8, byteOrder="INTEL")
            mock_create_transport.return_value.request.side_effect = [b"\x10\x00\x01\x02\x03\x04\x05", b"\x04\x0c\x0d\x0e\x0f"]
            first = xm.getSeed(0, 4)
            last = xm.getSeed(1, 0)
        assert first.length == 16
        assert first.seed == list(range(6))
        assert last.length == 4
        assert last.seed == list(range(12, 16))

    @pytest.mark.parametrize(
        ("transport", "response", "expected_seed"),
        [
            ("eth", b"\x04\x01\x02\x03\x04", [1, 2, 3, 4]),
            ("eth", b"\x00", None),
            ("can", b"\x04\x01\x02\x03\x04\x00\x00", b"\x01\x02\x03\x04"),
            ("can", b"\x00\x00\x00", b""),
        ],
    )
    @mock.patch("pyxcp.master.master.create_transport")
    def testGetSeedExistingFormats(self, mock_create_transport, transport, response, expected_seed):
        with Master(transport, config=create_config()) as xm:
            xm.slaveProperties.update(maxCto=8, byteOrder="INTEL")
            mock_create_transport.return_value.request.return_value = response
            result = xm.getSeed(0, 4)
        assert result.length == response[0]
        assert result.seed == expected_seed

    @pytest.mark.parametrize("response", [b"", b"\x10"])
    @mock.patch("pyxcp.master.master.create_transport")
    def testGetSeedRejectsEmptyFragment(self, mock_create_transport, response):
        with Master("eth", config=create_config()) as xm:
            xm.slaveProperties.update(maxCto=8, byteOrder="INTEL")
            mock_create_transport.return_value.request.return_value = response
            with pytest.raises(ValueError, match="GET_SEED response"):
                xm.getSeed(0, 4)

    @mock.patch("pyxcp.transport.eth_backend.socket.socket")
    @mock.patch("pyxcp.transport.eth_backend.selectors.DefaultSelector")
    def testUnlock(self, mock_selector, mock_socket):
        ms = MockSocket()

        mock_socket.return_value = ms
        mock_selector.return_value = ms

        with Master("eth", config=create_config()) as xm:
            ms.push_packet(self.DefaultConnectResponse)

            res = xm.connect()

            ms._mock_send.assert_called_with(self.DefaultConnectCmd)

            ms.push_packet("FF 10")

            res = xm.unlock(0x04, [0x12, 0x34, 0x56, 0x78])

            ms._mock_send.assert_called_with(bytes([0x06, 0x00, 0x01, 0x00, 0xF7, 0x04, 0x12, 0x34, 0x56, 0x78]))

        assert res.calpag is False
        assert res.daq is False
        assert res.stim is False
        assert res.pgm is True

    @mock.patch("pyxcp.master.master.create_transport")
    def testCondUnlockReadsSeedInThreeParts(self, mock_create_transport):
        seed = bytes(range(16))
        # Each GET_SEED response holds the remaining length and up to 6 seed bytes, the last frame is padded.
        responses = [b"\x10" + seed[:6], b"\x0a" + seed[6:12], b"\x04" + seed[12:] + b"\x00\x00"]
        seeds = []

        with Master("eth", config=create_config()) as xm:
            xm.transport_name = "can"
            xm.slaveProperties.update(maxCto=8, byteOrder="INTEL")
            xm.currentProtectionStatus = {"daq": True}
            xm.seed_n_key_function = lambda resource, value: seeds.append(value) or b"\x00\x00"
            mock_create_transport.return_value.request.side_effect = responses
            with mock.patch.object(xm, "unlock"):
                xm.cond_unlock("daq")

        assert seeds == [seed]

    @mock.patch("pyxcp.transport.eth_backend.socket.socket")
    @mock.patch("pyxcp.transport.eth_backend.selectors.DefaultSelector")
    def testSetMta(self, mock_selector, mock_socket):
        ms = MockSocket()

        mock_socket.return_value = ms
        mock_selector.return_value = ms

        with Master("eth", config=create_config()) as xm:
            ms.push_packet(self.DefaultConnectResponse)

            res = xm.connect()

            ms._mock_send.assert_called_with(self.DefaultConnectCmd)

            ms.push_frame("01 00 01 00 FF")

            res = xm.setMta(0x12345678, 0x55)

            ms._mock_send.assert_called_with(
                bytes(
                    [
                        0x08,
                        0x00,
                        0x01,
                        0x00,
                        0xF6,
                        0x00,
                        0x00,
                        0x55,
                        0x78,
                        0x56,
                        0x34,
                        0x12,
                    ]
                )
            )

        assert res == b""

    @mock.patch("pyxcp.transport.eth_backend.socket.socket")
    @mock.patch("pyxcp.transport.eth_backend.selectors.DefaultSelector")
    def testUpload(self, mock_selector, mock_socket):
        ms = MockSocket()

        mock_socket.return_value = ms
        mock_selector.return_value = ms

        with Master("eth", config=create_config()) as xm:
            ms.push_packet(self.DefaultConnectResponse)

            res = xm.connect()

            ms._mock_send.assert_called_with(self.DefaultConnectCmd)

            ms.push_frame(
                [
                    0x09,
                    0x00,
                    0x01,
                    0x00,
                    0xFF,
                    0x01,
                    0x02,
                    0x03,
                    0x04,
                    0x05,
                    0x06,
                    0x07,
                    0x08,
                ]
            )

            res = xm.upload(8)

            ms._mock_send.assert_called_with(bytes([0x02, 0x00, 0x01, 0x00, 0xF5, 0x08]))

        assert res == b"\x01\x02\x03\x04\x05\x06\x07\x08"

    @mock.patch("pyxcp.transport.eth_backend.socket.socket")
    @mock.patch("pyxcp.transport.eth_backend.selectors.DefaultSelector")
    def testUploadDropsPadding(self, mock_selector, mock_socket):
        ms = MockSocket()

        mock_socket.return_value = ms
        mock_selector.return_value = ms

        with Master("eth", config=create_config()) as xm:
            ms.push_packet(self.DefaultConnectResponse)
            xm.connect()

            # Positive response with four data bytes, padded to 8 bytes like a classic CAN frame.
            ms.push_frame("08 00 01 00 FF 11 22 33 44 AA AA AA")

            assert xm.upload(4) == b"\x11\x22\x33\x44"

    @mock.patch("pyxcp.transport.eth_backend.socket.socket")
    @mock.patch("pyxcp.transport.eth_backend.selectors.DefaultSelector")
    def testShortUpload(self, mock_selector, mock_socket):
        ms = MockSocket()

        mock_socket.return_value = ms
        mock_selector.return_value = ms

        with Master("eth", config=create_config()) as xm:
            ms.push_packet(self.DefaultConnectResponse)

            res = xm.connect()

            ms._mock_send.assert_called_with(self.DefaultConnectCmd)

            ms.push_frame("09 00 01 00 FF 01 02 03 04 05 06 07 08")

            res = xm.shortUpload(8, 0xCAFEBABE, 1)

            ms._mock_send.assert_called_with(
                bytes(
                    [
                        0x08,
                        0x00,
                        0x01,
                        0x00,
                        0xF4,
                        0x08,
                        0x00,
                        0x01,
                        0xBE,
                        0xBA,
                        0xFE,
                        0xCA,
                    ]
                )
            )

            assert res == b"\x01\x02\x03\x04\x05\x06\x07\x08"

    @mock.patch("pyxcp.transport.eth_backend.socket.socket")
    @mock.patch("pyxcp.transport.eth_backend.selectors.DefaultSelector")
    def testBuildChecksum(self, mock_selector, mock_socket):
        ms = MockSocket()

        mock_socket.return_value = ms
        mock_selector.return_value = ms

        with Master("eth", config=create_config()) as xm:
            ms.push_packet(self.DefaultConnectResponse)

            res = xm.connect()

            ms._mock_send.assert_called_with(self.DefaultConnectCmd)

            ms.push_frame("08 00 01 00 FF 09 00 00 04 05 06 07")

            res = xm.buildChecksum(1024)

            ms._mock_send.assert_called_with(
                bytes(
                    [
                        0x08,
                        0x00,
                        0x01,
                        0x00,
                        0xF3,
                        0x00,
                        0x00,
                        0x00,
                        0x00,
                        0x04,
                        0x00,
                        0x00,
                    ]
                )
            )

            assert res.checksumType == types.BuildChecksumResponse.checksumType.XCP_CRC_32
            assert res.checksum == 0x07060504

    @pytest.mark.skip
    @mock.patch("pyxcp.transport.eth_backend.socket.socket")
    @mock.patch("pyxcp.transport.eth_backend.selectors.DefaultSelector")
    def testTransportLayerCmd(self, mock_selector, mock_socket):
        ms = MockSocket()

        mock_socket.return_value = ms
        mock_selector.return_value = ms

        with Master("eth", config=create_config()) as xm:
            ms.push_packet(self.DefaultConnectResponse)

            res = xm.connect()

            ms._mock_send.assert_called_with(self.DefaultConnectCmd)

            ms.push_frame([0x03, 0x00, 0x01, 0x00, 0xFF, 0xAA, 0xBB])

            data = [0xBE, 0xEF]
            res = xm.transportLayerCmd(0x55, data)

            ms._mock_send.assert_called_with(bytes([0x04, 0x00, 0x01, 0x00, 0xF2, 0x55, 0xBE, 0xEF]))

        assert res == b"\xaa\xbb"

    @mock.patch("pyxcp.transport.eth_backend.socket.socket")
    @mock.patch("pyxcp.transport.eth_backend.selectors.DefaultSelector")
    def testUserCmd(self, mock_selector, mock_socket):
        ms = MockSocket()

        mock_socket.return_value = ms
        mock_selector.return_value = ms

        with Master("eth", config=create_config()) as xm:
            ms.push_packet(self.DefaultConnectResponse)

            res = xm.connect()

            ms._mock_send.assert_called_with(self.DefaultConnectCmd)

            ms.push_frame([0x03, 0x00, 0x01, 0x00, 0xFF, 0xAA, 0xBB])

            data = [0xBE, 0xEF]
            res = xm.userCmd(0x55, data)

            ms._mock_send.assert_called_with(bytes([0x04, 0x00, 0x01, 0x00, 0xF1, 0x55, 0xBE, 0xEF]))

        assert res == b"\xaa\xbb"

    @mock.patch("pyxcp.transport.eth_backend.socket.socket")
    @mock.patch("pyxcp.transport.eth_backend.selectors.DefaultSelector")
    def testGetVersion(self, mock_selector, mock_socket):
        ms = MockSocket()

        mock_socket.return_value = ms
        mock_selector.return_value = ms

        with Master("eth", config=create_config()) as xm:
            ms.push_packet(self.DefaultConnectResponse)

            res = xm.connect()

            ms._mock_send.assert_called_with(self.DefaultConnectCmd)

            ms.push_packet("FF 00 01 05 01 04")

            res = xm.getVersion()

            ms._mock_send.assert_called_with(bytes([0x02, 0x00, 0x01, 0x00, 0xC0, 0x00]))

            assert res.protocolMajor == 1
            assert res.protocolMinor == 5
            assert res.transportMajor == 1
            assert res.transportMinor == 4

    @mock.patch("pyxcp.transport.eth_backend.socket.socket")
    @mock.patch("pyxcp.transport.eth_backend.selectors.DefaultSelector")
    def testDownload(self, mock_selector, mock_socket):
        ms = MockSocket()

        mock_socket.return_value = ms
        mock_selector.return_value = ms

        with Master("eth", config=create_config()) as xm:
            ms.push_packet(self.DefaultConnectResponse)

            res = xm.connect()

            ms._mock_send.assert_called_with(self.DefaultConnectCmd)

            ms.push_frame([0x01, 0x00, 0x01, 0x00, 0xFF])

            data = [0xCA, 0xFE, 0xBA, 0xBE]
            res = xm.download(data)

            ms._mock_send.assert_called_with(bytes([0x06, 0x00, 0x01, 0x00, 0xF0, 0x04, 0xCA, 0xFE, 0xBA, 0xBE]))

        assert res == b""

    @mock.patch("pyxcp.transport.eth_backend.socket.socket")
    @mock.patch("pyxcp.transport.eth_backend.selectors.DefaultSelector")
    def testDownloadBlock(self, mock_selector, mock_socket):
        ms = MockSocket()

        mock_socket.return_value = ms
        mock_selector.return_value = ms
        with Master("eth", config=create_config()) as xm:
            ms.push_packet(self.DefaultConnectResponse)
            xm.connect()

            data = bytes([i for i in range(14)])
            # Downloading 14 bytes in block mode:
            #                               command code    n   payload...
            #  testing ->   DOWNLOAD:       0xF0,           14, 0, 1, 2, 3, 4, 5
            #               DOWNLOAD_NEXT:  0xEF,           8,  6, 7, 8, 9, 10,11
            #               DOWNLOAD_NEXT:  0xEF,           2,  12,13
            # DOWNLOAD service with block mode, this is the first DOWNLOAD packet of a block, no response
            # is expected from the slave device:
            res = xm.download(data=data, block_mode_length=len(data))
            assert res is None

            # DOWNLOAD service with normal mode, normal response expected
            ms.push_packet("FF")
            res = xm.download(data=data, block_mode_length=None)
            assert res == b""

    @mock.patch("pyxcp.transport.eth_backend.socket.socket")
    @mock.patch("pyxcp.transport.eth_backend.selectors.DefaultSelector")
    def testDownloadNext(self, mock_selector, mock_socket):
        ms = MockSocket()

        mock_socket.return_value = ms
        mock_selector.return_value = ms

        with Master("eth", config=create_config()) as xm:
            ms.push_packet(self.DefaultConnectResponse)

            res = xm.connect()

            ms._mock_send.assert_called_with(self.DefaultConnectCmd)

            ms.push_frame([0x01, 0x00, 0x01, 0x00, 0xFF])

            data = [0xCA, 0xFE, 0xBA, 0xBE]
            remaining_block_length = 42
            res = xm.downloadNext(data, remaining_block_length=remaining_block_length)

            ms._mock_send.assert_called_with(
                bytes(
                    [
                        0x06,
                        0x00,
                        0x01,
                        0x00,
                        0xEF,
                        remaining_block_length,
                        0xCA,
                        0xFE,
                        0xBA,
                        0xBE,
                    ]
                )
            )

        # no response shall be expected if it is not the last DOWNLOAD_NEXT packet of a block
        assert res is None

    @mock.patch("pyxcp.transport.eth_backend.socket.socket")
    @mock.patch("pyxcp.transport.eth_backend.selectors.DefaultSelector")
    def testDownloadNextBlock(self, mock_selector, mock_socket):
        ms = MockSocket()

        mock_socket.return_value = ms
        mock_selector.return_value = ms
        with Master("eth", config=create_config()) as xm:
            ms.push_packet(self.DefaultConnectResponse)
            xm.connect()

            data = bytes([i for i in range(14)])
            #  Downloading 14 bytes in block mode:
            #                               command code    n   payload...
            #               DOWNLOAD:       0xF0,           14, 0, 1, 2, 3, 4, 5
            #  testing ->   DOWNLOAD_NEXT:  0xEF,           8,  6, 7, 8, 9, 10,11
            #  testing ->   DOWNLOAD_NEXT:  0xEF,           2,  12,13

            # This is the first DOWNLOAD_NEXT packet of a block, no response is expected from the slave device.
            res = xm.downloadNext(data=data, remaining_block_length=8, last=False)
            assert res is None

            # This is the last DOWNLOAD_NEXT packet of a block, positive response is expected from the slave device.
            ms.push_packet("FF")
            res = xm.downloadNext(data=data, remaining_block_length=2, last=True)
            assert res == b""

    @pytest.mark.parametrize(
        "max_cto, length, expected",
        [
            (8, 6, [("DOWNLOAD", 6)]),
            (8, 10, [("DOWNLOAD", 10), ("DOWNLOAD_NEXT", 4)]),
            (8, 16, [("DOWNLOAD", 16), ("DOWNLOAD_NEXT", 10), ("DOWNLOAD_NEXT", 4)]),
            (248, 255, [("DOWNLOAD", 255), ("DOWNLOAD_NEXT", 9)]),
        ],
    )
    @mock.patch("pyxcp.transport.eth_backend.socket.socket")
    @mock.patch("pyxcp.transport.eth_backend.selectors.DefaultSelector")
    def testPushMasterBlockMode(self, mock_selector, mock_socket, max_cto, length, expected):
        ms = MockSocket()

        mock_socket.return_value = ms
        mock_selector.return_value = ms

        sent = []

        def send(command, *data):
            sent.append((command.name, data[0]))
            return b""

        with Master("eth", config=create_config()) as xm:
            xm.slaveProperties.update(maxCto=max_cto, maxBs=8, minSt=0, masterBlockMode=True)
            with (
                mock.patch.object(xm, "setMta"),
                mock.patch.object(xm.transport, "request", side_effect=send),
                mock.patch.object(xm.transport, "block_request", side_effect=send),
            ):
                xm.push(0x1000, 0, bytes(length))

        assert sent == expected

    @mock.patch("pyxcp.transport.eth_backend.socket.socket")
    @mock.patch("pyxcp.transport.eth_backend.selectors.DefaultSelector")
    def testDownloadMax(self, mock_selector, mock_socket):
        ms = MockSocket()

        mock_socket.return_value = ms
        mock_selector.return_value = ms

        with Master("eth", config=create_config()) as xm:
            ms.push_packet(self.DefaultConnectResponse)

            res = xm.connect()

            ms._mock_send.assert_called_with(self.DefaultConnectCmd)

            ms.push_frame([0x01, 0x00, 0x01, 0x00, 0xFF])

            data = [0xCA, 0xFE, 0xBA, 0xBE]
            res = xm.downloadMax(data)

            ms._mock_send.assert_called_with(bytes([0x05, 0x00, 0x01, 0x00, 0xEE, 0xCA, 0xFE, 0xBA, 0xBE]))

        assert res == b""

    @mock.patch("pyxcp.transport.eth_backend.socket.socket")
    @mock.patch("pyxcp.transport.eth_backend.selectors.DefaultSelector")
    def testShortDownload(self, mock_selector, mock_socket):
        ms = MockSocket()

        mock_socket.return_value = ms
        mock_selector.return_value = ms

        with Master("eth", config=create_config()) as xm:
            ms.push_packet(self.DefaultConnectResponse)

            res = xm.connect()

            ms._mock_send.assert_called_with(self.DefaultConnectCmd)

            ms.push_frame("01 00 01 00 FF")

            data = [0xCA, 0xFE, 0xBA, 0xBE]
            res = xm.shortDownload(0x12345678, 0x55, data)

            ms._mock_send.assert_called_with(
                bytes(
                    [
                        0x0C,
                        0x00,
                        0x01,
                        0x00,
                        0xED,
                        0x04,
                        0x00,
                        0x55,
                        0x78,
                        0x56,
                        0x34,
                        0x12,
                        0xCA,
                        0xFE,
                        0xBA,
                        0xBE,
                    ]
                )
            )

            assert res == b""

    @mock.patch("pyxcp.transport.eth_backend.socket.socket")
    @mock.patch("pyxcp.transport.eth_backend.selectors.DefaultSelector")
    def testModifyBits(self, mock_selector, mock_socket):
        ms = MockSocket()

        mock_socket.return_value = ms
        mock_selector.return_value = ms

        with Master("eth", config=create_config()) as xm:
            ms.push_packet(self.DefaultConnectResponse)

            res = xm.connect()

            ms._mock_send.assert_called_with(self.DefaultConnectCmd)

            ms.push_frame("01 00 01 00 ff")

            res = xm.modifyBits(0xFF, 0x1234, 0xABCD)

            ms._mock_send.assert_called_with(bytes([0x06, 0x00, 0x01, 0x00, 0xEC, 0xFF, 0x34, 0x12, 0xCD, 0xAB]))

            assert res == b""

    @mock.patch("pyxcp.transport.eth_backend.socket.socket")
    @mock.patch("pyxcp.transport.eth_backend.selectors.DefaultSelector")
    @pytest.mark.skip
    def testPagCommands(self, mock_selector, mock_socket):
        ms = MockSocket()

        mock_socket.return_value = ms
        mock_selector.return_value = ms

        with Master("eth", config=create_config()) as xm:
            ms.push_packet(self.DefaultConnectResponse)

            res = xm.connect()

            ms._mock_send.assert_called_with(self.DefaultConnectCmd)

            ms.push_packet("FF")

            res = xm.setCalPage(0x03, 0x12, 0x34)

            ms._mock_send.assert_called_with(bytes([0x04, 0x00, 0x01, 0x00, 0xEB, 0x03, 0x12, 0x34]))

            assert res == b""

            ms.push_packet("FF 00 00 55")

            res = xm.getCalPage(0x02, 0x44)

            ms._mock_send.assert_called_with(bytes([0x03, 0x00, 0x02, 0x00, 0xEA, 0x02, 0x44]))

            assert res == 0x55

            ms.push_packet("FF 10 01")

            res = xm.getPagProcessorInfo()

            ms._mock_send.assert_called_with(bytes([0x01, 0x00, 0x03, 0x00, 0xE9]))

            assert res.maxSegments == 16
            assert res.pagProperties.freezeSupported is True

            ms.push_packet("FF 00 00 00 78 56 34 12")

            res = xm.getSegmentInfo(0, 5, 1, 0)

            ms._mock_send.assert_called_with(bytes([0x05, 0x00, 0x04, 0x00, 0xE8, 0x00, 0x05, 0x01, 0x00]))

            assert res.basicInfo == 0x12345678

            ms.push_packet("FF aa bb cc 78 56")

            res = xm.getSegmentInfo(1, 5, 0, 0)

            ms._mock_send.assert_called_with(bytes([0x05, 0x00, 0x05, 0x00, 0xE8, 0x01, 0x05, 0x00, 0x00]))

            assert res.maxPages == 0xAA
            assert res.addressExtension == 0xBB
            assert res.maxMapping == 0xCC
            assert res.compressionMethod == 0x78
            assert res.encryptionMethod == 0x56

            ms.push_packet("FF 00 00 00 78 56 34 12")

            res = xm.getSegmentInfo(2, 5, 1, 3)

            ms._mock_send.assert_called_with(bytes([0x05, 0x00, 0x06, 0x00, 0xE8, 0x02, 0x05, 0x01, 0x03]))

            assert res.mappingInfo == 0x12345678

            ms.push_packet("FF 3F 55")

            res = xm.getPageInfo(0x12, 0x34)

            ms._mock_send.assert_called_with(bytes([0x04, 0x00, 0x07, 0x00, 0xE7, 0x00, 0x12, 0x34]))

            assert res[0].xcpWriteAccessWithEcu
            assert res[1] == 0x55

            ms.push_packet("FF")

            res = xm.setSegmentMode(0x01, 0x23)

            ms._mock_send.assert_called_with(bytes([0x03, 0x00, 0x08, 0x00, 0xE6, 0x01, 0x23]))

            assert res == b""

            ms.push_packet("FF 00 01")

            res = xm.getSegmentMode(0x23)

            ms._mock_send.assert_called_with(bytes([0x03, 0x00, 0x09, 0x00, 0xE5, 0x00, 0x23]))

            assert res == 0x01

            ms.push_packet("FF")

            res = xm.copyCalPage(0x12, 0x34, 0x56, 0x78)

            ms._mock_send.assert_called_with(bytes([0x05, 0x00, 0x0A, 0x00, 0xE4, 0x12, 0x34, 0x56, 0x78]))

            assert res == b""

    @mock.patch("pyxcp.transport.eth_backend.socket.socket")
    @mock.patch("pyxcp.transport.eth_backend.selectors.DefaultSelector")
    def testDaqCommands(self, mock_selector, mock_socket):
        ms = MockSocket()

        mock_socket.return_value = ms
        mock_selector.return_value = ms

        with Master("eth", config=create_config()) as xm:
            ms.push_packet(self.DefaultConnectResponse)

            res = xm.connect()

            ms._mock_send.assert_called_with(self.DefaultConnectCmd)

            ms.push_frame([0x01, 0x00, 0x01, 0x00, 0xFF])

            res = xm.setDaqPtr(2, 3, 4)

            ms._mock_send.assert_called_with(bytes([0x06, 0x00, 0x01, 0x00, 0xE2, 0x00, 0x02, 0x00, 0x03, 0x04]))

            assert res == b""

            ms.push_frame([0x01, 0x00, 0x02, 0x00, 0xFF])

            res = xm.writeDaq(31, 15, 1, 0x12345678)

            ms._mock_send.assert_called_with(
                bytes(
                    [
                        0x08,
                        0x00,
                        0x02,
                        0x00,
                        0xE1,
                        0x1F,
                        0x0F,
                        0x01,
                        0x78,
                        0x56,
                        0x34,
                        0x12,
                    ]
                )
            )

            assert res == b""

            ms.push_frame([0x01, 0x00, 0x03, 0x00, 0xFF])

            res = xm.setDaqListMode(0x3B, 256, 512, 1, 0xFF)

            ms._mock_send.assert_called_with(
                bytes(
                    [
                        0x08,
                        0x00,
                        0x03,
                        0x00,
                        0xE0,
                        0x3B,
                        0x00,
                        0x01,
                        0x00,
                        0x02,
                        0x01,
                        0xFF,
                    ]
                )
            )

            assert res == b""

            ms.push_frame([0x02, 0x00, 0x04, 0x00, 0xFF, 0x00])

            res = xm.startStopDaqList(1, 512)

            ms._mock_send.assert_called_with(bytes([0x04, 0x00, 0x04, 0x00, 0xDE, 0x01, 0x00, 0x02]))

            assert res.firstPid == 0

            ms.push_frame([0x01, 0x00, 0x05, 0x00, 0xFF])

            res = xm.startStopSynch(3)

            ms._mock_send.assert_called_with(bytes([0x02, 0x00, 0x05, 0x00, 0xDD, 0x03]))

            assert res == b""

            ms.push_packet("FF")

            res = xm.writeDaqMultiple(
                [
                    dict(bitOffset=1, size=2, address=3, addressExt=4),
                    dict(bitOffset=5, size=6, address=0x12345678, addressExt=7),
                ]
            )

            ms._mock_send.assert_called_with(
                bytes(
                    [
                        0x12,
                        0x00,
                        0x06,
                        0x00,
                        0xC7,
                        0x02,
                        0x01,
                        0x02,
                        0x03,
                        0x00,
                        0x00,
                        0x00,
                        0x04,
                        0x00,
                        0x05,
                        0x06,
                        0x78,
                        0x56,
                        0x34,
                        0x12,
                        0x07,
                        0x00,
                    ]
                )
            )

            assert res == b""

            ms.push_frame("08 00 07 00 FF 1F 03 04 78 56 34 12")

            res = xm.readDaq()

            ms._mock_send.assert_called_with(bytes([0x01, 0x00, 0x07, 0x00, 0xDB]))

            assert res.bitOffset == 31
            assert res.sizeofDaqElement == 3
            assert res.adressExtension == 4
            assert res.address == 0x12345678

            ms.push_frame("08 00 08 00 FF 00 03 04 78 56 34 12")

            res = xm.getDaqClock()

            ms._mock_send.assert_called_with(bytes([0x01, 0x00, 0x08, 0x00, 0xDC]))

            # todo: assert res.triggerInfo ==
            # todo: assert res.payloadFmt ==
            assert res.format == "LEGACY"
            assert res.timestamp == 0x12345678

            ms.push_frame("08 00 09 00 FF 55 00 01 34 12 22 03")

            res = xm.getDaqProcessorInfo()

            ms._mock_send.assert_called_with(bytes([0x01, 0x00, 0x09, 0x00, 0xDA]))

            assert res.daqProperties.overloadMsb is True
            assert res.daqProperties.bitStimSupported is False
            assert res.maxDaq == 256
            assert res.maxEventChannel == 0x1234
            assert res.minDaq == 0x22
            assert res.daqKeyByte.Optimisation_Type == "OM_ODT_TYPE_64"

            ms.push_frame("08 00 0A 00 FF 12 34 56 78 AA 34 12")

            res = xm.getDaqResolutionInfo()

            ms._mock_send.assert_called_with(bytes([0x01, 0x00, 0x0A, 0x00, 0xD9]))

            assert res.granularityOdtEntrySizeDaq == 0x12
            assert res.maxOdtEntrySizeDaq == 0x34
            assert res.granularityOdtEntrySizeStim == 0x56
            assert res.maxOdtEntrySizeStim == 0x78
            assert res.timestampMode.size == "S2"
            assert res.timestampMode.fixed is True
            assert res.timestampMode.unit == "DAQ_TIMESTAMP_UNIT_1PS"
            assert res.timestampTicks == 0x1234

            ms.push_frame("08 00 0B 00 FF AA 00 00 34 12 56 78")

            res = xm.getDaqListMode(256)

            ms._mock_send.assert_called_with(bytes([0x04, 0x00, 0x0B, 0x00, 0xDF, 0x00, 0x00, 0x01]))

            assert res.currentMode.resume is True
            assert res.currentMode.selected is False
            assert res.currentEventChannel == 0x1234
            assert res.currentPrescaler == 0x56
            assert res.currentPriority == 0x78

            ms.push_frame("07 00 0C 00 FF 48 EE 05 06 07 FF")

            res = xm.getDaqEventInfo(256)

            ms._mock_send.assert_called_with(bytes([0x04, 0x00, 0x0C, 0x00, 0xD7, 0x00, 0x00, 0x01]))

            assert res.daqEventProperties.consistency == "CONSISTENCY_DAQ"
            assert res.daqEventProperties.stim is True
            assert res.daqEventProperties.daq is False
            assert res.maxDaqList == 0xEE
            assert res.eventChannelNameLength == 0x05
            assert res.eventChannelTimeCycle == 0x06
            assert res.eventChannelTimeUnit == "EVENT_CHANNEL_TIME_UNIT_10MS"
            assert res.eventChannelPriority == 0xFF

            ms.push_packet("FF AA 34 12 02")

            res = xm.dtoCtrProperties(0x05, 0x1234, 0x5678, 0x02)

            ms._mock_send.assert_called_with(bytes([0x07, 0x00, 0x0D, 0x00, 0xC5, 0x05, 0x34, 0x12, 0x78, 0x56, 0x02]))

            assert res.properties.evtCtrPresent is True
            assert res.properties.relatedEventFixed is False
            assert res.relatedEventChannel == 0x1234
            assert res.mode.stimMode is True
            assert res.mode.daqMode is False

            ms.push_frame([0x01, 0x00, 0x0E, 0x00, 0xFF])

            res = xm.clearDaqList(256)

            ms._mock_send.assert_called_with(bytes([0x04, 0x00, 0x0E, 0x00, 0xE3, 0x00, 0x00, 0x01]))

            assert res == b""

            ms.push_frame("06 00 0F 00 FF 15 10 20 34 12")

            res = xm.getDaqListInfo(256)

            ms._mock_send.assert_called_with(bytes([0x04, 0x00, 0x0F, 0x00, 0xD8, 0x00, 0x00, 0x01]))

            assert res.daqListProperties.packed is True
            assert res.daqListProperties.eventFixed is False
            assert res.maxOdt == 0x10
            assert res.maxOdt == 0x10
            assert res.maxOdtEntries == 0x20
            assert res.fixedEvent == 0x1234

            ms.push_frame([0x01, 0x00, 0x10, 0x00, 0xFF])

            res = xm.freeDaq()

            ms._mock_send.assert_called_with(bytes([0x01, 0x00, 0x10, 0x00, 0xD6]))

            assert res == b""

            ms.push_frame([0x01, 0x00, 0x11, 0x00, 0xFF])

            res = xm.allocDaq(258)

            ms._mock_send.assert_called_with(bytes([0x04, 0x00, 0x11, 0x00, 0xD5, 0x00, 0x02, 0x01]))

            assert res == b""

            ms.push_frame([0x01, 0x00, 0x12, 0x00, 0xFF])

            res = xm.allocOdt(258, 3)

            ms._mock_send.assert_called_with(bytes([0x05, 0x00, 0x12, 0x00, 0xD4, 0x00, 0x02, 0x01, 0x03]))

            assert res == b""

            ms.push_frame([0x01, 0x00, 0x13, 0x00, 0xFF])

            res = xm.allocOdtEntry(258, 3, 4)

            ms._mock_send.assert_called_with(bytes([0x06, 0x00, 0x13, 0x00, 0xD3, 0x00, 0x02, 0x01, 0x03, 0x04]))

            assert res == b""

            ms.push_frame([0x01, 0x00, 0x14, 0x00, 0xFF])

            res = xm.setDaqPackedMode(258, 0)

            ms._mock_send.assert_called_with(bytes([0x05, 0x00, 0x14, 0x00, 0xC0, 0x01, 0x02, 0x01, 0x00]))

            assert res == b""

            ms.push_packet("FF 00 00 00 00")

            res = xm.getDaqPackedMode(258)

            ms._mock_send.assert_called_with(bytes([0x04, 0x00, 0x15, 0x00, 0xC0, 0x02, 0x02, 0x01]))

            assert res.daq_packed_mode == "NOT_PACKED"
            assert res.timestamp_mode.ts_present is False

            ms.push_frame([0x01, 0x00, 0x16, 0x00, 0xFF])

            res = xm.setDaqPackedMode(258, 2, 0b01, 0x1234)

            ms._mock_send.assert_called_with(
                bytes(
                    [
                        0x08,
                        0x00,
                        0x16,
                        0x00,
                        0xC0,
                        0x01,
                        0x02,
                        0x01,
                        0x02,
                        0x01,
                        0x34,
                        0x12,
                    ]
                )
            )

            assert res == b""

            ms.push_packet("FF 02 01 34 12")

            res = xm.getDaqPackedMode(258)

            ms._mock_send.assert_called_with(bytes([0x04, 0x00, 0x17, 0x00, 0xC0, 0x02, 0x02, 0x01]))

            assert res.daq_packed_mode == "EVENT_GROUPED"
            assert res.timestamp_mode.ts_present is True
            assert res.sample_count == 0x1234

    def testPackedModeHasErrorHandler(self):
        from pyxcp.errormatrix import ERROR_MATRIX

        handlers = ERROR_MATRIX[types.Command.SET_DAQ_PACKED_MODE]
        assert "ERR_CMD_UNKNOWN" in {str(k) for k in handlers}

    def testPackedModeNotImplemented(self):
        from pyxcp.master.errorhandler import getActions

        # Must resolve to actions (DISPLAY_ERROR -> SystemExit in the executor) and not raise InternalError.
        preActions, actions = getActions(types.Command.SET_DAQ_PACKED_MODE, types.XcpError.ERR_CMD_UNKNOWN)
        assert actions is not None

    @mock.patch("pyxcp.transport.eth_backend.socket.socket")
    @mock.patch("pyxcp.transport.eth_backend.selectors.DefaultSelector")
    def testGetPgmInfo(self, mock_selector, mock_socket):
        ms = MockSocket()

        mock_socket.return_value = ms
        mock_selector.return_value = ms

        with Master("eth", config=create_config()) as xm:
            ms.push_packet(self.DefaultConnectResponse)
            xm.connect()
            xm.slaveProperties.supportsPgm = True

            # One response per request: processor info, then GET_SECTOR_INFO modes 0, 1 and 2.
            responses = iter(["FF 01 01", "FF 00 01 00 00 10 00 00", "FF 00 01 00 00 04 00 00", "FF 05"])
            ms._mock_send.side_effect = lambda _: ms.push_packet(next(responses))

            res = xm.getPgmInfo()

            assert res["sectors"][0]["address"] == 0x1000
            assert res["sectors"][0]["length"] == 0x400
            assert res["sectors"][0]["nameLength"] == 5
            ms._mock_send.side_effect = None

    @mock.patch("pyxcp.transport.eth_backend.socket.socket")
    @mock.patch("pyxcp.transport.eth_backend.selectors.DefaultSelector")
    def testPgmCommands(self, mock_selector, mock_socket):
        ms = MockSocket()

        mock_socket.return_value = ms
        mock_selector.return_value = ms

        with Master("eth", config=create_config()) as xm:
            ms.push_packet(self.DefaultConnectResponse)

            res = xm.connect()

            ms._mock_send.assert_called_with(self.DefaultConnectCmd)

            ms.push_packet(b"\xff\x00\x01\x08\x2a\xff\x55")

            res = xm.programStart()

            ms._mock_send.assert_called_with(bytes([0x01, 0x00, 0x01, 0x00, 0xD2]))

            assert res.commModePgm.masterBlockMode is True
            assert res.commModePgm.interleavedMode is False
            assert res.commModePgm.slaveBlockMode is False
            assert res.maxCtoPgm == 8
            assert res.maxBsPgm == 0x2A
            assert res.minStPgm == 0xFF
            assert res.queueSizePgm == 0x55

            ms.push_packet("FF")

            res = xm.programClear(0x00, 0xA0000100)

            ms._mock_send.assert_called_with(
                bytes(
                    [
                        0x08,
                        0x00,
                        0x02,
                        0x00,
                        0xD1,
                        0x00,
                        0x00,
                        0x00,
                        0x00,
                        0x01,
                        0x00,
                        0xA0,
                    ]
                )
            )

            assert res == b""

            ms.push_packet("FF")

            res = xm.program([0x01, 0x02, 0x03, 0x04], block_length=4, last=True)

            ms._mock_send.assert_called_with(bytes([0x06, 0x00, 0x03, 0x00, 0xD0, 0x04, 0x01, 0x02, 0x03, 0x04]))

            assert res == b""

            ms.push_packet("FF")

            res = xm.programReset()

            ms._mock_send.assert_called_with(bytes([0x01, 0x00, 0x04, 0x00, 0xCF]))

            assert res == b""

            ms.push_packet("FF AA BB")

            res = xm.getPgmProcessorInfo()

            ms._mock_send.assert_called_with(bytes([0x01, 0x00, 0x05, 0x00, 0xCE]))

            assert res.pgmProperties.nonSeqPgmRequired is True
            assert res.pgmProperties.nonSeqPgmSupported is False
            assert res.maxSector == 0xBB

            ms.push_packet("FF AA BB CC 78 56 34 12")

            res = xm.getSectorInfo(0, 0x12)

            ms._mock_send.assert_called_with(bytes([0x03, 0x00, 0x06, 0x00, 0xCD, 0, 0x12]))

            assert res.clearSequenceNumber == 0xAA
            assert res.programSequenceNumber == 0xBB
            assert res.programmingMethod == 0xCC
            assert res.sectorInfo == 0x12345678

            ms.push_packet("FF AA")

            res = xm.getSectorInfo(2, 0x12)

            ms._mock_send.assert_called_with(bytes([0x03, 0x00, 0x07, 0x00, 0xCD, 2, 0x12]))

            assert res.sectorNameLength == 0xAA

            ms.push_packet("FF")

            res = xm.programPrepare(0x1234)

            ms._mock_send.assert_called_with(bytes([0x04, 0x00, 0x08, 0x00, 0xCC, 0x00, 0x34, 0x12]))

            assert res == b""

            ms.push_packet("FF")

            res = xm.programFormat(0x81, 0x82, 0x83, 0x01)

            ms._mock_send.assert_called_with(bytes([0x05, 0x00, 0x09, 0x00, 0xCB, 0x81, 0x82, 0x83, 0x01]))

            assert res == b""

            ms.push_packet("FF")

            res = xm.programNext([0x01, 0x02, 0x03, 0x04], remaining_block_length=4, last=True)

            ms._mock_send.assert_called_with(bytes([0x06, 0x00, 0x0A, 0x00, 0xCA, 0x04, 0x01, 0x02, 0x03, 0x04]))

            assert res == b""

            ms.push_packet("FF")

            res = xm.programMax([0x01, 0x02, 0x03, 0x04])

            ms._mock_send.assert_called_with(bytes([0x05, 0x00, 0x0B, 0x00, 0xC9, 0x01, 0x02, 0x03, 0x04]))

            assert res == b""

            ms.push_packet("FF")

            res = xm.programVerify(0x01, 0x0004, 0xCAFEBABE)

            ms._mock_send.assert_called_with(
                bytes(
                    [
                        0x08,
                        0x00,
                        0x0C,
                        0x00,
                        0xC8,
                        0x01,
                        0x04,
                        0x00,
                        0xBE,
                        0xBA,
                        0xFE,
                        0xCA,
                    ]
                )
            )

            assert res == b""

    @mock.patch("pyxcp.transport.eth_backend.socket.socket")
    @mock.patch("pyxcp.transport.eth_backend.selectors.DefaultSelector")
    def testDbgCommands(self, mock_selector, mock_socket):
        ms = MockSocket()

        mock_socket.return_value = ms
        mock_selector.return_value = ms

        with Master("eth", config=create_config()) as xm:
            ms.push_packet(self.DefaultConnectResponse)
            res = xm.connect()
            ms._mock_send.assert_called_with(self.DefaultConnectCmd)

            ms.push_packet(b"\xff\x01\x00\x02\x03\xff\xfe\xca")
            res = xm.dbgAttach()
            ms._mock_send.assert_called_with(bytes([0x03, 0x00, 0x01, 0x00, 0xC0, 0xFC, 0x00]))

            assert res.major == 1
            assert res.minor == 0
            assert res.timeout1 == 2
            assert res.timeout7 == 3
            assert res.maxCtoDbg == 0xCAFE

            ms.push_packet(b"\xff\x04\xfe\xca\xef\xbe\xad\xde")
            res = xm.dbgGetVendorInfo()
            ms._mock_send.assert_called_with(bytes([0x03, 0x00, 0x02, 0x00, 0xC0, 0xFC, 0x01]))

            assert res.length == 4
            assert res.vendorId == 0xCAFE
            assert res.vendorInfo == list(b"\xef\xbe\xad\xde")

            ms.push_packet(b"\xff\xff\x04\x02\x01\x03")
            res = xm.dbgGetModeInfo()
            ms._mock_send.assert_called_with(bytes([0x03, 0x00, 0x03, 0x00, 0xC0, 0xFC, 0x02]))

            assert res.maxHwIoPins == 4
            assert res.dialect == 2
            assert res.feature == 1
            assert res.serviceLevel == 3

            ms.push_packet(b"\xff\xff\xff\xff\xbe\xba\xfe\xca")
            res = xm.dbgGetJtagId()
            ms._mock_send.assert_called_with(bytes([0x03, 0x00, 0x04, 0x00, 0xC0, 0xFC, 0x03]))

            assert res.jtagId == 0xCAFEBABE

            ms.push_packet(b"\xff")
            res = xm.dbgHaltAfterReset()
            ms._mock_send.assert_called_with(bytes([0x03, 0x00, 0x05, 0x00, 0xC0, 0xFC, 0x04]))

            assert res == b""

            ms.push_packet(b"\xff\x02\x01\x03\x01\x02\x02\x03\x02\x02")
            res = xm.dbgGetHwioInfo(0)
            ms._mock_send.assert_called_with(bytes([0x04, 0x00, 0x06, 0x00, 0xC0, 0xFC, 0x05, 0x00]))

            assert res.num == 2
            assert res.pins[0].index == 1
            assert res.pins[0].mode == 3
            assert res.pins[0].pinClass == 1
            assert res.pins[0].state == 2
            assert res.pins[1].index == 2
            assert res.pins[1].mode == 3
            assert res.pins[1].pinClass == 2
            assert res.pins[1].state == 2

            ms.push_packet(b"\xff")
            res = xm.dbgSetHwioEvent(0, 1)
            ms._mock_send.assert_called_with(bytes([0x05, 0x00, 0x07, 0x00, 0xC0, 0xFC, 0x06, 0x00, 0x01]))

            assert res == b""

            ms.push_packet(b"\xff\x01\x00")
            res = xm.dbgHwioControl([[1, 2, 0], [2, 0, 0]])
            ms._mock_send.assert_called_with(
                bytes(
                    [
                        0x0C,
                        0x00,
                        0x08,
                        0x00,
                        0xC0,
                        0xFC,
                        0x07,
                        0x02,
                        0x01,
                        0x02,
                        0x00,
                        0x00,
                        0x02,
                        0x00,
                        0x00,
                        0x00,
                    ]
                )
            )

            assert res[0] == 1
            assert res[1] == 0

            ms.push_packet(b"\xff")
            res = xm.dbgExclusiveTargetAccess(1, 0)
            ms._mock_send.assert_called_with(bytes([0x05, 0x00, 0x09, 0x00, 0xC0, 0xFC, 0x08, 0x01, 0x00]))

            assert res == b""

            ms.push_packet(b"\xff\xff\x02\x00\x01\x04\x03\x02\x01\x00\x02\xca\xfe\xba\xbe")
            res = xm.dbgSequenceMultiple(0x3, 0)
            ms._mock_send.assert_called_with(bytes([0x06, 0x00, 0x0A, 0x00, 0xC0, 0xFC, 0x09, 0x03, 0x00, 0x00]))

            assert res.num == 2
            assert res.results[0].status == 0
            assert res.results[0].repeat == 1
            assert res.results[0].tdo == 0x04030201
            assert res.results[1].status == 0
            assert res.results[1].repeat == 2
            assert res.results[1].tdo == 0xCAFEBABE

            ms.push_packet(b"\xff\x02\x08\xaa\x10\xaa\x55")
            res = xm.dbgLlt(0, 1)
            ms._mock_send.assert_called_with(bytes([0x05, 0x00, 0x0B, 0x00, 0xC0, 0xFC, 0x0A, 0x00, 0x01]))

            assert res.num == 2
            assert res.results[0].length == 8
            assert res.results[0].data == list(b"\xaa")
            assert res.results[1].length == 16
            assert res.results[1].data == list(b"\xaa\x55")

            ms.push_packet(b"\xff\xff\xff\xff\x0d\xf0\xad\xba")
            res = xm.dbgReadModifyWrite(1, 4, 0xCAFEBABE, 0xFFFFFFFF, 0xDEADBEEF)
            ms._mock_send.assert_called_with(
                bytes(
                    [
                        0x18,
                        0x00,
                        0x0C,
                        0x00,
                        0xC0,
                        0xFC,
                        0x0B,
                        0x00,
                        0x01,
                        0x04,
                        0x00,
                        0x00,
                        0xBE,
                        0xBA,
                        0xFE,
                        0xCA,
                        0x00,
                        0x00,
                        0x00,
                        0x00,
                        0xFF,
                        0xFF,
                        0xFF,
                        0xFF,
                        0xEF,
                        0xBE,
                        0xAD,
                        0xDE,
                    ]
                )
            )

            assert res.value == 0xBAADF00D

            ms.push_packet(b"\xff")
            res = xm.dbgWrite(1, 4, 0xAAAA0001, [0xDDDD0001, 0xDDDD0002])
            ms._mock_send.assert_called_with(
                bytes(
                    [
                        0x18,
                        0x00,
                        0x0D,
                        0x00,
                        0xC0,
                        0xFC,
                        0x0C,
                        0x00,
                        0x01,
                        0x04,
                        0x02,
                        0x00,
                        0x01,
                        0x00,
                        0xAA,
                        0xAA,
                        0x00,
                        0x00,
                        0x00,
                        0x00,
                        0x01,
                        0x00,
                        0xDD,
                        0xDD,
                        0x02,
                        0x00,
                        0xDD,
                        0xDD,
                    ]
                )
            )

            assert res == b""

            ms.push_packet(b"\xff")
            res = xm.dbgWriteNext(2, [0xDDDD0003, 0xDDDD0004])
            ms._mock_send.assert_called_with(
                bytes(
                    [
                        0x10,
                        0x00,
                        0x0E,
                        0x00,
                        0xC0,
                        0xFC,
                        0x0D,
                        0x00,
                        0x02,
                        0x00,
                        0x00,
                        0x00,
                        0x03,
                        0x00,
                        0xDD,
                        0xDD,
                        0x04,
                        0x00,
                        0xDD,
                        0xDD,
                    ]
                )
            )

            assert res == b""

            ms.push_packet(b"\xff")
            res = xm.dbgWriteCan1(1, 0xAAAA0001)
            ms._mock_send.assert_called_with(
                bytes(
                    [
                        0x08,
                        0x00,
                        0x0F,
                        0x00,
                        0xC0,
                        0xFC,
                        0x0E,
                        0x01,
                        0x01,
                        0x00,
                        0xAA,
                        0xAA,
                    ]
                )
            )

            assert res == b""

            ms.push_packet(b"\xff")
            res = xm.dbgWriteCan2(4, 2)
            ms._mock_send.assert_called_with(bytes([0x05, 0x00, 0x10, 0x00, 0xC0, 0xFC, 0x0F, 0x04, 0x02]))

            assert res == b""

            ms.push_packet(b"\xff")
            res = xm.dbgWriteCanNext(1, [0xCAFEBABE])
            ms._mock_send.assert_called_with(
                bytes(
                    [
                        0x08,
                        0x00,
                        0x11,
                        0x00,
                        0xC0,
                        0xFC,
                        0x10,
                        0x01,
                        0xBE,
                        0xBA,
                        0xFE,
                        0xCA,
                    ]
                )
            )

            assert res == b""

            ms.push_packet(b"\xff\xff\xff\xff\x01\x00\xdd\xdd\x02\x00\xdd\xdd")
            res = xm.dbgRead(1, 4, 2, 0xAAAA0001)
            ms._mock_send.assert_called_with(
                bytes(
                    [
                        0x10,
                        0x00,
                        0x12,
                        0x00,
                        0xC0,
                        0xFC,
                        0x11,
                        0x00,
                        0x01,
                        0x04,
                        0x02,
                        0x00,
                        0x01,
                        0x00,
                        0xAA,
                        0xAA,
                        0x00,
                        0x00,
                        0x00,
                        0x00,
                    ]
                )
            )

            assert res.data[0] == 0xDDDD0001
            assert res.data[1] == 0xDDDD0002

            ms.push_packet(b"\xff")
            res = xm.dbgReadCan1(1, 0xAAAA0001)
            ms._mock_send.assert_called_with(
                bytes(
                    [
                        0x08,
                        0x00,
                        0x13,
                        0x00,
                        0xC0,
                        0xFC,
                        0x12,
                        0x01,
                        0x01,
                        0x00,
                        0xAA,
                        0xAA,
                    ]
                )
            )

            assert res == b""

            ms.push_packet(b"\xff")
            res = xm.dbgReadCan2(4, 2)
            ms._mock_send.assert_called_with(bytes([0x05, 0x00, 0x14, 0x00, 0xC0, 0xFC, 0x13, 0x04, 0x02]))

            assert res == b""

            ms.push_packet(
                "FF 01 00 00 D0 00 00 00 07 00 00 00 00 00 00 00 00 01 00 00 00 00 00 00 00 00 00 00 00 00 00 00 05 00"
                " 06 00 00 00 00 00 01 01 00 00 00 00 00 00 00 00 00 00 00 00 00 00 05 00 07 00 00 00 00 00 02 01 00 00"
                "00 00 00 00 00 00 01 00 00 00 00 00 05 00 01 00 00 00 00 00 03 01 00 00 00 00 00 00 00 00 02 00 00 00 "
                "00 00 05 00 04 00 00 00 00 00 04 02 00 00 00 00 00 00 00 00 02 00 00 00 00 00 05 00 04 00 00 00 00 00 "
                "00 00 01 00 00 00 00 00 05 00 05 00 00 00 00 00 05 02 00 00 00 00 00 00 00 00 02 00 00 00 00 00 05 00 "
                "04 00 00 00 00 00 00 00 02 00 00 00 00 00 05 00 05 00 00 00 00 00 06 01 00 00 00 00 00 00 00 00 04 00 "
                "00 00 00 00 05 00 05 00 00 00 00 00"
            )
            res = xm.dbgGetTriDescTbl()
            ms._mock_send.assert_called_with(
                bytes(
                    [
                        0x08,
                        0x00,
                        0x15,
                        0x00,
                        0xC0,
                        0xFC,
                        0x14,
                        0x00,
                        0x00,
                        0x00,
                        0x00,
                        0x00,
                    ]
                )
            )

            assert res.mode == 1
            assert res.length == 208
            assert res.table.tri_cnt == 7
            assert res.table.tris[0].tri == 0
            assert res.table.tris[0].trad_cnt == 1
            assert res.table.tris[0].trads[0].trai == 0x0
            assert res.table.tris[0].trads[0].trdt == 0x5
            assert res.table.tris[0].trads[0].trat == 0x6
            assert res.table.tris[1].tri == 1
            assert res.table.tris[1].trad_cnt == 1
            assert res.table.tris[1].trads[0].trai == 0x0
            assert res.table.tris[1].trads[0].trdt == 0x5
            assert res.table.tris[1].trads[0].trat == 0x7
            assert res.table.tris[2].tri == 2
            assert res.table.tris[2].trad_cnt == 1
            assert res.table.tris[2].trads[0].trai == 0x10000
            assert res.table.tris[2].trads[0].trdt == 0x5
            assert res.table.tris[2].trads[0].trat == 0x1
            assert res.table.tris[3].tri == 3
            assert res.table.tris[3].trad_cnt == 1
            assert res.table.tris[3].trads[0].trai == 0x20000
            assert res.table.tris[3].trads[0].trdt == 0x5
            assert res.table.tris[3].trads[0].trat == 0x4
            assert res.table.tris[4].tri == 4
            assert res.table.tris[4].trad_cnt == 2
            assert res.table.tris[4].trads[0].trai == 0x20000
            assert res.table.tris[4].trads[0].trdt == 0x5
            assert res.table.tris[4].trads[0].trat == 0x4
            assert res.table.tris[4].trads[1].trai == 0x10000
            assert res.table.tris[4].trads[1].trdt == 0x5
            assert res.table.tris[4].trads[1].trat == 0x5
            assert res.table.tris[5].tri == 5
            assert res.table.tris[5].trad_cnt == 2
            assert res.table.tris[5].trads[0].trai == 0x20000
            assert res.table.tris[5].trads[0].trdt == 0x5
            assert res.table.tris[5].trads[0].trat == 0x4
            assert res.table.tris[5].trads[1].trai == 0x20000
            assert res.table.tris[5].trads[1].trdt == 0x5
            assert res.table.tris[5].trads[1].trat == 0x5
            assert res.table.tris[6].tri == 6
            assert res.table.tris[6].trad_cnt == 1
            assert res.table.tris[6].trads[0].trai == 0x40000
            assert res.table.tris[6].trads[0].trdt == 0x5
            assert res.table.tris[6].trads[0].trat == 0x5

            ms.push_packet("FF 00 0F 00 81 00 0A 34 00 00 00 00 00 00 00 00 00 C2 03")
            res = xm.dbgLlbt([0x01, 0x00, 0x05, 0x34, 0x00, 0x26, 0x25, 0xA0, 0xDC, 0x03])
            ms._mock_send.assert_called_with(
                bytes(
                    [
                        0x10,
                        0x00,
                        0x16,
                        0x00,
                        0xC0,
                        0xFC,
                        0x15,
                        0x00,
                        0x0A,
                        0x00,
                        0x01,
                        0x00,
                        0x05,
                        0x34,
                        0x00,
                        0x26,
                        0x25,
                        0xA0,
                        0xDC,
                        0x03,
                    ]
                )
            )

            assert res.length == 15
            assert res.data == list(b"\x81\x00\x0a\x34\x00\x00\x00\x00\x00\x00\x00\x00\x00\xc2\x03")

    @mock.patch("pyxcp.transport.eth_backend.socket.socket")
    @mock.patch("pyxcp.transport.eth_backend.selectors.DefaultSelector")
    def testTimeCorrelationProperties(self, mock_selector, mock_socket):
        ms = MockSocket()

        mock_socket.return_value = ms
        mock_selector.return_value = ms

        with Master("eth", config=create_config()) as xm:
            ms.push_packet(self.DefaultConnectResponse)

            res = xm.connect()

            ms._mock_send.assert_called_with(self.DefaultConnectCmd)

            ms.push_packet("FF 15 25 01 1F 00 78 56")

            res = xm.timeCorrelationProperties(
                response_fmt=2,
                get_clk_info=True,
                cluster_id=0x1234,
                time_sync_bridge=1,
                set_cluster_id=True,
            )

            ms._mock_send.assert_called_with(bytes([0x06, 0x00, 0x01, 0x00, 0xC6, 0x16, 0x01, 0x00, 0x34, 0x12]))

            assert res.slave_config.response_fmt == 0x15 & 0x03
            assert res.slave_config.daq_ts_relation == 0x25 & 0x01
            assert res.slave_config.time_sync_bridge == (0x15 >> 3) & 0x03
            assert res.observable_clocks.xcp_slv_clk == 0x25 & 0x03
            assert res.sync_state.slv_clk_sync_state == 0x01
            assert res.clock_info.clk_relation is True
            assert res.cluster_id == 0x5678


def fake_slave(ms, connect_response, download_response="FF"):
    """Answer each command sent to the mocked socket and record the command codes."""
    responses = {
        0xFF: connect_response,
        0xFB: "FF 00 00 00 00 00 00 10",  # GET_COMM_MODE_INFO: no master block mode
        0xD2: "FF 00 00 08 00 00 00",  # PROGRAM_START: maxCtoPgm=8, no master block mode
        0xF6: "FF",  # SET_MTA
        0xF5: "FF 11 22 33 44",  # UPLOAD
        0xF0: download_response,  # DOWNLOAD
        0xD0: "FF",  # PROGRAM
    }
    commands = []

    def reply(frame):
        command = bytes(frame)[4]  # the frame starts with a 4 byte XCP on Ethernet header
        commands.append(command)
        ms.push_packet(responses[command])

    ms._mock_send.side_effect = reply
    return commands


class TestNormalModeDownload:
    # CommModeBasic=0x80: GET_COMM_MODE_INFO is supported. MaxCto=8.
    ConnectResponse = "FF 1D 80 08 DC 05 01 01"

    @pytest.mark.parametrize(
        "setup, method, args, command",
        [("getCommModeInfo", "push", (0x100, 0), 0xF0), ("programStart", "flash_program", (0x100,), 0xD0)],
    )
    @mock.patch("pyxcp.transport.eth_backend.socket.socket")
    @mock.patch("pyxcp.transport.eth_backend.selectors.DefaultSelector")
    def testReadsResponseOfEveryPacket(self, mock_selector, mock_socket, setup, method, args, command):
        ms = MockSocket()

        mock_socket.return_value = ms
        mock_selector.return_value = ms
        commands = fake_slave(ms, self.ConnectResponse)

        with Master("eth", config=create_config()) as xm:
            xm.connect()
            getattr(xm, setup)()
            getattr(xm, method)(*args, bytes(12))

            assert xm.upload(4) == b"\x11\x22\x33\x44"
            assert not xm.transport.resQueue

        assert commands[2:] == [0xF6, command, command, 0xF5]

    @mock.patch("pyxcp.transport.eth_backend.socket.socket")
    @mock.patch("pyxcp.transport.eth_backend.selectors.DefaultSelector")
    def testRejectedDownloadRaises(self, mock_selector, mock_socket):
        ms = MockSocket()

        mock_socket.return_value = ms
        mock_selector.return_value = ms
        fake_slave(ms, self.ConnectResponse, download_response="FE 24")  # ERR_ACCESS_DENIED

        with Master("eth", config=create_config()) as xm:
            xm.connect()
            xm.getCommModeInfo()

            with pytest.raises(XcpSystemExit, match="ERR_ACCESS_DENIED"):
                xm.push(0x100, 0, bytes(6))

    @mock.patch("pyxcp.transport.eth_backend.socket.socket")
    @mock.patch("pyxcp.transport.eth_backend.selectors.DefaultSelector")
    def testPushWithoutCommModeInfo(self, mock_selector, mock_socket):
        ms = MockSocket()

        mock_socket.return_value = ms
        mock_selector.return_value = ms
        # CommModeBasic=0x00: GET_COMM_MODE_INFO is not supported.
        commands = fake_slave(ms, "FF 1D 00 08 DC 05 01 01")

        with Master("eth", config=create_config()) as xm:
            xm.connect()
            xm.push(0x100, 0, b"abc")

        assert commands == [0xFF, 0xF6, 0xF0]


@pytest.mark.parametrize(
    "max_cto, max_cto_pgm, expected",
    [
        (16, 8, [(types.Command.PROGRAM, 12, 6), (types.Command.PROGRAM_NEXT, 6, 6)]),
        (8, 16, [(types.Command.PROGRAM, 12, 12)]),
    ],
)
def test_flash_program_block_mode_uses_programming_cto(max_cto, max_cto_pgm, expected):
    sent = []

    def capture(command, length, *data):
        sent.append((command, length, len(data)))
        return b""

    with mock.patch("pyxcp.master.master.create_transport") as create_transport:
        create_transport.return_value.request.side_effect = capture
        create_transport.return_value.block_request.side_effect = capture
        with Master("eth", config=create_config()) as xm:
            xm.slaveProperties.maxCto = max_cto
            xm.slaveProperties.pgmProcessor.update(maxCtoPgm=max_cto_pgm, maxBsPgm=8, minStPgm=0, masterBlockMode=True)
            with mock.patch.object(xm, "setMta"):
                xm.flash_program(0x1000, bytes(range(12)))

    assert sent == expected


def fake_upload_slave(memory: bytes, bytes_per_element: int, uploads: list):
    """Answer UPLOAD like a slave: alignment bytes (AG - 1), then the requested elements."""
    mta = 0

    def request(command, length, *data):
        nonlocal mta
        assert command == types.Command.UPLOAD
        uploads.append(length)
        byte_count = length * bytes_per_element
        response = bytes(bytes_per_element - 1) + memory[mta : mta + byte_count]
        mta += byte_count
        return response

    return request


@pytest.mark.parametrize(
    "address_granularity, bytes_per_element, length, expected_uploads",
    [
        (types.AddressGranularity.BYTE, 1, 16, [7, 7, 2]),
        (types.AddressGranularity.WORD, 2, 16, [3, 3, 2]),
        (types.AddressGranularity.WORD, 2, 5, [3]),
        (types.AddressGranularity.DWORD, 4, 16, [1, 1, 1, 1]),
        (types.AddressGranularity.DWORD, 4, 6, [1, 1]),
    ],
)
def test_fetch_counts_bytes_for_any_address_granularity(address_granularity, bytes_per_element, length, expected_uploads):
    memory = bytes(range(32))
    uploads = []
    with mock.patch("pyxcp.master.master.create_transport") as create_transport:
        create_transport.return_value.request.side_effect = fake_upload_slave(memory, bytes_per_element, uploads)
        with Master("eth", config=create_config()) as xm:
            xm.slaveProperties.maxCto = 8
            xm.slaveProperties.slaveBlockMode = False
            xm.slaveProperties.addressGranularity = address_granularity
            xm.slaveProperties.bytesPerElement = bytes_per_element
            data = xm.fetch(length)

    assert data == memory[:length]
    # Each UPLOAD response (PID, AG - 1 alignment bytes, elements) has to fit into MAX_CTO = 8.
    assert uploads == expected_uploads


def test_verify_fetches_whole_checksum_block_for_word_granularity():
    memory = bytes(range(16))
    cs = checksum.check(memory, "XCP_ADD_11")
    with mock.patch("pyxcp.master.master.create_transport"), Master("eth", config=create_config()) as xm:
        xm.slaveProperties.bytesPerElement = 2
        with (
            mock.patch.object(xm, "setMta"),
            mock.patch.object(xm, "buildChecksum", return_value=mock.Mock(checksum=cs, checksumType="XCP_ADD_11")),
            mock.patch.object(xm, "fetch", side_effect=lambda length: memory[:length]) as fetch,
        ):
            assert xm.verify(0x100, 8)  # BUILD_CHECKSUM block size is 8 WORDs = 16 bytes.
        fetch.assert_called_once_with(16)
