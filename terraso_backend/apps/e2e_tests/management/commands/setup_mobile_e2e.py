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

from dataclasses import dataclass
from datetime import timedelta

from django.conf import settings
from django.core.management.base import BaseCommand, CommandError
from django.db import transaction

from apps.core.admin import create_partner_refresh_token
from apps.core.models import User
from apps.e2e_tests.models import TestUser
from apps.project_management.models import Site
from apps.soil_id.models import SoilData, SoilMetadata

TOKEN_TTL = timedelta(days=365)
MOBILE_SECRETS_FILE = "~/secrets/terraso-mobile-client/.env"


@dataclass(frozen=True)
class MobileTestUser:
    email: str
    last_name: str
    token_variable: str


# Flows only read this user's data.
SEEDED_USER = MobileTestUser(
    "testuser-mobile-e2e@terraso.org", "Mobile Test User", "E2E_REFRESH_TOKEN"
)
# Flows that create data use this user, and empty it first. Shared by both platforms, so don't run iOS and Android at the same time.
NEW_USER = MobileTestUser(
    "testuser-mobile-e2e-new@terraso.org", "Mobile New User", "E2E_NEW_USER_REFRESH_TOKEN"
)
ALL_USERS = (SEEDED_USER, NEW_USER)

# Enough sites that the sites list has to scroll.
SEEDED_SITE_COUNT = 10
# Clustered about 1 km apart so one map view shows them all.
SEEDED_SITES_ORIGIN = (-1.28, 36.80)
SEEDED_SITES_SPACING = 0.01
SEEDED_SITES_PER_ROW = 5


def seeded_site_name(number: int) -> str:
    return f"E2E seeded site {number:02d}"


class Command(BaseCommand):
    help = (
        "Sets up a local backend for mobile-client's E2E tests: creates the test users, adds the "
        "seeded user's sites, and prints a new 1-year refresh token per user as lines to paste "
        "into mobile-client's secrets file. Safe to re-run. Local development only."
    )

    def handle(self, *args, **kwargs):
        refuse_outside_development()
        with transaction.atomic():
            users = {spec: ensure_test_user(spec) for spec in ALL_USERS}
            created_sites = ensure_seeded_sites(users[SEEDED_USER])
        tokens = {
            spec: create_partner_refresh_token(user, TOKEN_TTL) for spec, user in users.items()
        }
        self.stdout.write(summary(users, created_sites, tokens))


def refuse_outside_development():
    # Staging and production test users are managed in Django admin, where a person chooses to mint a token; this keeps a stray run from creating accounts there.
    if settings.ENV != "development":
        raise CommandError(f"Refusing to run with ENV={settings.ENV}; local development only.")


def ensure_test_user(spec: MobileTestUser) -> User:
    user, created = User.objects.get_or_create(
        email=spec.email, defaults={"first_name": "E2E", "last_name": spec.last_name}
    )
    if created:
        user.set_unusable_password()
        user.save()
    elif not user.is_active:
        # The backend refuses to renew tokens for inactive users, so a token would be useless.
        raise CommandError(f"{spec.email} is inactive. Reactivate it in Django admin first.")
    TestUser.objects.get_or_create(user=user)
    return user


def ensure_seeded_sites(user: User) -> int:
    """Adds whichever seeded sites are missing, e.g. after a test or a person deleted one."""
    existing = set(Site.objects.filter(owner=user).values_list("name", flat=True))
    created = 0
    for number in range(1, SEEDED_SITE_COUNT + 1):
        if seeded_site_name(number) not in existing:
            create_seeded_site(user, number)
            created += 1
    return created


def create_seeded_site(user: User, number: int):
    row, column = divmod(number - 1, SEEDED_SITES_PER_ROW)
    site = Site.objects.create(
        name=seeded_site_name(number),
        latitude=SEEDED_SITES_ORIGIN[0] + row * SEEDED_SITES_SPACING,
        longitude=SEEDED_SITES_ORIGIN[1] + column * SEEDED_SITES_SPACING,
        owner=user,
    )
    # As the app's addSite does, so the sites look like ones a user made.
    SoilData.objects.create(site=site)
    SoilMetadata.objects.create(site=site)
    site.mark_seen_by(user)


def summary(users: dict, created_sites: int, tokens: dict) -> str:
    variables = ", ".join(spec.token_variable for spec in ALL_USERS)
    lines = [f"Test user: {spec.email}" for spec in users]
    lines += [
        f"Added {created_sites} seeded site(s) for {SEEDED_USER.email}.",
        "",
        (
            f"Paste these lines into {MOBILE_SECRETS_FILE}, replacing any existing E2E_ENABLED, "
            f"{variables} lines. If E2E_ENABLED is new, restart Metro."
        ),
        "",
        "E2E_ENABLED=true",
    ]
    lines += [f"{spec.token_variable}={tokens[spec]}" for spec in ALL_USERS]
    return "\n".join(lines)
