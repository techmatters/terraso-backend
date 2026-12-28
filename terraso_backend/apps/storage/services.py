# Copyright © 2021-2023 Technology Matters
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

import pathlib
import urllib.request
import uuid

from django.conf import settings
from django.core.files.base import ContentFile

from .s3 import ProfileImageStorage, SoilImageStorage


class UploadService:
    @property
    def storage(self):
        raise NotImplementedError()

    @property
    def base_url(self):
        raise NotImplementedError()

    def _content_file_from_url(self, url):
        content, content_type = self._download_from_url(url)
        uploaded = ContentFile(content)
        # The storage key has no extension, so django-storages can't guess the
        # MIME type and would fall back to application/octet-stream. Carry the
        # source's Content-Type through so the object is served as a real image
        # (octet-stream + nosniff makes clients download rather than render it).
        if content_type:
            uploaded.content_type = content_type
        return uploaded

    def upload_url(self, user_id, url):
        return self.upload_file(user_id, self._content_file_from_url(url))

    def upload_url_get_path(self, user_id, url):
        return self.upload_file_get_path(user_id, self._content_file_from_url(url))

    def upload_file(self, user_id, file, file_name=None):
        if not file_name:
            file_name = uuid.uuid4().hex

        path = self.get_path_on_storage(user_id, file_name)

        if self.storage.exists(path):
            path = self._uniquify(path)

        self.storage.save(path, file)
        return self.get_uploaded_file_url(path)

    def upload_file_get_path(self, user_id, file, file_name=None):
        if not file_name:
            file_name = uuid.uuid4().hex

        path = self.get_path_on_storage(user_id, file_name)

        if self.storage.exists(path):
            path = self._uniquify(path)

        self.storage.save(path, file)
        return path

    def delete_file(self, path):
        self.storage.delete(path)

    def get_path_on_storage(self, user_id, file_name):
        return f"{user_id}/{file_name}"

    def get_uploaded_file_url(self, path):
        # We want to replace space chars by the encoded %20 value. It's
        # necessary for the result URL be a valid URL to be persisted on
        # URLField, for example. Special characters are ok to be kept.
        clean_filename = path.split("/")[-1].replace(" ", "%20")
        object_name_prefix = "/".join(path.split("/")[:-1])

        return f"{self.base_url}/{object_name_prefix}/{clean_filename}"

    def _download_from_url(self, url):
        with urllib.request.urlopen(url) as response:
            return response.read(), response.headers.get_content_type()

    def _uniquify(self, path):
        path_object = pathlib.Path(path)
        directory = path_object.parent
        file_name = path_object.stem
        file_extension = path_object.suffix

        counter = 1

        given_path = directory.joinpath(f"{file_name}_{counter}{file_extension}")
        while self.storage.exists(str(given_path)):
            counter += 1
            given_path = directory.joinpath(f"{file_name}_{counter}{file_extension}")

        return str(given_path)

    def get_signed_url(self, path):
        signed_url = self.storage.url(path)
        return signed_url

    def get_file(self, path, mode="rb"):
        return self.storage.open(path, mode)


class ProfileImageService(UploadService):
    storage = ProfileImageStorage()
    base_url = settings.PROFILE_IMAGES_BASE_URL

    def get_path_on_storage(self, user_id, file_name):
        return f"{user_id}/profile-image"


profile_image_upload_service = ProfileImageService()


class SoilImageService(UploadService):
    """Presigned direct-to-S3 uploads for soil images tied to a site + depth.

    Unlike the other upload services, the client PUTs bytes straight to S3 using
    a short-lived presigned URL minted here — the bytes never pass through the
    backend (important for large DNG files). The object key encodes the site and
    depth interval so images are findable by S3 prefix even before any database
    record exists.
    """

    storage = SoilImageStorage()
    # Soil images are served back via time-limited signed URLs (get_signed_url),
    # not a permanent public base URL, so base_url is unused here.
    base_url = ""

    def build_object_key(self, site_id, depth_start, depth_end, name, extension):
        # Deterministic key: (site, depth, name) identifies one image slot, so a
        # re-upload with the same name overwrites the previous image. The client
        # can compute this path up front without a round-trip to the backend.
        return f"soil-images/{site_id}/{depth_start}-{depth_end}/{name}{extension}"

    def create_presigned_put_url(self, object_key, content_type, expiration=None):
        """Mint a presigned S3 PUT URL for ``object_key``.

        The URL binds ``content_type``; the client must send a matching
        Content-Type header on its PUT or S3 rejects the upload with
        SignatureDoesNotMatch.
        """
        if expiration is None:
            expiration = settings.SOIL_IMAGE_UPLOAD_URL_EXPIRATION
        client = self.storage.connection.meta.client
        return client.generate_presigned_url(
            "put_object",
            Params={
                "Bucket": self.storage.bucket_name,
                "Key": object_key,
                "ContentType": content_type,
            },
            ExpiresIn=expiration,
        )

    def slot_prefix(self, site_id, depth_start, depth_end, name):
        # Prefix matching the stored "{name}.{ext}" object for a slot. The
        # trailing dot keeps e.g. name="main" from matching "main-jpeg.jpg".
        return f"soil-images/{site_id}/{depth_start}-{depth_end}/{name}."

    def find_object_key(self, prefix):
        """Return the S3 key of the object at ``prefix`` (the slot), or None.

        Deterministic keys mean a slot holds at most one object; if several
        match (e.g. same name uploaded under two extensions), the first is used.
        """
        client = self.storage.connection.meta.client
        response = client.list_objects_v2(Bucket=self.storage.bucket_name, Prefix=prefix, MaxKeys=1)
        contents = response.get("Contents") or []
        return contents[0]["Key"] if contents else None

    def create_presigned_get_url(self, object_key, expiration=None):
        """Mint a presigned S3 GET (download) URL for ``object_key``."""
        if expiration is None:
            expiration = settings.SOIL_IMAGE_DOWNLOAD_URL_EXPIRATION
        client = self.storage.connection.meta.client
        return client.generate_presigned_url(
            "get_object",
            Params={"Bucket": self.storage.bucket_name, "Key": object_key},
            ExpiresIn=expiration,
        )


soil_image_upload_service = SoilImageService()


def build_profile_image_url(stored_value):
    """Build the servable URL for a stored User/Landscape ``profile_image`` value.

    New rows store only the S3 object key (e.g. ``"<id>/profile-image_2"``); we
    prepend the current ``PROFILE_IMAGES_BASE_URL`` so the URL always points at
    the configured S3 target (local silo, CDN, …) rather than a value frozen at
    upload time. Empty stays empty.
    """
    if not stored_value:
        return ""
    # TEMPORARY — delete once the `strip_profile_image_prefixes` management
    # command has run in every environment (local, staging, prod). Until then,
    # rows created before this change still hold a full URL; pass those through
    # unchanged so nothing double-prefixes during the transition. Once every row
    # holds a bare key, this branch is dead code and should be removed.
    if stored_value.startswith(("http://", "https://")):
        return stored_value
    return f"{settings.PROFILE_IMAGES_BASE_URL}/{stored_value}"
