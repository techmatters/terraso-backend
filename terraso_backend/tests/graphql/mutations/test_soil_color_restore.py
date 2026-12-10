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

"""GraphQL round-trip tests for dual soil color + session-restore fields (§2c/§2d)."""

import pytest
from graphene_django.utils.testing import graphql_query

pytestmark = pytest.mark.django_db

UPDATE_QUERY = """
    mutation ($input: DepthDependentSoilDataUpdateMutationInput!) {
        updateDepthDependentSoilData(input: $input) {
            soilData {
                depthDependentData {
                    colorHue
                    colorValue
                    colorChroma
                    colorPhotoUsed
                    colorManualHue
                    colorImageHue
                    colorReferenceSample { r g b }
                    colorSoilSample { r g b }
                    colorReferenceRoi { x y w h }
                    colorExcludedBucketsRef { r g b }
                    colorImageJpegUploaded
                    colorReferenceCardId
                }
            }
            errors
        }
    }
"""


def _update(client, site, **fields):
    response = graphql_query(
        UPDATE_QUERY,
        variables={
            "input": {"siteId": str(site.id), "depthInterval": {"start": 0, "end": 10}, **fields}
        },
        client=client,
    )
    body = response.json()["data"]["updateDepthDependentSoilData"]
    assert body["errors"] is None
    return body["soilData"]["depthDependentData"][0]


def test_new_fields_round_trip_and_manual_wins(client, user, site):
    client.force_login(user)
    dd = _update(
        client,
        site,
        colorManualHue=1,
        colorManualValue=2,
        colorManualChroma=3,
        colorImageHue=4,
        colorImageValue=5,
        colorImageChroma=6,
        colorReferenceSample={"r": 0.1, "g": 0.2, "b": 0.3},
        colorSoilSample={"r": 0.4, "g": 0.5, "b": 0.6},
        colorReferenceRoi={"x": 0.0, "y": 0.1, "w": 0.5, "h": 0.6},
        colorExcludedBucketsRef=[{"r": 0.7, "g": 0.8, "b": 0.9}],
        colorImageJpegUploaded="2026-01-02T03:04:05+00:00",
        colorReferenceCardId="card-1",
    )

    # dual slots stored independently
    assert dd["colorManualHue"] == 1
    assert dd["colorImageHue"] == 4
    # legacy view is computed manual-wins
    assert dd["colorHue"] == 1
    assert dd["colorValue"] == 2
    assert dd["colorChroma"] == 3
    assert dd["colorPhotoUsed"] is False
    # typed compound fields round-trip
    assert dd["colorReferenceSample"] == {"r": 0.1, "g": 0.2, "b": 0.3}
    assert dd["colorSoilSample"] == {"r": 0.4, "g": 0.5, "b": 0.6}
    assert dd["colorReferenceRoi"] == {"x": 0.0, "y": 0.1, "w": 0.5, "h": 0.6}
    assert dd["colorExcludedBucketsRef"] == [{"r": 0.7, "g": 0.8, "b": 0.9}]
    assert dd["colorImageJpegUploaded"] is not None  # upload marker set
    assert dd["colorReferenceCardId"] == "card-1"


def test_image_only_sets_photo_used(client, user, site):
    client.force_login(user)
    dd = _update(client, site, colorImageHue=4, colorImageValue=5, colorImageChroma=6)
    assert dd["colorHue"] == 4  # image shows when no manual
    assert dd["colorPhotoUsed"] is True


def test_legacy_input_with_photo_used_routes_to_image(client, user, site):
    client.force_login(user)
    # old client: legacy fields only, photo-based color
    dd = _update(client, site, colorHue=7, colorValue=4, colorChroma=3, colorPhotoUsed=True)
    assert dd["colorImageHue"] == 7  # routed into the image slot
    assert dd["colorManualHue"] is None
    assert dd["colorHue"] == 7  # computed view unchanged for old clients
    assert dd["colorPhotoUsed"] is True


# --- Partial-update preservation (regression: changing the reference card
# wiped the ROIs). A second update that does NOT resend the compound restore
# fields must leave them intact. ---

_ROI = {"x": 0.0, "y": 0.1, "w": 0.5, "h": 0.6}


def test_update_mutation_partial_preserves_roi(client, user, site):
    client.force_login(user)
    _update(client, site, colorImageHue=4, colorReferenceRoi=_ROI)
    # Second update changes ONLY the reference card (as the client does when you
    # pick a different calibration card) — it must not clear the ROI.
    dd = _update(client, site, colorReferenceCardId="GREY_CARD")
    assert dd["colorReferenceRoi"] == _ROI
    assert dd["colorReferenceCardId"] == "GREY_CARD"


PUSH_QUERY = """
    mutation ($input: SoilDataPushInput!) {
        pushSoilData(input: $input) {
            results {
                result {
                    __typename
                    ... on SoilDataPushEntryFailure { reason }
                    ... on SoilDataPushEntrySuccess {
                        soilData {
                            depthDependentData {
                                colorImageHue
                                colorReferenceRoi { x y w h }
                                colorReferenceCardId
                            }
                        }
                    }
                }
            }
            errors
        }
    }
"""


def _push(client, site, depth_dependent):
    response = graphql_query(
        PUSH_QUERY,
        input_data={
            "soilDataEntries": [
                {
                    "siteId": str(site.id),
                    "soilData": {
                        "depthDependentData": [
                            {"depthInterval": {"start": 0, "end": 10}, **depth_dependent}
                        ],
                        "depthIntervals": [],
                        "deletedDepthIntervals": [],
                    },
                }
            ]
        },
        client=client,
    )
    body = response.json()["data"]["pushSoilData"]
    assert body["errors"] is None
    result = body["results"][0]["result"]
    assert result["__typename"] == "SoilDataPushEntrySuccess", result
    return result["soilData"]["depthDependentData"][0]


def test_push_partial_preserves_roi(client, user, site):
    client.force_login(user)
    _push(client, site, {"colorImageHue": 4, "colorReferenceRoi": _ROI})
    # Second push resends only the reference card — ROI must survive.
    dd = _push(client, site, {"colorReferenceCardId": "GREY_CARD"})
    assert dd["colorReferenceRoi"] == _ROI
    assert dd["colorReferenceCardId"] == "GREY_CARD"
