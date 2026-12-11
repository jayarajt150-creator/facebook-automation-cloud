# Facebook Automation Cloud

Automated daily Facebook Page publishing using **GitHub Actions**, **Google Gemini**, **Pillow** (4-slide `1080x1350` Instagram-style editorial carousels), and the **direct Meta Graph API** — with **zero Zapier** and **zero Cloudinary** middlemen.

## Architecture

1. **Instagram-Style Editorial Content & Carousel Generation (`scripts/generate_content.py`):**
   - Fetches live tech/AI trend signals (RSS feeds + Hacker News), applies date-grounded Gemini prompts across prioritized pillars (`AI FRONTIER`, `AI TOOLBOX`, `TECH TIPS & TRICKS`, `TREND RADAR`, etc.), and deduplicates against `data/publishing/content_history.json` and `data/publishing/publishing_ledger.json`.
   - Fetches real photography (Gemini image generation, Pexels, Unsplash, Pixabay, Wikipedia, Openverse, Wikimedia, plus brand logos and founder/CEO portrait staging) and renders a 4-slide `1080x1350` PNG carousel (`data/publishing/carousel/slide_01.png` .. `slide_04.png`).
2. **Direct Meta Graph API Multi-Photo Publishing (`scripts/facebook_graph.py` + `scripts/publish_facebook.py`):**
   - Uploads each slide as an unpublished photo (`POST https://graph.facebook.com/v22.0/{FB_PAGE_ID}/photos` with `published=false`), then publishes all 4 slides together as a single native Facebook Page post (`POST https://graph.facebook.com/v22.0/{FB_PAGE_ID}/feed` with `attached_media[...]`) using `Authorization: Bearer <FB_PAGE_ACCESS_TOKEN>`.
   - Runs a pre-flight `verify_page_access()` check before claiming the ledger, so bad credentials never leave stuck claims.
3. **Duplicate-Publishing Protection (`scripts/publishing_ledger.py`):**
   - Computes a SHA-256 fingerprint of the post copy, claims `in_progress` in `data/publishing/publishing_ledger.json`, commits and pushes the checkpoint to `main`, calls Meta Graph API, and records `submitted` (with `post_id` and permalink), `failed` (definite 4xx client/auth rejection), or `unknown` (network/5xx error requiring manual check).

## Scheduled Workflows

| Workflow | Schedule | Purpose |
| --- | --- | --- |
| `.github/workflows/publish-facebook.yml` | Triggered via `cron-job.org` (`workflow_dispatch`, daily at 5:00 PM IST) | Generate copy + card and publish directly to your Facebook Page |
| `.github/workflows/daily-summary.yml` | Daily at 9:00 PM IST (`30 15 * * *` UTC) | Post run summary to GitHub Step Summary & optional webhook |
| `.github/workflows/tests.yml` | Push / PR to `main` | Run unit tests + offline `--dry-run` generation & validation smoke test |

### `cron-job.org` Setup (Exact 5:00 PM IST Trigger)

To trigger `publish-facebook.yml` reliably on the minute without GitHub Actions cron queue delays (or duplicate posts):

- **URL:** `https://api.github.com/repos/jayarajt150-creator/facebook-automation-cloud/actions/workflows/publish-facebook.yml/dispatches`
- **Request Method:** `POST`
- **Schedule:** Daily at `17:00` (`Asia/Kolkata`)
- **Headers:**
  - `Accept`: `application/vnd.github+json`
  - `Content-Type`: `application/json`
  - `User-Agent`: `cron-job-org`
  - `Authorization`: `Bearer <GITHUB_PAT>` *(requires `actions:write` or classic `repo` + `workflow` scopes)*
- **Request Body:**
  ```json
  {"ref":"main","inputs":{"dry_run":false,"publish_to_facebook":true,"check_facebook_auth":false}}
  ```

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

---

## Testing Safely Before Going Live

1. **Check authentication only:** Run **Actions → Publish Facebook Post → Run workflow** with `check_facebook_auth=true`, `dry_run=true`, `publish_to_facebook=false`.
2. **Test AI generation without posting:** Run with `dry_run=false`, `publish_to_facebook=false` and inspect the `generated-facebook-content` artifact (`latest_content.json` + `facebook_card.png`).
3. **Publish one live test post:** Run with `dry_run=false`, `publish_to_facebook=true`.

## Resolving `in_progress` or `unknown` Ledger Entries

If a network timeout leaves an attempt in `in_progress` or `unknown`, automatic retries are intentionally blocked to prevent duplicate posts:

1. Check your Facebook Page and the GitHub Actions log.
2. Open `data/publishing/publishing_ledger.json` on `main`.
3. If the post is live on your Page, change `status` to `succeeded` (and fill in `external_id` if known). If confirmed not posted, change `status` to `failed` to allow a retry.
4. Commit the update to `main`.
