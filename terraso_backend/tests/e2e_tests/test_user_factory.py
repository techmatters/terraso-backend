# Copyright © 2026 Technology Matters
#
# This program is free software: you can redistribute it and/or modify
# it under the terms of the GNU Affero General Public License as published
# by the Free Software Foundation, either version 3 of the License, or
# (at your option) any later version.
#
# This program is distributed in the hope that it will be useful,
# but WITHOUT ANY WARRANTY; without even the implied warranty of
# MERCHANTABILITY or FITNESS FOR A PARTICULAR PURPOSE. See the
# GNU Affero General Public License for more details.
#
# You should have received a copy of the GNU Affero General Public License
# along with this program. If not, see https://www.gnu.org/licenses/.

import importlib
from datetime import timedelta

import pytest
from django.conf import settings
from django.test import override_settings
from django.urls import clear_url_caches
from django.utils import timezone
from mixer.backend.django import mixer

from apps.auth.services import JWTService
from apps.core.models import User
from apps.e2e_tests import user_factory
from apps.e2e_tests.models import TestUser as E2ETestUser  # alias: pytest collects Test* names
from apps.project_management.models import Site
from apps.shared_data.models import DataEntry

pytestmark = pytest.mark.django_db

URL = "/e2e/users"
SECRET = "test-secret"


def _reload_urls():
    # config.urls decides at import time whether to include the route, so it has to be re-imported after changing settings.
    importlib.reload(importlib.import_module(settings.ROOT_URLCONF))
    clear_url_caches()


@pytest.fixture
def urls_with():
    """Returns a function that reloads the URL config under the given settings; restores it afterwards."""
    overrides = []

    def apply(**settings_overrides):
        override = override_settings(**settings_overrides)
        override.enable()
        overrides.append(override)
        _reload_urls()

    yield apply
    for override in reversed(overrides):
        override.disable()
    _reload_urls()


@pytest.fixture
def factory_enabled(urls_with):
    urls_with(ENV="development", E2E_FACTORY_SECRET=SECRET)


def _create(client, body=None, secret=SECRET):
    headers = {"HTTP_X_E2E_SECRET": secret} if secret is not None else {}
    return client.post(URL, body or {}, content_type="application/json", **headers)


@pytest.mark.parametrize(
    "env, secret",
    [("production", SECRET), ("staging", SECRET), ("development", "")],
)
def test_route_does_not_exist_unless_development_with_secret(client, urls_with, env, secret):
    urls_with(ENV=env, E2E_FACTORY_SECRET=secret)

    response = _create(client, secret=secret)

    assert response.status_code == 404
    assert not User.objects.filter(test_user__isnull=False).exists()


@pytest.mark.parametrize("secret", [None, "", "wrong-secret"])
def test_rejects_missing_or_wrong_secret(client, factory_enabled, secret):
    response = _create(client, secret=secret)

    assert response.status_code == 403
    assert not User.objects.filter(test_user__isnull=False).exists()


def test_only_accepts_post(client, factory_enabled):
    response = client.get(URL, HTTP_X_E2E_SECRET=SECRET)

    assert response.status_code == 405


@pytest.mark.parametrize("body", ["not json", '["a list"]', '{"label": 5}'])
def test_rejects_bad_body(client, factory_enabled, body):
    response = _create(client, body)

    assert response.status_code == 400


def test_creates_a_new_user_like_a_real_signup(client, factory_enabled):
    response = _create(client, {"label": "create-site-from-map"})

    assert response.status_code == 201
    data = response.json()
    user = User.objects.get(id=data["id"])
    assert data["email"] == user.email
    assert user.email.endswith("@e2e.invalid")
    assert user.first_name == "E2E"
    assert user.last_name == "create-site-from-map"
    assert not user.has_usable_password()
    assert user.language() == settings.DEFAULT_LANGUAGE_CODE
    assert not user.group_notifications_enabled()
    assert not user.story_map_notifications_enabled()
    expires_at = E2ETestUser.objects.get(user=user).expires_at
    assert abs(expires_at - (timezone.now() + user_factory.USER_LIFETIME)) < timedelta(minutes=1)


def test_cuts_a_long_label_to_fit_the_last_name(client, factory_enabled):
    max_length = User._meta.get_field("last_name").max_length
    label = "x" * (max_length + 10)

    data = _create(client, {"label": label}).json()

    assert User.objects.get(id=data["id"]).last_name == label[:max_length]


def test_each_request_makes_a_different_user(client, factory_enabled):
    emails = {_create(client).json()["email"] for _ in range(3)}

    assert len(emails) == 3


def test_ignores_an_email_in_the_request(client, factory_enabled):
    """The most important rule: callers can't choose the account, so can't get tokens for a real user."""
    existing = mixer.blend(User, email="someone@example.com")

    data = _create(client, {"email": existing.email, "id": str(existing.id)}).json()

    assert data["email"] != existing.email
    assert data["id"] != str(existing.id)
    assert JWTService().verify_refresh_token(data["refresh_token"])["sub"] == data["id"]


def test_returned_tokens_work(client, factory_enabled):
    data = _create(client).json()

    access = JWTService().verify_access_token(data["access_token"])
    assert access["sub"] == data["id"]
    refresh = JWTService().verify_refresh_token(data["refresh_token"])
    assert refresh["service_account"] is True
    assert refresh["exp"] - refresh["iat"] == user_factory.REFRESH_TOKEN_LIFETIME.total_seconds()

    # As the app does when it signs in with the token.
    exchanged = client.post(
        "/auth/tokens", {"refresh_token": data["refresh_token"]}, content_type="application/json"
    )
    assert exchanged.status_code == 200
    assert JWTService().verify_access_token(exchanged.json()["access_token"])["sub"] == data["id"]


def _test_user(expires_in: timedelta | None) -> User:
    user = mixer.blend(User)
    expires_at = timezone.now() + expires_in if expires_in is not None else None
    mixer.blend(E2ETestUser, user=user, expires_at=expires_at)
    return user


def test_deletes_expired_throwaway_users_and_their_sites(client, factory_enabled):
    expired = _test_user(timedelta(hours=-1))
    site = mixer.blend(Site, owner=expired, project=None)

    _create(client)

    assert not User.objects.filter(id=expired.id).exists()
    assert not Site.objects.filter(id=site.id).exists()
    # Soft-deleted, so the harddelete command removes it later.
    assert User.objects.all_with_deleted().filter(id=expired.id).exists()


def test_keeps_unexpired_and_long_lived_test_users(client, factory_enabled):
    unexpired = _test_user(timedelta(hours=1))
    long_lived = _test_user(expires_in=None)
    regular = mixer.blend(User)

    _create(client)

    assert User.objects.filter(id__in=[unexpired.id, long_lived.id, regular.id]).count() == 3


def test_deleting_twice_does_not_fail(client, factory_enabled):
    _test_user(timedelta(hours=-1))

    assert user_factory.delete_expired_users() == 1
    assert user_factory.delete_expired_users() == 0


def test_deletes_at_most_the_cap_per_request():
    for _ in range(user_factory.MAX_USERS_DELETED_PER_REQUEST + 1):
        _test_user(timedelta(hours=-1))

    assert user_factory.delete_expired_users() == user_factory.MAX_USERS_DELETED_PER_REQUEST
    assert user_factory.delete_expired_users() == 1


def test_a_blocked_delete_does_not_fail_the_request(client, factory_enabled):
    blocked = _test_user(timedelta(hours=-1))
    mixer.blend(DataEntry, created_by=blocked)

    response = _create(client)

    assert response.status_code == 201
    assert User.objects.filter(id=blocked.id).exists()
