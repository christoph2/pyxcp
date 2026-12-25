"""Reproduce multi-part GET_SEED behavior against an isolated cxcp ECUSim."""

import argparse
import re
import shutil
import subprocess  # nosec B404 - invokes the local test build and simulator without a shell
import sys
import tempfile
from pathlib import Path

from pyxcp import types
from pyxcp.config import create_application_from_config
from pyxcp.master import Master

from run import SOURCE, free_port, prepare_source, wait_for_server


SEED = bytes(range(16))


def build_simulator(source):
    config = source / "examples" / "xcpsim" / "xcp_config.h"
    text = config.read_text()
    for option in ("XCP_ENABLE_GET_SEED", "XCP_ENABLE_UNLOCK"):
        text, count = re.subn(rf"(?m)^(#define {option}\s+)XCP_OFF\b", r"\g<1>XCP_ON", text)
        if count != 1:
            raise RuntimeError(f"Expected one {option} setting, found {count}")
    text, count = re.subn(r"(?m)^(\s*#define XCP_MAX_CTO\s+)\(64\)", r"\g<1>(8)", text)
    if count != 1:
        raise RuntimeError(f"Expected one XCP_MAX_CTO setting, found {count}")
    config.write_text(text)

    simulator = source / "examples" / "ECUSim"
    shutil.copy2(Path(__file__).with_name("seed_hooks.c"), simulator / "seed_hooks.c")
    with (simulator / "CMakeLists.txt").open("a") as cmake:
        cmake.write("\ntarget_sources(ECUSim PRIVATE seed_hooks.c)\n")
    build = source / "build" / "seed"
    subprocess.run(["/usr/bin/cmake", "-S", str(simulator), "-B", str(build)], check=True)  # nosec B603
    subprocess.run(["/usr/bin/cmake", "--build", str(build), "--parallel", "2"], check=True)  # nosec B603
    return build / "ECUSim"


def check_seed(port, process, can_parser_adapter):
    wait_for_server(process, port)
    app = create_application_from_config({"Transport": {"Eth": {"host": "127.0.0.1", "port": port, "protocol": "TCP"}}})
    received = []

    def key_from_seed(resource, seed):
        if resource != types.RESOURCE_VALUES["daq"]:
            raise AssertionError(f"Unexpected resource: {resource}")
        received.append(seed)
        if seed != SEED:
            raise AssertionError(f"Expected 16 seed bytes, received {len(seed)}: {seed.hex()}")
        return b"\xa5"

    with Master("eth", config=app) as master:
        master.connect()
        if master.slaveProperties.maxCto != 8:
            raise AssertionError(f"Expected MAX_CTO=8, got {master.slaveProperties.maxCto}")
        if can_parser_adapter:
            # Only select CAN's GET_SEED parser; the actual transport remains Ethernet.
            master.transport_name = "can"
        master.seed_n_key_function = key_from_seed
        master.cond_unlock("daq")
        if received != [SEED] or master.getCurrentProtectionStatus()["daq"]:
            raise AssertionError("DAQ was not unlocked with the complete seed")
        master.disconnect()
    print("PASS: complete 16-byte seed and DAQ unlock", flush=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--can-parser-adapter", action="store_true", help="Exercise CAN's seed parser over Ethernet")
    args = parser.parse_args()
    if not (SOURCE / "examples" / "ECUSim" / "CMakeLists.txt").is_file():
        raise RuntimeError("Mount a cxcp checkout read-only at /cxcp")
    with tempfile.TemporaryDirectory(prefix="pyxcp-cxcp-seed-") as directory:
        root = Path(directory)
        source = root / "cxcp"
        prepare_source(source)
        simulator = build_simulator(source)
        port = free_port()
        with (root / "ECUSim.log").open("w+") as log:
            process = subprocess.Popen(  # nosec B603 - simulator is built from the explicitly mounted cxcp checkout
                [str(simulator), "-t", "-4", "-p", str(port)], cwd=root, stdout=log, stderr=subprocess.STDOUT
            )
            try:
                check_seed(port, process, args.can_parser_adapter)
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
