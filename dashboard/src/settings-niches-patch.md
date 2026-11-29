# Dashboard — niche toggle (wired in, v3.3)

This used to be a manual patch. It is done now — do not apply the old steps
by hand; the code below is already in the overlay.

## What is wired

- `dashboard/src/niches.js` — reads/writes engine `niches.yaml`, dispatches
  `enable-niche` on enable. (Engine repo only — never the brain's `writeRaw()`.)
- `dashboard/src/index.js` — routes `GET /api/niches`,
  `POST /api/niches/toggle` (audit-logged), `GET /api/niches/visitors`.
- `dashboard/src/github.js` — `WORKFLOWS` includes `hourly-niches` and
  `enable-niche`, so the dashboard can dispatch them.
- `dashboard/public/app.js` — "নিশ" tab (after Settings) with one card per
  niche and an on/off button; the Visitors tab has a "নিশ সাইট" section
  (same Cloudflare token, no new permission).
- `dashboard/src/analytics.js` — `nicheVisitors()` derives each host from
  `niches.yaml` `base_url` (never hardcoded).

## What NOT to do

- Do not add `niches.yaml` to `RAW_OK` in settings.js — that writes to the
  brain repo, not the engine repo.
- Do not use `writeRaw` for the toggle without validation (audit bypass bug).
- Enabling a niche creates its own brain repo (`OWNER/byteloom-brain-<id>`,
  `GH_REPO_CREATE_TOKEN`), seeds it, creates the Pages project and deploys.
  Disabling stops hourly jobs; it does not delete the site or the repo.
