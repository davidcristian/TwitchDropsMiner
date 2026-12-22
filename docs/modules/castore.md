# `castore.py`

**Purpose.** Every TLS connection of the app checks the server's certificate against the certificates that the
operating system trusts, so that a certificate the user or a company network installed works too. `main.py` calls
this module once at its start ([main.md](main.md#startup-order)).

## Public contract

- `use_system_certificates(platform, environ)` sets up every SSL context created after the call. On Windows and
  macOS it calls `truststore.inject_into_ssl()`, because Python's own contexts do not use the whole store there.
  On Linux it keeps Python's own contexts, and sets `SSL_CERT_FILE` in `environ` to the result of
  `missing_ca_file` when there is one.
- `missing_ca_file(cafile, capath, candidates=CA_FILES)` returns the first of `candidates` that exists when the
  default file and folder of OpenSSL, `cafile` and `capath`, have no certificates, and `None` otherwise. The
  Python in a packaged build can have default paths that the user's distribution does not use.

## Invariants

- The call stays before the first import of `aiohttp`, which creates its SSL context when it is imported.
- Linux does not use `truststore` ([ADR-0023](../adr/ADR-0023-linux-tls-certificates.md)).

**Dependencies.** Third-party: `truststore`, on Windows and macOS only. Otherwise the standard library.
