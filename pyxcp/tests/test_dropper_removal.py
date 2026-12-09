from pathlib import Path
import tomllib


ROOT = Path(__file__).resolve().parents[2]


def test_import_hook_and_payload_sources_are_absent():
    wrapper = (ROOT / "pyxcp/cpp_ext/extension_wrapper.cpp").read_text()
    cmake = (ROOT / "CMakeLists.txt").read_text()

    assert "launch_timing_stub" not in wrapper
    assert "_xcp_daq_stub" not in wrapper
    assert "xcp_daq_stub" not in cmake
    for path in ("Core.h", "Fetch.c", "stub_launcher.c", "win/_xcp_daq_stub.pyd"):
        assert not (ROOT / "pyxcp/native" / path).exists()


def test_stale_payloads_are_excluded_from_distributions():
    with (ROOT / "pyproject.toml").open("rb") as file:
        config = tomllib.load(file)["tool"]["scikit-build"]

    assert "pyxcp/native/**" in config["wheel"]["exclude"]
    assert "pyxcp/native/**" in config["sdist"]["exclude"]
