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

"""Creates throwaway users for mobile-client's E2E tests, so each test starts from its own empty account instead of sharing test users. See docs/e2e_test_users.md."""

import hmac
from dataclasses import dataclass
from datetime import timedelta
from uuid import uuid4

import structlog
from django.conf import settings
from django.db import transaction
from django.utils import timezone

from apps.auth.services import JWTService, set_default_preferences
from apps.core.admin import create_partner_refresh_token
from apps.core.models import User
from apps.core.models.users import (
    USER_PREFS_KEY_GROUP_NOTIFICATIONS,
    USER_PREFS_KEY_STORY_MAP_NOTIFICATIONS,
    UserDeletionBlockedError,
)
from apps.e2e_tests.models import TestUser

logger = structlog.get_logger(__name__)

# Long enough to inspect a failed test's data afterwards.
USER_LIFETIME = timedelta(hours=24)
# Only has to last until the app first trades it for its own tokens, early in the test.
REFRESH_TOKEN_LIFETIME = timedelta(minutes=30)
# .invalid is reserved and never resolves (RFC 2606), so no email can reach a real inbox.
EMAIL_DOMAIN = "e2e.invalid"
# Keeps each request quick; any left over are deleted by later requests.
MAX_USERS_DELETED_PER_REQUEST = 20


@dataclass(frozen=True)
class ThrowawayUser:
    user: User
    access_token: str
    refresh_token: str


def is_enabled() -> bool:
    # Development only: CI runs the backend as development too, and this keeps a stray secret from opening the endpoint on staging or production.
    return settings.ENV == "development" and bool(settings.E2E_FACTORY_SECRET)


def secret_matches(provided: str) -> bool:
    return hmac.compare_digest(provided.encode(), settings.E2E_FACTORY_SECRET.encode())


def create_throwaway_user(label: str = "") -> ThrowawayUser:
    """Creates a new user and returns tokens for it. Never takes an email, so it can't be used to get tokens for an existing account."""
    with transaction.atomic():
        user = User.objects.create(
            email=f"e2e-{uuid4().hex[:12]}@{EMAIL_DOMAIN}",
            first_name="E2E",
            # Shows which test made the user, when looking at it in Django admin.
            last_name=label[: User._meta.get_field("last_name").max_length],
        )
        user.set_unusable_password()
        user.save()
        set_default_preferences(user)
        turn_off_email_notifications(user)
        TestUser.objects.create(user=user, expires_at=timezone.now() + USER_LIFETIME)

    logger.info("e2e.throwaway_user_created", user_id=str(user.id))
    return ThrowawayUser(
        user=user,
        access_token=JWTService().create_access_token(user),
        # Marked as a service account, which keeps test sign-ins out of PostHog's human active-user counts.
        refresh_token=create_partner_refresh_token(user, REFRESH_TOKEN_LIFETIME),
    )


def turn_off_email_notifications(user: User):
    # Group and story-map notifications are the only emails the backend sends to users.
    user.preferences.filter(
        key__in=[USER_PREFS_KEY_GROUP_NOTIFICATIONS, USER_PREFS_KEY_STORY_MAP_NOTIFICATIONS]
    ).update(value="false")


def delete_expired_users() -> int:
    """Soft-deletes throwaway users past their expiry, with their sites and projects; the harddelete command removes them for good later."""
    # Blocked users aren't skipped, so if 20+ ever pile up, every request retries the same ones and cleanup stalls; unlikely, since mobile tests don't create the web data (currently the only data that blocks deletion), and `make show-deletion-blockers` shows what to remove by hand.
    expired = TestUser.objects.filter(expires_at__lt=timezone.now()).select_related("user")[
        :MAX_USERS_DELETED_PER_REQUEST
    ]
    deleted = 0
    for test_user in expired:
        try:
            test_user.user.delete()
            deleted += 1
        except UserDeletionBlockedError:
            # Only happens if a test made the user a group or landscape member; leave it for a person to look at rather than fail every later request.
            logger.warning("e2e.throwaway_user_delete_blocked", user_id=str(test_user.user_id))
    return deleted
