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

import pytest
from django.conf import settings
from mixer.backend.django import mixer

from apps.core.models import Landscape
from apps.story_map.models import StoryMap

pytestmark = pytest.mark.django_db

SITEMAP_URL = "/web-client/sitemap.xml"
STORY_MAP_ID_FOR_DOMAIN = "domain001"


def get_sitemap(client):
    response = client.get(SITEMAP_URL)
    return response, response.content.decode("utf-8")


def test_sitemap_returns_xml(client):
    response, body = get_sitemap(client)

    assert response.status_code == 200
    assert response["Content-Type"].startswith("application/xml")
    assert body.startswith('<?xml version="1.0" encoding="UTF-8"?>')
    assert "<urlset" in body


def test_sitemap_lists_published_story_maps(client):
    story_map = mixer.blend(
        StoryMap,
        title="From the Mountain to Your Cup",
        story_map_id="bbfc642d",
        slug="from-the-mountain-to-your-cup",
        is_published=True,
    )

    _, body = get_sitemap(client)

    assert story_map.story_map_id in body
    assert f"/tools/story-maps/{story_map.story_map_id}/{story_map.slug}" in body


def test_sitemap_excludes_unpublished_story_maps(client):
    story_map = mixer.blend(
        StoryMap,
        story_map_id="unpub001",
        slug="unpublished-map",
        is_published=False,
    )

    _, body = get_sitemap(client)

    assert story_map.story_map_id not in body
    assert "unpublished-map" not in body


def test_sitemap_excludes_soft_deleted_story_maps(client):
    story_map = mixer.blend(
        StoryMap,
        story_map_id="deleted01",
        slug="deleted-map",
        is_published=True,
    )
    # django-safedelete soft delete policy: the row stays in the table, so the
    # sitemap query must not fall back to `all_objects`.
    story_map.delete()

    _, body = get_sitemap(client)

    assert story_map.story_map_id not in body
    assert "deleted-map" not in body


def test_sitemap_still_lists_landscapes(client):
    landscape = mixer.blend(Landscape, slug="mt-kenya-landscape")

    _, body = get_sitemap(client)

    assert f"/landscapes/{landscape.slug}/profile" in body


def test_sitemap_urls_use_web_client_domain(client):
    mixer.blend(
        StoryMap,
        story_map_id=STORY_MAP_ID_FOR_DOMAIN,
        slug="domain-test",
        is_published=True,
    )

    _, body = get_sitemap(client)

    # Django's Site has no port, so URLs are built as protocol://domain/path.
    # With WEB_CLIENT_PORT=443 (production) that equals WEB_CLIENT_URL; see the
    # known-limitations note in the PR about non-443 ports.
    origin = f"{settings.WEB_CLIENT_PROTOCOL}://{settings.WEB_CLIENT_DOMAIN}"
    assert origin in body
    assert f"{origin}/tools/story-maps/{STORY_MAP_ID_FOR_DOMAIN}/" in body
    assert "/web-client/sitemap" not in body


def test_sitemap_includes_lastmod_for_story_maps(client):
    story_map = mixer.blend(
        StoryMap,
        story_map_id="lastmod01",
        slug="lastmod-test",
        is_published=True,
    )

    _, body = get_sitemap(client)

    assert "<lastmod>" in body
    # W3C date or datetime, per the sitemap protocol.
    assert story_map.updated_at.strftime("%Y-%m-%d") in body
