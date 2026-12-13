# Copyright (c) Oh Dear
# GNU General Public License v3.0+ (see LICENSES/GPL-3.0-or-later.txt or https://www.gnu.org/licenses/gpl-3.0.txt)
# SPDX-License-Identifier: GPL-3.0-or-later

from __future__ import annotations

from ansible_collections.ohdearapp.ohdear.plugins.modules import monitor_info
from ansible_collections.ohdearapp.ohdear.tests.unit.conftest import OTHER_TEAM_ID, TEAM_ID


def ids(result):
    return [m["id"] for m in result["monitors"]]


def test_lists_the_monitors_of_a_team_without_deleted_ones(run, fake):
    fake.team_ids.append(OTHER_TEAM_ID)
    first = fake.add_monitor("https://example.com", TEAM_ID)
    fake.add_monitor("https://example.org", OTHER_TEAM_ID)
    deleted = fake.add_monitor("https://example.net", TEAM_ID)
    fake.monitors[deleted["id"]]["marked_for_deletion_at"] = "2026-12-13 10:00:00"

    result = run(monitor_info, team_id=TEAM_ID)

    assert result["changed"] is False
    assert ids(result) == [first["id"]]
    assert result["monitors"][0]["checks"]["uptime"] is True


def test_without_a_team_lists_every_monitor_the_token_can_access(run, fake):
    fake.team_ids.append(OTHER_TEAM_ID)
    first = fake.add_monitor("https://example.com", TEAM_ID)
    second = fake.add_monitor("https://example.org", OTHER_TEAM_ID)
    fake.add_monitor("https://hidden.example.com", 3)

    result = run(monitor_info)

    assert ids(result) == [first["id"], second["id"]]


def test_filters_on_the_exact_url(run, fake):
    first = fake.add_monitor("https://example.com", TEAM_ID)
    second = fake.add_monitor("https://example.com", TEAM_ID)
    fake.add_monitor("https://example.com/", TEAM_ID)

    result = run(monitor_info, team_id=TEAM_ID, url="https://example.com")

    assert ids(result) == [first["id"], second["id"]]


def test_reads_one_monitor_by_id(run, fake):
    existing = fake.add_monitor("https://example.com", TEAM_ID)

    result = run(monitor_info, id=existing["id"])

    assert ids(result) == [existing["id"]]
    assert result["monitors"][0]["url"] == "https://example.com"


def test_a_deleted_monitor_gives_an_empty_list(run, fake):
    existing = fake.add_monitor("https://example.com", TEAM_ID)
    fake.monitors[existing["id"]]["marked_for_deletion_at"] = "2026-12-13 10:00:00"

    assert run(monitor_info, id=existing["id"])["monitors"] == []


def test_an_id_that_does_not_exist_gives_an_empty_list_when_the_team_is_accessible(run, fake):
    assert run(monitor_info, id=999, team_id=TEAM_ID)["monitors"] == []


def test_an_id_the_token_cannot_access_is_an_error(run, fake):
    hidden = fake.add_monitor("https://example.com", OTHER_TEAM_ID)

    result = run(monitor_info, id=hidden["id"], team_id=OTHER_TEAM_ID)

    assert result["failed"] is True
    assert "cannot access monitors in team %d" % OTHER_TEAM_ID in result["msg"]


def test_a_team_the_user_is_not_in_gives_the_api_error(run, fake):
    result = run(monitor_info, team_id=OTHER_TEAM_ID)

    assert result["failed"] is True
    assert "filter.team_id: The team id(s) do not belong to the current user." in result["msg"]


def test_check_mode_reads_as_normal(run, fake):
    existing = fake.add_monitor("https://example.com", TEAM_ID)

    assert ids(run(monitor_info, check_mode=True, team_id=TEAM_ID)) == [existing["id"]]


def test_an_id_is_found_even_when_the_default_team_is_another_one(run, fake, monkeypatch):
    fake.team_ids.append(OTHER_TEAM_ID)
    other = fake.add_monitor("https://example.com", OTHER_TEAM_ID)
    monkeypatch.setenv("OHDEAR_TEAM_ID", str(TEAM_ID))

    assert ids(run(monitor_info, id=other["id"])) == [other["id"]]
