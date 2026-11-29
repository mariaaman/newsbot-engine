# Dashboard patch — niche toggle (apply by hand, ~10 lines)

`niches.yaml` engine repo-তে থাকে, brain-এ না — তাই `settings.js` এর `writeRaw()`
(brain only, `RAW_OK = config/...|prompts/...`) দিয়ে এটা edit করা যাবে না।
নতুন ফাইল `dashboard/src/niches.js` ইঞ্জিন repo-তে সরাসরি লেখে।

## 1. `dashboard/src/index.js` — route যোগ করো
`settings` import-এর পাশে:
```js
import { listNiches, setNicheEnabled } from "./niches.js";
```
routes-এ যোগ করো (POST /api/dispatch-এর কাছে):
```js
"GET /api/niches": async (env) => listNiches(env),
"POST /api/niches/toggle": async (env, req, b) => setNicheEnabled(env, b.id, b.enabled),
```
`b.id` / `b.enabled` validate করা হয় `niches.js`-এ (id regex + boolean)।

## 2. `dashboard/src/github.js` — WORKFLOWS-এ যোগ করো
```js
export const WORKFLOWS = ["hourly", "deploy", "validate-config", "setup", "readiness", "llm-check", "hourly-niches", "enable-niche"];
```
না করলে dashboard থেকে `hourly-niches` dispatch করা যাবে না।

## 2b. Toggle-এ enable workflow dispatch (already in niches.js)
`setNicheEnabled()` এখন enable করলে `dispatch(env, "enable-niche", { niche, mode: "auto" })`
চালায় — তাই উপরের WORKFLOWS-এ `"enable-niche"` থাকতেই হবে, নাহলে dispatch 400 দেবে।
Disable করলে কোনো workflow চলে না।

## 3. যা করো না
- `RAW_OK`-এ `niches.yaml` যোগ করো না — সেটা brain-এর `config/` পথ ধরে ভুল repo-তে লিখত।
- Toggle-এ validation ছাড়া `writeRaw` ব্যবহার করো না (audit-এর bypass বাগ)।
- Toggle করলেই সাইট তৈরি হয় — enable-niche.yml নতুন brain repo বানায়
  (GH_REPO_CREATE_TOKEN), seed করে, Pages project বানায় (setup_check.py /
  deploy_sites.py) আর deploy করে। Shared fallback চাইলে setup_niche.py --shared দেখো।
  যা এখনো হাতে লাগে: প্রথমবারের engine/brain token গুলো (FIRST_RUN ধাপ ২-৩),
  custom domain / AdSense / affiliate — এগুলো কেনা/আবেদন, কোড নয়।
