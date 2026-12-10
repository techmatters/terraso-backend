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

from unittest import mock

import pytest

from apps.storage.services import SoilImageService

pytestmark = pytest.mark.unit


def test_build_object_key_encodes_site_depth_and_name():
    key = SoilImageService().build_object_key(
        site_id="abc123", depth_start=0, depth_end=10, name="main", extension=".jpg"
    )
    assert key == "soil-images/abc123/0-10/main.jpg"


def test_build_object_key_is_deterministic():
    service = SoilImageService()
    first = service.build_object_key(
        site_id="s", depth_start=0, depth_end=10, name="main", extension=".dng"
    )
    second = service.build_object_key(
        site_id="s", depth_start=0, depth_end=10, name="main", extension=".dng"
    )
    # Same (site, depth, name) -> same key, so a re-upload overwrites the slot.
    assert first == second == "soil-images/s/0-10/main.dng"


def test_create_presigned_put_url_binds_bucket_key_and_content_type():
    service = SoilImageService()
    fake_client = mock.Mock()
    fake_client.generate_presigned_url.return_value = "https://silo/signed-put"

    with mock.patch.object(
        type(service.storage), "connection", new_callable=mock.PropertyMock
    ) as connection:
        connection.return_value.meta.client = fake_client
        url = service.create_presigned_put_url(
            "soil-images/s/0-10/abc.jpg", "image/jpeg", expiration=123
        )

    assert url == "https://silo/signed-put"
    args, kwargs = fake_client.generate_presigned_url.call_args
    assert args[0] == "put_object"
    assert kwargs["Params"]["Bucket"] == service.storage.bucket_name
    assert kwargs["Params"]["Key"] == "soil-images/s/0-10/abc.jpg"
    assert kwargs["Params"]["ContentType"] == "image/jpeg"
    assert kwargs["ExpiresIn"] == 123


def test_slot_prefix_has_trailing_dot():
    # trailing dot so name="main" doesn't match "main-jpeg.jpg"
    prefix = SoilImageService().slot_prefix("s", 0, 10, "main")
    assert prefix == "soil-images/s/0-10/main."


def test_find_object_key_returns_first_match_or_none():
    service = SoilImageService()
    fake_client = mock.Mock()
    with mock.patch.object(
        type(service.storage), "connection", new_callable=mock.PropertyMock
    ) as connection:
        connection.return_value.meta.client = fake_client

        fake_client.list_objects_v2.return_value = {
            "Contents": [{"Key": "soil-images/s/0-10/main.jpg"}]
        }
        assert service.find_object_key("soil-images/s/0-10/main.") == (
            "soil-images/s/0-10/main.jpg"
        )
        _, kwargs = fake_client.list_objects_v2.call_args
        assert kwargs["Prefix"] == "soil-images/s/0-10/main."
        assert kwargs["Bucket"] == service.storage.bucket_name

        fake_client.list_objects_v2.return_value = {}  # no Contents key
        assert service.find_object_key("soil-images/s/0-10/none.") is None


def test_create_presigned_get_url_binds_bucket_and_key():
    service = SoilImageService()
    fake_client = mock.Mock()
    fake_client.generate_presigned_url.return_value = "https://silo/signed-get"

    with mock.patch.object(
        type(service.storage), "connection", new_callable=mock.PropertyMock
    ) as connection:
        connection.return_value.meta.client = fake_client
        url = service.create_presigned_get_url("soil-images/s/0-10/main.jpg", expiration=99)

    assert url == "https://silo/signed-get"
    args, kwargs = fake_client.generate_presigned_url.call_args
    assert args[0] == "get_object"
    assert kwargs["Params"]["Bucket"] == service.storage.bucket_name
    assert kwargs["Params"]["Key"] == "soil-images/s/0-10/main.jpg"
    assert kwargs["ExpiresIn"] == 99
