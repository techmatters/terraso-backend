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

import re
from datetime import timedelta

import graphene
from django.conf import settings
from django.utils import timezone

from apps.graphql.schema.commons import BaseAuthenticatedMutation
from apps.graphql.schema.constants import MutationTypes
from apps.project_management.models.sites import Site
from apps.project_management.permission_rules import Context
from apps.project_management.permission_table import SiteAction, check_site_permission
from apps.soil_id.graphql.types import DepthIntervalInput
from apps.storage.services import soil_image_upload_service

# Short client-chosen label for the image slot (e.g. "main", "secondary"). Kept
# strict so it drops cleanly into the S3 object key without escaping surprises.
NAME_PATTERN = re.compile(r"[A-Za-z0-9_-]{1,32}")


class SoilImageUploadUrlRequest(BaseAuthenticatedMutation):
    """Mint a short-lived presigned S3 PUT URL for a soil image.

    Phase 1 of the site+depth image feature: the client requests a URL here
    (authorized against the site), then PUTs the image bytes directly to S3 —
    they never transit the backend. The returned ``object_key`` encodes site +
    depth, so uploaded images are findable by S3 prefix without any database
    record. Recording the key in the database (to list images later) is a
    tentative follow-up and is intentionally not done here yet.
    """

    # Only used to name the model in not-allowed errors; this mutation does not
    # write a model of its own.
    model_class = Site

    # Nullable: on the error path the base mutation returns only `errors`, so
    # these stay null. Marking them required would make GraphQL null the whole
    # payload on error and surface a top-level non-null violation instead.
    upload_url = graphene.String()
    object_key = graphene.String()

    class Input:
        site_id = graphene.ID(required=True)
        depth_interval = graphene.Field(DepthIntervalInput, required=True)
        content_type = graphene.String(required=True)
        name = graphene.String(required=True)

    @classmethod
    def mutate_and_get_payload(cls, root, info, site_id, depth_interval, content_type, name):
        site = cls.get_or_throw(Site, "id", site_id)

        user = info.context.user
        if not check_site_permission(user, SiteAction.ENTER_DATA, Context(site=site)):
            raise cls.not_allowed(MutationTypes.CREATE)

        extension = settings.SOIL_IMAGE_ACCEPTED_CONTENT_TYPES.get(content_type)
        if extension is None:
            accepted = ", ".join(sorted(settings.SOIL_IMAGE_ACCEPTED_CONTENT_TYPES))
            raise ValueError(f"Unsupported content type '{content_type}'. Accepted: {accepted}")

        if not NAME_PATTERN.fullmatch(name):
            raise ValueError(f"Invalid name '{name}'. Use 1-32 of: letters, digits, '-', '_'.")

        object_key = soil_image_upload_service.build_object_key(
            site_id=site.id,
            depth_start=depth_interval["start"],
            depth_end=depth_interval["end"],
            name=name,
            extension=extension,
        )
        upload_url = soil_image_upload_service.create_presigned_put_url(object_key, content_type)

        return cls(upload_url=upload_url, object_key=object_key)


class SoilImageDownloadUrlRequest(BaseAuthenticatedMutation):
    """Mint a short-lived presigned S3 GET URL for a previously uploaded image.

    Looks up the image at the (site, depth, name) slot and returns a time-limited
    download URL plus its expiry. If no image exists at that slot, both fields are
    null (not an error) so the client can treat it as "no image yet".
    """

    # Only used to name the model in not-allowed errors; this mutation does not
    # write a model of its own.
    model_class = Site

    download_url = graphene.String()
    expires_at = graphene.DateTime()

    class Input:
        site_id = graphene.ID(required=True)
        depth_interval = graphene.Field(DepthIntervalInput, required=True)
        name = graphene.String(required=True)

    @classmethod
    def mutate_and_get_payload(cls, root, info, site_id, depth_interval, name):
        site = cls.get_or_throw(Site, "id", site_id)

        user = info.context.user
        if not check_site_permission(user, SiteAction.ENTER_DATA, Context(site=site)):
            raise cls.not_allowed(MutationTypes.UPDATE)

        if not NAME_PATTERN.fullmatch(name):
            raise ValueError(f"Invalid name '{name}'. Use 1-32 of: letters, digits, '-', '_'.")

        prefix = soil_image_upload_service.slot_prefix(
            site_id=site.id,
            depth_start=depth_interval["start"],
            depth_end=depth_interval["end"],
            name=name,
        )
        object_key = soil_image_upload_service.find_object_key(prefix)
        if object_key is None:
            return cls(download_url=None, expires_at=None)

        download_url = soil_image_upload_service.create_presigned_get_url(object_key)
        expires_at = timezone.now() + timedelta(seconds=settings.SOIL_IMAGE_DOWNLOAD_URL_EXPIRATION)
        return cls(download_url=download_url, expires_at=expires_at)
