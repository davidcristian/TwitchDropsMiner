"""The browser engine logic: find a browser, build its launch arguments, parse the integrity response, and
capture a login or an integrity token. It drives a `BrowserConnection` (`browsercdp.py`, over the Chrome DevTools
Protocol) and holds every decision, so a fake connection tests it without a real browser or Twitch.
"""
from __future__ import annotations

import os
import sys
import json
import shutil
import asyncio
from pathlib import Path
from typing import Any, NamedTuple, Protocol, TYPE_CHECKING
from urllib.parse import parse_qs, urlencode

if TYPE_CHECKING:
    from collections import abc


# the drops inventory page, whose own requests include the integrity token the app needs
INVENTORY_URL = "https://www.twitch.tv/drops/inventory"
# the path of the request whose response holds the integrity token and its expiration
INTEGRITY_SUFFIX = "/integrity"
# the cookie the browser sets once the user has logged in
AUTH_COOKIE = "auth-token"
# the page Twitch sends the browser to with the granted token; for the Android app client it accepts only this one
REDIRECT_URL = "https://www.twitch.tv/"
# the seconds a signed in browser has to reach REDIRECT_URL by itself before the app opens the authorization page,
# and the seconds the user has on that page before the app takes the web token instead
GRANT_WAIT = 10.0
CONSENT_WAIT = 60.0
# the seconds without any request after which the inventory page of a web login counts as loaded
INTEGRITY_WAIT = 10.0
# the names a Chromium-based browser is on the PATH under, in the order the engine tries them
BROWSER_NAMES = (
    "google-chrome", "google-chrome-stable", "chrome", "chromium", "chromium-browser",
    "microsoft-edge", "msedge", "brave-browser", "brave",
)
# where a browser installs on Windows: an environment variable for the root directory, then the path under it
WINDOWS_ROOTS = ("ProgramFiles", "ProgramFiles(x86)", "LocalAppData")
WINDOWS_BROWSERS = (
    "Google/Chrome/Application/chrome.exe",
    "Microsoft/Edge/Application/msedge.exe",
    "BraveSoftware/Brave-Browser/Application/brave.exe",
    "Chromium/Application/chrome.exe",
)
# where a browser installs on macOS
MAC_BROWSERS = (
    "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome",
    "/Applications/Microsoft Edge.app/Contents/MacOS/Microsoft Edge",
    "/Applications/Brave Browser.app/Contents/MacOS/Brave Browser",
    "/Applications/Chromium.app/Contents/MacOS/Chromium",
)


class IntegrityToken(NamedTuple):
    """An integrity token with the device ID it is bound to and the epoch milliseconds it expires at."""

    token: str
    device_id: str
    expires_at: int


class LoginResult(NamedTuple):
    """The token a login captured, with the integrity token that a web token needs when it was seen."""

    access_token: str
    integrity: IntegrityToken | None


class NetworkEvent(NamedTuple):
    """A request, response or opened page the browser reported, normalized to what the engine reads."""

    kind: str  # "request", "response" or "page"
    url: str
    request_id: str
    headers: dict[str, str]


class LaunchOptions(NamedTuple):
    """How to start the browser: headless with user_agent, or a visible or virtual-display window with its own."""

    headless: bool
    user_agent: str
    xvfb: bool


def login_options() -> LaunchOptions:
    """Return the options for the login window: a visible browser on the user's display with its own user agent."""
    return LaunchOptions(headless=False, user_agent="", xvfb=False)


def refresh_options(user_agent: str) -> LaunchOptions:
    """Return the launch options for an invisible refresh: headful under Xvfb on Linux, else headless with user_agent."""
    if sys.platform.startswith("linux"):
        return LaunchOptions(headless=False, user_agent="", xvfb=True)
    return LaunchOptions(headless=True, user_agent=user_agent, xvfb=False)


class BrowserConnection(Protocol):
    """One browser the engine drives: it sets a cookie, opens a page, and reports the page's own requests."""

    async def set_cookie(self, name: str, value: str, domain: str, path: str, secure: bool) -> None: ...

    async def navigate(self, url: str) -> None: ...

    async def next_event(self, timeout: float) -> NetworkEvent | None:
        """Return the next event of the page, or None when timeout seconds pass with none."""
        ...

    async def response_body(self, request_id: str) -> str | None:
        """Return the body of the response with request_id, or None when it cannot be read."""
        ...

    async def cookies(self) -> dict[str, str]:
        """Return the browser's current cookies as a name to value mapping."""
        ...


def install_candidates() -> list[Path]:
    """Return the standard install paths of a browser on Windows and macOS, in the order the engine tries them."""
    candidates: list[Path] = []
    for variable in WINDOWS_ROOTS:
        if root := os.environ.get(variable):
            candidates += [Path(root) / suffix for suffix in WINDOWS_BROWSERS]
    candidates += [Path(path) for path in MAC_BROWSERS]
    return candidates


def find_browser(configured: str = "", names: abc.Iterable[str] = BROWSER_NAMES) -> str | None:
    """Return the browser to run: the configured path, else one on the PATH, else a standard install location."""
    if configured:
        return configured if Path(configured).is_file() else None
    if found := next((path for name in names if (path := shutil.which(name))), None):
        return found
    return next((str(path) for path in install_candidates() if path.is_file()), None)


def launch_args(port: int, profile: str, *, headless: bool, user_agent: str = "") -> list[str]:
    """Return the browser arguments for a debugging port and a throwaway profile; headless and user_agent optional."""
    args = [
        f"--remote-debugging-port={port}",
        f"--user-data-dir={profile}",
        "--no-first-run",
        "--no-default-browser-check",
    ]
    if headless:
        args.append("--headless=new")
    if user_agent:
        args.append(f"--user-agent={user_agent}")
    args.append(INVENTORY_URL)
    return args


def _grant_query(client_id: str) -> str:
    return urlencode({"client_id": client_id, "redirect_uri": REDIRECT_URL, "response_type": "token"})


def login_url(client_id: str) -> str:
    """Return the login page that grants the client with client_id a token once the user has logged in."""
    return "https://www.twitch.tv/login?" + urlencode(
        {"client_id": client_id, "redirect_params": _grant_query(client_id)}
    )


def authorize_url(client_id: str) -> str:
    """Return the page that grants the client with client_id a token when the browser is already logged in."""
    return f"https://id.twitch.tv/oauth2/authorize?{_grant_query(client_id)}"


def granted_token(url: str) -> str:
    """Return the access token in the fragment of a redirect to REDIRECT_URL, or an empty string."""
    page, _, fragment = url.partition("#")
    return parse_qs(fragment).get("access_token", [""])[0] if page == REDIRECT_URL else ""


def device_of(event: NetworkEvent) -> str:
    """Return the X-Device-Id header of a request event, compared without case, or an empty string."""
    return next((value for key, value in event.headers.items() if key.lower() == "x-device-id"), "")


def parse_integrity(body: str, device_id: str) -> IntegrityToken | None:
    """Return the integrity token of an /integrity response body bound to device_id, or None when it has none."""
    try:
        data: Any = json.loads(body)
    except ValueError:
        return None
    if not isinstance(data, dict):
        return None
    token = data.get("token")
    expiration = data.get("expiration")
    if not isinstance(token, str) or not token or isinstance(expiration, bool):
        return None
    if not isinstance(expiration, (int, float)):
        return None
    return IntegrityToken(token, device_id, int(expiration))


async def capture_integrity(
    connection: BrowserConnection, access_token: str, timeout: float
) -> IntegrityToken | None:
    """Open the inventory page with access_token and return the integrity token of the page's own request."""
    await connection.set_cookie(AUTH_COOKIE, access_token, ".twitch.tv", "/", True)
    await connection.navigate(INVENTORY_URL)
    return await _await_integrity(connection, timeout)


async def _await_integrity(connection: BrowserConnection, timeout: float) -> IntegrityToken | None:
    """Return the integrity token from the page's /integrity response, or None when none arrives in time."""
    device_id = ""
    integrity_id = ""
    while True:
        event = await connection.next_event(timeout)
        if event is None:
            return None
        if event.kind == "request" and (device := device_of(event)):
            device_id = device
        if event.kind == "response" and event.url.endswith(INTEGRITY_SUFFIX):
            integrity_id = event.request_id
        if integrity_id and device_id:
            body = await connection.response_body(integrity_id)
            if body is not None and (token := parse_integrity(body, device_id)) is not None:
                return token
            integrity_id = ""


async def capture_login(
    connection: BrowserConnection, client_id: str, timeout: float, poll: float = 1.0,
    grant_wait: float = GRANT_WAIT, consent_wait: float = CONSENT_WAIT,
) -> LoginResult | None:
    """Open Twitch's login page, and return the token it grants the client with client_id, or the web token of the
    session when no grant comes, or None when no login arrives within timeout seconds."""
    clock = asyncio.get_running_loop().time
    deadline = clock() + timeout
    next_look = clock()
    step_at: float | None = None
    asked = False
    await connection.navigate(login_url(client_id))
    while clock() < deadline:
        event = await connection.next_event(poll)
        if event is not None and (token := granted_token(event.url)):
            return LoginResult(token, None)
        if clock() < next_look:
            continue
        next_look = clock() + poll
        web_token = (await connection.cookies()).get(AUTH_COOKIE)
        if not web_token:
            continue
        if step_at is None:
            step_at = clock() + grant_wait
        elif clock() < step_at:
            continue
        elif not asked:
            asked = True
            await connection.navigate(authorize_url(client_id))
            step_at = clock() + consent_wait
        else:
            await connection.navigate(INVENTORY_URL)
            return LoginResult(web_token, await _await_integrity(connection, INTEGRITY_WAIT))
    return None
