# parse_ts() এখন None ফেরায় — বাকি caller-দের অবস্থা (সত্যি কথা)

`newsbot/models.py` patched: খালি/ভুল timestamp-এ `parse_ts()` এখন `ValueError` না ছুড়ে
`None` ফেরায়। যেসব caller `None` ধরতে পারে না, তাদের অবস্থা:

| Caller | অবস্থা |
|---|---|
| `state.py` load_stories / load_cooldowns / new_today / updates_today | ঠিক করা হয়েছে (এই overlay-তেই patched full copy আছে) |
| `qa.py` fact_vocab | ঠিক করা হয়েছে (এই overlay-তেই patched full copy আছে) |
| `publish.py` _as_dt | আগে থেকেই ঠিক — `try/except ValueError` + `None` ফেরায় |
| `gate.py:103` `last = parse_ts(story.last_updated or story.first_seen)` | **আর crash করে না**, কারণ `load_stories()` এখন unparseable timestamp-ওয়ালা story আগেই skip করে দেয়। কিন্তু story হাতে বানানো হলে (test/fixture) এখনো `now - last` এ `TypeError` হতে পারে — তাই `gate.py` তে এই লাইনটা এভাবে guard করো: `last = parse_ts(...) or now` |
| `stories.py:17` `last_news()` | একই কথা — stored state এখন validated, তাই run-এ crash হবে না। হাতে বানানো Story-তে `or utcnow()` guard করো |

সারাংশ: আসল run-এ (stored state থেকে) crash-এর পথ বন্ধ। শুধু test/fixture-এ হাতে Story বানালে উপরের ২ লাইনে guard লাগবে।
