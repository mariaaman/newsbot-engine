# Engine overlay — কীভাবে ব্যবহার করবে (বাংলা, v3 separate-brain ডিফল্ট)

## এই zip কী
এটা `newsbot-engine` repo-র **root-এ unzip করার জন্য** বানানো। zip-এর ভেতরে কোনো
wrapper ফোল্ডার নেই — `niches.yaml`, `newsbot/`, `.github/`, `scripts/`,
`dashboard/`, `brain-template/` সরাসরি repo root-এ পড়বে।

## Unzip করো
```bash
cd newsbot-engine        # engine repo-র root
unzip -o engine-overlay.zip
git status               # নিচের list-টা মিলিয়ে দেখো
git add -A && git commit -m "newsbot: 12-niche overlay (niches registry + fixes)"
```

## কী replace হবে (আগের ফাইল overwrite হবে — commit করার আগে diff দেখে নাও)
| ফাইল | কেন |
|---|---|
| `newsbot/cli.py` | `--niche` + `niches` subcommand, run শুরুতেই disabled niche skip |
| `newsbot/state.py` | corrupt line-এ run crash বন্ধ, `new_today()` published_at দিয়ে গোনা |
| `newsbot/models.py` | `parse_ts()` খালি/ভুল timestamp-এ `None` ফেরায়, crash না |
| `newsbot/qa.py` | final LLM check fail করলে hard fail (`qa_check_missing`) |
| `.github/workflows/hourly.yml` | `niche` input + Select niches step + mark-deployed শুধু deploy success হলে |
| `.github/workflows/deploy.yml` | build/deploy-এ id + mark-deployed শুধু deploy success হলে |

## কী যোগ হবে (নতুন ফাইল, কিছু overwrite করে না)
- `niches.yaml` — ১২ নিশের registry (শুধু সপ্তাহ ১ `enabled: true`)
- `newsbot/niches.py` — registry পড়া/validate করা
- `scripts/setup_niche.py` — একটা নিশের one-time setup check
- `.github/workflows/hourly-niches.yml` — ১২ নিশের matrix workflow (প্রতি নিশের নিজের brain repo checkout করে)
- `.github/workflows/enable-niche.yml` — enable করলেই seed + Pages project + প্রথম deploy (নতুন, v2)
- `scripts/seed_niche_brain.py --mode separate` — নিশকে নতুন brain repo-র root-এ বসায় (`--mode shared` দিলে আগের shared পথ)
- `dashboard/src/niches.js` + `dashboard/src/settings-niches-patch.md` — admin toggle
- `brain-template/niches/<id>/` — নতুন brain বানানোর template (config + sources + prompts + ২০টা evergreen টপিক)
- `fixes/` — sensitive-config, unzip-DELETE, parse_ts-callers নোট, APPLY-OVERLAY

## Enable করলে কী automatic হবে (v2 — শুধু enable-ই কাজ)
1. Admin toggle চাপো (dashboard `niches.js`) — এটা `niches.yaml`-এ `enabled: true` করে commit করে আর **`enable-niche.yml` dispatch করে**।
2. `enable-niche.yml` যা করে (সব আগের সিস্টেমেরই মেকানিজম):
   - `scripts/setup_niche.py --auto` — `GH_REPO_CREATE_TOKEN` দিয়ে নতুন private repo `OWNER/byteloom-brain-<id>` বানায় (POST /user/repos, `--org` দিলে /orgs/<org>/repos), তারপর `seed_niche_brain.py --mode separate` দিয়ে seed করে। টোকেন না থাকলে exit 3 FAIL।
   - `scripts/setup_check.py` — Pages project না থাকলে **বানিয়ে দেয়** (`check_cloudflare()`, POST /pages/projects)। `deploy_sites.py`-ও প্রথম deploy-এ project বানায়। তাই Pages project হাতে বানাতে হয় না।
   - dry-run → আসল run → Hugo build → Cloudflare deploy → `https://<pages_project>.pages.dev`-এ সাইট লাইভ → mark-deployed (শুধু deploy success হলে)।
3. এরপর hourly-niches প্রতি ঘণ্টায় ওই নিশ চালায়। Disabled নিশের job চলে না।

## যা automatic হবে না (সত্যি কথা)
- **একবারের token/secret:** `CLOUDFLARE_API_TOKEN` (Pages: Edit + Workers AI: Read), `CLOUDFLARE_ACCOUNT_ID`, `BRAIN_REPO_TOKEN`, `CFLLM_ACCOUNTS` — এগুলো engine repo-র Secrets-এ আগেই থাকতে হবে (FIRST_RUN ধাপ ২-৩)। কোনো script token বানিয়ে দিতে পারে না।
- **Custom domain / AdSense / affiliate:** ডোমেইন কেনা/DNS, AdSense-এ আবেদন (১০-১৫টা আর্টিকেলের পর), affiliate signup — কেনা/আবেদন, কোড নয়। Custom domain ছাড়াই `.pages.dev`-এ সাইট চলে।
- **Separate-brain-ই ডিফল্ট (v3):** টোকেন লাগবে — `GH_REPO_CREATE_TOKEN`, classic PAT, scope `repo`। এটা ছাড়া `--auto` exit 3 FAIL দেবে। Shared fallback চাইলে `--shared` দাও, তখন টোকেন লাগে না।

## প্রথমবার চালানো
```bash
python -m newsbot niches            # enabled নিশের list (এখন শুধু tech-gadgets)
python -m newsbot run --mode dry-run --brain brain --niche tech-gadgets
python scripts/setup_niche.py --niche tech-gadgets --auto --dry-run   # separate-brain plan দেখো (টোকেন ছাড়া FAIL); --shared --dry-run দিলে shared plan দেখো
```

## কোয়ালিটি v3.4 — সাপ্তাহিক রিপোর্ট + evergreen চেক
- `scripts/weekly_quality.py` + `.github/workflows/weekly-quality.yml` (প্রতি রবিবার 06:00 UTC, শুধু রিপোর্ট — কিছু ছাপে না): ৫টা আর্টিকেল নমুনা + গত ৭ দিনের reject কারণ, `brain/state/quality-report.md`-এ জমা হয়।
- `scripts/evergreen_check.py`: ৩০ দিনের পুরনো, দামের কথা আছে এমন আর্টিকেল flag করে (মানুষ যাচাই করবে)।
- বিস্তারিত বাংলায়: `QUALITY-BN.md`। নিউজ brain-এর config প্যাচ আলাদা ফোল্ডারে: `news-brain-quality-patch/` (শুধু embedding 0.74 → 0.78)।
