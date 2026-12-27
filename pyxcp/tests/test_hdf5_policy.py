import pytest


h5py = pytest.importorskip("h5py")

from pyxcp.transport.hdf5_policy import BATCH_SIZE, BufferedDataset


@pytest.mark.parametrize("count", [BATCH_SIZE - 1, BATCH_SIZE, 2 * BATCH_SIZE])
def test_final_flush_keeps_all_samples(tmp_path, count):
    with h5py.File(tmp_path / "samples.h5", "w") as hdf:
        buffered = BufferedDataset(hdf.create_dataset("raw", shape=(0,), maxshape=(None,), dtype="u4", chunks=(1024,)))
        for value in range(count):
            buffered.add_sample(value)

        buffered.flush()  # as in Hdf5OnlinePolicy.finalize()

        assert hdf["raw"][:].tolist() == list(range(count))
