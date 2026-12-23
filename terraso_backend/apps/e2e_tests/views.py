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

import json

from django.http import Http404, JsonResponse
from django.views import View

from apps.e2e_tests import user_factory

SECRET_HEADER = "X-E2E-Secret"


class InvalidBody(Exception):
    pass


def parse_label(body: bytes) -> str:
    try:
        data = json.loads(body or "{}")
    except json.JSONDecodeError:
        raise InvalidBody("The body must be JSON")
    label = data.get("label", "") if isinstance(data, dict) else None
    if not isinstance(label, str):
        raise InvalidBody("label must be a string")
    return label


class ThrowawayUserView(View):
    def post(self, request, *args, **kwargs):
        # The route is only registered when enabled; checking again guards against the URL config and settings disagreeing.
        if not user_factory.is_enabled():
            raise Http404()
        if not user_factory.secret_matches(request.headers.get(SECRET_HEADER, "")):
            return JsonResponse({"error": f"Missing or wrong {SECRET_HEADER} header"}, status=403)

        try:
            label = parse_label(request.body)
        except InvalidBody:
            return JsonResponse({"error": "Invalid request body"}, status=400)

        user_factory.delete_expired_users()
        created = user_factory.create_throwaway_user(label=label)
        return JsonResponse(
            {
                "id": str(created.user.id),
                "email": created.user.email,
                "access_token": created.access_token,
                "refresh_token": created.refresh_token,
            },
            status=201,
        )
