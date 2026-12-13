..
  Copyright (c) Oh Dear
  GNU General Public License v3.0+ (see LICENSES/GPL-3.0-or-later.txt or https://www.gnu.org/licenses/gpl-3.0.txt)
  SPDX-License-Identifier: GPL-3.0-or-later

.. _ansible_collections.ohdearapp.ohdear.docsite.guide_terraform:

Moving from Terraform, or using both
====================================

This collection and the `Oh Dear Terraform provider <https://github.com/ohdearapp/terraform-provider-ohdear>`_ manage the same thing: HTTP monitors in Oh Dear. They have the same options and the same behaviour, so you can move monitors from one to the other without changing them in Oh Dear.

.. contents::
  :local:
  :depth: 1

How the Terraform settings map to Ansible
-----------------------------------------

.. list-table::
  :header-rows: 1

  * - Terraform
    - Ansible
  * - ``provider "ohdear"`` block
    - ``module_defaults`` with ``group/ohdearapp.ohdear.all``
  * - ``api_token``, ``api_url``, ``team_id`` on the provider
    - The same options on the task, or in ``module_defaults``
  * - ``OHDEAR_TOKEN``, ``OHDEAR_API_URL``, ``OHDEAR_TEAM_ID``
    - The same environment variables
  * - ``resource "ohdear_monitor"``
    - ``ohdearapp.ohdear.monitor``
  * - ``url``
    - ``url``
  * - ``team_id`` on the resource
    - ``team_id``
  * - ``checks { ... }`` block
    - ``checks`` dictionary
  * - ``id`` in the Terraform state
    - ``id``
  * - ``terraform destroy``, or removing the resource
    - ``state: absent``
  * - ``terraform import ohdear_monitor.example 1234``
    - ``ohdearapp.ohdear.monitor_info`` to find the ID, then ``id``
  * - ``terraform plan``
    - ``ansible-playbook --check --diff``

The same resource in both tools:

.. code-block:: text

  provider "ohdear" {
    team_id = 1234
  }

  resource "ohdear_monitor" "example" {
    url = "https://example.com"

    checks {
      uptime = true
      dns    = true
    }
  }

.. code-block:: yaml

  - name: Monitor example.com
    ohdearapp.ohdear.monitor:
      url: https://example.com
      team_id: 1234
      checks:
        uptime: true
        dns: true

What works the same
-------------------

- Without ``checks``, both leave every check alone, and a new monitor gets Oh Dear's default checks.
- With ``checks``, each of the five checks is off unless you set it to ``true``.
- On an existing monitor, neither tool changes the checks it has no option for, such as lighthouse, domain and cron. A new monitor created with ``checks`` only gets the checks set to ``true`` in both.
- ``certificate_health`` and ``mixed_content`` on an ``http://`` url is an error in both.
- A ``team_id`` of ``0`` is an error in both.
- A new ``url`` changes the monitor in place. Oh Dear keeps its history.
- Both treat a monitor that is marked for deletion as deleted.

What works differently
----------------------

Ansible has no state file. That causes the differences below.

.. list-table::
  :header-rows: 1

  * - Situation
    - Terraform
    - Ansible
  * - How a monitor is found
    - By the ID in the state file.
    - By ``id``. Without it, by the exact url in the team.
  * - Changing the url
    - Change ``url``.
    - Set ``id``, and change ``url``. Without the ID, a new url means a new monitor.
  * - Changing the team
    - Deletes the monitor and creates a new one.
    - With ``id``, the task fails, so nothing is deleted by accident. Without it, the task creates a monitor in the new team and leaves the old one.
  * - The monitor was deleted in Oh Dear
    - The next ``apply`` creates it again.
    - Without ``id``, the task creates it again. With it, the task fails, because Oh Dear cannot create a monitor with a given ID.
  * - The same url is monitored twice in a team
    - Each resource has its own ID.
    - Without ``id``, the task fails and lists the IDs. Set the ID to pick one.

Move monitors from Terraform to Ansible
---------------------------------------

#. Find the ID of each monitor:

   .. code-block:: shell

     terraform state show ohdear_monitor.example

#. Write a task for each monitor, with the same url, team and checks as in Terraform. Set ``id`` if you want to change the url later, or if the url is monitored more than once in the team.

#. Run the playbook with ``--check --diff``. It should report no changes. If it does, make the task match the monitor first.

#. Tell Terraform to forget the monitors, without deleting them in Oh Dear:

   .. code-block:: shell

     terraform state rm ohdear_monitor.example

   With OpenTofu, use ``tofu state rm``. Or replace the resource with a ``removed`` block that has ``destroy = false``.

#. Remove the ``ohdear_monitor`` resources from your Terraform code.

Using both tools
----------------

You can use Terraform for some monitors and Ansible for others. Never let both manage the same monitor. Each would undo the other's changes.

Be careful with url lookups. A task without ``id`` adopts any HTTP monitor with the same url in the team, also one that Terraform manages. Give such tasks an ``id``, or keep the two sets of monitors in different teams.
