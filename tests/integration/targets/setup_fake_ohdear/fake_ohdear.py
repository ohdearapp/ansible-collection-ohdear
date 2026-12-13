# Copyright (c) Oh Dear
# GNU General Public License v3.0+ (see LICENSES/GPL-3.0-or-later.txt or https://www.gnu.org/licenses/gpl-3.0.txt)
# SPDX-License-Identifier: GPL-3.0-or-later

"""An in-memory stand-in for the parts of the Oh Dear API that this collection calls.

The unit and integration tests run against it, so they never create real monitors on
ohdear.app. A real monitor runs real checks and sends notifications to the team.

It copies the Go fake in terraform-provider-ohdear (internal/fakeohdear/server.go) and
the real API where the modules depend on it:

- A new HTTP monitor gets every check type that fits its URL. Then only the requested
  checks stay enabled. Without a "checks" field, the API's default checks stay enabled.
- certificate_health and mixed_content only exist on https:// URLs.
- The performance check follows the uptime check. Enabling or disabling it directly
  answers 422.
- One URL can be monitored at most 10 times per team.
- A PUT that leaves out send_report_to_emails empties that list.
- Changing the URL keeps the monitor. For an http URL, the checks that need https are
  removed. For an https URL, they are added and enabled.
- DELETE only marks a monitor for deletion. GET keeps answering 200 with
  marked_for_deletion_at set. The monitor list leaves marked monitors out.
- A monitor in a team the token cannot access answers 404, the same as a monitor that
  does not exist. The API does this on purpose, so it does not reveal which monitors exist.
- The monitor list is paginated with page[number] and page[size], like
  spatie/laravel-json-api-paginate. filter[team_id] must name a team of the user.
- A rejected token answers 401 with {"error": "Unauthenticated."}, not with "message".

Paths under /_fake/ are not part of the API. Tests use them to set up state and to
make the next responses fail. They need no token.

Run it on its own with: python server.py --port 0 --port-file /tmp/port
"""

import argparse
import copy
import json
import os
import re
import sys
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, urlparse

# The check types the real API attaches to an HTTP monitor, in the order it returns them.
HTTP_CHECK_TYPES = [
    "uptime",
    "performance",
    "certificate_health",
    "broken_links",
    "mixed_content",
    "lighthouse",
    "cron",
    "application_health",
    "sitemap",
    "dns",
    "domain",
    "dns_blocklist",
]

# The checks the real API enables when a request has no "checks" field.
DEFAULT_ENABLED_CHECKS = [
    "uptime",
    "performance",
    "certificate_health",
    "broken_links",
    "mixed_content",
    "lighthouse",
    "dns",
    "domain",
    "dns_blocklist",
]

HTTPS_ONLY_CHECKS = ["certificate_health", "mixed_content"]

# Every check type the API accepts in a "checks" field.
ALL_CHECK_TYPES = HTTP_CHECK_TYPES + ["ai", "ports"]

DEFAULT_PAGE_SIZE = 200
MAX_PAGE_SIZE = 1000
MAX_MONITORS_PER_URL = 10

NOT_FOUND = {"message": "Not Found"}


class FakeOhDear:
    """Holds the fake's state and serves it over HTTP on 127.0.0.1."""

    def __init__(self, token="fake-token", team_ids=(1,), full_access=True, port=0):
        self.token = token
        self.team_ids = list(team_ids)
        self.full_access = full_access
        self.token_monitor_ids = []
        self.lock = threading.RLock()
        self.next_id = 1
        self.monitors = {}
        self.unexpected = []
        self.requests = []
        self.last_request_headers = {}
        self.queued_failures = []

        handler = _make_handler(self)
        self.httpd = ThreadingHTTPServer(("127.0.0.1", port), handler)
        self.port = self.httpd.server_address[1]
        self.url = "http://127.0.0.1:%d" % self.port
        self.thread = None

    def start(self):
        # A short poll interval keeps stop() fast. Each unit test starts its own fake.
        self.thread = threading.Thread(target=self.httpd.serve_forever, kwargs={"poll_interval": 0.05}, daemon=True)
        self.thread.start()
        return self

    def stop(self):
        self.httpd.shutdown()
        self.httpd.server_close()

    def serve_forever(self):
        self.httpd.serve_forever()

    # Setup helpers. Tests call these directly, or through /_fake/ over HTTP.

    def add_monitor(self, url, team_id, checks=None, monitor_type="http"):
        """Adds a monitor the way POST /api/monitors would, without any validation."""
        with self.lock:
            monitor = self._new_monitor(url, team_id, monitor_type)
            wanted = DEFAULT_ENABLED_CHECKS if checks is None else checks
            for check in monitor["checks"]:
                if check["enabled"] != (check["type"] in wanted):
                    _set_enabled(monitor, check, not check["enabled"])
            self.monitors[monitor["id"]] = monitor
            return copy.deepcopy(monitor)

    def set_report_recipients(self, monitor_id, emails):
        with self.lock:
            self.monitors[monitor_id]["send_report_to_emails"] = list(emails)

    def report_recipients(self, monitor_id):
        with self.lock:
            return list(self.monitors[monitor_id]["send_report_to_emails"])

    def monitor(self, monitor_id):
        with self.lock:
            return copy.deepcopy(self.monitors.get(monitor_id))

    def fail_next(self, status, count=1, body=None, content_type="application/json", headers=None):
        """Makes the next `count` API requests answer `status` with `body`."""
        with self.lock:
            for _dummy in range(count):
                self.queued_failures.append(
                    {
                        "status": status,
                        "body": body,
                        "content_type": content_type,
                        "headers": headers or {},
                    }
                )

    def api_requests(self):
        """Lists the API requests so far, as "METHOD /path?query"."""
        with self.lock:
            return list(self.requests)

    # Internals.

    def _new_monitor(self, url, team_id, monitor_type="http"):
        monitor = {
            "id": self.next_id,
            "team_id": team_id,
            "type": monitor_type,
            "url": url,
            "label": _label(url),
            "group_name": None,
            "tags": [],
            "summarized_check_result": "pending",
            "latest_run_date": None,
            "checks": [],
            "send_report_to_emails": [],
            "marked_for_deletion_at": None,
            "created_at": _now(),
            "updated_at": _now(),
        }
        self.next_id += 1

        for check_type in HTTP_CHECK_TYPES:
            if check_type in HTTPS_ONLY_CHECKS and not url.startswith("https://"):
                continue
            monitor["checks"].append(self._new_check(check_type))

        return monitor

    def _new_check(self, check_type):
        check = {"id": self.next_id, "type": check_type, "enabled": True}
        self.next_id += 1
        return check

    def _attach_checks_for_url(self, monitor):
        """Mirrors Monitor::attachAppropriateChecks() for the checks that depend on the URL scheme."""
        https = monitor["url"].startswith("https://")
        if not https:
            monitor["checks"] = [c for c in monitor["checks"] if c["type"] not in HTTPS_ONLY_CHECKS]
            return

        present = set(c["type"] for c in monitor["checks"])
        for check_type in HTTPS_ONLY_CHECKS:
            if check_type not in present:
                monitor["checks"].append(self._new_check(check_type))

    def _can_access(self, monitor):
        if monitor["team_id"] not in self.team_ids:
            return False
        if self.full_access:
            return True
        return monitor["id"] in self.token_monitor_ids

    def _visible_monitor(self, monitor_id):
        monitor = self.monitors.get(monitor_id)
        if monitor is None or not self._can_access(monitor):
            return None
        return monitor

    def _same_url_count(self, url, team_id, except_id=None):
        return len(
            [m for m in self.monitors.values() if m["team_id"] == team_id and m["url"] == url and m["id"] != except_id]
        )


def _label(url):
    return re.sub(r"^https?://", "", url).rstrip("/")


def _now():
    return time.strftime("%Y-%m-%d %H:%M:%S", time.gmtime())


def _set_enabled(monitor, check, enabled):
    """Mirrors Check::enable() and Check::disable() in the real API."""
    if check["type"] == "performance":
        return
    check["enabled"] = enabled
    if check["type"] != "uptime":
        return
    for other in monitor["checks"]:
        if other["type"] == "performance":
            other["enabled"] = enabled


def _valid_url(url):
    return isinstance(url, str) and (url.startswith("http://") or url.startswith("https://"))


def _invalid(errors):
    return 422, {"message": "The given data was invalid.", "errors": errors}


def _make_handler(fake):
    class Handler(BaseHTTPRequestHandler):
        protocol_version = "HTTP/1.1"

        def log_message(self, format, *args):  # pylint: disable=redefined-builtin
            pass

        def do_GET(self):
            self._dispatch("GET")

        def do_POST(self):
            self._dispatch("POST")

        def do_PUT(self):
            self._dispatch("PUT")

        def do_DELETE(self):
            self._dispatch("DELETE")

        def _dispatch(self, method):
            parsed = urlparse(self.path)
            path = parsed.path
            query = parse_qs(parsed.query)
            body = self._read_body()

            if path.startswith("/_fake/"):
                status, payload = self._control(method, path, body)
                self._send(status, payload)
                return

            with fake.lock:
                fake.requests.append("%s %s" % (method, self.path))
                fake.last_request_headers = dict(self.headers.items())

                if fake.queued_failures:
                    failure = fake.queued_failures.pop(0)
                    self._send_raw(failure)
                    return

                if self.headers.get("Authorization") != "Bearer " + fake.token:
                    self._send(401, {"error": "Unauthenticated."})
                    return

                status, payload = self._route(method, path, query, body)
                self._send(status, payload)

        def _route(self, method, path, query, body):
            if body is _INVALID_JSON:
                return 400, {"message": "Invalid JSON"}

            if method == "GET" and path == "/api/me":
                return self._me()
            if method == "GET" and path == "/api/monitors":
                return self._list_monitors(query)
            if method == "POST" and path == "/api/monitors":
                return self._create_monitor(body or {})

            match = re.match(r"^/api/monitors/(\d+)$", path)
            if match:
                monitor_id = int(match.group(1))
                if method == "GET":
                    return self._get_monitor(monitor_id)
                if method == "PUT":
                    return self._update_monitor(monitor_id, body or {})
                if method == "DELETE":
                    return self._delete_monitor(monitor_id)

            match = re.match(r"^/api/checks/(\d+)/(enable|disable)$", path)
            if match and method == "POST":
                return self._toggle_check(int(match.group(1)), match.group(2) == "enable")

            fake.unexpected.append("%s %s" % (method, path))
            return 404, NOT_FOUND

        def _me(self):
            return 200, {
                "id": 1,
                "name": "Fake User",
                "email": "fake@example.com",
                "photo_url": "",
                "teams": [{"id": team_id, "name": "Team %d" % team_id} for team_id in fake.team_ids],
                "capabilities": {
                    "full_access": fake.full_access,
                    "monitor_ids": [] if fake.full_access else list(fake.token_monitor_ids),
                    "status_page_ids": [],
                },
            }

        def _list_monitors(self, query):
            team_filter = query.get("filter[team_id]", [None])[0]
            team_ids = None
            if team_filter is not None:
                team_ids = []
                for raw in team_filter.split(","):
                    if not raw.isdigit() or int(raw) not in fake.team_ids:
                        return _invalid({"filter.team_id": ["The team id(s) do not belong to the current user."]})
                    team_ids.append(int(raw))

            try:
                size = int(query.get("page[size]", [DEFAULT_PAGE_SIZE])[0])
                number = int(query.get("page[number]", [1])[0])
            except ValueError:
                size, number = DEFAULT_PAGE_SIZE, 1
            size = max(1, min(size, MAX_PAGE_SIZE))
            number = max(1, number)

            monitors = sorted(
                (
                    m
                    for m in fake.monitors.values()
                    if m["marked_for_deletion_at"] is None
                    and fake._can_access(m)
                    and (team_ids is None or m["team_id"] in team_ids)
                ),
                key=lambda m: m["id"],
            )
            total = len(monitors)
            last_page = max(1, (total + size - 1) // size)
            page = monitors[(number - 1) * size : number * size]

            base = "%s/api/monitors" % fake.url
            return 200, {
                "data": page,
                "links": {
                    "first": "%s?page%%5Bnumber%%5D=1" % base,
                    "last": "%s?page%%5Bnumber%%5D=%d" % (base, last_page),
                    "prev": None if number <= 1 else "%s?page%%5Bnumber%%5D=%d" % (base, number - 1),
                    "next": None if number >= last_page else "%s?page%%5Bnumber%%5D=%d" % (base, number + 1),
                },
                "meta": {
                    "current_page": number,
                    "last_page": last_page,
                    "per_page": size,
                    "total": total,
                    "from": (number - 1) * size + 1 if page else None,
                    "to": (number - 1) * size + len(page) if page else None,
                    "path": base,
                },
            }

        def _get_monitor(self, monitor_id):
            monitor = fake._visible_monitor(monitor_id)
            if monitor is None:
                return 404, NOT_FOUND
            return 200, monitor

        def _create_monitor(self, body):
            url = body.get("url")
            errors = {}
            if not _valid_url(url):
                errors["url"] = ["The url field must be a valid URL."]
            if body.get("type") != "http":
                errors["type"] = ["The selected type is invalid."]
            team_id = body.get("team_id")
            if team_id not in fake.team_ids:
                errors["team_id"] = ["The selected team id is invalid."]
            checks = body.get("checks")
            if checks is not None:
                if not isinstance(checks, list):
                    errors["checks"] = ["The checks field must be an array."]
                else:
                    for index, check in enumerate(checks):
                        if check not in ALL_CHECK_TYPES:
                            errors["checks.%d" % index] = ["The selected check type is invalid."]
            if "url" not in errors and fake._same_url_count(url, team_id) >= MAX_MONITORS_PER_URL:
                errors["url"] = ["You've already added this monitor a couple of times."]
            if errors:
                return _invalid(errors)

            monitor = fake.add_monitor(url.strip(), team_id, checks)
            return 201, fake.monitors[monitor["id"]]

        def _update_monitor(self, monitor_id, body):
            monitor = fake._visible_monitor(monitor_id)
            if monitor is None:
                return 404, NOT_FOUND

            errors = {}
            for field in ("type", "team_id"):
                if field in body:
                    errors[field] = ["The %s field must be missing." % field]
            url = body.get("url", monitor["url"])
            if not _valid_url(url):
                errors["url"] = ["The url field must be a valid URL."]
            elif fake._same_url_count(url, monitor["team_id"], except_id=monitor_id) >= MAX_MONITORS_PER_URL:
                errors["url"] = ["You've already added this monitor a couple of times."]
            if errors:
                return _invalid(errors)

            monitor["url"] = url.strip()
            monitor["label"] = _label(monitor["url"])
            monitor["send_report_to_emails"] = list(body.get("send_report_to_emails") or [])
            monitor["updated_at"] = _now()
            fake._attach_checks_for_url(monitor)
            return 200, monitor

        def _delete_monitor(self, monitor_id):
            monitor = fake._visible_monitor(monitor_id)
            if monitor is None:
                return 404, NOT_FOUND
            monitor["marked_for_deletion_at"] = _now()
            return 204, None

        def _toggle_check(self, check_id, enabled):
            for monitor in fake.monitors.values():
                if not fake._can_access(monitor):
                    continue
                for check in monitor["checks"]:
                    if check["id"] != check_id:
                        continue
                    if check["type"] == "performance":
                        return 422, {"message": "You cannot enable or disable performance checks directly."}
                    _set_enabled(monitor, check, enabled)
                    return 200, check
            return 404, NOT_FOUND

        def _control(self, method, path, body):
            """Serves /_fake/, which tests use to read and change the fake's state."""
            body = body if isinstance(body, dict) else {}
            with fake.lock:
                if method == "GET" and path == "/_fake/unexpected":
                    return 200, {"unexpected": list(fake.unexpected)}
                if method == "GET" and path == "/_fake/requests":
                    return 200, {"requests": list(fake.requests)}
                if method == "POST" and path == "/_fake/monitors":
                    monitor = fake.add_monitor(
                        body["url"],
                        body["team_id"],
                        body.get("checks"),
                        body.get("type", "http"),
                    )
                    return 201, monitor
                if method == "POST" and path == "/_fake/fail-next":
                    fake.fail_next(
                        body["status"],
                        body.get("count", 1),
                        body.get("body"),
                        body.get("content_type", "application/json"),
                        body.get("headers"),
                    )
                    return 204, None

                match = re.match(r"^/_fake/monitors/(\d+)(/recipients)?$", path)
                if match:
                    monitor_id = int(match.group(1))
                    if monitor_id not in fake.monitors:
                        return 404, NOT_FOUND
                    if method == "PUT" and match.group(2):
                        fake.set_report_recipients(monitor_id, body.get("emails", []))
                        return 204, None
                    if method == "GET" and not match.group(2):
                        return 200, fake.monitors[monitor_id]
            return 404, NOT_FOUND

        def _read_body(self):
            length = int(self.headers.get("Content-Length") or 0)
            if not length:
                return None
            raw = self.rfile.read(length)
            try:
                return json.loads(raw.decode("utf-8"))
            except ValueError:
                return _INVALID_JSON

        def _send(self, status, payload):
            if payload is None:
                self.send_response(status)
                self.send_header("Content-Length", "0")
                self.end_headers()
                return
            self._send_raw(
                {
                    "status": status,
                    "body": json.dumps(payload),
                    "content_type": "application/json",
                    "headers": {},
                }
            )

        def _send_raw(self, response):
            body = response["body"]
            if body is None:
                body = ""
            elif not isinstance(body, str):
                body = json.dumps(body)
            data = body.encode("utf-8")
            self.send_response(response["status"])
            self.send_header("Content-Type", response["content_type"])
            for name, value in response["headers"].items():
                self.send_header(name, str(value))
            self.send_header("Content-Length", str(len(data)))
            self.end_headers()
            self.wfile.write(data)

    return Handler


_INVALID_JSON = object()


def main(argv=None):
    parser = argparse.ArgumentParser(description="Run the fake Oh Dear API.")
    parser.add_argument("--port", type=int, default=0)
    parser.add_argument("--port-file", help="Write the port the fake listens on to this file.")
    parser.add_argument("--token", default=os.environ.get("FAKE_OHDEAR_TOKEN", "fake-token"))
    parser.add_argument("--team-id", type=int, action="append", default=None)
    args = parser.parse_args(argv)

    fake = FakeOhDear(token=args.token, team_ids=args.team_id or [1], port=args.port)
    if args.port_file:
        with open(args.port_file + ".tmp", "w") as handle:
            handle.write(str(fake.port))
        os.rename(args.port_file + ".tmp", args.port_file)
    sys.stdout.write("fake Oh Dear API listening on %s\n" % fake.url)
    sys.stdout.flush()
    fake.serve_forever()


if __name__ == "__main__":
    main()
