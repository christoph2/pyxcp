"""Verify master-block DOWNLOAD frames against cxcp ECUSim over TCP."""

import argparse
import re
import select
import socket
import struct
import subprocess  # nosec B404 - invokes the local test build and simulator without a shell
import sys
import tempfile
import threading
from pathlib import Path
from unittest import mock

from pyxcp import types
from pyxcp.config import create_application_from_config
from pyxcp.master import Master

from run import ADDRESS, SOURCE, free_port, prepare_source, wait_for_server


DOWNLOAD = types.Command.DOWNLOAD
DOWNLOAD_NEXT = types.Command.DOWNLOAD_NEXT
CASES = {
    8: {
        5: [(DOWNLOAD, 5)],
        6: [(DOWNLOAD, 6)],
        7: [(DOWNLOAD, 7), (DOWNLOAD_NEXT, 1)],
        10: [(DOWNLOAD, 10), (DOWNLOAD_NEXT, 4)],
        11: [(DOWNLOAD, 11), (DOWNLOAD_NEXT, 5)],
        12: [(DOWNLOAD, 12), (DOWNLOAD_NEXT, 6)],
        13: [(DOWNLOAD, 13), (DOWNLOAD_NEXT, 7), (DOWNLOAD_NEXT, 1)],
        16: [(DOWNLOAD, 16), (DOWNLOAD_NEXT, 10), (DOWNLOAD_NEXT, 4)],
        48: [(DOWNLOAD, 48)] + [(DOWNLOAD_NEXT, remaining) for remaining in (42, 36, 30, 24, 18, 12, 6)],
        49: [(DOWNLOAD, 48)] + [(DOWNLOAD_NEXT, remaining) for remaining in (42, 36, 30, 24, 18, 12, 6)] + [(DOWNLOAD, 1)],
    },
    248: {
        245: [(DOWNLOAD, 245)],
        246: [(DOWNLOAD, 246)],
        247: [(DOWNLOAD, 247), (DOWNLOAD_NEXT, 1)],
        255: [(DOWNLOAD, 255), (DOWNLOAD_NEXT, 9)],
    },
}


class FrameProxy:
    """Forward the TCP stream unchanged and capture complete master-side XCP frames."""

    def __init__(self, server_port):
        self.server_port = server_port
        self.listener = socket.socket()
        self.listener.bind(("127.0.0.1", 0))
        self.listener.listen(1)
        self.listener.settimeout(0.1)
        self.port = self.listener.getsockname()[1]
        self.frames = []
        self.lock = threading.Lock()
        self.stop = threading.Event()
        self.error = None
        self.thread = threading.Thread(target=self._serve)

    def __enter__(self):
        self.thread.start()
        return self

    def __exit__(self, exc_type, exc, traceback):
        self.stop.set()
        self.thread.join(timeout=10)
        self.listener.close()
        if self.thread.is_alive():
            raise RuntimeError("TCP capture proxy did not stop")
        if self.error is not None:
            if exc is not None:
                print(f"TCP capture proxy failed: {self.error}", file=sys.stderr)
            else:
                raise RuntimeError("TCP capture proxy failed") from self.error

    def snapshot(self):
        with self.lock:
            return list(self.frames)

    def _serve(self):
        try:
            while not self.stop.is_set():
                try:
                    client, _ = self.listener.accept()
                    break
                except socket.timeout:
                    continue
            else:
                return
            with client, socket.create_connection(("127.0.0.1", self.server_port), timeout=10) as server:
                server.settimeout(None)
                pending = bytearray()
                while not self.stop.is_set():
                    ready, _, _ = select.select([client, server], [], [], 0.1)
                    for peer in ready:
                        data = peer.recv(4096)
                        if not data:
                            return
                        if peer is client:
                            pending.extend(data)
                            while len(pending) >= 4:
                                size = struct.unpack_from("<H", pending)[0]
                                if size == 0 or size > 255:
                                    raise ValueError(f"Unexpected XCP frame length: {size}")
                                if len(pending) < size + 4:
                                    break
                                frame = bytes(pending[4 : size + 4])
                                del pending[: size + 4]
                                with self.lock:
                                    self.frames.append(frame)
                        (server if peer is client else client).sendall(data)
        except Exception as exc:
            self.error = exc


def build_simulator(source, max_cto):
    config = source / "examples" / "xcpsim" / "xcp_config.h"
    text = config.read_text()
    for option in ("XCP_ENABLE_MASTER_BLOCKMODE", "XCP_ENABLE_DOWNLOAD_NEXT"):
        text, count = re.subn(rf"(?m)^(#define {option}\s+)XCP_OFF\b", r"\g<1>XCP_ON", text)
        if count != 1:
            raise RuntimeError(f"Expected one {option} setting, found {count}")
    text, count = re.subn(r"(?m)^(\s*#define XCP_MAX_CTO\s+)\(64\)", rf"\g<1>({max_cto})", text)
    if count != 1:
        raise RuntimeError(f"Expected one XCP_MAX_CTO setting, found {count}")
    config.write_text(text)

    build = source / "build" / "block-download"
    subprocess.run(["/usr/bin/cmake", "-S", str(source / "examples" / "ECUSim"), "-B", str(build)], check=True)  # nosec B603
    subprocess.run(["/usr/bin/cmake", "--build", str(build), "--parallel", "2"], check=True)  # nosec B603
    return build / "ECUSim"


def check_download(port, process, max_cto, lengths):
    wait_for_server(process, port)
    with FrameProxy(port) as proxy:
        app = create_application_from_config({"Transport": {"Eth": {"host": "127.0.0.1", "port": proxy.port, "protocol": "TCP"}}})
        with Master("eth", config=app) as master:
            master.connect()
            master.getCommModeInfo()
            if master.slaveProperties.maxCto != max_cto or not master.slaveProperties.masterBlockMode:
                raise AssertionError("ECUSim did not advertise the requested master-block configuration")
            if master.slaveProperties.maxBs != 8:
                raise AssertionError(f"Expected MAX_BS=8, got {master.slaveProperties.maxBs}")
            for length in lengths:
                before = len(proxy.snapshot())
                data = bytes(range(length))
                master.push(ADDRESS, 0, data)
                frames = [frame for frame in proxy.snapshot()[before:] if frame[0] in (DOWNLOAD, DOWNLOAD_NEXT)]
                commands = [(frame[0], frame[1]) for frame in frames]
                expected = CASES[max_cto][length]
                if commands != expected:
                    raise AssertionError(f"MAX_CTO={max_cto}, length={length}: expected {expected}, got {commands}")
                if b"".join(frame[2:] for frame in frames) != data:
                    raise AssertionError(f"MAX_CTO={max_cto}, length={length}: transmitted payload differs")
                master.setMta(ADDRESS)
                received = master.fetch(length)
                if received != data:
                    raise AssertionError(f"MAX_CTO={max_cto}, length={length}: RAM readback differs")
                print(f"PASS: MAX_CTO={max_cto}, length={length}", flush=True)
            master.disconnect()


def check_program():
    app = create_application_from_config({"Transport": {"Eth": {"host": "127.0.0.1", "port": 5555, "protocol": "TCP"}}})
    cases = [(8, 8, length, CASES[8][length]) for length in (5, 6, 7, 10, 12, 13, 16)]
    cases.extend([(16, 8, 10, CASES[8][10]), (8, 16, 12, [(DOWNLOAD, 12)])])
    for max_cto, max_cto_pgm, length, download_commands in cases:
        sent = []

        def capture(command, *args):
            sent.append((command, args[0], bytes(args[1:])))
            return b""

        with mock.patch("pyxcp.master.master.create_transport") as create_transport:
            create_transport.return_value.request.side_effect = capture
            create_transport.return_value.block_request.side_effect = capture
            with Master("eth", config=app) as master:
                master.slaveProperties.maxCto = max_cto
                master.slaveProperties.pgmProcessor.update(
                    maxCtoPgm=max_cto_pgm, maxBsPgm=8, minStPgm=0, masterBlockMode=True
                )
                with mock.patch.object(master, "setMta"):
                    master.flash_program(ADDRESS, bytes(range(length)))
        expected = [
            (types.Command.PROGRAM if command == DOWNLOAD else types.Command.PROGRAM_NEXT, remaining)
            for command, remaining in download_commands
        ]
        actual = [(command, remaining) for command, remaining, _ in sent]
        if actual != expected:
            raise AssertionError(f"PROGRAM length={length}: expected {expected}, got {actual}")
        if any(len(chunk) > max_cto_pgm - 2 for _, _, chunk in sent):
            raise AssertionError(f"PROGRAM length={length}: packet exceeds MAX_CTO_PGM={max_cto_pgm}")
        if b"".join(chunk for _, _, chunk in sent) != bytes(range(length)):
            raise AssertionError(f"PROGRAM length={length}: transmitted payload differs")
        print(f"PASS: mocked PROGRAM MAX_CTO={max_cto}, MAX_CTO_PGM={max_cto_pgm}, length={length}", flush=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--cto", type=int, choices=tuple(CASES), default=8)
    parser.add_argument("--length", type=int)
    parser.add_argument("--program-unit", action="store_true", help="Run mocked programming checks without cxcp")
    args = parser.parse_args()
    if args.program_unit:
        if args.length is not None or args.cto != 8:
            parser.error("--program-unit cannot be combined with --length or a non-default --cto")
        check_program()
        return
    if args.length is not None and args.length not in CASES[args.cto]:
        parser.error(f"--length must be one of {tuple(CASES[args.cto])} for --cto {args.cto}")
    lengths = [args.length] if args.length is not None else CASES[args.cto]
    if not (SOURCE / "examples" / "ECUSim" / "CMakeLists.txt").is_file():
        raise RuntimeError("Mount a cxcp checkout read-only at /cxcp")
    with tempfile.TemporaryDirectory(prefix="pyxcp-cxcp-block-") as directory:
        root = Path(directory)
        source = root / "cxcp"
        prepare_source(source)
        simulator = build_simulator(source, args.cto)
        port = free_port()
        with (root / "ECUSim.log").open("w+") as log:
            process = subprocess.Popen(  # nosec B603 - simulator is built from the explicitly mounted cxcp checkout
                [str(simulator), "-t", "-4", "-p", str(port)], cwd=root, stdout=log, stderr=subprocess.STDOUT
            )
            try:
                check_download(port, process, args.cto, lengths)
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
