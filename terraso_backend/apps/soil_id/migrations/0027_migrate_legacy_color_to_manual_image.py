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

"""Normalize the legacy single color slot into the dual manual/image slots.

Part of the soil-color dual-color change (S3ROUNDTRIP.md §2d, §8-3). For every
existing row that has a color, move it by the flag: color_photo_used == True ->
color_image_*, else -> color_manual_*. The manual-wins view then reads back the
exact same color, so there is no visible color change. The new restore fields
(samples, ROIs, markers, excluded buckets) stay null for old rows — never
captured. The legacy columns are left in place here; they are dropped in a
later contract migration.
"""

from django.db import migrations
from django.db.models import Q

_HAS_COLOR = (
    Q(color_hue__isnull=False) | Q(color_value__isnull=False) | Q(color_chroma__isnull=False)
)


def copy_legacy_to_dual(apps, schema_editor):
    Model = apps.get_model("soil_id", "DepthDependentSoilData")
    for row in Model.objects.filter(_HAS_COLOR).iterator():
        if row.color_photo_used:
            row.color_image_hue = row.color_hue
            row.color_image_value = row.color_value
            row.color_image_chroma = row.color_chroma
            fields = ["color_image_hue", "color_image_value", "color_image_chroma"]
        else:
            row.color_manual_hue = row.color_hue
            row.color_manual_value = row.color_value
            row.color_manual_chroma = row.color_chroma
            fields = ["color_manual_hue", "color_manual_value", "color_manual_chroma"]
        row.save(update_fields=fields)


def restore_dual_to_legacy(apps, schema_editor):
    """Best-effort reverse: collapse the dual slots back to the legacy slot
    (manual wins), setting color_photo_used = image-only."""
    Model = apps.get_model("soil_id", "DepthDependentSoilData")
    dual = (
        Q(color_manual_hue__isnull=False)
        | Q(color_manual_value__isnull=False)
        | Q(color_manual_chroma__isnull=False)
        | Q(color_image_hue__isnull=False)
        | Q(color_image_value__isnull=False)
        | Q(color_image_chroma__isnull=False)
    )
    for row in Model.objects.filter(dual).iterator():
        manual_present = (
            row.color_manual_hue is not None
            or row.color_manual_value is not None
            or row.color_manual_chroma is not None
        )
        if manual_present:
            row.color_hue = row.color_manual_hue
            row.color_value = row.color_manual_value
            row.color_chroma = row.color_manual_chroma
            row.color_photo_used = False
        else:
            row.color_hue = row.color_image_hue
            row.color_value = row.color_image_value
            row.color_chroma = row.color_image_chroma
            row.color_photo_used = True
        row.save(
            update_fields=["color_hue", "color_value", "color_chroma", "color_photo_used"]
        )


class Migration(migrations.Migration):
    dependencies = [
        ("soil_id", "0026_depthdependentsoildata_color_excluded_buckets_ref_and_more"),
    ]

    operations = [
        migrations.RunPython(copy_legacy_to_dual, restore_dual_to_legacy),
    ]
