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
