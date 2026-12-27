import numpy as np

from cutout.core.compressed_mask import CompressedMask


def test_a_soft_mask_is_smaller_and_unchanged_after_decompression() -> None:
    distance = np.hypot(*np.mgrid[-200:200, -300:300])
    mask = np.rint(np.clip(150 - distance, 0, 10) * 6553.5).astype(np.uint16).tobytes()
    compressed = CompressedMask.compress(mask)
    assert len(compressed.data) < len(mask) / 10
    assert compressed.decompress() == mask


def test_noise_is_unchanged_after_decompression() -> None:
    mask = np.random.default_rng(1).integers(0, 65536, 10_000, np.uint16).tobytes()
    assert CompressedMask.compress(mask).decompress() == mask
