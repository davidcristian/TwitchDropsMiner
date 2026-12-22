from __future__ import annotations

import ssl
import subprocess
import sys
from pathlib import Path

import pytest

import castore

REPO = Path(castore.__file__).parent
# prints the module of the SSL context class that code imported after the call uses
CONTEXT_MODULE = "import castore, ssl; castore.use_system_certificates({platform!r}); print(ssl.SSLContext.__module__)"


def default_paths(monkeypatch, cafile: str | None, capath: str | None) -> None:
    paths = ssl.DefaultVerifyPaths(cafile, capath, "SSL_CERT_FILE", "", "SSL_CERT_DIR", "")
    monkeypatch.setattr(ssl, "get_default_verify_paths", lambda: paths)


def test_the_file_of_openssl_is_used_when_it_exists(tmp_path):
    bundle = tmp_path / "bundle.pem"
    bundle.write_text("")

    assert castore.missing_ca_file("/usr/lib/ssl/cert.pem", None, (str(bundle),)) is None


def test_a_folder_with_hashed_certificates_is_used(tmp_path):
    (tmp_path / "0a1b2c3d.0").write_text("")
    bundle = tmp_path / "bundle.pem"
    bundle.write_text("")

    assert castore.missing_ca_file(None, str(tmp_path), (str(bundle),)) is None


@pytest.mark.parametrize("folder", [None, "missing", "."])
def test_the_first_candidate_that_exists_replaces_a_folder_without_hashed_certificates(tmp_path, folder):
    bundle = tmp_path / "bundle.pem"
    bundle.write_text("")
    capath = None if folder is None else str(tmp_path / folder)

    assert castore.missing_ca_file(None, capath, (str(tmp_path / "none.pem"), str(bundle))) == str(bundle)


def test_no_candidate_gives_none(tmp_path):
    assert castore.missing_ca_file(None, None, (str(tmp_path / "none.pem"),)) is None


def test_linux_sets_the_certificate_file_only_when_openssl_finds_no_certificates(monkeypatch, tmp_path):
    bundle = tmp_path / "bundle.pem"
    bundle.write_text("")
    monkeypatch.setattr(castore.missing_ca_file, "__defaults__", ((str(bundle),),))
    found: list[dict[str, str]] = []
    for cafile in (None, "/usr/lib/ssl/cert.pem"):
        default_paths(monkeypatch, cafile, None)
        environ: dict[str, str] = {}
        castore.use_system_certificates("linux", environ)
        found.append(environ)

    assert found == [{"SSL_CERT_FILE": str(bundle)}, {}]


@pytest.mark.parametrize(("platform", "module"), [("linux", "ssl"), ("win32", "truststore._api"), ("darwin", "truststore._api")])
def test_only_windows_and_macos_use_the_context_of_truststore(platform, module):
    result = subprocess.run(
        [sys.executable, "-c", CONTEXT_MODULE.format(platform=platform)],
        capture_output=True, text=True, cwd=REPO, check=True,
    )

    assert result.stdout.strip() == module
