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

"""Unit tests for the dual soil-color manual-wins logic (S3ROUNDTRIP.md §2d)."""

import pytest

from apps.soil_id.graphql.soil_data.color_types import route_and_coerce_color_fields
from apps.soil_id.models.depth_dependent_soil_data import DepthDependentSoilData

pytestmark = pytest.mark.unit


# --- derived manual-wins properties on the model ---


def test_derived_color_prefers_manual():
    d = DepthDependentSoilData(
        color_manual_hue=1,
        color_manual_value=2,
        color_manual_chroma=3,
        color_image_hue=4,
        color_image_value=5,
        color_image_chroma=6,
    )
    assert (d.derived_color_hue, d.derived_color_value, d.derived_color_chroma) == (1, 2, 3)
    assert d.derived_color_photo_used is False  # manual present -> not photo


def test_derived_color_falls_back_to_image():
    d = DepthDependentSoilData(color_image_hue=4, color_image_value=5, color_image_chroma=6)
    assert (d.derived_color_hue, d.derived_color_value, d.derived_color_chroma) == (4, 5, 6)
    assert d.derived_color_photo_used is True  # image only -> photo


def test_derived_color_none_when_empty():
    d = DepthDependentSoilData()
    assert d.derived_color_hue is None
    assert d.derived_color_photo_used is None  # undefined with no color


# --- legacy write-routing ---


def test_routing_legacy_to_image_when_photo_used():
    fields = {"color_hue": 7, "color_value": 4, "color_chroma": 3, "color_photo_used": True}
    route_and_coerce_color_fields(fields)
    assert fields == {"color_image_hue": 7, "color_image_value": 4, "color_image_chroma": 3}


def test_routing_legacy_to_manual_when_not_photo_used():
    fields = {"color_hue": 7, "color_value": 4, "color_chroma": 3, "color_photo_used": False}
    route_and_coerce_color_fields(fields)
    assert fields == {"color_manual_hue": 7, "color_manual_value": 4, "color_manual_chroma": 3}


def test_routing_drops_lone_photo_used_flag():
    fields = {"color_photo_used": True}  # derived field; cannot be written on its own
    route_and_coerce_color_fields(fields)
    assert fields == {}


def test_routing_explicit_new_slot_wins_over_legacy():
    fields = {"color_hue": 7, "color_photo_used": False, "color_manual_hue": 9}
    route_and_coerce_color_fields(fields)
    assert fields == {"color_manual_hue": 9}  # explicit kept, legacy dropped


def test_routing_leaves_other_fields_untouched():
    fields = {"texture": "CLAY", "color_hue": 1, "color_photo_used": False}
    route_and_coerce_color_fields(fields)
    assert fields == {"texture": "CLAY", "color_manual_hue": 1}


# --- compound input coercion to JSON ---


def test_routing_coerces_compound_inputs_to_plain_json():
    fields = {
        "color_reference_sample": {"r": 0.1, "g": 0.2, "b": 0.3},
        "color_soil_roi": {"x": 0.0, "y": 0.1, "w": 0.5, "h": 0.6},
        "color_excluded_buckets_ref": [{"r": 0.4, "g": 0.5, "b": 0.6}],
    }
    route_and_coerce_color_fields(fields)
    assert fields["color_reference_sample"] == {"r": 0.1, "g": 0.2, "b": 0.3}
    assert fields["color_soil_roi"] == {"x": 0.0, "y": 0.1, "w": 0.5, "h": 0.6}
    assert fields["color_excluded_buckets_ref"] == [{"r": 0.4, "g": 0.5, "b": 0.6}]
