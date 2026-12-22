"""Have every TLS connection of the app check certificates against the certificate store of the operating system."""
from __future__ import annotations

import os
import re
import ssl
import sys
from collections.abc import MutableMapping
from pathlib import Path

# where Linux distributions keep all certificates in one file, for a build whose OpenSSL has other default paths
CA_FILES = (
    "/etc/ssl/cert.pem",  # Alpine, Arch, Fedora, RHEL
    "/etc/pki/ca-trust/extracted/pem/tls-ca-bundle.pem",  # Fedora 43, RHEL 11
    "/etc/pki/tls/cert.pem",  # older Fedora, RHEL and CentOS
    "/etc/ssl/certs/ca-certificates.crt",  # Debian, Ubuntu
    "/etc/ssl/ca-bundle.pem",  # SUSE
)
# the name of a certificate in a folder that OpenSSL can search
HASHED_NAME = re.compile(r"[0-9a-fA-F]{8}\.[0-9]")


def missing_ca_file(cafile: str | None, capath: str | None, candidates: tuple[str, ...] = CA_FILES) -> str | None:
    """Return the candidate to use when OpenSSL's own file and folder have no certificates, or None."""
    if cafile:
        return None
    if capath and Path(capath).is_dir() and any(HASHED_NAME.fullmatch(name) for name in os.listdir(capath)):
        return None
    return next((path for path in candidates if Path(path).is_file()), None)


def use_system_certificates(platform: str = sys.platform, environ: MutableMapping[str, str] = os.environ) -> None:
    """Set up the certificates of every SSL context that is created after this call."""
    if platform.startswith("linux"):
        # not truststore: it loads the paths again for each connection, and OpenSSL before 3.4 keeps every copy
        # and searches them all in each handshake, so the handshakes get slower for as long as the app runs
        defaults = ssl.get_default_verify_paths()
        if (path := missing_ca_file(defaults.cafile, defaults.capath)) is not None:
            environ["SSL_CERT_FILE"] = path
        return
    import truststore
    truststore.inject_into_ssl()
