#!/usr/bin/python
# Copyright (c) Oh Dear
# GNU General Public License v3.0+ (see LICENSES/GPL-3.0-or-later.txt or https://www.gnu.org/licenses/gpl-3.0.txt)
# SPDX-License-Identifier: GPL-3.0-or-later

from __future__ import annotations

DOCUMENTATION = r"""
module: monitor
short_description: Manage an HTTP monitor in Oh Dear
version_added: 1.0.0
description:
  - Creates, updates and deletes an HTTP monitor in L(Oh Dear, https://ohdear.app).
  - The module does the same as the C(ohdear_monitor) resource of the Oh Dear Terraform provider.
  - "The module finds the monitor in one of two ways:"
  - With O(id), it uses that monitor. This is the only way to change the url of a monitor.
  - Without O(id), it looks in the team O(team_id) for an HTTP monitor with this exact O(url).
    This needs an API token with full access, because a token limited to some monitors cannot see the others.
    One url can be monitored up to 10 times per team. When more than one monitor matches, the
    module fails and lists their IDs. Set O(id) to pick one.
author:
  - Oh Dear (@ohdearapp)
options:
  id:
    description:
      - The ID of the monitor. It is the number in the monitor's URL in Oh Dear.
      - Use it to manage a monitor you already have, or to change its url.
      - The module cannot create a monitor with a given ID. When O(state=present) and the monitor with
        this ID does not exist, the module fails.
    type: int
  url:
    description:
      - The URL Oh Dear checks. It must start with V(http://) or V(https://), have a host and contain no spaces.
      - Required when O(state=present).
      - When O(id) is set, a different url changes the url of that monitor. Oh Dear keeps the monitor and its history.
    type: str
  team_id:
    description:
      - The team the monitor is in.
      - If not set, the module uses the E(OHDEAR_TEAM_ID) environment variable. It must be 1 or more.
      - Without O(id), the module only looks for the monitor in this team, and creates it there.
      - With O(id), the monitor must be in this team. Oh Dear cannot move a monitor to another team.
      - The module needs it when O(id) is not set, and when the API answers 404 for O(id). The API answers 404
        both when a monitor does not exist and when the token cannot access it. The module uses the team to
        tell the two apart.
    type: int
  state:
    description:
      - V(present) creates the monitor, or updates it to match.
      - V(absent) deletes the monitor. Oh Dear marks it for deletion and removes it a little later.
        The module treats a monitor that is marked for deletion as deleted.
    type: str
    choices: [present, absent]
    default: present
  checks:
    description:
      - The checks the module switches on or off.
      - Without O(checks), the module leaves every check alone, and a new monitor gets Oh Dear's default checks.
      - With O(checks), the module switches off every check below that you do not set to V(true). This is the
        same as a C(checks) block in the Terraform provider.
      - On an existing monitor, the module never changes checks it has no option for, such as lighthouse, domain
        and cron. A new monitor created with O(checks) only gets the checks you set to V(true), so those other
        checks start off.
      - The performance check follows the uptime check.
    type: dict
    suboptions:
      uptime:
        description: Enable the uptime check.
        type: bool
        default: false
      broken_links:
        description: Enable the broken links check.
        type: bool
        default: false
      certificate_health:
        description:
          - Enable the certificate health check.
          - Needs an https url. Setting it to V(true) for an http url is an error.
        type: bool
        default: false
      mixed_content:
        description:
          - Enable the mixed content check.
          - Needs an https url. Setting it to V(true) for an http url is an error.
        type: bool
        default: false
      dns:
        description: Enable the DNS check.
        type: bool
        default: false
extends_documentation_fragment:
  - ohdearapp.ohdear.api
  - ohdearapp.ohdear.attributes
  - ohdearapp.ohdear.attributes.actionable
seealso:
  - module: ohdearapp.ohdear.monitor_info
  - name: Oh Dear API documentation
    description: The API this module uses.
    link: https://ohdear.app/docs/api/introduction
"""

EXAMPLES = r"""
- name: Monitor a site with Oh Dear's default checks
  ohdearapp.ohdear.monitor:
    url: https://example.com
    team_id: 1234

- name: Only run the uptime and DNS checks, and switch the others off
  ohdearapp.ohdear.monitor:
    url: https://example.com
    team_id: 1234
    checks:
      uptime: true
      dns: true

- name: Set the token and team once for several tasks
  module_defaults:
    group/ohdearapp.ohdear.all:
      api_token: "{{ ohdear_token }}"
      team_id: 1234
  block:
    - name: Monitor two sites
      ohdearapp.ohdear.monitor:
        url: "{{ item }}"
      loop:
        - https://example.com
        - https://example.org

- name: Change the url of monitor 5678 and keep its history
  ohdearapp.ohdear.monitor:
    id: 5678
    url: https://www.example.com

- name: Delete the monitor for a url
  ohdearapp.ohdear.monitor:
    url: https://example.com
    team_id: 1234
    state: absent
"""

RETURN = r"""
monitor:
  description:
    - The monitor after the change.
    - When O(state=absent), the monitor before it was deleted, or an empty dict when there was none.
    - In check mode, the monitor as it would be. A monitor that would be created has no RV(monitor.id) yet.
      Its RV(monitor.checks) only lists the checks of O(checks), because Oh Dear picks the others when it
      creates the monitor.
  returned: always
  type: dict
  contains:
    id:
      description: The ID of the monitor.
      type: int
      sample: 5678
    team_id:
      description: The team the monitor is in.
      type: int
      sample: 1234
    type:
      description: The type of the monitor.
      type: str
      sample: http
    url:
      description: The URL Oh Dear checks.
      type: str
      sample: https://example.com
    label:
      description: The name Oh Dear shows for the monitor.
      type: str
      sample: example.com
    group_name:
      description: The group of the monitor in Oh Dear.
      type: str
    tags:
      description: The tags of the monitor.
      type: list
      elements: str
    checks:
      description:
        - Each check type of the monitor, and whether it is enabled.
        - It lists every check type, also the ones the module does not manage.
      type: dict
      sample: {"uptime": true, "performance": true, "broken_links": false, "dns": true}
    summarized_check_result:
      description: The overall result of the monitor's checks.
      type: str
      sample: succeeded
    latest_run_date:
      description: When a check of the monitor last ran.
      type: str
    created_at:
      description: When the monitor was created.
      type: str
    updated_at:
      description: When the monitor was last changed.
      type: str
"""

from ansible.module_utils.basic import AnsibleModule

from ansible_collections.ohdearapp.ohdear.plugins.module_utils._api import (
    HTTPS_ONLY_CHECKS,
    MANAGED_CHECKS,
    URL_MESSAGE,
    URL_PATTERN,
    OhDearError,
    checks_by_type,
    client_from_module,
    get_monitor_by_id,
    monitor_result,
    ohdear_argument_spec,
)


class MonitorModule:
    def __init__(self, module):
        self.module = module
        self.params = module.params
        self.client = client_from_module(module)
        self.team_id = self.params["team_id"]
        self.wanted_checks = self.params["checks"]
        # Set after each write, so a task that fails halfway still reports what it changed.
        self.changed = False

    def validate(self):
        url = self.params["url"]
        if url is not None and not URL_PATTERN.fullmatch(url):
            self.module.fail_json(msg="url %s, got %r." % (URL_MESSAGE, url))

        if url is None or url.startswith("https://") or not self.wanted_checks:
            return
        for check in HTTPS_ONLY_CHECKS:
            if self.wanted_checks.get(check):
                self.module.fail_json(msg="Oh Dear can only run the %s check on an https url, got %s." % (check, url))

    def find(self):
        """Returns the monitor this task is about, or None when there is none."""
        monitor_id = self.params["id"]
        if monitor_id is not None:
            monitor = get_monitor_by_id(self.client, monitor_id, self.team_id)
            if monitor is not None and monitor.get("type") != "http":
                message = "Monitor %d is a %s monitor. This module only manages HTTP monitors."
                self.module.fail_json(msg=message % (monitor_id, monitor.get("type")))
            if monitor is not None and self.team_id is not None and monitor.get("team_id") != self.team_id:
                self.module.fail_json(
                    msg=(
                        "Monitor %d is in team %s, but team_id is %d. team_id can come from the task, from "
                        "module_defaults or from OHDEAR_TEAM_ID. Set team_id to %s on this task. Oh Dear cannot "
                        "move a monitor to another team."
                        % (monitor_id, monitor.get("team_id"), self.team_id, monitor.get("team_id"))
                    )
                )
            return monitor

        if self.team_id is None:
            self.module.fail_json(
                msg=(
                    "Missing team_id. Set team_id on the task, in module_defaults, or in the OHDEAR_TEAM_ID "
                    "environment variable. Or set id to manage a monitor by its ID."
                )
            )

        # A token without full access only lists its own monitors. A hidden monitor with
        # the same url would look absent, so the task could create a duplicate or skip a delete.
        if not (self.client.me().get("capabilities") or {}).get("full_access"):
            self.module.fail_json(
                msg="api_token only has access to some monitors, so the module cannot look a monitor up by its url. "
                "Set id."
            )

        url = self.params["url"]
        matches = [
            monitor
            for monitor in self.client.list_monitors(self.team_id)
            if monitor.get("type") == "http" and monitor.get("url") == url and monitor.get("team_id") == self.team_id
        ]
        if len(matches) > 1:
            ids = ", ".join(str(m.get("id")) for m in sorted(matches, key=lambda m: m.get("id")))
            self.module.fail_json(
                msg=(
                    "Team %d has %d monitors for %s, with IDs %s. Set id to pick one."
                    % (self.team_id, len(matches), url, ids)
                )
            )
        return matches[0] if matches else None

    def run(self):
        self.validate()
        monitor = self.find()
        if self.params["state"] == "absent":
            return self.absent(monitor)
        return self.present(monitor)

    def absent(self, monitor):
        if monitor is None:
            return dict(changed=False, monitor={}, diff=dict(before={}, after={}))

        if not self.module.check_mode:
            self.client.delete_monitor(monitor["id"])
            self.changed = True
        return dict(changed=True, monitor=monitor_result(monitor), diff=dict(before=_diff_view(monitor), after={}))

    def present(self, monitor):
        if monitor is None:
            if self.params["id"] is not None:
                self.module.fail_json(
                    msg=(
                        "Monitor %d does not exist in Oh Dear, or it is being deleted. The module cannot create a "
                        "monitor with a given ID. Remove id to create a new monitor." % self.params["id"]
                    )
                )
            return self.create()
        return self.update(monitor)

    def create(self):
        url = self.params["url"]
        wanted = None
        if self.wanted_checks is not None:
            wanted = [check for check in MANAGED_CHECKS if self.wanted_checks[check]]

        if self.module.check_mode:
            planned = {"id": None, "team_id": self.team_id, "type": "http", "url": url, "checks": []}
            after = {"url": url, "team_id": self.team_id}
            if self.wanted_checks is not None:
                https = url.startswith("https://")
                planned["checks"] = [
                    {"type": check, "enabled": self.wanted_checks[check]}
                    for check in MANAGED_CHECKS
                    if https or check not in HTTPS_ONLY_CHECKS
                ]
                after = _diff_view(planned)
            return dict(changed=True, monitor=monitor_result(planned), diff=dict(before={}, after=after))

        monitor = self.client.create_monitor(url, self.team_id, wanted)
        self.changed = True
        return dict(changed=True, monitor=monitor_result(monitor), diff=dict(before={}, after=_diff_view(monitor)))

    def update(self, monitor):
        url = self.params["url"]
        planned = self._with_wanted_checks(_with_url(monitor, url))
        diff = dict(before=_diff_view(monitor), after=_diff_view(planned))
        changed = diff["before"] != diff["after"]
        if not changed or self.module.check_mode:
            return dict(changed=changed, monitor=monitor_result(planned), diff=diff)

        current = monitor
        if monitor.get("url") != url:
            self.client.update_monitor_url(monitor["id"], url)
            self.changed = True
            # The url change may have added or removed checks. So the checks to enable or
            # disable are computed from the monitor the API returns, not from the prediction.
            current = self.client.get_monitor(monitor["id"])

        toggles = self._toggles(current)
        for check in toggles:
            self.client.set_check_enabled(check["id"], self.wanted_checks[check["type"]])
            self.changed = True
        if toggles:
            current = self.client.get_monitor(monitor["id"])

        diff["after"] = _diff_view(current)
        return dict(changed=True, monitor=monitor_result(current), diff=diff)

    def _with_wanted_checks(self, monitor):
        """Switches the checks of a copied monitor the way the checks option asks, and returns it.

        The API switches the performance check together with the uptime check.
        """
        for check in self._toggles(monitor):
            check["enabled"] = self.wanted_checks[check["type"]]
            if check["type"] != "uptime":
                continue
            for other in monitor["checks"]:
                if other.get("type") == "performance":
                    other["enabled"] = check["enabled"]
        return monitor

    def _toggles(self, monitor):
        """Returns the checks of a monitor that must be enabled or disabled to match the checks option."""
        if self.wanted_checks is None:
            return []

        existing_types = checks_by_type(monitor)
        for check_type in MANAGED_CHECKS:
            if self.wanted_checks[check_type] and check_type not in existing_types:
                message = "Monitor %s has no %s check, so the module cannot enable it."
                self.module.fail_json(msg=message % (monitor.get("id"), check_type), changed=self.changed)

        return [
            check
            for check in monitor.get("checks") or []
            if check.get("type") in MANAGED_CHECKS and bool(check.get("enabled")) != self.wanted_checks[check["type"]]
        ]


def _with_url(monitor, url):
    """Returns a copy of the monitor as the API leaves it after a change to this url.

    For an http url, the API removes the checks that need https. For an https url, it
    adds them, enabled.
    """
    planned = dict(monitor)
    planned["checks"] = [dict(check) for check in monitor.get("checks") or []]
    if url == monitor.get("url"):
        return planned

    planned["url"] = url
    if not url.startswith("https://"):
        planned["checks"] = [c for c in planned["checks"] if c.get("type") not in HTTPS_ONLY_CHECKS]
        return planned

    existing_types = checks_by_type(planned)
    for check_type in HTTPS_ONLY_CHECKS:
        if check_type not in existing_types:
            planned["checks"].append({"id": None, "type": check_type, "enabled": True})
    return planned


def _diff_view(monitor):
    """Returns what --diff shows for a monitor: its url, team and the checks the module manages."""
    checks = checks_by_type(monitor)
    return {
        "url": monitor.get("url"),
        "team_id": monitor.get("team_id"),
        "checks": dict((check, checks[check]) for check in MANAGED_CHECKS if check in checks),
    }


def main():
    argument_spec = ohdear_argument_spec()
    argument_spec.update(
        id=dict(type="int"),
        url=dict(type="str"),
        state=dict(type="str", choices=["present", "absent"], default="present"),
        checks=dict(
            type="dict",
            options=dict((check, dict(type="bool", default=False)) for check in MANAGED_CHECKS),
        ),
    )
    module = AnsibleModule(
        argument_spec=argument_spec,
        required_if=[("state", "present", ["url"])],
        required_one_of=[("id", "url")],
        supports_check_mode=True,
    )

    task = MonitorModule(module)
    try:
        result = task.run()
    except OhDearError as error:
        module.fail_json(msg=str(error), status=error.status, changed=task.changed)
    module.exit_json(**result)


if __name__ == "__main__":
    main()
