# অটোমেশন patch — কী বদলেছে

| ফাইল | কাজ |
|---|---|
| `.github/workflows/hourly-niches.yml` | `select` জবে `pip install pyyaml` যোগ (এটা ছাড়া `import yaml` ক্র্যাশ করত, matrix ফাঁকা থাকত, কোনো niche চলত না) + নতুন ধাপ: enabled niche-এর brain repo না থাকলে নিজে তৈরি ও seed |
| `.github/workflows/auto-enable-niches.yml` | একই PyYAML ফিক্স |
| `scripts/ensure_niche_brains.py` | self-heal: `config/newsbot.yaml` নেই এমন enabled niche-এর repo বানায়/seed করে; অবস্থা জানতে না পারলে হাত দেয় না |
| `.github/workflows/auto-rollout.yml` + `scripts/auto_rollout.py` | প্রতিদিন নতুন niche চালু করে (শুধু ON করে, কখনো OFF নয়) |
| `rollout.yaml` | সেটিং: `start_date`, `days_per_step: 7`, `niches_per_account: 1`, `max_niches` (0 = অ্যাকাউন্ট সংখ্যা × niches_per_account) |
| `rollout-state.json` | কোন niche আগেই হ্যান্ডেল হয়েছে (হাতে বন্ধ করা niche আর ফেরত চালু হয় না) |
| `tests/test_automation.py`, `tests/test_workflows.py` | নতুন টেস্ট; পুরোনো টেস্টের দুটি অনুমতি-তালিকা হালনাগাদ |

## নিয়ম
- রোলআউট: step = (আজ − start_date) ÷ days_per_step + 1। niche চালু হয় যখন `launch_week ≤ step` এবং ধারণক্ষমতা আছে।
- ধারণক্ষমতা: Cloudflare ফ্রি সীমা প্রতি অ্যাকাউন্টে দিনে ১০,০০০ neurons, সব সাইট ভাগ করে। ড্যাশবোর্ডে অ্যাকাউন্ট বাড়ালে সীমা নিজে বাড়ে।
- কোনো niche রোলআউটের বাইরে রাখতে `niches.yaml`-এ সেই niche-এ `auto_rollout: false` দাও। পুরো রোলআউট বন্ধ করতে `rollout.yaml`-এ `auto: false`।
- সব secret আগের মতোই লাগবে: `GH_REPO_CREATE_TOKEN`, `CLOUDFLARE_API_TOKEN`, `CLOUDFLARE_ACCOUNT_ID`, `CFLLM_ACCOUNTS`।
