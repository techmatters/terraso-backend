# Soil image upload API (client guide)

Upload soil images (JPG / DNG) tied to a **site + depth interval**, via a
presigned S3 PUT. Two steps per image: ask the backend for a URL (GraphQL),
then upload the bytes straight to S3 (plain HTTP PUT). The bytes never pass
through the backend.

> Status: Phase 1 (dev/testing). No database record is kept yet — see
> [Limitations](#limitations).

## Step 1 — request a presigned upload URL (GraphQL)

Authenticated call (normal `Authorization: Bearer <jwt>`). One per image.

```graphql
mutation RequestSoilImageUploadUrl($input: SoilImageUploadUrlRequestInput!) {
  requestSoilImageUploadUrl(input: $input) {
    uploadUrl
    objectKey
    errors
  }
}
```

Variables:

```json
{
  "input": {
    "siteId": "<site-uuid>",
    "depthInterval": { "start": 0, "end": 10 },
    "contentType": "image/jpeg",
    "name": "main"
  }
}
```

### Inputs

| Field | Type | Notes |
|---|---|---|
| `siteId` | ID! | The site the image belongs to. Caller must have data-entry access to it. |
| `depthInterval` | `{ start: Int!, end: Int! }` | Depth interval in cm, e.g. `{start: 0, end: 10}`. |
| `contentType` | String! | One of `image/jpeg`, `image/x-adobe-dng`. Anything else → error. |
| `name` | String! | Short label for the image slot, e.g. `main`, `secondary`. `1–32` chars of `[A-Za-z0-9_-]`. |

### Response

| Field | Notes |
|---|---|
| `uploadUrl` | Short-lived (default 1 hour) presigned S3 **PUT** URL. Null on error. |
| `objectKey` | Where the object will live in S3 (see [key format](#object-key-format)). Null on error. |
| `errors` | Null on success; a list of `{message}` on failure. **Always check this** — on error both other fields are null. |

Errors you can get: not authenticated, no access to the site, unsupported
`contentType`, or invalid `name`.

## Step 2 — upload the bytes (plain HTTP PUT, not GraphQL)

```
PUT <uploadUrl>
Content-Type: image/jpeg        # MUST exactly match the contentType from step 1
<raw image bytes as the request body>
```

- **No `Authorization` header** on this request — the presigned URL carries its
  own auth.
- A `200` means it's stored.
- ⚠️ Most common failure: a missing/mismatched `Content-Type` header → S3 returns
  **`SignatureDoesNotMatch`**. It must byte-for-byte equal the `contentType` you
  sent in step 1.

## Object key format

```
soil-images/{siteId}/{depthStart}-{depthEnd}/{name}.{ext}

e.g.  soil-images/9c3f1b2a-…/0-10/main.jpg
```

The key is **deterministic** — fully determined by `siteId`, depth, `name`, and
content type — so the client can compute it up front without a round-trip.
`(site, depth, name)` identifies one image **slot**.

## Overwrite behavior

Because the key is deterministic, re-uploading with the same `siteId` + depth +
`name` **overwrites** the previous image at that slot (same `objectKey`). To keep
distinct images, use distinct `name`s (e.g. `main-raw`, `main-jpeg`).

## Downloading an image

To fetch a previously uploaded image, request a short-lived presigned **GET**
URL for a slot:

```graphql
mutation RequestSoilImageDownloadUrl($input: SoilImageDownloadUrlRequestInput!) {
  requestSoilImageDownloadUrl(input: $input) {
    downloadUrl
    expiresAt
    errors
  }
}
```
Variables:
```json
{
  "input": {
    "siteId": "<site-uuid>",
    "depthInterval": { "start": 0, "end": 10 },
    "name": "main-jpeg"
  }
}
```
- Authenticated; same site access as upload (`ENTER_DATA`).
- No `contentType` needed — the backend looks up whatever object is stored at the
  slot (any extension).
- Returns `downloadUrl` (presigned GET, default 1h) and `expiresAt` (ISO
  timestamp). Then just `GET downloadUrl` (no auth header).
- **No image at that slot → `downloadUrl` and `expiresAt` are both `null`, with
  no error.** Treat null as "no image yet". A real failure (no site access,
  invalid name) comes back in `errors`.

## Content types

| Format | `contentType` to send |
|---|---|
| JPEG | `image/jpeg` |
| DNG (raw) | `image/x-adobe-dng` |

DNG has no official MIME type; `image/x-adobe-dng` is the agreed convention. If
the client library emits a different string for DNG, tell the backend team — the
allow-list is one line (`SOIL_IMAGE_ACCEPTED_CONTENT_TYPES`).

## Limitations (Phase 1)

- **No database record.** The backend does not persist anything about the
  upload; there is no confirm step.
- **Fetch by slot, not list.** You can download a known slot (see
  [Downloading an image](#downloading-an-image)), but there's no endpoint to
  *list* all of a site's images. To enumerate, list by S3 prefix
  (`soil-images/{siteId}/{start}-{end}/`).

A `SoilImage` model + a list query remain deferred "Phase C" items.

## Storage / config notes

- Bucket is set per environment via `SOIL_IMAGES_S3_BUCKET`. Local dev uses the
  silo bucket `terraso-local-soil-images`; real environments use a dedicated
  `terraso-{env}-soil-images` bucket (must be created in AWS + granted to the
  backend's IAM identity).
- Bucket is **private**; images are served via time-limited signed URLs, not
  public URLs.
