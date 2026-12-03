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

from io import StringIO

import pytest
from django.core.management import CommandError, call_command
from mixer.backend.django import mixer

from apps.auth.services import JWTService
from apps.core.models import User
from apps.e2e_tests.management.commands.mint_e2e_refresh_token import DEFAULT_EMAIL
from apps.e2e_tests.models import TestUser as E2ETestUser  # alias: pytest collects Test* names

pytestmark = pytest.mark.django_db


def _mint(**kwargs):
    out = StringIO()
    call_command("mint_e2e_refresh_token", stdout=out, **kwargs)
    output = out.getvalue()
    assert "E2E_ENABLED=true\n" in output
    return output.split("E2E_REFRESH_TOKEN=", 1)[1].strip()


@pytest.fixture(autouse=True)
def development_env(settings):
    settings.ENV = "development"


def test_creates_test_user_and_prints_lines_with_a_refresh_token():
    token = _mint()

    user = User.objects.get(email=DEFAULT_EMAIL)
    assert not user.has_usable_password()
    assert E2ETestUser.objects.filter(user=user).exists()
    payload = JWTService().verify_refresh_token(token)
    assert payload["sub"] == str(user.id)


def test_reuses_existing_user_and_mints_a_new_token():
    first = _mint()
    second = _mint()

    assert first != second
    assert User.objects.filter(email=DEFAULT_EMAIL).count() == 1
    assert E2ETestUser.objects.filter(user__email=DEFAULT_EMAIL).count() == 1


def test_refuses_inactive_user():
    mixer.blend(User, email=DEFAULT_EMAIL, is_active=False)

    with pytest.raises(CommandError, match="inactive"):
        _mint()


def test_refuses_outside_development(settings):
    settings.ENV = "staging"

    with pytest.raises(CommandError, match="local development only"):
        _mint()
    assert not User.objects.filter(email=DEFAULT_EMAIL).exists()
