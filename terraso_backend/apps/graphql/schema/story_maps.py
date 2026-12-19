# Copyright © 2023 Technology Matters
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

import django_filters
import graphene
import rules
import structlog
from django.db.models import Q
from graphene import relay
from graphene_django import DjangoObjectType

from apps.graphql.exceptions import GraphQLNotAllowedException
from apps.story_map.models.story_maps import StoryMap
from apps.story_map.views import refresh_story_map_config_urls

from .commons import BaseDeleteMutation, TerrasoConnection
from .constants import MutationTypes

logger = structlog.get_logger(__name__)


def _can_access_draft(story_map, user):
    return story_map.created_by == user or (
        story_map.membership_list and story_map.membership_list.is_approved_member(user)
    )


def _resolve_configuration(story_map, info, field):
    if not _can_access_draft(story_map, info.context.user):
        if field == "configuration" or not story_map.is_published:
            return None

    config = getattr(story_map, field)

    refresh_story_map_config_urls(config)

    return config


class StoryMapFilterSet(django_filters.FilterSet):
    memberships__user__email__not = django_filters.CharFilter(
        method="filter_memberships_user_email_not"
    )
    memberships__user__email = django_filters.CharFilter(method="filter_memberships_user_email")

    class Meta:
        model = StoryMap
        fields = {
            "slug": ["exact"],
            "story_map_id": ["exact"],
            "featured": ["exact"],
        }

    def filter_queryset(self, queryset):
        queryset = super().filter_queryset(queryset)
        # django-filter treats an empty string as an omitted filter; here it is
        # a valid part of a Story Map's public identity.
        if self.data.get("slug") == "":
            queryset = queryset.filter(slug="")
        return queryset

    def filter_memberships_user_email_not(self, queryset, name, value):
        return queryset.exclude(
            Q(
                membership_list__memberships__user__email=value,
                membership_list__memberships__deleted_at__isnull=True,
            )
            | Q(created_by__email=value)
        )

    def filter_memberships_user_email(self, queryset, name, value):
        return queryset.filter(
            Q(
                membership_list__memberships__user__email=value,
                membership_list__memberships__deleted_at__isnull=True,
            )
            | Q(created_by__email=value)
        )


class StoryMapNode(DjangoObjectType):
    id = graphene.ID(source="pk", required=True)

    class Meta:
        model = StoryMap
        fields = (
            "id",
            "slug",
            "story_map_id",
            "title",
            "configuration",
            "published_configuration",
            "is_published",
            "featured",
            "created_by",
            "created_at",
            "updated_at",
            "published_at",
            "membership_list",
        )
        filterset_class = StoryMapFilterSet
        interfaces = (relay.Node,)
        connection_class = TerrasoConnection

    def resolve_title(self, info):
        if _can_access_draft(self, info.context.user):
            return self.title

        snapshot = self.published_configuration if self.is_published else None
        title = snapshot.get("title") if isinstance(snapshot, dict) else None
        return title if isinstance(title, str) else ""

    def resolve_configuration(self, info):
        if info.context.user.is_anonymous:
            return None

        return _resolve_configuration(self, info, "configuration")

    def resolve_published_configuration(self, info):
        return _resolve_configuration(self, info, "published_configuration")

    def resolve_membership_list(self, info):
        user = info.context.user
        if user.is_anonymous or self.membership_list is None:
            return None

        is_owner = self.created_by == info.context.user
        is_member = self.membership_list and self.membership_list.is_member(info.context.user)

        if is_owner or is_member:
            if not hasattr(info.context, "membership_permissions"):
                info.context.membership_permissions = {}
            info.context.membership_permissions[self.membership_list.pk] = {"is_owner": is_owner}
            return self.membership_list

        return None

    @classmethod
    def get_queryset(cls, queryset, info):
        return get_visible_story_maps_queryset(queryset, info)


def get_visible_story_maps_queryset(queryset, info):
    if info.context.user.is_anonymous:
        return queryset.filter(is_published=True)

    user_pk = getattr(info.context.user, "pk", False)

    base_query = Q(is_published=True) | Q(created_by=user_pk)
    membership_query = Q(membership_list__memberships__user=user_pk) if user_pk is not None else Q()

    final_query = base_query | membership_query

    return queryset.filter(final_query).distinct()


def resolve_featured_story_maps_random(info, *, first):
    return StoryMap.objects.filter(is_published=True, featured=True).order_by("?")[:first]


class StoryMapDeleteMutation(BaseDeleteMutation):
    story_map = graphene.Field(StoryMapNode)

    model_class = StoryMap

    class Input:
        id = graphene.ID()

    @classmethod
    def mutate_and_get_payload(cls, root, info, **kwargs):
        user = info.context.user
        story_map = StoryMap.objects.get(pk=kwargs["id"])

        if not rules.test_rule("allowed_to_delete_story_map", user, story_map):
            logger.info(
                "Attempt to delete a StoryMap, but user lacks permission",
                extra={"user_id": user.pk, "story_map_id": str(story_map.id)},
            )
            raise GraphQLNotAllowedException(
                model_name=StoryMap.__name__, operation=MutationTypes.DELETE
            )

        return super().mutate_and_get_payload(root, info, **kwargs)
