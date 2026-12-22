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

from django.conf import settings
from django.contrib.sitemaps import Sitemap
from django.contrib.sites.models import Site

from apps.core.models import Landscape
from apps.story_map.models import StoryMap

# The web client is a single-page app: a sitemap crawler cannot execute the
# JavaScript that renders landscape and story map pages, so the URL list is
# generated here instead.
#
# The web client serves `sitemap.xml` as a sitemap index whose single item is
# this view, reachable at https://api.terraso.org/web-client/sitemap.xml. Every
# URL is rendered against WEB_CLIENT_DOMAIN so it points back at the web client
# even though the document is served from the API.
#
# This class enumerates more than one model, so it implements Sitemap directly
# rather than GenericSitemap: GenericSitemap.items() calls `queryset.filter()`
# and therefore only accepts a single QuerySet.


class WebClientSitemap(Sitemap):
    protocol = settings.WEB_CLIENT_PROTOCOL

    def get_urls(self, site=None, **kwargs):
        site = Site(domain=settings.WEB_CLIENT_DOMAIN)
        return super().get_urls(site=site, **kwargs)

    def items(self):
        return list(self.landscapes()) + list(self.story_maps())

    def lastmod(self, item):
        return item.updated_at

    @classmethod
    def location(cls, item):
        if isinstance(item, Landscape):
            return f"/landscapes/{item.slug}/profile"
        if isinstance(item, StoryMap):
            return f"/tools/story-maps/{item.story_map_id}/{item.slug}"
        return None

    @classmethod
    def pathargs(cls):
        return {"sitemaps": {"blog": WebClientSitemap()}}

    @classmethod
    def landscapes(cls):
        return Landscape.objects.all()

    @classmethod
    def story_maps(cls):
        # Published maps only. StoryMap uses django-safedelete with a soft
        # delete policy, and the default `.objects` manager is what excludes
        # deleted rows -- keep using it here rather than `all_objects`.
        return StoryMap.objects.filter(is_published=True)
