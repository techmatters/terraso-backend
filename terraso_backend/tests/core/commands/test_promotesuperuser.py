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

from apps.core.models import User

pytestmark = pytest.mark.django_db


def _run_command(email):
    out = StringIO()
    call_command("promotesuperuser", "--email", email, stdout=out)
    return out.getvalue()


def test_promotes_user_to_superuser():
    user = mixer.blend(User, email="promote@example.com", is_staff=False, is_superuser=False)

    output = _run_command(user.email)

    user.refresh_from_db()
    assert user.is_staff is True
    assert user.is_superuser is True
    assert "Promoted promote@example.com to superuser" in output


def test_promoting_already_superuser_is_idempotent():
    user = mixer.blend(User, is_staff=True, is_superuser=True)

    _run_command(user.email)

    user.refresh_from_db()
    assert user.is_staff is True
    assert user.is_superuser is True


def test_errors_on_unknown_email():
    with pytest.raises(CommandError, match="No user found with email 'nobody@example.com'"):
        _run_command("nobody@example.com")


def test_does_not_promote_soft_deleted_user():
    user = mixer.blend(User, email="deleted@example.com")
    user.delete()

    with pytest.raises(CommandError, match="No user found with email 'deleted@example.com'"):
        _run_command(user.email)

    user = User.all_objects.get(pk=user.pk)
    assert user.is_superuser is False
    assert user.is_staff is False
