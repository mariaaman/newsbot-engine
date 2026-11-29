# Fixes — এই overlay-তে যা ইতিমধ্যে করা আছে

| Fix | অবস্থা |
|---|---|
| `newsbot/state.py` — corrupt line-এ run crash | এই zip-এ patched full copy আছে (engine-overlay/newsbot/state.py) |
| `newsbot/models.py` — `parse_ts()` empty/bad ts-এ crash | এই zip-এ patched full copy আছে |
| `newsbot/qa.py` — final LLM check fail করলেও publish | এই zip-এ patched full copy আছে (`qa_check_missing` hard fail) |
| `hourly.yml` / `deploy.yml` — failed deploy-কে successful ধরা | এই zip-এ patched full copy আছে (`success() && ... outcome == 'success'`) |
| `sensitive` gate compromise (শুধু minors / sexual accusation / health claims) | `fixes/sensitive-config.yaml` — brain-এর `config/newsbot.yaml`-এ বসাতে হবে; ১২টা niche config-এ আগেই বসানো আছে |
| `unzip.yml` | `fixes/unzip-DELETE.md` পড়ো — লাইভে যাওয়ার আগেই engine repo থেকে মুছে ফেলো |

## এখনো বাকি (audit থেকে, এই pack-এ নেই)
TOTP rotation-এ 2FA বন্ধ হয়ে যাওয়া, ad-snippet stored XSS + CSP নেই,
unpinned wrangler/Hugo, over-broad dashboard token, KV-তে LLM token plaintext,
brain-write race, cleanup destructive — ১২টা সাইটে scale করার আগে এগুলো ঠিক করো।
