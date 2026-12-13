# Copyright (c) Oh Dear
# GNU General Public License v3.0+ (see LICENSES/GPL-3.0-or-later.txt or https://www.gnu.org/licenses/gpl-3.0.txt)
# SPDX-License-Identifier: GPL-3.0-or-later

from __future__ import annotations

import os
import re

import pytest

from ansible_collections.ohdearapp.ohdear.plugins.module_utils import _api
from ansible_collections.ohdearapp.ohdear.plugins.module_utils._version import COLLECTION_VERSION
from ansible_collections.ohdearapp.ohdear.tests.unit.conftest import TEAM_ID, TOKEN

COLLECTION_ROOT = os.path.join(os.path.dirname(__file__), "..", "..", "..", "..")


@pytest.fixture
def waits():
    return []


@pytest.fixture
def client(fake, waits):
    return _api.OhDearClient(fake.url, TOKEN, sleep=waits.append)


def test_the_user_agent_version_matches_galaxy_yml():
    with open(os.path.join(COLLECTION_ROOT, "galaxy.yml")) as handle:
        version = re.search(r"^version:\s*(\S+)\s*$", handle.read(), re.MULTILINE).group(1)

    assert version == COLLECTION_VERSION
    assert ("ansible-collection-ohdear/%s " % version) in _api.USER_AGENT


@pytest.mark.parametrize(
    "url, valid",
    [
        ("https://example.com", True),
        ("http://example.com/path?q=1", True),
        ("https://example.com/", True),
        ("example.com", False),
        ("ftp://example.com", False),
        ("https://", False),
        ("https://example.com\n", False),
        ("https://exa mple.com", False),
    ],
)
def test_the_url_pattern_matches_the_terraform_provider(url, valid):
    assert bool(_api.URL_PATTERN.fullmatch(url)) is valid


def test_a_429_is_retried_with_the_retry_after_wait(client, fake, waits):
    fake.fail_next(429, count=2, body={"message": "Too Many Attempts."}, headers={"Retry-After": "7"})

    assert client.me()["teams"] == [{"id": TEAM_ID, "name": "Team %d" % TEAM_ID}]
    assert waits == [7, 7]


def test_a_429_is_retried_for_a_post_too(client, fake, waits):
    fake.fail_next(429, body={"message": "Too Many Attempts."})

    created = client.create_monitor("https://example.com", TEAM_ID)

    assert created["url"] == "https://example.com"
    assert len(fake.monitors) == 1
    assert waits == [5]


def test_retries_stop_after_three_with_backoff(client, fake, waits):
    fake.fail_next(503, count=4, body="<html>Service Unavailable</html>", content_type="text/html")

    with pytest.raises(_api.OhDearError) as error:
        client.me()

    assert waits == [5, 10, 20]
    assert error.value.status == 503
    assert "Service Unavailable" in str(error.value)


def test_a_server_error_on_a_post_is_not_retried(client, fake, waits):
    fake.fail_next(502, body="Bad Gateway", content_type="text/plain")

    with pytest.raises(_api.OhDearError):
        client.create_monitor("https://example.com", TEAM_ID)

    assert waits == []
    assert fake.monitors == {}


def test_a_connection_error_is_readable_and_retried_for_get(waits):
    client = _api.OhDearClient("http://127.0.0.1:1", TOKEN, sleep=waits.append)

    with pytest.raises(_api.OhDearError) as error:
        client.me()

    assert "Could not reach the Oh Dear API at http://127.0.0.1:1 for GET /api/me" in str(error.value)
    assert len(waits) == 3


def test_a_json_404_counts_as_not_found_and_a_proxy_404_does_not(client, fake):
    with pytest.raises(_api.OhDearError) as api_404:
        client.get_monitor(1)
    fake.fail_next(404, body="<h1>404</h1>", content_type="text/html")
    with pytest.raises(_api.OhDearError) as proxy_404:
        client.get_monitor(1)

    assert api_404.value.is_not_found is True
    assert proxy_404.value.is_not_found is False


def test_a_success_with_a_body_that_is_not_json_is_an_error(client, fake):
    fake.fail_next(200, body="<html>Login</html>", content_type="text/html")

    with pytest.raises(_api.OhDearError) as error:
        client.me()

    assert "the body is not JSON: <html>Login</html>" in str(error.value)


def test_requests_send_the_token_and_the_user_agent(fake):
    _api.OhDearClient(fake.url + "/", TOKEN).me()

    assert fake.api_requests() == ["GET /api/me"]
    assert fake.last_request_headers["Authorization"] == "Bearer " + TOKEN
    assert fake.last_request_headers["User-Agent"] == _api.USER_AGENT


def test_update_monitor_url_sends_the_current_report_recipients(client, fake):
    existing = fake.add_monitor("https://example.com", TEAM_ID)
    fake.set_report_recipients(existing["id"], ["a@example.com", "b@example.com"])

    client.update_monitor_url(existing["id"], "https://example.org")

    assert fake.report_recipients(existing["id"]) == ["a@example.com", "b@example.com"]


def test_list_monitors_follows_every_page(client, fake, monkeypatch):
    monkeypatch.setattr(_api, "PAGE_SIZE", 2)
    for number in range(5):
        fake.add_monitor("https://site%d.example.com" % number, TEAM_ID)

    monitors = client.list_monitors(TEAM_ID)

    assert len(monitors) == 5
    assert len([r for r in fake.api_requests() if r.startswith("GET /api/monitors?")]) == 3


@pytest.mark.parametrize(
    "me, team_id, expected",
    [
        ({"teams": [{"id": 1}], "capabilities": {"full_access": True}}, 1, None),
        ({"teams": [{"id": 1}], "capabilities": {"full_access": True}}, 2, "cannot access monitors in team 2"),
        ({"teams": [{"id": 1}], "capabilities": {"full_access": False, "monitor_ids": [5]}}, 1, None),
        ({"teams": [{"id": 1}], "capabilities": {"full_access": False, "monitor_ids": [6]}}, 1, "monitor 5 is not one"),
    ],
)
def test_access_problem(me, team_id, expected):
    problem = _api.access_problem(me, team_id, 5)

    if expected is None:
        assert problem is None
    else:
        assert expected in problem


def test_a_header_python_refuses_gives_an_error_without_the_header(fake):
    client = _api.OhDearClient(fake.url, TOKEN + "\n")

    with pytest.raises(_api.OhDearError) as error:
        client.me()

    assert str(error.value) == "Could not send GET /api/me to the Oh Dear API at %s: ValueError" % fake.url


def test_a_redirect_is_an_error_and_is_not_followed(client, fake):
    fake.fail_next(302, body="", headers={"Location": "http://127.0.0.2:%d/api/me" % fake.port})

    with pytest.raises(_api.OhDearError) as error:
        client.me()

    assert "a redirect to http://127.0.0.2:%d/api/me. Set api_url to that URL." % fake.port in str(error.value)
    assert fake.api_requests() == ["GET /api/me"]


def test_a_netrc_entry_does_not_replace_the_token(fake, tmp_path, monkeypatch):
    netrc = tmp_path / "netrc"
    netrc.write_text("default login someone password something-else\n")
    netrc.chmod(0o600)
    monkeypatch.setenv("NETRC", str(netrc))

    _api.OhDearClient(fake.url, TOKEN).me()

    assert fake.last_request_headers["Authorization"] == "Bearer " + TOKEN


@pytest.mark.parametrize(
    "retry_after, expected", [(" 3 ", 3), ("99", 20), ("\u00b2", 5), ("Wed, 21 Oct 2026 07:28:00 GMT", 5)]
)
def test_retry_after_is_followed_when_it_is_a_plain_number(client, fake, waits, retry_after, expected):
    fake.fail_next(429, body={"message": "Too Many Attempts."}, headers={"Retry-After": retry_after})

    client.me()

    assert waits == [expected]
