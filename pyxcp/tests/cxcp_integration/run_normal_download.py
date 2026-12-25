"""Exercise normal-mode DOWNLOAD and PROGRAM responses against cxcp ECUSim."""

import argparse
import re
import subprocess  # nosec B404 - invokes the local test build and simulator without a shell
import sys
import tempfile
from pathlib import Path

from pyxcp import types
from pyxcp.config import create_application_from_config
from pyxcp.master import Master
from pyxcp.master.errorhandler import SystemExit as XcpSystemExit

from run import ADDRESS, SOURCE, free_port, prepare_source, wait_for_server


DENIED_ADDRESS = 0xD000
CASES = ("no-comm-info", "download", "download-denied", "program", "program-denied")


def build_simulator(source, case):
    config = source / "examples" / "xcpsim" / "xcp_config.h"
    text = config.read_text()
    options = {
        "XCP_ENABLE_GET_COMM_MODE_INFO": "XCP_OFF" if case == "no-comm-info" else "XCP_ON",
        "XCP_ENABLE_PGM_COMMANDS": "XCP_ON",
    }
    for option, value in options.items():
        text, count = re.subn(rf"(?m)^(#define {option}\s+)XCP_(?:ON|OFF)\b", rf"\g<1>{value}", text)
        if count != 1:
            raise RuntimeError(f"Expected one {option} setting, found {count}")
    text, count = re.subn(r"(?m)^(\s*#define XCP_MAX_CTO\s+)\(64\)", r"\g<1>(8)", text)
    if count != 1:
        raise RuntimeError(f"Expected one XCP_MAX_CTO setting, found {count}")
    config.write_text(text)

    hook = source / "examples" / "ECUSim" / "app_config.c"
    text = hook.read_text()
    original = "    return XCP_TRUE;\n}"
    if text.count(original) != 1:
        raise RuntimeError("Expected one ECUSim memory access hook")
    text = text.replace(original, "    return access != XCP_MEM_ACCESS_WRITE || mta.address != 0xD000U;\n}")
    hook.write_text(text)

    simulator = source / "examples" / "ECUSim"
    build = source / "build" / "normal-download"
    subprocess.run(["/usr/bin/cmake", "-S", str(simulator), "-B", str(build)], check=True)  # nosec B603
    subprocess.run(["/usr/bin/cmake", "--build", str(build), "--parallel", "2"], check=True)  # nosec B603
    return build / "ECUSim"


def check_client(port, process, case):
    wait_for_server(process, port)
    app = create_application_from_config({"Transport": {"Eth": {"host": "127.0.0.1", "port": port, "protocol": "TCP"}}})
    with Master("eth", config=app) as master:
        master.connect()
        if master.slaveProperties.maxCto != 8:
            raise AssertionError(f"Expected MAX_CTO=8, got {master.slaveProperties.maxCto}")
        if case == "no-comm-info":
            if master.slaveProperties.optionalCommMode:
                raise AssertionError("GET_COMM_MODE_INFO unexpectedly advertised")
        else:
            master.getCommModeInfo()
            if master.slaveProperties.masterBlockMode:
                raise AssertionError("Expected normal mode")

        program = case.startswith("program")
        if program:
            master.programStart()
            if master.slaveProperties.pgmProcessor.masterBlockMode:
                raise AssertionError("Expected normal programming mode")

        command = types.Command.PROGRAM if program else types.Command.DOWNLOAD
        requests = []
        request = master.transport.request
        block_request = master.transport.block_request

        def record_request(cmd, *data):
            if cmd == command:
                requests.append("request")
            return request(cmd, *data)

        def record_block_request(cmd, *data):
            if cmd == command:
                requests.append("block_request")
            return block_request(cmd, *data)

        master.transport.request = record_request
        master.transport.block_request = record_block_request
        transfer = master.flash_program if program else lambda address, data: master.push(address, 0, data)

        if case.endswith("-denied"):
            try:
                transfer(DENIED_ADDRESS, bytes(range(6)))
            except XcpSystemExit as exc:
                if "ERR_ACCESS_DENIED" not in str(exc):
                    raise AssertionError(f"Expected ERR_ACCESS_DENIED, got {exc}") from exc
            else:
                raise AssertionError("Rejected full packet returned without an error")
            if requests != ["request"]:
                raise AssertionError(f"Expected one response-waiting request, got {requests}")
        else:
            for length in (5, 6, 12, 13):
                requests.clear()
                data = bytes(range(length))
                transfer(ADDRESS, data)
                expected = ["request"] * ((length + 5) // 6)
                if requests != expected:
                    raise AssertionError(f"Length {length}: expected {expected}, got {requests}")
                if not program:
                    master.setMta(ADDRESS)
                    actual = master.fetch(length)
                    if actual != data:
                        raise AssertionError(f"Length {length}: received {actual.hex()}, expected {data.hex()}")
        if program:
            master.programReset()
        master.disconnect()
    print(f"PASS: {case}", flush=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--case", choices=CASES, required=True)
    args = parser.parse_args()
    if not (SOURCE / "examples" / "ECUSim" / "CMakeLists.txt").is_file():
        raise RuntimeError("Mount a cxcp checkout read-only at /cxcp")
    with tempfile.TemporaryDirectory(prefix="pyxcp-cxcp-normal-") as directory:
        root = Path(directory)
        source = root / "cxcp"
        prepare_source(source)
        simulator = build_simulator(source, args.case)
        port = free_port()
        with (root / "ECUSim.log").open("w+") as log:
            process = subprocess.Popen(  # nosec B603 - simulator is built from the explicitly mounted cxcp checkout
                [str(simulator), "-t", "-4", "-p", str(port)], cwd=root, stdout=log, stderr=subprocess.STDOUT
            )
            try:
                check_client(port, process, args.case)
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
