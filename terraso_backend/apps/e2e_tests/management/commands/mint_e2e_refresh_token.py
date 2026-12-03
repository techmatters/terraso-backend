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

from datetime import timedelta

from django.conf import settings
from django.core.management.base import BaseCommand, CommandError

from apps.core.admin import create_partner_refresh_token
from apps.core.models import User
from apps.e2e_tests.models import TestUser

DEFAULT_EMAIL = "testuser-mobile-e2e@terraso.org"
TOKEN_TTL = timedelta(days=365)
MOBILE_SECRETS_FILE = "~/secrets/terraso-mobile-client/.env"


class Command(BaseCommand):
    help = (
        "Creates the mobile E2E test user if it doesn't exist, and prints a new 1-year refresh "
        "token for it, as lines to paste into mobile-client's secrets file. Local development only."
    )

    def add_arguments(self, parser):
        parser.add_argument("--email", default=DEFAULT_EMAIL, help="The test user's email")

    def handle(self, *args, **kwargs):
        # Staging and production test users are managed in Django admin, where a person chooses to mint a token; this keeps a stray run from creating accounts there.
        if settings.ENV != "development":
            raise CommandError(f"Refusing to run with ENV={settings.ENV}; local development only.")

        email = kwargs["email"]
        user, created = User.objects.get_or_create(
            email=email, defaults={"first_name": "E2E", "last_name": "Test User"}
        )
        if created:
            user.set_unusable_password()
            user.save()
        elif not user.is_active:
            # The backend refuses to renew tokens for inactive users, so a token would be useless.
            raise CommandError(f"{email} is inactive. Reactivate it in Django admin first.")

        TestUser.objects.get_or_create(user=user)

        token = create_partner_refresh_token(user, TOKEN_TTL)
        self.stdout.write(
            f"{'Created' if created else 'Found'} E2E test user {email}.\n\n"
            f"Paste these lines into {MOBILE_SECRETS_FILE}, replacing any existing "
            "E2E_ENABLED or E2E_REFRESH_TOKEN lines. If E2E_ENABLED is new, restart Metro.\n\n"
            "E2E_ENABLED=true\n"
            f"E2E_REFRESH_TOKEN={token}"
        )
