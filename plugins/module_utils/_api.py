# Copyright (c) Oh Dear
# Simplified BSD License (see LICENSES/BSD-2-Clause.txt or https://opensource.org/licenses/BSD-2-Clause)
# SPDX-License-Identifier: BSD-2-Clause

# This module util is private to the collection. It can change at any time.

"""Talks to the Oh Dear API for the modules in this collection."""

from __future__ import annotations

import http.client
import json
import os
import re
import socket
import time
from urllib.error import HTTPError, URLError
from urllib.parse import urlencode

from ansible.module_utils.common.text.converters import to_native, to_text
from ansible.module_utils.errors import AnsibleFallbackNotFound
from ansible.module_utils.urls import ConnectionError as UrlsConnectionError
from ansible.module_utils.urls import SSLValidationError, open_url

from ansible_collections.ohdearapp.ohdear.plugins.module_utils._version import COLLECTION_VERSION

DEFAULT_API_URL = "https://ohdear.app"

# Refuses whitespace too. The API trims the url, so a trailing newline would make
# every run see a changed url.
URL_PATTERN = re.compile(r"https?://[^\s/]+(/\S*)?")
URL_MESSAGE = "must be an http:// or https:// URL with a host"

# The checks the monitor module can switch on and off.
MANAGED_CHECKS = ("uptime", "broken_links", "certificate_health", "mixed_content", "dns")

# Oh Dear can only run these checks on an https url.
HTTPS_ONLY_CHECKS = ("certificate_health", "mixed_content")

TIMEOUT_SECONDS = 60
MAX_RETRIES = 3
RETRY_WAIT_SECONDS = 5
RETRY_MAX_WAIT_SECONDS = 20

# The largest page the monitor list returns.
PAGE_SIZE = 1000

USER_AGENT = "ansible-collection-ohdear/%s (https://github.com/ohdearapp/ansible-collection-ohdear)" % (
    COLLECTION_VERSION
)


def ohdear_argument_spec():
    """Returns the options every module in this collection takes to reach the API.

    plugins/doc_fragments/api.py documents the same options. Change both together.
    """
    return dict(
        api_token=dict(type="str", no_log=True, fallback=(_non_empty_env, ["OHDEAR_TOKEN"])),
        api_url=dict(type="str", default=DEFAULT_API_URL, fallback=(_non_empty_env, ["OHDEAR_API_URL"])),
        team_id=dict(type="int", fallback=(_non_empty_env, ["OHDEAR_TEAM_ID"])),
    )


def _non_empty_env(name):
    """Reads an environment variable for an option, and treats an empty one as not set.

    Ansible's own env_fallback returns the empty string, and an empty OHDEAR_TEAM_ID
    then fails to convert to a number. The Terraform provider treats it as not set.
    """
    value = os.environ.get(name, "")
    if not value:
        raise AnsibleFallbackNotFound
    return value


class OhDearError(Exception):
    """An error from the Oh Dear API, or from reaching it.

    api_message is the "message" field of the API's JSON answer. It is None when the
    answer was not JSON, for example an error page from a proxy.
    """

    def __init__(self, message, status=None, api_message=None):
        super().__init__(message)
        self.status = status
        self.api_message = api_message

    @property
    def is_not_found(self):
        """Tells whether the API itself answered 404.

        The API also answers 404 for a monitor in a team the token cannot access, so
        that it does not reveal which monitors exist. A 404 without the API's JSON
        message comes from something in between, such as a proxy, and does not count.
        """
        return self.status == 404 and self.api_message is not None


class OhDearClient:
    """Sends requests to the Oh Dear API and turns error answers into OhDearError."""

    def __init__(self, api_url, api_token, sleep=time.sleep):
        self.base_url = api_url.rstrip("/")
        self._api_token = api_token
        self._sleep = sleep

    def request(self, method, path, query=None, body=None):
        """Sends one request and returns the decoded JSON answer, or None for an empty one.

        A 429 is retried for every method, because the API refused the request before it
        did anything. A connection error and a 502, 503 or 504 are only retried for GET:
        a POST that timed out may still have created a monitor.
        """
        url = self.base_url + path
        if query:
            url += "?" + urlencode(query)
        data = None if body is None else json.dumps(body)
        headers = {
            "Authorization": "Bearer %s" % self._api_token,
            "Accept": "application/json",
            "Content-Type": "application/json",
        }

        attempt = 0
        while True:
            try:
                response = open_url(
                    url,
                    data=data,
                    headers=headers,
                    method=method,
                    http_agent=USER_AGENT,
                    timeout=TIMEOUT_SECONDS,
                    # A redirect could send the token to another host, so it is an error instead.
                    follow_redirects="none",
                    # open_url would otherwise replace the token with credentials from ~/.netrc.
                    use_netrc=False,
                )
                return self._decode(method, path, response.getcode(), response.read())
            except HTTPError as error:
                raw = error.read() if error.fp is not None else b""
                if attempt < MAX_RETRIES and self._should_retry(method, error.code):
                    attempt += 1
                    self._sleep(self._wait_seconds(attempt, error.headers.get("Retry-After")))
                    continue
                raise self._error(method, path, error.code, raw, error.headers) from None
            except (URLError, UrlsConnectionError, SSLValidationError, socket.timeout, OSError) as error:
                if attempt < MAX_RETRIES and method == "GET":
                    attempt += 1
                    self._sleep(self._wait_seconds(attempt))
                    continue
                message = "Could not reach the Oh Dear API at %s for %s %s: %s"
                raise OhDearError(message % (self.base_url, method, path, _reason(error))) from error
            except (ValueError, http.client.HTTPException) as error:
                # The message of these errors can quote a request header, and so the token.
                message = "Could not send %s %s to the Oh Dear API at %s: %s"
                raise OhDearError(message % (method, path, self.base_url, type(error).__name__)) from None

    @staticmethod
    def _should_retry(method, status):
        if status == 429:
            return True
        return method == "GET" and status in (502, 503, 504)

    @staticmethod
    def _wait_seconds(attempt, retry_after=None):
        # isdecimal, not isdigit: "²" is a digit that int() refuses.
        if retry_after is not None and retry_after.strip().isdecimal():
            return min(int(retry_after), RETRY_MAX_WAIT_SECONDS)
        return min(RETRY_WAIT_SECONDS * 2 ** (attempt - 1), RETRY_MAX_WAIT_SECONDS)

    def _decode(self, method, path, status, raw):
        text = to_text(raw or b"", errors="surrogate_or_replace")
        if not text.strip():
            return None
        try:
            return json.loads(text)
        except ValueError:
            message = "Oh Dear answered %s %s with HTTP %d, but the body is not JSON: %s"
            raise OhDearError(message % (method, path, status, _snippet(text)), status=status) from None

    def _error(self, method, path, status, raw, headers):
        text = to_text(raw or b"", errors="surrogate_or_replace")
        prefix = "Oh Dear answered %s %s with HTTP %d" % (method, path, status)
        if 300 <= status < 400:
            location = headers.get("Location") if headers is not None else None
            return OhDearError("%s, a redirect to %s. Set api_url to that URL." % (prefix, location), status=status)
        try:
            payload = json.loads(text)
        except ValueError:
            payload = None
        if not isinstance(payload, dict):
            payload = {}

        # Most errors carry "message". A rejected token carries "error" instead.
        api_message = payload.get("message") if isinstance(payload.get("message"), str) else None
        shown = api_message or payload.get("error")
        if isinstance(shown, str):
            lines = ["%s: %s" % (prefix, shown)]
        elif text.strip():
            lines = ["%s, and the body is not the API's JSON: %s" % (prefix, _snippet(text))]
        else:
            lines = ["%s, with an empty body." % prefix]

        errors = payload.get("errors")
        if isinstance(errors, dict):
            for field in sorted(errors):
                messages = errors[field]
                if isinstance(messages, list):
                    messages = " ".join(to_text(m) for m in messages)
                lines.append("%s: %s" % (field, messages))
        if status == 401:
            lines.append("Check api_token, or the OHDEAR_TOKEN environment variable.")
        return OhDearError("\n".join(lines), status=status, api_message=api_message)

    # The endpoints the modules use.

    def me(self):
        return self.request("GET", "/api/me")

    def get_monitor(self, monitor_id):
        return self.request("GET", "/api/monitors/%d" % monitor_id)

    def list_monitors(self, team_id=None):
        """Returns every monitor the token can see, following the pages of the list.

        The API leaves out monitors that are marked for deletion.
        """
        monitors = []
        page = 1
        while True:
            query = [("page[size]", PAGE_SIZE), ("page[number]", page)]
            if team_id is not None:
                query.append(("filter[team_id]", team_id))
            answer = self.request("GET", "/api/monitors", query=query) or {}
            monitors.extend(answer.get("data") or [])
            last_page = (answer.get("meta") or {}).get("last_page") or 1
            if page >= last_page:
                return monitors
            page += 1

    def create_monitor(self, url, team_id, checks=None):
        """Creates an HTTP monitor. With checks set to None, the API enables its default checks."""
        body = {"url": url, "type": "http", "team_id": team_id}
        if checks is not None:
            body["checks"] = list(checks)
        return self.request("POST", "/api/monitors", body=body)

    def update_monitor_url(self, monitor_id, url):
        """Changes the url of a monitor, which keeps its history.

        The API empties send_report_to_emails when a PUT leaves it out. So this reads
        the current list first and sends it along unchanged.
        """
        current = self.get_monitor(monitor_id)
        return self.request(
            "PUT",
            "/api/monitors/%d" % monitor_id,
            body={
                "url": url,
                "send_report_to_emails": list(current.get("send_report_to_emails") or []),
            },
        )

    def delete_monitor(self, monitor_id):
        """Deletes a monitor. The API only marks it, and removes it later in a job."""
        self.request("DELETE", "/api/monitors/%d" % monitor_id)

    def set_check_enabled(self, check_id, enabled):
        action = "enable" if enabled else "disable"
        return self.request("POST", "/api/checks/%d/%s" % (check_id, action))


def client_from_module(module):
    """Validates the connection options and returns a client, or fails the module."""
    params = module.params
    api_token = (params.get("api_token") or "").strip()
    if not api_token:
        module.fail_json(msg="Missing Oh Dear API token. Set api_token, or the OHDEAR_TOKEN environment variable.")
    # A vaulted or exported token often ends in a newline. Python refuses such a header
    # and quotes it in the error, so the token would show up in the task output.
    if any(character.isspace() or ord(character) < 32 for character in api_token):
        module.fail_json(msg="api_token contains a space or a control character. Check api_token, or OHDEAR_TOKEN.")
    api_url = params["api_url"]
    if not URL_PATTERN.fullmatch(api_url):
        message = "api_url %s, got %r. Check api_url, or the OHDEAR_API_URL environment variable."
        module.fail_json(msg=message % (URL_MESSAGE, api_url))
    team_id = params.get("team_id")
    if team_id is not None and team_id < 1:
        message = "team_id must be 1 or more, got %d. Check team_id, or the OHDEAR_TEAM_ID environment variable."
        module.fail_json(msg=message % team_id)
    return OhDearClient(api_url, api_token)


def is_marked_for_deletion(monitor):
    """Tells whether a monitor is deleted. The API keeps answering for it until a job removes it."""
    return bool(monitor.get("marked_for_deletion_at"))


def access_problem(me, team_id, monitor_id):
    """Explains why the token behind GET /api/me cannot see a monitor in this team, or returns None.

    A token without full access only sees the monitors it was created for.
    """
    if team_id not in [team.get("id") for team in me.get("teams") or []]:
        return "api_token cannot access monitors in team %d. Check that api_token belongs to that team." % team_id
    capabilities = me.get("capabilities") or {}
    if capabilities.get("full_access"):
        return None
    if monitor_id in (capabilities.get("monitor_ids") or []):
        return None
    return "api_token only has access to some monitors in team %d, and monitor %d is not one of them." % (
        team_id,
        monitor_id,
    )


def get_monitor_by_id(client, monitor_id, team_id):
    """Returns the monitor with this ID, or None when it does not exist or is deleted.

    The API answers 404 both for a monitor that does not exist and for one the token
    cannot access. GET /api/me tells the two apart for the team the monitor should be
    in. Without a team, there is no way to tell, so that is an error.
    """
    try:
        monitor = client.get_monitor(monitor_id)
    except OhDearError as error:
        if not error.is_not_found:
            raise
        if team_id is None:
            raise OhDearError(
                "Oh Dear answered 404 for monitor %d. The monitor does not exist, or api_token cannot "
                "access it. Set team_id, so the module can check which of the two it is." % monitor_id,
                status=404,
            ) from None
        problem = access_problem(client.me(), team_id, monitor_id)
        if problem is not None:
            raise OhDearError(
                "Oh Dear answered 404 for monitor %d, and %s" % (monitor_id, problem), status=404
            ) from None
        return None
    if is_marked_for_deletion(monitor):
        return None
    return monitor


def checks_by_type(monitor):
    """Maps each check type of a monitor to whether it is enabled."""
    return dict((check.get("type"), bool(check.get("enabled"))) for check in monitor.get("checks") or [])


def monitor_result(monitor):
    """Returns the monitor fields the modules return, in a stable shape."""
    return {
        "id": monitor.get("id"),
        "team_id": monitor.get("team_id"),
        "type": monitor.get("type"),
        "url": monitor.get("url"),
        "label": monitor.get("label"),
        "group_name": monitor.get("group_name"),
        "tags": list(monitor.get("tags") or []),
        "checks": checks_by_type(monitor),
        "summarized_check_result": monitor.get("summarized_check_result"),
        "latest_run_date": monitor.get("latest_run_date"),
        "created_at": monitor.get("created_at"),
        "updated_at": monitor.get("updated_at"),
    }


def _snippet(text, limit=200):
    collapsed = " ".join(text.split())
    if len(collapsed) > limit:
        return collapsed[:limit] + "..."
    return collapsed


def _reason(error):
    reason = getattr(error, "reason", None)
    return to_native(reason if reason is not None else error)
