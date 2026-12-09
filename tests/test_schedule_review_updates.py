"""Regression tests for export ranges, spacing advice and calendar room lanes."""
from datetime import datetime, time
from unittest.mock import patch

import pytest
from django.urls import reverse

from infra import models

pytestmark = pytest.mark.django_db


@pytest.mark.parametrize("start,options,days", [
    ("2026-01-31", {"period": "1month"}, 28),
    ("2028-01-31", {"period": "1month"}, 29),
    ("2026-10-31", {"period": "3months"}, 92),
    ("2026-10-26", {"period": "2weeks"}, 14),
    ("2026-10-26", {"period": "custom", "end": "2027-01-31"}, 98),
    ("2026-10-26", {"days": "45"}, 45),
])
def test_export_longer_ranges(staff_client, room, start, options, days):
    # Inspect the generated date rows through the existing writer.
    with patch("infra.exports._write_sheet") as writer:
        response = staff_client.get(reverse("export_schedule"), {"start": start, **options})
        assert response.status_code == 200
        rows = list(writer.call_args.args[4])
        assert len(rows) == days
        assert (rows[-1][0] - rows[0][0]).days == days - 1


@pytest.mark.parametrize("options", [
    {"period": "custom", "end": "2026-10-25"},
    {"period": "custom"}, {"period": "unknown"}, {"days": "-1"},
])
def test_export_invalid_ranges(staff_client, options):
    response = staff_client.get(reverse("export_schedule"), {"start": "2026-10-26", **options})
    assert response.status_code == 400


def test_calendar_includes_treatment_type(viewer_client, appointment):
    response = viewer_client.get(reverse("calendar_events"), {
        "start": "2026-10-26T00:00:00+01:00", "end": "2026-10-27T00:00:00+01:00",
    })
    event, = response.json()
    assert "V1" in event["title"]
    assert event["extendedProps"]["treatment_type"] == "V1"


def test_availability_identifies_rooms_with_different_hours(viewer_client, room):
    other = models.TreatmentSpace.objects.create(name="Afternoon room")
    models.SpaceSchedule.objects.create(space=other, weekday=0, open_time=time(10), close_time=time(16))
    response = viewer_client.get(reverse("calendar_availability"), {
        "start": "2026-10-26T00:00:00+01:00", "end": "2026-10-27T00:00:00+01:00",
    })
    events = {item["extendedProps"]["space_id"]: item for item in response.json()}
    assert len(events) == 2
    assert datetime.fromisoformat(events[room.pk]["start"]).hour == 8
    assert datetime.fromisoformat(events[other.pk]["start"]).hour == 10
    assert events[room.pk]["extendedProps"]["room_lane"] != events[other.pk]["extendedProps"]["room_lane"]
    assert all(event["extendedProps"]["room_count"] == 2 for event in events.values())
    assert events[other.pk]["title"] == "Afternoon room"


@pytest.mark.parametrize("with_minimum", [True, False])
def test_changed_date_refreshes_both_neighbours_without_enforcing_spacing(staff_client, room, patient, with_minimum):
    def window(day):
        return {
            "space_id": room.pk,
            "start": f"2026-10-{day:02d}T08:00:00+01:00",
            "end": f"2026-10-{day:02d}T12:30:00+01:00",
        }
    windows = [window(26), window(28), window(30)]
    pending = {
        "patient_id": patient.pk, "treatment_type": 1,
        "windows": windows, "original_windows": windows.copy(), "flagged": [False]*3,
    }
    if with_minimum:
        pending["min_interval_days"] = 56
    session = staff_client.session
    session["pending_course"] = pending
    session.save()
    review = staff_client.get(reverse("review_course"))
    assert b"Gap to next treatment" in review.content
    response = staff_client.post(reverse("select_window", kwargs={"appointment_index": 1}), window(26))
    assert response.status_code == 200
    rows = response.context["appointments"]
    assert rows[0]["next_gap"] == rows[1]["previous_gap"] == 0
    assert rows[1]["next_gap"] == rows[2]["previous_gap"] == 4
    assert b'id="proposed-appointments"' in response.content
    assert b"0 days" in response.content and b"4 days" in response.content
    assert staff_client.session["pending_course"]["windows"][1] == window(26)
    # Reversed treatment dates remain a deliberate manual choice too.
    response = staff_client.post(reverse("select_window", kwargs={"appointment_index": 1}), window(25))
    assert response.context["appointments"][0]["next_gap"] == -1


def test_course_picker_targets_the_full_list(staff_client, room, patient):
    window = {"space_id": room.pk, "start": "2026-10-26T08:00:00+01:00", "end": "2026-10-26T12:30:00+01:00"}
    session = staff_client.session
    session["pending_course"] = {
        "patient_id": patient.pk, "treatment_type": 1, "windows": [window],
        "original_windows": [window], "flagged": [False],
    }
    session.save()
    response = staff_client.get(reverse("appointment_alternatives", kwargs={"appointment_index": 0}))
    assert response.status_code == 200
    assert response.context["select_target"] == "#proposed-appointments"
