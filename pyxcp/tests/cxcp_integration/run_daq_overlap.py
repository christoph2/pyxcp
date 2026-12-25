"""Exercise overlapping DAQ measurements against cxcp ECUSim."""

import argparse
import logging
import re
import struct
import subprocess  # nosec B404 - invokes the local test build and simulator without a shell
import sys
import tempfile
import threading
from pathlib import Path

from pyxcp import types
from pyxcp.config import create_application_from_config
from pyxcp.daq_stim import DaqList, DaqOnlinePolicy
from pyxcp.master import Master

from run import ADDRESS, SOURCE, build_simulator, free_port, prepare_source, wait_for_server


DATA = bytes(range(1, 17))
CASES = {
    "contained": [("word", 0, "U32"), ("byte", 2, "U8")],
    "alias": [("alias", 0, "U8"), ("flags", 0, "U8")],
    "partial": [("low", 0, "U16"), ("high", 1, "U16")],
    "mixed": [
        ("word", 0, "U32"),
        ("byte", 2, "U8"),
        ("next", 4, "U16"),
        ("alias", 6, "U8"),
        ("flags", 6, "U8"),
        ("low", 4, "U16"),
        ("high", 5, "U16"),
    ],
    "issue-210": [("Core0", 0, "F32"), ("Core1", 4, "F32"), ("Core2", 8, "F32"), ("Core3", 11, "F32")],
}
SIZES = {"U8": 1, "U16": 2, "U32": 4, "F32": 4}


class Capture(DaqOnlinePolicy):
    def __init__(self, daq_list):
        super().__init__([daq_list], logger=logging.getLogger("cxcp_daq_overlap"))
        self.pid_off = False
        self.received = threading.Event()
        self.values = None

    def on_daq_list(self, daq_list, timestamp0, timestamp1, payload):
        if not self.received.is_set():
            self.values = payload
            self.received.set()


def check_client(port, process, case, slave_byte_order):
    wait_for_server(process, port)
    measurements = CASES[case]
    daq_list = DaqList("overlap", 0, False, False, [(name, ADDRESS + offset, 0, kind) for name, offset, kind in measurements])
    policy = Capture(daq_list)
    app = create_application_from_config({"Transport": {"Eth": {"host": "127.0.0.1", "port": port, "protocol": "TCP"}}})
    with Master("eth", config=app, policy=policy) as master:
        master.connect()
        expected_order = types.ByteOrder.INTEL if slave_byte_order == "little" else types.ByteOrder.MOTOROLA
        if master.slaveProperties.byteOrder != expected_order:
            raise AssertionError(f"Unexpected slave byte order: {master.slaveProperties.byteOrder}")
        master.setMta(ADDRESS)
        master.download(DATA)
        policy.setup()
        headers = [name for name, _ in daq_list.headers]
        policy.start()
        try:
            if not policy.received.wait(10):
                raise TimeoutError(f"No decoded DAQ sample for {case}; headers: {headers}")
            actual = dict(zip(headers, policy.values, strict=True))
            expected = {}
            for name, offset, kind in measurements:
                raw = DATA[offset : offset + SIZES[kind]]
                expected[name] = (
                    struct.unpack(("<" if slave_byte_order == "little" else ">") + "f", raw)[0]
                    if kind == "F32"
                    else int.from_bytes(raw, slave_byte_order)
                )
            if actual != expected or len(headers) != len(expected):
                raise AssertionError(f"{case}: expected {expected}, got {actual}; headers: {headers}")
        finally:
            policy.stop()
        master.disconnect()
    print(f"PASS: overlapping DAQ {case}: {actual}", flush=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--server-only", action="store_true")
    mode.add_argument("--client-only", action="store_true")
    parser.add_argument("--case", choices=(*CASES, "all"), default="all")
    parser.add_argument("--port", type=int)
    parser.add_argument("--slave-byte-order", choices=("little", "big"))
    args = parser.parse_args()
    if args.port is not None and not 1 <= args.port <= 65535:
        parser.error("--port must be between 1 and 65535")
    if args.client_only:
        if args.slave_byte_order is None:
            parser.error("--client-only requires --slave-byte-order")
        for case in CASES if args.case == "all" else (args.case,):
            check_client(args.port or 5555, None, case, args.slave_byte_order)
        return
    if args.slave_byte_order is not None:
        parser.error("--slave-byte-order requires --client-only")
    if args.server_only and args.case != "all":
        parser.error("--case cannot be used with --server-only")
    if not (SOURCE / "examples" / "ECUSim" / "CMakeLists.txt").is_file():
        raise RuntimeError("Mount a cxcp checkout read-only at /cxcp")
    with tempfile.TemporaryDirectory(prefix="pyxcp-cxcp-daq-") as directory:
        root = Path(directory)
        source = root / "cxcp"
        prepare_source(source)
        config = source / "examples" / "xcpsim" / "xcp_config.h"
        text, count = re.subn(
            r"(?m)^(#define XCP_ENABLE_SET_DAQ_LIST_MODE\s+)XCP_OFF\b", r"\g<1>XCP_ON", config.read_text()
        )
        if count != 1:
            raise RuntimeError(f"Expected one XCP_ENABLE_SET_DAQ_LIST_MODE setting, found {count}")
        config.write_text(text)
        simulator = build_simulator(source, "XCP_ADD_44")
        if args.server_only:
            subprocess.run([str(simulator), "-t", "-4", "-p", str(args.port or 5555)], cwd=root, check=True)  # nosec B603
            return
        port = args.port or free_port()
        with (root / "ECUSim.log").open("w+") as log:
            process = subprocess.Popen(  # nosec B603 - simulator is built from the explicitly mounted cxcp checkout
                [str(simulator), "-t", "-4", "-p", str(port)], cwd=root, stdout=log, stderr=subprocess.STDOUT
            )
            try:
                for case in CASES if args.case == "all" else (args.case,):
                    check_client(port, process, case, sys.byteorder)
            except BaseException:
                log.flush()
                log.seek(0)
                print(log.read(), file=sys.stderr)
                raise
            finally:
                process.terminate()
                try:
                    process.wait(timeout=10)
                except subprocess.TimeoutExpired:
                    process.kill()
                    process.wait()


if __name__ == "__main__":
    main()
