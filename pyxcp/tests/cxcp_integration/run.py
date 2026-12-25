"""Optional end-to-end checksum tests against a local cxcp checkout."""

import argparse
import os
import re
import shutil
import socket
import subprocess  # nosec B404 - invokes the local test build and simulator without a shell
import sys
import tempfile
import time
from pathlib import Path

from pyxcp import checksum, types
from pyxcp.config import create_application_from_config
from pyxcp.master import Master


SOURCE = Path("/cxcp")
DATA = bytes(range(1, 9))
EXPECTED = {
    "XCP_ADD_22": {"little": 0x1410, "big": 0x1014},
    "XCP_ADD_24": {"little": 0x1410, "big": 0x1014},
    "XCP_ADD_44": {"little": 0x0C0A0806, "big": 0x06080A0C},
}
ADDRESS = 0xC000


def prepare_source(destination):
    for name in ("src", "inc", "flsemu"):
        shutil.copytree(
            SOURCE / name,
            destination / name,
            ignore=shutil.ignore_patterns(".git", "build", "CMakeFiles", "__pycache__", "*.o", "*.obj"),
        )
    simulator = destination / "examples" / "ECUSim"
    simulator.mkdir(parents=True)
    for pattern in ("CMakeLists.txt", "*.c", "*.cpp", "*.h"):
        for path in (SOURCE / "examples" / "ECUSim").glob(pattern):
            shutil.copy2(path, simulator / path.name)
    config_dir = destination / "examples" / "xcpsim"
    config_dir.mkdir()
    shutil.copy2(SOURCE / "examples" / "xcpsim" / "xcp_config.h", config_dir)


def build_simulator(source, algorithm):
    config = source / "examples" / "xcpsim" / "xcp_config.h"
    text = config.read_text()
    text, replacements = re.subn(
        r"(?m)^(#define XCP_CHECKSUM_METHOD\s+)\S+",
        rf"\g<1>XCP_CHECKSUM_METHOD_{algorithm}",
        text,
    )
    if replacements != 1:
        raise RuntimeError(f"Expected one checksum configuration, found {replacements}")
    config.write_text(text)
    build = source / "build" / algorithm
    subprocess.run(["/usr/bin/cmake", "-S", str(source / "examples" / "ECUSim"), "-B", str(build)], check=True)  # nosec B603
    subprocess.run(["/usr/bin/cmake", "--build", str(build), "--parallel", "2"], check=True)  # nosec B603
    return build / "ECUSim"


def free_port():
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        return sock.getsockname()[1]


def wait_for_server(process, port):
    deadline = time.monotonic() + (30 if process is not None else 180)
    while time.monotonic() < deadline:
        if process is not None and process.poll() is not None:
            raise RuntimeError(f"ECUSim exited with status {process.returncode}")
        try:
            with socket.create_connection(("127.0.0.1", port), timeout=0.2):
                return
        except OSError:
            time.sleep(0.1)
    raise TimeoutError("ECUSim did not start listening")


def check_client(algorithm, port, slave_byte_order, process=None):
    wait_for_server(process, port)
    app = create_application_from_config({"Transport": {"Eth": {"host": "127.0.0.1", "port": port, "protocol": "TCP"}}})
    with Master("eth", config=app) as master:
        master.connect()
        expected_order = types.ByteOrder.INTEL if slave_byte_order == "little" else types.ByteOrder.MOTOROLA
        if master.slaveProperties.byteOrder != expected_order:
            raise AssertionError(f"Unexpected slave byte order: {master.slaveProperties.byteOrder}")
        master.setMta(ADDRESS)
        master.download(DATA)
        master.setMta(ADDRESS)
        if master.fetch(len(DATA)) != DATA:
            raise AssertionError("Downloaded bytes did not round-trip")
        master.setMta(ADDRESS)
        response = master.buildChecksum(len(DATA))
        if response.checksumType != algorithm:
            raise AssertionError(f"Unexpected checksum method: {response.checksumType}")
        if response.checksum != EXPECTED[algorithm][slave_byte_order]:
            raise AssertionError(f"Unexpected slave checksum: {response.checksum:#x}")
        if not checksum.validate_checksum(DATA, response):
            raise AssertionError("Correct data failed checksum validation")
        if checksum.validate_checksum(bytes(len(DATA)), response):
            raise AssertionError("Incorrect data passed checksum validation")
        if not master.verify(ADDRESS, len(DATA)):
            raise AssertionError("Master verification failed")
        master.disconnect()
    print(f"PASS {algorithm} (master {sys.byteorder}-endian, slave {slave_byte_order}-endian)", flush=True)


def check_algorithm(simulator, algorithm, directory):
    port = free_port()
    log_path = directory / f"{algorithm}.log"
    with log_path.open("w+") as log:
        process = subprocess.Popen(  # nosec B603 - simulator is built from the explicitly mounted cxcp checkout
            [str(simulator), "-t", "-4", "-p", str(port)], cwd=directory, stdout=log, stderr=subprocess.STDOUT
        )
        try:
            check_client(algorithm, port, sys.byteorder, process)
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


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--server-only", choices=EXPECTED)
    mode.add_argument("--client-only", choices=EXPECTED)
    parser.add_argument("--slave-byte-order", choices=("little", "big"))
    parser.add_argument("--port", type=int, default=5555)
    args = parser.parse_args()
    if args.client_only:
        if args.slave_byte_order is None:
            parser.error("--client-only requires --slave-byte-order")
        check_client(args.client_only, args.port, args.slave_byte_order)
        return
    if args.slave_byte_order is not None:
        parser.error("--slave-byte-order requires --client-only")
    if not (SOURCE / "examples" / "ECUSim" / "CMakeLists.txt").is_file():
        raise RuntimeError("Mount a cxcp checkout read-only at /cxcp")
    print(f"Running on {os.uname().machine}, {sys.byteorder}-endian", flush=True)
    with tempfile.TemporaryDirectory(prefix="pyxcp-cxcp-") as directory:
        root = Path(directory)
        source = root / "cxcp"
        prepare_source(source)
        if args.server_only:
            simulator = build_simulator(source, args.server_only)
            subprocess.run([str(simulator), "-t", "-4", "-p", str(args.port)], cwd=root, check=True)  # nosec B603
            return
        for algorithm in EXPECTED:
            simulator = build_simulator(source, algorithm)
            check_algorithm(simulator, algorithm, root)


if __name__ == "__main__":
    main()
