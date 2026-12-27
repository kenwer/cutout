import hashlib

from cutout.core.model_licenses import MODEL_LICENSES, license_text


def test_the_licenses_are_unchanged() -> None:
    # The files at the sources on the date of the copy
    hashes = [
        hashlib.sha256(license.text().encode()).hexdigest()[:16] for license in MODEL_LICENSES
    ]
    assert hashes == ["25d122eb8f5b880f", "fd43efe8b6be4ae6"]


def test_the_text_names_every_source() -> None:
    text = license_text()
    for license in MODEL_LICENSES:
        assert license.source in text and license.text() in text
