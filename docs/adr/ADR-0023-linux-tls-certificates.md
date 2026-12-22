# ADR-0023: Linux checks certificates without truststore

**Status:** Accepted (2026-12-22)

## Context

`truststore` replaces Python's `ssl.SSLContext` with a class that uses the certificate store of the operating
system. On Linux, its class calls `set_default_verify_paths` for each new connection. OpenSSL before 3.4 adds the
certificate folder to its search list again at each call, and a handshake searches every entry of the list. All
connections of the app share one context, and the watch loop opens a new connection every 20 seconds.

Measured on 2026-12-22 with OpenSSL 3.0.13 and `truststore` 0.10.4, on one context and a local server: a handshake
took 12 ms on the first connection, 49 ms after 500, 169 ms after 2000 and 318 ms after 4320, which is one day of
the watch loop. The event loop, and so the window, stops for that time.

## Decision

1. **On Linux the app does not use `truststore`.** Python's own contexts already load the system's certificates
   there, once per context.
2. **`castore.py` sets `SSL_CERT_FILE` when OpenSSL's default paths have no certificates.** It tries the files that
   `truststore` tries. A packaged build can have an OpenSSL built with the paths of another distribution.
3. **Windows and macOS keep `truststore`.** It checks certificates with the system's own functions there and does
   not call `set_default_verify_paths`.

## Consequences

- `truststore` stays in `requirements.txt` for Windows and macOS.
- A program that the app starts inherits `SSL_CERT_FILE` when the app set it. It names the system's own file.
- `CA_FILES` is a list that this project maintains. A distribution with another path needs a new entry.

## Alternatives rejected

- **Making `truststore` load the paths once,** by replacing its private `_configure_context`. An update of
  `truststore` can rename that function.
- **Waiting for OpenSSL 3.4.** The Linux builds run on Ubuntu 22.04, which has OpenSSL 3.0.

## Related

- [castore.md](../modules/castore.md), [main.md](../modules/main.md#startup-order).
