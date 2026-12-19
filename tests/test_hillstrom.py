import hashlib
import ssl
import urllib.error

import certifi
import pandas as pd
import pytest

from uplift_targeting.data import hillstrom

COLUMNS = [
    "recency",
    "history_segment",
    "history",
    "mens",
    "womens",
    "zip_code",
    "newbie",
    "channel",
    "segment",
    "visit",
    "conversion",
    "spend",
]


def tiny_file(tmp_path, arms=("No E-Mail", "Mens E-Mail", "Womens E-Mail")):
    rows = [[5, "1) $0 - $100", 50.0, 1, 0, "Urban", 1, "Web", arm, 0, 0, 0.0] for arm in arms]
    path = tmp_path / hillstrom.FILENAME
    pd.DataFrame(rows, columns=COLUMNS).to_csv(path, index=False, compression="gzip")
    return path


def test_sha256_matches_hashlib(tmp_path):
    path = tmp_path / "x.bin"
    path.write_bytes(b"uplift")
    assert hillstrom.sha256(path) == hashlib.sha256(b"uplift").hexdigest()


def test_verify_refuses_another_file(tmp_path):
    with pytest.raises(ValueError, match="D15"):
        hillstrom.verify(tiny_file(tmp_path))


def test_download_uses_a_present_file_without_the_network(tmp_path, monkeypatch):
    path = tiny_file(tmp_path)
    monkeypatch.setattr(hillstrom, "SHA256", hillstrom.sha256(path))
    assert hillstrom.download(tmp_path) == path


def test_download_fetches_and_verifies(tmp_path, monkeypatch):
    (tmp_path / "src").mkdir()
    source = tiny_file(tmp_path / "src")
    monkeypatch.setattr(hillstrom, "SHA256", hillstrom.sha256(source))
    target = tmp_path / "raw"
    path = hillstrom.download(target, url=source.as_uri())  # a file:// URL: no network
    assert path == target / hillstrom.FILENAME
    assert hillstrom.sha256(path) == hillstrom.SHA256


def test_download_deletes_a_file_that_fails_the_check(tmp_path):
    (tmp_path / "src").mkdir()
    source = tiny_file(tmp_path / "src")
    target = tmp_path / "raw"
    with pytest.raises(ValueError, match="D15"):
        hillstrom.download(target, url=source.as_uri())
    assert list(target.iterdir()) == []  # neither the file nor a .part is left behind


def test_load_names_the_arm_and_flags_email(tmp_path):
    df = hillstrom.load(tiny_file(tmp_path))
    assert list(df["arm"]) == ["No E-Mail", "Mens E-Mail", "Womens E-Mail"]
    assert list(df["emailed"]) == [False, True, True]


def test_load_refuses_unknown_arms(tmp_path):
    with pytest.raises(ValueError, match="unexpected arms"):
        hillstrom.load(tiny_file(tmp_path, arms=("No E-Mail", "SMS")))


def test_download_deletes_the_partial_file_on_a_network_error(tmp_path):
    target = tmp_path / "raw"
    missing = (tmp_path / "no-such-file.csv.gz").as_uri()
    with pytest.raises(urllib.error.URLError):
        hillstrom.download(target, url=missing)
    assert list(target.iterdir()) == []


def test_ssl_context_adds_certifi_to_the_system_roots():
    context = hillstrom.ssl_context()
    assert context.verify_mode == ssl.CERT_REQUIRED and context.check_hostname

    def count(ctx):
        return ctx.cert_store_stats()["x509_ca"]

    certifi_only = count(ssl.create_default_context(cafile=certifi.where()))
    system_only = count(ssl.create_default_context())  # can be 0 on a fresh python.org macOS install
    assert certifi_only > 0
    assert count(context) >= max(certifi_only, system_only)
