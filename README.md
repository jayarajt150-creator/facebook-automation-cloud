# Facebook Automation Cloud

Automated **twice-daily** Facebook Page publishing using **GitHub Actions**, **Google Gemini**, **Pillow** (single `1080x1350` editorial posters), and the **direct Meta Graph API** — with **zero Zapier** and **zero Cloudinary** middlemen.

## Architecture

1. **Single-Poster Editorial Content & Instagram Topic Sync (`scripts/generate_content.py`):**
   - **Two slots per IST day:** `am` at **09:00 IST** and `pm` at **17:00 IST**.
   - **Evening slot on Sun, Tue, Thu:** Mirrors the latest unposted topic from `jayarajt150-creator/social-media-automation-cloud` (`data/publishing/content_history.json`) so Facebook covers the exact same topic as Instagram — rendered as a **single `1080x1350` editorial poster** (no carousel). Instagram publishes in the evening, so the morning slot always generates a fresh topic instead of re-posting yesterday's story.
   - **Every other slot:** Fetches live tech/AI trend signals (RSS feeds + Hacker News), deduplicates against both Facebook and Instagram history, and auto-generates a fresh topic.
   - Fetches real photography (Gemini image generation, Pexels, Unsplash, Pixabay, Wikipedia, Openverse, Wikimedia, plus brand logos and founder/CEO portrait staging) and renders `data/publishing/poster/facebook_poster.png` (`1080x1350`).
   - **Photo relevance gate:** every stock candidate must match its own description/tags against the visual query (two nouns for multi-word queries). An unrelated photo is rejected and the next source is tried; if nothing relevant is found, the poster renders a typographic backdrop instead of a misleading image.
2. **Direct Meta Graph API Publishing (`scripts/facebook_graph.py` + `scripts/publish_facebook.py`):**
   - Uploads the single `1080x1350` PNG poster directly via `POST https://graph.facebook.com/v22.0/{FB_PAGE_ID}/photos` using `Authorization: Bearer <FB_PAGE_ACCESS_TOKEN>`.
   - Runs a pre-flight `verify_page_access()` check before claiming the ledger, so bad credentials never leave stuck claims.
3. **Duplicate-Publishing Protection (`scripts/publishing_ledger.py`):**
   - **Slot claims:** one post per IST day per slot (`YYYY-MM-DD:am` / `YYYY-MM-DD:pm`). A duplicate or delayed trigger in an already-posted slot exits without generating or posting.
   - **Content fingerprint:** SHA-256 of the post copy, claimed `in_progress` before the Graph API call.
   - Commits and pushes the checkpoint to `main`, then records `submitted` (with `post_id` and permalink), `failed` (definite 4xx client/auth rejection), or `unknown` (network/5xx error requiring manual check).
   - A `failed` entry releases its topic for regeneration on a later slot; `submitted` and `unknown` stay blocked.

## Scheduled Workflows

| Workflow | Schedule | Purpose |
| --- | --- | --- |
| `.github/workflows/publish-facebook.yml` | GitHub cron at `03:30 UTC` (09:00 IST) and `11:30 UTC` (17:00 IST), plus optional `cron-job.org` dispatch | Generate copy + poster and publish directly to your Facebook Page |
| `.github/workflows/daily-summary.yml` | Daily at 9:00 PM IST (`30 15 * * *` UTC) | Post run summary to GitHub Step Summary & optional webhook |
| `.github/workflows/tests.yml` | Push / PR to `main` | Run unit tests + offline `--dry-run` generation & validation smoke test |

GitHub cron can be delayed under load. Slot claims make delayed runs safe: a run that lands after the slot is already posted is skipped, and a late morning run still publishes as the `am` slot because the workflow maps its trigger cron to the slot explicitly.

### Optional `cron-job.org` Setup (Exact 09:00 / 17:00 IST Triggers)

To trigger `publish-facebook.yml` on the minute, create **two** jobs:

- **URL:** `https://api.github.com/repos/jayarajt150-creator/facebook-automation-cloud/actions/workflows/publish-facebook.yml/dispatches`
- **Request Method:** `POST`
- **Schedules:** `09:00` and `17:00` (`Asia/Kolkata`)
- **Headers:**
  - `Accept`: `application/vnd.github+json`
  - `Content-Type`: `application/json`
  - `User-Agent`: `cron-job-org`
  - `Authorization`: `Bearer <GITHUB_PAT>` *(requires `actions:write` or classic `repo` + `workflow` scopes)*
- **Morning body:**

  ```json
  {"ref":"main","inputs":{"dry_run":false,"publish_to_facebook":true,"check_facebook_auth":false,"slot":"am"}}
  ```

- **Evening body:**

  ```json
  {"ref":"main","inputs":{"dry_run":false,"publish_to_facebook":true,"check_facebook_auth":false,"slot":"pm"}}
  ```

The `slot` input defaults to `auto`, which derives `am`/`pm` from the IST clock. Pass it explicitly when using cron-job.org.

---

## Meta Graph API Setup Guide (No Zapier)

1. **Create a Meta App:**
   - Go to [Meta for Developers](https://developers.facebook.com/apps/) → **Create App** → choose **Business** (or **Other → Business**).
   - Add **Facebook Login for Business** (or use **Tools → Graph API Explorer** for initial token generation).
2. **Grant Page Permissions:**
   - Request / authorize:
     - `pages_manage_posts`
     - `pages_read_engagement`
   - Select the specific **Facebook Page** you want to automate.
3. **Get a Long-Lived (Non-Expiring) Page Access Token:**
   - **Option A — Token Exchange Helper (`scripts/exchange_fb_token.py`):**

     ```bash
     export FB_APP_ID="your_app_id"
     export FB_APP_SECRET="your_app_secret"
     export FB_SHORT_LIVED_USER_TOKEN="your_graph_explorer_user_token"
     python scripts/exchange_fb_token.py --exchange --show-token
     ```

     This exchanges your short-lived User Token for a 60-day User Token and calls `/me/accounts`, which returns **non-expiring Page Access Tokens** and your numeric `FB_PAGE_ID`.
   - **Option B — Business Manager System User (recommended for production):**
     - In Meta Business Suite → **Business Settings → Users → System Users**, create an Admin/Employee System User, assign your Facebook Page with **Create Content** access, and generate a never-expiring token with `pages_manage_posts` and `pages_read_engagement`.

---

## GitHub Secrets & Variables

Configure under **Settings → Secrets and variables → Actions**:

### Required Secrets
| Name | Description |
| --- | --- |
| `GEMINI_API_KEY` | Google Gemini API key from Google AI Studio |
| `FB_PAGE_ID` | Numeric Facebook Page ID (5–30 digits, e.g., `102345678901234`) |
| `FB_PAGE_ACCESS_TOKEN` | Long-lived / System User Page Access Token (`pages_manage_posts`, `pages_read_engagement`) |

### Optional Secrets
| Name | Description |
| --- | --- |
| `FB_APP_ID` | Meta App ID (enables `/debug_token` expiry & scope checks in `--check-auth`) |
| `FB_APP_SECRET` | Meta App Secret (paired with `FB_APP_ID` for `--check-auth`) |
| `PEXELS_API_KEY` | Optional Pexels API key for card background photos |
| `UNSPLASH_ACCESS_KEY` | Optional Unsplash API key for card background photos |
| `PIXABAY_API_KEY` | Optional Pixabay API key for card background photos |
| `PUBLISHING_ALERT_WEBHOOK_URL` | Optional Slack / Discord / HTTPS webhook URL for failure alerts & daily summaries |

### Optional Repository Variables
| Name | Default | Description |
| --- | --- | --- |
| `GEMINI_MODEL` | `gemini-3.8-flash` | Primary Gemini model |
| `GEMINI_FALLBACK_MODELS` | `gemini-3.5-flash-lite,gemini-3.5-flash` | Comma-separated fallback models |
| `GEMINI_IMAGE_MODEL` | *(unset)* | Optional Gemini image generation model for card backgrounds |
| `FB_GRAPH_API_VERSION` | `v22.0` | Meta Graph API version |
| `POSTER_BRAND_TEXT` | *(unset)* | Footer label rendered on the bottom of each `1080x1350` card |
| `CONTENT_PILLARS_JSON` | *(built-in pillars)* | JSON array of custom content pillar strings |

### Local Environment
Copy `.env.example` to `.env`. `PUBLISH_SLOT` accepts `am`, `pm`, or `auto` (default).

---

## Testing Safely Before Going Live

1. **Run the test suite locally:**
   ```bash
   PYTHONPATH=scripts python -m unittest discover -s tests -p "test_*.py" -v
   ```
2. **Check authentication only:** Run **Actions → Publish Facebook Post → Run workflow** with `check_facebook_auth=true`, `dry_run=true`, `publish_to_facebook=false`.
3. **Test AI generation without posting:** Run with `dry_run=false`, `publish_to_facebook=false` and inspect the `generated-facebook-content` artifact (`latest_content.json` + poster).
4. **Publish one live test post:** Run with `dry_run=false`, `publish_to_facebook=true`, and an unused `slot`.

## Live Publishing Dashboard

- **Live URL:** https://jayarajt150-creator.github.io/facebook-automation-cloud/
- **Local development:**
  ```bash
  cd dashboard
  npm install
  npm run dev
  ```
- **Static export & deployment:** Automatically built and deployed to GitHub Pages via [deploy-dashboard.yml](.github/workflows/deploy-dashboard.yml) whenever `dashboard/**` changes on `main`.
- **Page identity:** set `NEXT_PUBLIC_FB_PAGE_ID` and `NEXT_PUBLIC_FB_PAGE_NAME` (defaults are baked into `dashboard/lib/dashboardData.ts`).

## Resolving `in_progress` or `unknown` Ledger Entries

If a network timeout leaves an attempt in `in_progress` or `unknown`, automatic retries are intentionally blocked to prevent duplicate posts:

1. Check your Facebook Page and the GitHub Actions log.
2. Open `data/publishing/publishing_ledger.json` on `main`.
3. Update **both** relevant records:
   - `items.<fingerprint>.platforms.facebook.status`
   - `schedule.<YYYY-MM-DD:am|pm>.status`
4. If the post is live on your Page, set both to `succeeded` (and fill in `external_id` if known). If confirmed not posted, set both to `failed` to allow a retry on the next slot.
5. Commit the update to `main`.

Slot records are pruned automatically after 60 days.
