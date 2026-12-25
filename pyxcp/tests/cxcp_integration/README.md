# Optional cxcp interoperability tests

These tests build the local pyXCP checkout and run it against three separately
built cxcp ECUSim instances over TCP. They check CONNECT byte order, RAM
write/read, `BUILD_CHECKSUM`, `validate_checksum`, and `Master.verify` against
independent expected values for `XCP_ADD_22`, `XCP_ADD_24`, and `XCP_ADD_44`.
The 8-byte test data is aligned to both word sizes. Unaligned checksum behavior
is intentionally not specified here.

The test is opt-in and is not included in pytest discovery or GitHub Actions.
It needs Docker, an accessible cxcp checkout with `examples/ECUSim`, and
Docker's multi-platform emulation (or a native host) for the chosen platform.
The image installs pyXCP from this checkout; its build requires network access.
The cxcp source is mounted read-only and copied into a temporary directory.
The test container has no external network access; the simulator only listens
inside that container, where its unrestricted memory access is isolated.

From the pyXCP repository root in PowerShell, for example:

```powershell
docker build --platform linux/s390x -f pyxcp\tests\cxcp_integration\Dockerfile -t pyxcp-cxcp:s390x .
docker run --rm --platform linux/s390x --network none `
  --mount "type=bind,source=C:\csprojects\cxcp,target=/cxcp,readonly" pyxcp-cxcp:s390x
```

Replace `linux/s390x` and the image tag with `linux/amd64`, `linux/arm64`,
or `linux/arm/v7` for the other target architectures. Emulated builds can take
considerably longer and availability depends on the Docker host and Python
dependencies. Both projects run on the chosen architecture, so s390x verifies
the big-endian slave path.

To test different master and slave architectures without exposing any ports,
build both images, start the simulator in an isolated network namespace, and
let the master share that namespace. For example, with an AMD64 master and an
s390x slave (repeat for each `XCP_ADD_22`, `XCP_ADD_24`, and `XCP_ADD_44`):

```powershell
$server = docker run -d --rm --platform linux/s390x --network none `
  --mount "type=bind,source=C:\csprojects\cxcp,target=/cxcp,readonly" `
  pyxcp-cxcp:s390x --server-only XCP_ADD_44
try {
  docker run --rm --platform linux/amd64 --network "container:$server" `
    pyxcp-cxcp:amd64 --client-only XCP_ADD_44 --slave-byte-order big
} finally {
  docker stop $server
}
```

For the reverse direction, swap the platform and image names and use
`--slave-byte-order little`. `--client-only` waits for the server build and
startup; the shared network namespace has no external network connection.

The simulator configuration is copied and its checksum method changed only in
the temporary copy. The mounted checkout must be buildable, including any
local modifications. Any build, startup, protocol, or assertion error fails
the command. cxcp revisions can change simulator configuration or behavior;
record the checkout revisions when reporting results.

## Multi-part seed reproduction

`run_seed.py` exercises a 16-byte seed with `XCP_MAX_CTO=8`. It requires a
cxcp version supporting multi-part GET_SEED responses. The harness enables
the seed/key commands and builds ECUSim with the deterministic test-only
hooks in `seed_hooks.c`; these hooks are not suitable for real security.

```powershell
docker build --platform linux/amd64 -f pyxcp\tests\cxcp_integration\Dockerfile -t pyxcp-cxcp:seed .
docker run --rm --platform linux/amd64 --network none `
  --mount "type=bind,source=C:\path\to\cxcp,target=/cxcp,readonly" `
  --entrypoint /opt/pyxcp/bin/python pyxcp-cxcp:seed `
  /build/pyxcp/pyxcp/tests/cxcp_integration/run_seed.py
```

For diagnosing `cond_unlock()` independently of Ethernet's GET_SEED parser,
append `--can-parser-adapter`. This selects the CAN seed parser while the
actual connection remains TCP; it is not a CAN transport test. On versions
with the Ethernet parser defect the unadapted run fails to parse the first
segmented response. With only that parser defect fixed, affected versions may
still pass an incomplete seed to the key callback.

## Normal-mode downloads and programming

`run_normal_download.py` checks normal-mode responses with `XCP_MAX_CTO=8`.
The `no-comm-info` case disables `GET_COMM_MODE_INFO`; `download` tests
5-, 6-, 12-, and 13-byte RAM transfers and reads the data back. The
`download-denied` case requires an `ERR_ACCESS_DENIED` response to a
full-sized packet. `program` and `program-denied` exercise the equivalent
response handling for `flash_program()`. The test checks that each packet
uses the response-waiting transport path.

The harness enables programming and temporarily modifies the simulator's
memory-access hook to reject writes at `0xD000`. These changes are made only
in the temporary cxcp copy; the mounted checkout is not modified. ECUSim
acknowledges `PROGRAM` but does not write the programmed data, so these
cases do not verify flash contents.

```powershell
docker build --platform linux/amd64 -f pyxcp\tests\cxcp_integration\Dockerfile -t pyxcp-cxcp:normal .
foreach ($case in @('no-comm-info', 'download', 'download-denied', 'program', 'program-denied')) {
  docker run --rm --platform linux/amd64 --network none `
    --mount "type=bind,source=C:\path\to\cxcp,target=/cxcp,readonly" `
    --entrypoint /opt/pyxcp/bin/python pyxcp-cxcp:normal `
    /build/pyxcp/pyxcp/tests/cxcp_integration/run_normal_download.py --case $case
  if ($LASTEXITCODE -ne 0) { throw "Failed: $case" }
}
```

These are regression checks: versions affected by #364 are expected to fail.
They run over Ethernet, not against a real ECU or a physical flash device.

## Master-block downloads

`run_block_download.py` enables cxcp master-block mode and verifies RAM
readback and the actual `DOWNLOAD` / `DOWNLOAD_NEXT` frames using a
transparent local TCP proxy. The cases cover packet boundaries, multiple
blocks, `XCP_MAX_CTO=8`, and a 255-byte block with `XCP_MAX_CTO=248`.
Only the temporary cxcp configuration is changed.

```powershell
docker build --platform linux/amd64 -f pyxcp\tests\cxcp_integration\Dockerfile -t pyxcp-cxcp:block .
foreach ($cto in @(8, 248)) {
  docker run --rm --platform linux/amd64 --network none `
    --mount "type=bind,source=C:\path\to\cxcp,target=/cxcp,readonly" `
    --entrypoint /opt/pyxcp/bin/python pyxcp-cxcp:block `
    /build/pyxcp/pyxcp/tests/cxcp_integration/run_block_download.py --cto $cto
  if ($LASTEXITCODE -ne 0) { throw "Failed: MAX_CTO=$cto" }
}
docker run --rm --platform linux/amd64 --network none `
  --entrypoint /opt/pyxcp/bin/python pyxcp-cxcp:block `
  /build/pyxcp/pyxcp/tests/cxcp_integration/run_block_download.py --program-unit
if ($LASTEXITCODE -ne 0) { throw "Failed: PROGRAM unit test" }
```

`--program-unit` checks `PROGRAM` / `PROGRAM_NEXT` using a mocked transport,
including configurations where `MAX_CTO_PGM` differs from `MAX_CTO`. It does
not use cxcp or physical flash: ECUSim does not advertise master-block
programming or implement programming-block writes. Versions affected by #368
or the programming CTO defect are expected to fail these regression checks.

## Overlapping DAQ measurements

`run_daq_overlap.py` writes known bytes to cxcp RAM, configures DAQ lists over
TCP, and checks the decoded names and values from actual DAQ frames. Cases
include aliases, contained and partial overlaps, a mixed layout, and the
overlapping `F32` layout reported in #210. The test enables
`XCP_ENABLE_SET_DAQ_LIST_MODE` and selects `XCP_ADD_44` only in the temporary
cxcp configuration; the mounted checkout is not modified.

```powershell
docker build --platform linux/amd64 -f pyxcp\tests\cxcp_integration\Dockerfile -t pyxcp-cxcp:daq .
docker run --rm --platform linux/amd64 --network none `
  --mount "type=bind,source=C:\path\to\cxcp,target=/cxcp,readonly" `
  --entrypoint /opt/pyxcp/bin/python pyxcp-cxcp:daq `
  /build/pyxcp/pyxcp/tests/cxcp_integration/run_daq_overlap.py --case all
if ($LASTEXITCODE -ne 0) { throw "Failed: overlapping DAQ test" }
```

Individual cases can be selected with `--case contained`, `alias`, `partial`,
`mixed`, or `issue-210`. Versions affected by #366 are expected to fail; some
overlaps can abort the decoder process. Run the reproducer in an isolated
container. This test covers DAQ, not STIM or physical hardware.

Different master and slave architectures can share an isolated network
namespace, as in the checksum example. For an AMD64 master and an s390x
slave, after building both images:

```powershell
$server = docker run -d --rm --platform linux/s390x --network none `
  --mount "type=bind,source=C:\path\to\cxcp,target=/cxcp,readonly" `
  --entrypoint /opt/pyxcp/bin/python pyxcp-cxcp:daq-s390x `
  /build/pyxcp/pyxcp/tests/cxcp_integration/run_daq_overlap.py --server-only
try {
  docker run --rm --platform linux/amd64 --network "container:$server" `
    --entrypoint /opt/pyxcp/bin/python pyxcp-cxcp:daq-amd64 `
    /build/pyxcp/pyxcp/tests/cxcp_integration/run_daq_overlap.py --client-only --slave-byte-order big
  if ($LASTEXITCODE -ne 0) { throw "Failed: mixed-platform DAQ test" }
} finally {
  docker stop $server
}
```

For the reverse direction, swap the images and platforms and use
`--slave-byte-order little`. Fragmentation and protected entry-consistency
configurations are not covered by this test.
