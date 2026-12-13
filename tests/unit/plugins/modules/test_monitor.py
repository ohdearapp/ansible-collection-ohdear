# Copyright (c) Oh Dear
# GNU General Public License v3.0+ (see LICENSES/GPL-3.0-or-later.txt or https://www.gnu.org/licenses/gpl-3.0.txt)
# SPDX-License-Identifier: GPL-3.0-or-later

from __future__ import annotations

from ansible_collections.ohdearapp.ohdear.plugins.module_utils import _api
from ansible_collections.ohdearapp.ohdear.plugins.modules import monitor
from ansible_collections.ohdearapp.ohdear.tests.unit.conftest import OTHER_TEAM_ID, TEAM_ID, TOKEN

ALL_OFF = {"uptime": False, "broken_links": False, "certificate_health": False, "mixed_content": False, "dns": False}


def checks_of(fake, monitor_id):
    return dict((c["type"], c["enabled"]) for c in fake.monitor(monitor_id)["checks"])


def test_creating_without_checks_gets_the_default_checks_and_is_idempotent(run, fake):
    first = run(monitor, url="https://example.com", team_id=TEAM_ID)
    second = run(monitor, url="https://example.com", team_id=TEAM_ID)

    assert first["changed"] is True
    assert second["changed"] is False
    assert second["monitor"]["id"] == first["monitor"]["id"]
    checks = checks_of(fake, first["monitor"]["id"])
    assert checks["uptime"] and checks["lighthouse"] and checks["certificate_health"]
    assert checks["cron"] is False


def test_checks_left_out_of_the_option_are_switched_off_and_a_second_run_changes_nothing(run, fake, writes):
    first = run(monitor, url="https://example.com", team_id=TEAM_ID, checks={"uptime": True})
    written = len(writes())
    second = run(monitor, url="https://example.com", team_id=TEAM_ID, checks={"uptime": True})

    assert first["changed"] is True
    assert second["changed"] is False
    assert len(writes()) == written
    checks = checks_of(fake, first["monitor"]["id"])
    assert checks["uptime"] is True
    assert checks["performance"] is True
    assert checks["broken_links"] is False
    assert checks["dns"] is False
    assert checks["lighthouse"] is False


def test_without_checks_an_existing_monitors_checks_are_left_alone(run, fake, writes):
    existing = fake.add_monitor("https://example.com", TEAM_ID, checks=["dns"])

    result = run(monitor, url="https://example.com", team_id=TEAM_ID)

    assert result["changed"] is False
    assert writes() == []
    assert checks_of(fake, existing["id"])["uptime"] is False


def test_toggles_only_the_checks_that_differ_and_never_the_unmanaged_ones(run, fake, writes):
    existing = fake.add_monitor("https://example.com", TEAM_ID, checks=["uptime", "lighthouse", "cron"])
    ids = dict((c["type"], c["id"]) for c in existing["checks"])

    result = run(monitor, url="https://example.com", team_id=TEAM_ID, checks={"uptime": False, "dns": True})

    assert result["changed"] is True
    assert sorted(writes()) == sorted(
        [
            "POST /api/checks/%d/disable" % ids["uptime"],
            "POST /api/checks/%d/enable" % ids["dns"],
        ]
    )
    checks = checks_of(fake, existing["id"])
    assert checks["lighthouse"] is True
    assert checks["cron"] is True
    assert checks["performance"] is False
    assert result["monitor"]["checks"]["dns"] is True


def test_check_mode_reports_a_create_without_creating(run, fake, writes):
    result = run(monitor, check_mode=True, diff=True, url="https://example.com", team_id=TEAM_ID, checks={"dns": True})

    assert result["changed"] is True
    assert writes() == []
    assert fake.monitors == {}
    assert result["monitor"]["id"] is None
    assert result["diff"]["before"] == {}
    assert result["diff"]["after"]["checks"] == dict(ALL_OFF, dns=True)


def test_check_mode_reports_toggles_and_a_url_change_without_making_them(run, fake, writes):
    existing = fake.add_monitor("https://example.com", TEAM_ID, checks=["uptime"])

    result = run(
        monitor,
        check_mode=True,
        diff=True,
        id=existing["id"],
        url="http://example.org",
        checks={"uptime": False, "dns": True},
    )

    assert result["changed"] is True
    assert writes() == []
    assert result["diff"]["before"] == {
        "url": "https://example.com",
        "team_id": TEAM_ID,
        "checks": dict(ALL_OFF, uptime=True),
    }
    assert result["diff"]["after"] == {
        "url": "http://example.org",
        "team_id": TEAM_ID,
        "checks": {"uptime": False, "broken_links": False, "dns": True},
    }


def test_check_mode_reports_no_change_when_nothing_differs(run, fake):
    fake.add_monitor("https://example.com", TEAM_ID, checks=["uptime"])

    result = run(monitor, check_mode=True, url="https://example.com", team_id=TEAM_ID, checks={"uptime": True})

    assert result["changed"] is False


def test_a_url_change_keeps_the_monitor_and_its_report_recipients(run, fake):
    existing = fake.add_monitor("https://example.com", TEAM_ID)
    fake.set_report_recipients(existing["id"], ["ops@example.com"])

    result = run(monitor, id=existing["id"], url="https://www.example.com")
    again = run(monitor, id=existing["id"], url="https://www.example.com")

    assert result["changed"] is True
    assert again["changed"] is False
    assert result["monitor"]["id"] == existing["id"]
    assert fake.monitor(existing["id"])["url"] == "https://www.example.com"
    assert fake.report_recipients(existing["id"]) == ["ops@example.com"]


def test_moving_to_https_turns_off_the_https_checks_the_api_adds_when_checks_are_managed(run, fake):
    existing = fake.add_monitor("http://example.com", TEAM_ID, checks=["uptime"])

    result = run(monitor, id=existing["id"], url="https://example.com", checks={"uptime": True})

    assert result["changed"] is True
    checks = checks_of(fake, existing["id"])
    assert checks["certificate_health"] is False
    assert checks["mixed_content"] is False
    assert run(monitor, id=existing["id"], url="https://example.com", checks={"uptime": True})["changed"] is False


def test_moving_to_http_drops_the_https_only_checks_from_the_result(run, fake):
    existing = fake.add_monitor("https://example.com", TEAM_ID)

    result = run(monitor, diff=True, id=existing["id"], url="http://example.com")

    assert result["changed"] is True
    assert "certificate_health" not in result["diff"]["after"]["checks"]
    assert "certificate_health" not in result["monitor"]["checks"]


def test_https_only_checks_on_an_http_url_fail_before_calling_the_api(run, fake):
    result = run(monitor, url="http://example.com", team_id=TEAM_ID, checks={"mixed_content": True})

    assert result["failed"] is True
    assert "mixed_content check on an https url" in result["msg"]
    assert fake.api_requests() == []


def test_an_ambiguous_url_fails_and_lists_the_ids(run, fake):
    first = fake.add_monitor("https://example.com", TEAM_ID)
    second = fake.add_monitor("https://example.com", TEAM_ID)

    result = run(monitor, url="https://example.com", team_id=TEAM_ID, state="absent")

    assert result["failed"] is True
    assert "%d, %d" % (first["id"], second["id"]) in result["msg"]
    assert "Set id to pick one" in result["msg"]
    assert fake.monitor(first["id"])["marked_for_deletion_at"] is None


def test_an_id_picks_one_of_several_monitors_for_the_same_url(run, fake):
    fake.add_monitor("https://example.com", TEAM_ID)
    second = fake.add_monitor("https://example.com", TEAM_ID)

    result = run(monitor, id=second["id"], url="https://example.com", state="absent")

    assert result["changed"] is True
    assert fake.monitor(second["id"])["marked_for_deletion_at"] is not None


def test_the_url_lookup_skips_other_teams_and_other_monitor_types(run, fake):
    fake.team_ids.append(OTHER_TEAM_ID)
    other_team = fake.add_monitor("https://example.com", OTHER_TEAM_ID)
    ping = fake.add_monitor("https://example.com", TEAM_ID, monitor_type="ping")

    result = run(monitor, url="https://example.com", team_id=TEAM_ID)

    assert result["changed"] is True
    assert result["monitor"]["id"] not in (other_team["id"], ping["id"])


def test_the_url_lookup_reads_every_page_of_the_monitor_list(run, fake, monkeypatch):
    monkeypatch.setattr(_api, "PAGE_SIZE", 2)
    for number in range(4):
        fake.add_monitor("https://site%d.example.com" % number, TEAM_ID)
    last = fake.add_monitor("https://example.com", TEAM_ID)

    result = run(monitor, url="https://example.com", team_id=TEAM_ID)

    assert result["changed"] is False
    assert result["monitor"]["id"] == last["id"]


def test_absent_deletes_and_a_second_run_changes_nothing(run, fake):
    existing = fake.add_monitor("https://example.com", TEAM_ID)

    first = run(monitor, url="https://example.com", team_id=TEAM_ID, state="absent")
    second = run(monitor, url="https://example.com", team_id=TEAM_ID, state="absent")
    by_id = run(monitor, id=existing["id"], state="absent")

    assert first["changed"] is True
    assert second["changed"] is False
    assert by_id["changed"] is False
    assert fake.monitor(existing["id"])["marked_for_deletion_at"] is not None


def test_check_mode_reports_a_delete_without_deleting(run, fake, writes):
    existing = fake.add_monitor("https://example.com", TEAM_ID)

    result = run(monitor, check_mode=True, diff=True, id=existing["id"], state="absent")

    assert result["changed"] is True
    assert result["diff"]["after"] == {}
    assert writes() == []


def test_a_monitor_marked_for_deletion_is_created_again(run, fake):
    existing = fake.add_monitor("https://example.com", TEAM_ID)
    run(monitor, id=existing["id"], state="absent")

    result = run(monitor, url="https://example.com", team_id=TEAM_ID)

    assert result["changed"] is True
    assert result["monitor"]["id"] != existing["id"]


def test_an_id_that_does_not_exist_is_absent_when_the_team_is_accessible(run, fake):
    result = run(monitor, id=999, team_id=TEAM_ID, state="absent")

    assert result["changed"] is False
    assert "GET /api/me" in fake.api_requests()


def test_present_with_an_id_that_does_not_exist_fails_instead_of_creating(run, fake, writes):
    result = run(monitor, id=999, url="https://example.com", team_id=TEAM_ID)

    assert result["failed"] is True
    assert "Monitor 999 does not exist" in result["msg"]
    assert writes() == []


def test_a_404_for_a_monitor_the_token_cannot_access_is_an_error_not_absent(run, fake):
    hidden = fake.add_monitor("https://example.com", OTHER_TEAM_ID)

    result = run(monitor, id=hidden["id"], team_id=OTHER_TEAM_ID, state="absent")

    assert result["failed"] is True
    assert "cannot access monitors in team %d" % OTHER_TEAM_ID in result["msg"]


def test_a_limited_token_only_reaches_its_own_monitors(run, fake):
    own = fake.add_monitor("https://example.com", TEAM_ID)
    fake.full_access = False
    fake.token_monitor_ids = [own["id"]]
    hidden = fake.add_monitor("https://example.org", TEAM_ID)

    result = run(monitor, id=hidden["id"], team_id=TEAM_ID, state="absent")

    assert result["failed"] is True
    assert "only has access to some monitors in team %d" % TEAM_ID in result["msg"]


def test_a_404_without_a_team_cannot_be_explained_and_fails(run):
    result = run(monitor, id=999, state="absent")

    assert result["failed"] is True
    assert "Set team_id" in result["msg"]


def test_a_404_from_a_proxy_is_an_error_not_a_deleted_monitor(run, fake):
    fake.fail_next(404, body="<html>Not Found</html>", content_type="text/html")

    result = run(monitor, id=1, team_id=TEAM_ID, state="absent")

    assert result["failed"] is True
    assert "not the API's JSON" in result["msg"]
    assert "GET /api/me" not in fake.api_requests()


def test_an_id_in_another_team_fails_instead_of_moving_the_monitor(run, fake, writes):
    fake.team_ids.append(OTHER_TEAM_ID)
    existing = fake.add_monitor("https://example.com", OTHER_TEAM_ID)

    result = run(monitor, id=existing["id"], url="https://example.com", team_id=TEAM_ID)

    assert result["failed"] is True
    assert "cannot move a monitor" in result["msg"]
    assert writes() == []


def test_a_missing_token_fails_before_calling_the_api(run, fake):
    result = run(monitor, connection=False, api_url=fake.url, url="https://example.com", team_id=TEAM_ID)

    assert result["failed"] is True
    assert "Missing Oh Dear API token" in result["msg"]
    assert fake.api_requests() == []


def test_a_missing_team_fails_before_calling_the_api(run, fake):
    result = run(monitor, url="https://example.com")

    assert result["failed"] is True
    assert "Missing team_id" in result["msg"]
    assert fake.api_requests() == []


def test_team_id_zero_is_an_error(run):
    result = run(monitor, url="https://example.com", team_id=0)

    assert result["failed"] is True
    assert "team_id must be 1 or more" in result["msg"]


def test_a_url_with_whitespace_is_an_error(run):
    result = run(monitor, url="https://example.com\n", team_id=TEAM_ID)

    assert result["failed"] is True
    assert "must be an http:// or https:// URL" in result["msg"]


def test_the_connection_options_fall_back_to_the_environment(run, fake, monkeypatch):
    monkeypatch.setenv("OHDEAR_TOKEN", TOKEN)
    monkeypatch.setenv("OHDEAR_API_URL", fake.url)
    monkeypatch.setenv("OHDEAR_TEAM_ID", str(TEAM_ID))

    result = run(monitor, connection=False, url="https://example.com")

    assert result["changed"] is True
    assert result["monitor"]["team_id"] == TEAM_ID


def test_a_rejected_token_gives_a_readable_error_without_the_token(run, fake):
    result = run(
        monitor,
        connection=False,
        api_token="wrong-" + TOKEN,
        api_url=fake.url,
        url="https://example.com",
        team_id=TEAM_ID,
    )

    assert result["failed"] is True
    assert result["status"] == 401
    assert "Unauthenticated." in result["msg"]
    assert "OHDEAR_TOKEN" in result["msg"]
    shown = dict((key, value) for key, value in result.items() if not key.startswith("_ansible"))
    assert TOKEN not in str(shown)


def test_validation_errors_from_the_api_are_shown_per_field(run, fake):
    for _dummy in range(10):
        fake.add_monitor("https://example.com", TEAM_ID)
    first = fake.add_monitor("https://example.org", TEAM_ID)

    result = run(monitor, id=first["id"], url="https://example.com")

    assert result["failed"] is True
    assert result["status"] == 422
    assert "url: You've already added this monitor a couple of times." in result["msg"]


def test_a_token_with_a_trailing_newline_is_trimmed(run, fake):
    result = run(monitor, api_token=TOKEN + "\n", url="https://example.com", team_id=TEAM_ID)

    assert result["changed"] is True


def test_a_token_with_a_control_character_fails_without_showing_it(run, fake):
    result = run(monitor, api_token=TOKEN + "\rX", url="https://example.com", team_id=TEAM_ID)

    assert result["failed"] is True
    assert "control character" in result["msg"]
    assert TOKEN not in result["msg"]
    assert fake.api_requests() == []


def test_an_empty_team_id_environment_variable_counts_as_not_set(run, fake, monkeypatch):
    monkeypatch.setenv("OHDEAR_TEAM_ID", "")

    result = run(monitor, url="https://example.com")

    assert result["failed"] is True
    assert "Missing team_id" in result["msg"]


def test_an_id_of_a_monitor_that_is_not_http_fails_without_changing_it(run, fake, writes):
    ping = fake.add_monitor("https://example.com", TEAM_ID, monitor_type="ping")

    updated = run(monitor, id=ping["id"], url="https://example.org", checks={"uptime": True})
    deleted = run(monitor, id=ping["id"], state="absent")

    assert updated["failed"] is True
    assert deleted["failed"] is True
    assert "is a ping monitor" in deleted["msg"]
    assert writes() == []


def test_a_failure_after_a_write_still_reports_the_change(run, fake, monkeypatch):
    existing = fake.add_monitor("https://example.com", TEAM_ID, checks=["uptime"])

    def refuse(client, check_id, enabled):
        raise _api.OhDearError("Refused.", status=422)

    monkeypatch.setattr(_api.OhDearClient, "set_check_enabled", refuse)

    result = run(monitor, id=existing["id"], url="https://example.org", checks={"dns": True})

    assert result["failed"] is True
    assert result["changed"] is True
    assert fake.monitor(existing["id"])["url"] == "https://example.org"


def test_check_mode_predicts_that_performance_follows_uptime(run, fake):
    fake.add_monitor("https://example.com", TEAM_ID, checks=["uptime"])

    predicted = run(monitor, check_mode=True, url="https://example.com", team_id=TEAM_ID, checks={"dns": True})
    applied = run(monitor, url="https://example.com", team_id=TEAM_ID, checks={"dns": True})

    assert predicted["monitor"]["checks"] == applied["monitor"]["checks"]
    assert applied["monitor"]["checks"]["performance"] is False


def test_check_mode_predicts_the_same_create_diff_as_a_real_run(run, fake):
    args = dict(url="http://example.com", team_id=TEAM_ID, checks={"uptime": True})

    predicted = run(monitor, check_mode=True, diff=True, **args)
    applied = run(monitor, diff=True, **args)

    assert predicted["diff"]["after"] == applied["diff"]["after"]


def test_a_limited_token_cannot_look_a_monitor_up_by_url(run, fake, writes):
    own = fake.add_monitor("https://example.com", TEAM_ID)
    fake.add_monitor("https://example.org", TEAM_ID)
    fake.full_access = False
    fake.token_monitor_ids = [own["id"]]

    result = run(monitor, url="https://example.org", team_id=TEAM_ID, state="absent")

    assert result["failed"] is True
    assert "Set id" in result["msg"]
    assert writes() == []
