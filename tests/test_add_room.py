"""Rooms can be added from schedule management with booking permission."""
import pytest
from django.contrib.auth.models import Permission
from django.contrib.contenttypes.models import ContentType
from django.test import Client
from django.urls import reverse

from infra import models

pytestmark = pytest.mark.django_db


@pytest.fixture
def room_manager(client, django_user_model):
    content_type = ContentType.objects.get_for_model(models.TreatmentAppointment)
    permission, _ = Permission.objects.get_or_create(
        content_type=content_type, codename="can_book_appointments",
        defaults={"name": "Can book appointments"},
    )
    user = django_user_model.objects.create_user("room_manager", password="test-password")
    user.user_permissions.add(permission)
    client.force_login(user)
    return client


def test_add_room_is_available_before_first_room(room_manager):
    response = room_manager.get(reverse("schedule_management"))
    assert response.status_code == 200
    assert reverse("add_room") in response.content.decode()
    assert room_manager.get(reverse("add_room")).status_code == 200


@pytest.mark.parametrize("location", ["", "Floor 2"])
def test_room_creation_selects_room_for_setting_hours(room_manager, location):
    response = room_manager.post(reverse("add_room"), {"name": "  Room A  ", "location": location})
    room = models.TreatmentSpace.objects.get()
    assert room.name == "Room A" and room.location == location
    assert response.url == f"{reverse('schedule_management')}?space_id={room.pk}"
    page = room_manager.get(response.url)
    assert page.status_code == 200 and page.context["selected_space_id"] == room.pk
    assert len(page.context["weekday_rows"]) == 7
    assert not models.SpaceSchedule.objects.filter(space=room).exists()


@pytest.mark.parametrize("payload", [
    {}, {"name": "   "}, {"name": "x"*51},
    {"name": "Room", "location": "x"*101},
])
def test_invalid_room_input_shows_errors_without_saving(room_manager, payload):
    response = room_manager.post(reverse("add_room"), payload)
    assert response.status_code == 400
    assert response.context["form"].errors
    assert not models.TreatmentSpace.objects.exists()


def test_add_room_requires_booking_permission(viewer_client):
    url = reverse("add_room")
    assert Client().get(url).status_code == 302
    assert viewer_client.get(url).status_code == 403
    assert viewer_client.post(url, {"name": "Room"}).status_code == 403
    assert not models.TreatmentSpace.objects.exists()


def test_add_room_post_requires_csrf(room_manager):
    client = Client(enforce_csrf_checks=True)
    client.cookies = room_manager.cookies.copy()
    url = reverse("add_room")
    assert b"csrfmiddlewaretoken" in client.get(url).content
    assert client.post(url, {"name": "Room"}).status_code == 403
    assert not models.TreatmentSpace.objects.exists()
