# Manga library API

Library endpoints require a valid JWT access token in the `Authorization: Bearer <token>` header.

## Upload

`POST /kai/manga/upload` accepts multipart form fields `files` (one PDF or one or more PDF/image files), `title`, and optional `status`. Supported files are PDF, PNG, JPG, and JPEG (maximum request size: 100 MB). Uploaded files are combined into one PDF in selection order; images become individual PDF pages. The backend stores a compact JPEG rendering of the first page as the cover and records the page count, PDF size, and last-read page.

## Translate

`POST /kai/manga/translate` accepts `files` (one PDF or multiple PNG/JPG/JPEG images, without mixing PDFs and images). Translation currently returns HTTP 501 because the AI translation pipeline and its translated-output contract are not configured; it does not report a successful translation or create a translated PDF.

## List

`GET /kai/manga/list` returns manga metadata, compact `cover_image` data URLs, and pagination metadata. It does not return the stored PDF contents. Supported query parameters:

- `page` and `per_page` (1–100 rows per page)
- `status` (one of `Reading`, `On-Hold`, `Dropped`, `Plan to Read`, `Completed`)
- `search` (title substring)
- `sort_by` (`created_date`, `last_updated_date`, `title`, `id`, or `page_count`; `created_at` and `updated_at` remain accepted as legacy aliases)
- `order` (`asc` or `desc`)

## Open manga PDF

`GET /kai/manga/get/<id>` streams the stored PDF inline for a browser PDF viewer. The endpoint only returns manga owned by the authenticated user.

`GET /kai/manga/page/<id>/<page_number>` renders one PDF page to a JPEG for the manga reader. `PUT /kai/manga/progress/<id>` accepts JSON `{ "last_read_page": <page number> }` to save reading progress. `PUT /kai/manga/edit/<id>` accepts either JSON metadata (`title`, `status`) or multipart form fields `title`, `status`, and optional image `cover` to update the cover together with other metadata.

The application migrates legacy `created_at` and `updated_at` columns to `created_date` and `last_updated_date` on startup, preserving their values and reconciling any partially migrated duplicate columns. It also adds missing cover, page-count, file-size, and reading-progress columns to existing `mangas` tables. For older records, the first list request generates missing cover metadata from the stored PDF.