#!/usr/bin/python
# Copyright (c) Oh Dear
# GNU General Public License v3.0+ (see LICENSES/GPL-3.0-or-later.txt or https://www.gnu.org/licenses/gpl-3.0.txt)
# SPDX-License-Identifier: GPL-3.0-or-later

from __future__ import annotations

DOCUMENTATION = r"""
module: monitor_info
short_description: Read monitors from Oh Dear
version_added: 1.0.0
description:
  - Reads monitors from L(Oh Dear, https://ohdear.app), by ID, by url, or all monitors of a team.
  - Use it to find the ID of a monitor you made outside Ansible, for example in the Oh Dear UI or with Terraform.
    Then manage that monitor with M(ohdearapp.ohdear.monitor) and its O(ohdearapp.ohdear.monitor#module:id) option.
  - It lists monitors of every type. M(ohdearapp.ohdear.monitor) only manages HTTP monitors.
  - It leaves out monitors that are marked for deletion.
author:
  - Oh Dear (@ohdearapp)
options:
  id:
    description:
      - Only return the monitor with this ID.
      - When the API answers 404, the module needs O(team_id) to tell a monitor that does not exist from one
        the token cannot access. A monitor that does not exist gives an empty list. A monitor the token cannot
        access is an error.
    type: int
  url:
    description:
      - Only return monitors with exactly this url.
    type: str
  team_id:
    description:
      - Only return monitors in this team.
      - If not set, the module uses the E(OHDEAR_TEAM_ID) environment variable. It must be 1 or more.
      - Without it, and without E(OHDEAR_TEAM_ID), the module returns every monitor the token can access.
    type: int
extends_documentation_fragment:
  - ohdearapp.ohdear.api
  - ohdearapp.ohdear.attributes
  - ohdearapp.ohdear.attributes.info_module
seealso:
  - module: ohdearapp.ohdear.monitor
"""

EXAMPLES = r"""
- name: Read every monitor of team 1234
  ohdearapp.ohdear.monitor_info:
    team_id: 1234
  register: result

- name: Find the ID of the monitor for a url
  ohdearapp.ohdear.monitor_info:
    url: https://example.com
    team_id: 1234
  register: result

- name: Show the IDs
  ansible.builtin.debug:
    msg: "{{ result.monitors | map(attribute='id') }}"

- name: Read monitor 5678
  ohdearapp.ohdear.monitor_info:
    id: 5678
    team_id: 1234
"""

RETURN = r"""
monitors:
  description: The monitors that match, sorted by ID. An empty list when none match.
  returned: always
  type: list
  elements: dict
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
      description: The type of the monitor, such as V(http), V(ping) or V(tcp).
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
      description: Each check type of the monitor, and whether it is enabled.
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
    OhDearError,
    client_from_module,
    get_monitor_by_id,
    is_marked_for_deletion,
    monitor_result,
    ohdear_argument_spec,
)


def find_monitors(client, monitor_id, url, team_id):
    if monitor_id is not None:
        monitor = get_monitor_by_id(client, monitor_id, team_id)
        monitors = [] if monitor is None else [monitor]
    else:
        monitors = client.list_monitors(team_id)

    return sorted(
        (
            monitor
            for monitor in monitors
            if not is_marked_for_deletion(monitor)
            and (url is None or monitor.get("url") == url)
            and (team_id is None or monitor.get("team_id") == team_id)
        ),
        key=lambda monitor: monitor.get("id"),
    )


def main():
    argument_spec = ohdear_argument_spec()
    argument_spec.update(
        id=dict(type="int"),
        url=dict(type="str"),
    )
    module = AnsibleModule(argument_spec=argument_spec, supports_check_mode=True)
    client = client_from_module(module)

    try:
        monitors = find_monitors(client, module.params["id"], module.params["url"], module.params["team_id"])
    except OhDearError as error:
        module.fail_json(msg=str(error), status=error.status)
    module.exit_json(changed=False, monitors=[monitor_result(monitor) for monitor in monitors])


if __name__ == "__main__":
    main()
