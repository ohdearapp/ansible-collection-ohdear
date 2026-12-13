# Copyright (c) Oh Dear
# GNU General Public License v3.0+ (see LICENSES/GPL-3.0-or-later.txt or https://www.gnu.org/licenses/gpl-3.0.txt)
# SPDX-License-Identifier: GPL-3.0-or-later

from __future__ import annotations

import json

import pytest
from ansible.module_utils.testing import patch_module_args

from ansible_collections.ohdearapp.ohdear.tests.integration.targets.setup_fake_ohdear.fake_ohdear import FakeOhDear

TOKEN = "unit-test-token-4f1c9a"
TEAM_ID = 1
OTHER_TEAM_ID = 2


@pytest.fixture(autouse=True)
def no_ohdear_environment(monkeypatch):
    for name in ("OHDEAR_TOKEN", "OHDEAR_API_URL", "OHDEAR_TEAM_ID"):
        monkeypatch.delenv(name, raising=False)


@pytest.fixture
def fake():
    server = FakeOhDear(token=TOKEN, team_ids=[TEAM_ID]).start()
    yield server
    server.stop()
    assert server.unexpected == [], "the module called endpoints the fake does not know"


@pytest.fixture
def run(fake, capsys):
    """Runs a module's main() against the fake and returns its JSON result.

    Connection options default to the fake. Pass check_mode or diff to run the
    module the way --check and --diff do.
    """

    def runner(module, check_mode=False, diff=False, connection=True, **args):
        if connection:
            args.setdefault("api_token", TOKEN)
            args.setdefault("api_url", fake.url)
        args["_ansible_check_mode"] = check_mode
        args["_ansible_diff"] = diff
        with patch_module_args(args):
            with pytest.raises(SystemExit):
                module.main()
        result = json.loads(capsys.readouterr().out)
        return result

    return runner


@pytest.fixture
def writes(fake):
    """Returns a function that lists the API requests that changed something."""

    def requests():
        return [request for request in fake.api_requests() if not request.startswith("GET ")]

    return requests
