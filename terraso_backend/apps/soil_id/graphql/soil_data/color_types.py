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

"""Shared GraphQL types for soil-color session-restore fields (S3ROUNDTRIP.md §2c).

These are backed by JSONField columns on DepthDependentSoilData but exposed as
typed GraphQL objects so clients get real types. They live in their own module
to avoid an import cycle between the node (queries.py) and the inputs (types.py).
"""

import graphene


class LinearRgb(graphene.ObjectType):
    """A linear-sRGB color, each channel 0..1."""

    r = graphene.Float(required=True)
    g = graphene.Float(required=True)
    b = graphene.Float(required=True)


class LinearRgbInput(graphene.InputObjectType):
    r = graphene.Float(required=True)
    g = graphene.Float(required=True)
    b = graphene.Float(required=True)


class Roi(graphene.ObjectType):
    """A fractional region of interest, each component 0..1."""

    x = graphene.Float(required=True)
    y = graphene.Float(required=True)
    w = graphene.Float(required=True)
    h = graphene.Float(required=True)


class RoiInput(graphene.InputObjectType):
    x = graphene.Float(required=True)
    y = graphene.Float(required=True)
    w = graphene.Float(required=True)
    h = graphene.Float(required=True)


def linear_rgb_to_json(value):
    """Coerce a LinearRgbInput (or dict/None) into a plain {r,g,b} dict for JSON."""
    if value is None:
        return None
    return {"r": value["r"], "g": value["g"], "b": value["b"]}


def roi_to_json(value):
    if value is None:
        return None
    return {"x": value["x"], "y": value["y"], "w": value["w"], "h": value["h"]}


def linear_rgb_list_to_json(value):
    if value is None:
        return None
    return [linear_rgb_to_json(item) for item in value]


_LEGACY_COLOR_COMPONENTS = ("hue", "value", "chroma")
_SAMPLE_FIELDS = ("color_reference_sample", "color_soil_sample")
_ROI_FIELDS = ("color_reference_roi", "color_soil_roi")
_BUCKET_FIELDS = ("color_excluded_buckets_ref", "color_excluded_buckets_soil")


def route_and_coerce_color_fields(fields):
    """In-place normalization of a depth-dependent update dict before it is
    assigned to the model (S3ROUNDTRIP.md §2d).

    - Routes legacy ``color_hue/value/chroma`` into ``color_image_*`` when
      ``color_photo_used`` is true, else ``color_manual_*`` (old clients). An
      explicitly-provided new slot wins, so routing never clobbers it. The
      derived ``color_photo_used`` input is never stored — it's dropped here.
    - Coerces the typed compound inputs (LinearRgbInput / RoiInput / lists) into
      plain dicts/lists for the JSONField columns.
    - Drops a compound field that arrived as ``None``: graphene hands the
      resolver a null for an omitted ``Field(InputObjectType)``/``List`` input
      (unlike scalars, which are simply absent), so assigning it would clear the
      stored value on an unrelated partial update (e.g. changing only the
      reference card wiped the ROIs). These fields are only meaningful alongside
      an image and are always resent in full when set, so never clearing them on
      their own is safe.
    """
    legacy_present = any(f"color_{c}" in fields for c in _LEGACY_COLOR_COMPONENTS)
    photo_used = fields.pop("color_photo_used", None)
    if legacy_present:
        prefix = "color_image" if photo_used else "color_manual"
        for component in _LEGACY_COLOR_COMPONENTS:
            legacy_key = f"color_{component}"
            if legacy_key not in fields:
                continue
            target_key = f"{prefix}_{component}"
            if target_key in fields:
                fields.pop(legacy_key)  # explicit new-slot value wins
            else:
                fields[target_key] = fields.pop(legacy_key)

    _coerce_compound(fields, _SAMPLE_FIELDS, linear_rgb_to_json)
    _coerce_compound(fields, _ROI_FIELDS, roi_to_json)
    _coerce_compound(fields, _BUCKET_FIELDS, linear_rgb_list_to_json)


def _coerce_compound(fields, keys, coerce):
    """Coerce present compound fields to JSON, dropping ones that arrived as
    ``None`` (an omitted graphene input) so a partial update preserves them."""
    for key in keys:
        if key not in fields:
            continue
        if fields[key] is None:
            del fields[key]
        else:
            fields[key] = coerce(fields[key])
