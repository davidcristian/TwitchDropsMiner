from __future__ import annotations

import asyncio

import pytest

import browser
from browser import IntegrityToken, LoginResult, NetworkEvent


class FakeConnection:
    """A `BrowserConnection` for tests: it replays scripted events and response bodies."""

    def __init__(
        self,
        events: list[NetworkEvent] | None = None,
        bodies: dict[str, str] | None = None,
    ) -> None:
        self._events = list(events or [])
        self._bodies = bodies or {}
        self.set_cookie_args: tuple | None = None
        self.navigated: list[str] = []

    async def set_cookie(self, name: str, value: str, domain: str, path: str, secure: bool) -> None:
        self.set_cookie_args = (name, value, domain, path, secure)

    async def navigate(self, url: str) -> None:
        self.navigated.append(url)

    async def next_event(self, timeout: float) -> NetworkEvent | None:
        if self._events:
            return self._events.pop(0)
        await asyncio.sleep(timeout)
        return None

    async def response_body(self, request_id: str) -> str | None:
        return self._bodies.get(request_id)

    async def cookies(self) -> dict[str, str]:
        return {}


def integrity_body(expiration: int = 1793000000000) -> str:
    return f'{{"token": "v4.local.TOKEN", "expiration": {expiration}, "request_id": "r"}}'


def request_event(device_id: str = "DEV") -> NetworkEvent:
    return NetworkEvent("request", "https://gql.twitch.tv/integrity", "req1", {"X-Device-Id": device_id})


def response_event() -> NetworkEvent:
    return NetworkEvent("response", "https://gql.twitch.tv/integrity", "req1", {})


def test_find_browser_returns_the_configured_file(tmp_path):
    chrome = tmp_path / "chrome"
    chrome.write_text("")
    assert browser.find_browser(str(chrome)) == str(chrome)


def test_find_browser_rejects_a_configured_path_that_is_not_a_file(tmp_path):
    assert browser.find_browser(str(tmp_path / "missing")) is None


def test_find_browser_returns_the_first_name_on_the_path():
    assert browser.find_browser("", names=["definitely-not-a-browser", "sh"]) == browser.shutil.which("sh")


def test_find_browser_returns_none_when_nothing_is_found(monkeypatch):
    monkeypatch.setattr(browser, "MAC_BROWSERS", ())
    for variable in browser.WINDOWS_ROOTS:
        monkeypatch.delenv(variable, raising=False)
    assert browser.find_browser("", names=["definitely-not-a-browser-xyz"]) is None


def test_find_browser_finds_a_windows_install(tmp_path, monkeypatch):
    chrome = tmp_path / "Google" / "Chrome" / "Application" / "chrome.exe"
    chrome.parent.mkdir(parents=True)
    chrome.write_text("")
    monkeypatch.setenv("ProgramFiles", str(tmp_path))
    assert browser.find_browser("", names=["no-such-browser"]) == str(chrome)


def test_find_browser_finds_a_macos_install(tmp_path, monkeypatch):
    app = tmp_path / "Chromium"
    app.write_text("")
    monkeypatch.setattr(browser, "MAC_BROWSERS", (str(app),))
    for variable in browser.WINDOWS_ROOTS:
        monkeypatch.delenv(variable, raising=False)
    assert browser.find_browser("", names=["no-such-browser"]) == str(app)


def test_install_candidates_includes_windows_roots_and_mac_paths(monkeypatch):
    monkeypatch.setenv("ProgramFiles", "C:/PF")
    monkeypatch.delenv("ProgramFiles(x86)", raising=False)
    monkeypatch.delenv("LocalAppData", raising=False)
    candidates = [path.as_posix() for path in browser.install_candidates()]
    assert any("C:/PF" in path and path.endswith("chrome.exe") for path in candidates)
    assert any(path.startswith("/Applications/") for path in candidates)


def test_launch_args_for_login_has_no_headless_or_user_agent():
    args = browser.launch_args(9222, "/tmp/p", headless=False)
    assert "--headless=new" not in args
    assert not any(arg.startswith("--user-agent=") for arg in args)
    assert args[-1] == browser.INVENTORY_URL


def test_launch_args_for_refresh_has_headless_and_the_user_agent():
    args = browser.launch_args(9222, "/tmp/p", headless=True, user_agent="UA/1")
    assert "--headless=new" in args
    assert "--user-agent=UA/1" in args


def test_login_options_is_a_visible_window_with_its_own_user_agent():
    assert browser.login_options() == browser.LaunchOptions(headless=False, user_agent="", xvfb=False)


def test_refresh_options_on_linux_is_headful_under_xvfb(monkeypatch):
    monkeypatch.setattr(browser.sys, "platform", "linux")
    assert browser.refresh_options("UA/1") == browser.LaunchOptions(headless=False, user_agent="", xvfb=True)


def test_refresh_options_off_linux_is_headless_with_the_user_agent(monkeypatch):
    monkeypatch.setattr(browser.sys, "platform", "win32")
    assert browser.refresh_options("UA/1") == browser.LaunchOptions(headless=True, user_agent="UA/1", xvfb=False)


def test_device_of_reads_the_header_without_case():
    assert browser.device_of(NetworkEvent("request", "u", "1", {"x-DEVICE-id": "abc"})) == "abc"


def test_device_of_is_empty_without_the_header():
    assert browser.device_of(NetworkEvent("request", "u", "1", {"Other": "y"})) == ""


def test_parse_integrity_reads_the_token_and_expiration():
    token = browser.parse_integrity(integrity_body(1793000000000), "DEV")
    assert token == IntegrityToken("v4.local.TOKEN", "DEV", 1793000000000)


@pytest.mark.parametrize("body", ["not json", "[]", '{"expiration": 1}', '{"token": "t"}', '{"token": "", "expiration": 1}'])
def test_parse_integrity_rejects_a_body_without_a_token_and_expiration(body):
    assert browser.parse_integrity(body, "DEV") is None


def test_parse_integrity_rejects_a_boolean_expiration():
    assert browser.parse_integrity('{"token": "t", "expiration": true}', "DEV") is None


def test_capture_integrity_sets_the_cookie_navigates_and_returns_the_token():
    conn = FakeConnection(events=[request_event("DEV"), response_event()], bodies={"req1": integrity_body()})
    token = asyncio.run(browser.capture_integrity(conn, "AUTH", 1.0))
    assert token == IntegrityToken("v4.local.TOKEN", "DEV", 1793000000000)
    assert conn.set_cookie_args == (browser.AUTH_COOKIE, "AUTH", ".twitch.tv", "/", True)
    assert conn.navigated == [browser.INVENTORY_URL]


def test_capture_integrity_returns_none_when_no_integrity_arrives():
    conn = FakeConnection(events=[])
    assert asyncio.run(browser.capture_integrity(conn, "AUTH", 0.01)) is None


def test_capture_integrity_keeps_waiting_after_a_body_it_cannot_parse():
    conn = FakeConnection(events=[request_event("DEV"), response_event()], bodies={"req1": "broken"})
    assert asyncio.run(browser.capture_integrity(conn, "AUTH", 0.01)) is None


class EndlessEvents(list):
    """A page's events that never run out."""

    def __bool__(self) -> bool:
        return True

    def pop(self, index: int = 0) -> NetworkEvent:
        return request_event()


class ScriptedLogin(FakeConnection):
    """A browser whose session cookie appears at once, and which reports the events of a page once it is opened."""

    def __init__(self, pages: dict[str, list[NetworkEvent]], *, web_token: str = "", bodies: dict | None = None) -> None:
        super().__init__(bodies=bodies)
        self._pages = pages
        self._web_token = web_token

    async def navigate(self, url: str) -> None:
        await super().navigate(url)
        self._events.extend(self._pages.get(url, []))

    async def cookies(self) -> dict[str, str]:
        return {browser.AUTH_COOKIE: self._web_token} if self._web_token else {}


LOGIN = browser.login_url("CID")
AUTHORIZE = browser.authorize_url("CID")
GRANT = NetworkEvent("page", "https://www.twitch.tv/#access_token=GRANTED&scope=&token_type=bearer", "", {})


def captured_login(conn: FakeConnection, timeout: float = 5.0) -> LoginResult | None:
    return asyncio.run(browser.capture_login(conn, "CID", timeout, poll=0.01, grant_wait=0.03, consent_wait=0.03))


def test_the_login_page_gets_the_client_and_the_redirect_to_the_granted_token():
    query = "client_id%3DCID%26redirect_uri%3Dhttps%253A%252F%252Fwww.twitch.tv%252F%26response_type%3Dtoken"
    assert LOGIN == f"https://www.twitch.tv/login?client_id=CID&redirect_params={query}"


@pytest.mark.parametrize(
    ("url", "token"),
    [
        (GRANT.url, "GRANTED"),
        ("https://www.twitch.tv/", ""),
        ("https://www.twitch.tv/#error=access_denied", ""),
        ("https://www.twitch.tv.example.com/#access_token=X", ""),
        ("https://example.com/?next=https://www.twitch.tv/#access_token=X", ""),
    ],
)
def test_granted_token_reads_only_the_redirect_to_twitch(url, token):
    assert browser.granted_token(url) == token


def test_capture_login_returns_the_granted_token_of_the_login_page_with_no_integrity_token():
    conn = ScriptedLogin({LOGIN: [request_event(), GRANT]}, web_token="WEB")
    assert captured_login(conn) == LoginResult("GRANTED", None)
    assert conn.navigated == [LOGIN]


def test_capture_login_opens_the_authorization_page_when_the_login_page_grants_no_token():
    conn = ScriptedLogin({AUTHORIZE: [GRANT]}, web_token="WEB")
    assert captured_login(conn) == LoginResult("GRANTED", None)
    assert conn.navigated == [LOGIN, AUTHORIZE]


def test_capture_login_returns_the_web_token_with_its_integrity_token_when_twitch_grants_none():
    pages = {browser.INVENTORY_URL: [request_event("DEV"), response_event()]}
    conn = ScriptedLogin(pages, web_token="WEB", bodies={"req1": integrity_body()})
    assert captured_login(conn) == LoginResult("WEB", IntegrityToken("v4.local.TOKEN", "DEV", 1793000000000))
    assert conn.navigated == [LOGIN, AUTHORIZE, browser.INVENTORY_URL]


def test_capture_login_returns_none_when_no_login_happens():
    conn = ScriptedLogin({})
    assert captured_login(conn, timeout=0.05) is None
    assert conn.navigated == [LOGIN]


def test_capture_login_times_out_while_the_page_keeps_sending_requests():
    conn = ScriptedLogin({})
    conn._events = EndlessEvents()
    assert captured_login(conn, timeout=0.05) is None
