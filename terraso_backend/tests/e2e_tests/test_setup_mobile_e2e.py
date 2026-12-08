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
from apps.e2e_tests.management.commands.setup_mobile_e2e import (
    ALL_USERS,
    NEW_USER,
    SEEDED_SITE_COUNT,
    SEEDED_USER,
    seeded_site_name,
)
from apps.e2e_tests.models import TestUser as E2ETestUser  # alias: pytest collects Test* names
from apps.project_management.models import Site
from apps.soil_id.models import SoilData

pytestmark = pytest.mark.django_db


def _setup():
    """Runs the command and returns the printed tokens, by variable name."""
    out = StringIO()
    call_command("setup_mobile_e2e", stdout=out)
    output = out.getvalue()
    assert "E2E_ENABLED=true\n" in output
    return {
        spec.token_variable: output.split(f"\n{spec.token_variable}=", 1)[1].split("\n", 1)[0]
        for spec in ALL_USERS
    }


@pytest.fixture(autouse=True)
def development_env(settings):
    settings.ENV = "development"


def test_creates_test_users_and_prints_a_token_for_each():
    tokens = _setup()

    for spec in ALL_USERS:
        user = User.objects.get(email=spec.email)
        assert not user.has_usable_password()
        assert E2ETestUser.objects.filter(user=user).exists()
        payload = JWTService().verify_refresh_token(tokens[spec.token_variable])
        assert payload["sub"] == str(user.id)


def test_seeds_sites_for_the_seeded_user_only():
    _setup()

    seeded_sites = Site.objects.filter(owner__email=SEEDED_USER.email)
    assert seeded_sites.count() == SEEDED_SITE_COUNT
    assert SoilData.objects.filter(site__in=seeded_sites).count() == SEEDED_SITE_COUNT
    assert not Site.objects.filter(owner__email=NEW_USER.email).exists()


def test_rerun_reuses_users_restores_missing_sites_and_mints_new_tokens():
    first = _setup()
    Site.objects.get(name=seeded_site_name(3)).delete()
    second = _setup()

    for spec in ALL_USERS:
        assert first[spec.token_variable] != second[spec.token_variable]
        assert User.objects.filter(email=spec.email).count() == 1
        assert E2ETestUser.objects.filter(user__email=spec.email).count() == 1
    assert Site.objects.filter(owner__email=SEEDED_USER.email).count() == SEEDED_SITE_COUNT


def test_refuses_inactive_user():
    mixer.blend(User, email=NEW_USER.email, is_active=False)

    with pytest.raises(CommandError, match="inactive"):
        _setup()
    # All or nothing: the other users aren't left half set up.
    assert not User.objects.filter(email=SEEDED_USER.email).exists()


def test_refuses_outside_development(settings):
    settings.ENV = "staging"

    with pytest.raises(CommandError, match="local development only"):
        _setup()
    assert not User.objects.filter(email__in=[spec.email for spec in ALL_USERS]).exists()
