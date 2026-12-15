# Oh Dear Ansible collection

Manage your [Oh Dear](https://ohdear.app/) monitors with Ansible.

The collection has the same options and behaviour as the [Oh Dear Terraform provider](https://github.com/ohdearapp/terraform-provider-ohdear) version 4. Oh Dear maintains both.

| Module | What it does |
|---|---|
| `ohdearapp.ohdear.monitor` | Creates, updates and deletes an HTTP monitor. |
| `ohdearapp.ohdear.monitor_info` | Reads monitors by ID, by url, or all monitors of a team. |

## Install

The collection needs ansible-core 2.19 or later. It needs no other Python packages.

```shell
ansible-galaxy collection install ohdearapp.ohdear
```

Or add it to your `requirements.yml`:

```yaml
---
collections:
  - name: ohdearapp.ohdear
    version: ">=1.0.0"
```

## Connect to Oh Dear

Every module needs an API token. You can create one in Oh Dear under [API tokens](https://ohdear.app/user/api-tokens).

| Option | Environment variable | Default |
|---|---|---|
| `api_token` | `OHDEAR_TOKEN` | none, required |
| `api_url` | `OHDEAR_API_URL` | `https://ohdear.app` |
| `team_id` | `OHDEAR_TEAM_ID` | none |

The modules never write the token to their output or to a log, also not with `-vvvv`.

Set the options once for a play with the `group/ohdearapp.ohdear.all` action group:

```yaml
---
- name: Monitor our sites
  hosts: localhost
  gather_facts: false
  module_defaults:
    group/ohdearapp.ohdear.all:
      api_token: "{{ vault_ohdear_token }}"
      team_id: 1234
  tasks:
    - name: Monitor each site
      ohdearapp.ohdear.monitor:
        url: "{{ item }}"
      loop:
        - https://example.com
        - https://example.org
```

## Manage a monitor

```yaml
- name: Monitor a site with Oh Dear's default checks
  ohdearapp.ohdear.monitor:
    url: https://example.com

- name: Only run the uptime and DNS checks
  ohdearapp.ohdear.monitor:
    url: https://example.com
    checks:
      uptime: true
      dns: true

- name: Delete the monitor
  ohdearapp.ohdear.monitor:
    url: https://example.com
    state: absent
```

Every task is idempotent. A second run reports `changed: false`. `--check` shows what would change, and `--diff` shows the url and checks before and after.

### How the module finds a monitor

Ansible keeps no state file. So each task looks the monitor up in Oh Dear:

- **With `id`**, the task uses the monitor with that ID. This is the only way to change the url of a monitor. Oh Dear keeps the monitor and its history.
- **Without `id`**, the task looks in the team `team_id` for an HTTP monitor with exactly this `url`. This needs a token with full access, because a token limited to some monitors cannot see the others.

One url can be monitored up to 10 times per team. When more than one monitor matches, the task fails and lists their IDs. It never guesses. Set `id` to pick one.

### Checks

- **Without `checks`**, the module leaves every check alone. A new monitor gets Oh Dear's default checks.
- **With `checks`**, the module manages the five checks in it: `uptime`, `broken_links`, `certificate_health`, `mixed_content` and `dns`. Each check is off unless you set it to `true`. A `checks` block in Terraform works the same way.
- On an existing monitor, the module never changes other checks, such as lighthouse, domain and cron. A new monitor created with `checks` only gets the checks you set to `true`, so those other checks start off.
- The performance check follows the uptime check.
- `certificate_health` and `mixed_content` need an https url. Setting either one to `true` for an http url is an error.

### Find existing monitors

`monitor_info` does what `terraform import` does: it finds the ID of a monitor you made somewhere else.

```yaml
- name: Find the monitor for a url
  ohdearapp.ohdear.monitor_info:
    url: https://example.com
    team_id: 1234
  register: result

- name: Show its ID
  ansible.builtin.debug:
    msg: "{{ result.monitors | map(attribute='id') }}"
```

### When the API answers 404

The Oh Dear API answers 404 both for a monitor that does not exist and for a monitor the token cannot access. It does this on purpose, so it does not reveal which monitors exist. The modules use `team_id` and `GET /api/me` to tell the two apart. A monitor the token cannot access is an error, never "already deleted".

## Moving from Terraform, or using both

Read the [Terraform guide](docs/docsite/rst/guide_terraform.rst). It maps each Terraform setting to its Ansible option, and explains how to move monitors over without touching them in Oh Dear.

## Supported versions

| ansible-core | Python on the controller | Python on the target |
|---|---|---|
| 2.19 (end of life, still tested) | 3.11 to 3.13 | 3.8 to 3.13 |
| 2.20 | 3.12 to 3.14 | 3.9 to 3.14 |
| 2.21 | 3.12 to 3.14 | 3.9 to 3.14 |
| 2.22 | 3.13 to 3.15 | 3.9 to 3.15 |

CI tests every pull request against each of these, and against ansible-core's `devel` branch every week.

The collection follows [semantic versioning](https://semver.org/). Breaking changes only come in a new major version.

## Development

You need Python 3.13 or later, [nox](https://nox.thea.codes/) and [antsibull-nox](https://github.com/ansible-community/antsibull-nox). The ansible-test sessions also need Docker or Podman.

```shell
pip install nox antsibull-nox
nox                             # lint, docs, licences, Galaxy import check and ansible-lint
nox -e ansible-test-sanity-2.22
nox -e ansible-test-units-2.22
nox -e ansible-test-integration-2.22-3.14
```

The unit and integration tests run against an in-memory fake of the Oh Dear API in `tests/integration/targets/setup_fake_ohdear`. They need no API token and never create monitors on ohdear.app. When a module starts using a new endpoint, add it to the fake first.

## Releasing

Every change goes through a pull request. Nobody can push to `main` directly, and a pull request can only be merged when CI is green and the branch is up to date with `main`.

A merge to `main` releases itself when the version in `galaxy.yml` has no tag yet. The release workflow builds the collection and attests the tarball. Then it publishes the collection to Galaxy, tags the merge commit and makes a GitHub release.

So a pull request that changes `plugins/` or `meta/` has to carry its own release. CI checks these three steps:

1. Add a [changelog fragment](https://docs.ansible.com/projects/ansible/latest/community/development_process.html#creating-a-changelog-fragment) in `changelogs/fragments/`.
2. Set the new version in `galaxy.yml` and in `plugins/module_utils/_version.py`. The User-Agent carries the second one. Pick the version from the fragment: `breaking_changes` or `major_changes` raise the major version, `minor_changes` the minor version, and `bugfixes` the patch version.
3. Run `antsibull-changelog release`. This moves the fragments into `CHANGELOG.md`.

A pull request that changes neither `plugins/` nor `meta/` can keep the version. Its change ships with the next release.

Check a downloaded tarball with `gh attestation verify ohdearapp-ohdear-1.1.0.tar.gz --repo ohdearapp/ansible-collection-ohdear`.

## Communication

Report bugs and ask for features in [GitHub issues](https://github.com/ohdearapp/ansible-collection-ohdear/issues). For general Ansible questions, use the [Ansible forum](https://forum.ansible.com/c/help/6).

## Code of conduct

We follow the [Ansible code of conduct](https://docs.ansible.com/projects/ansible/latest/community/code_of_conduct.html).

## Licence

GNU General Public License v3.0 or later. See [COPYING](COPYING).

The files in `plugins/module_utils/` are under the BSD 2-Clause licence, so modules under other licences can use them. See [LICENSES/BSD-2-Clause.txt](LICENSES/BSD-2-Clause.txt).
