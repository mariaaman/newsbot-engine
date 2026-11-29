# কোয়ালিটি — সাপ্তাহিক চেক আর evergreen তাজা রাখা (v3.4, বাংলা)

## ১. সাপ্তাহিক রিপোর্ট — প্রতি রবিবার, অটোমেটিক
`.github/workflows/weekly-quality.yml` প্রতি রবিবার 06:00 UTC-তে চলে। এটা **শুধু
রিপোর্ট** — কিছু ছাপে না, কিছু বদলায় না, deploy করে না।

কী করে:
- নতুন আর্টিকেলগুলোর মধ্য থেকে **৫টা** নমুনা নেয় (`scripts/weekly_quality.py`)
- প্রতিটার ভাষা, slug, শব্দ সংখ্যা, সোর্সের `[S#]` সংখ্যা, AI-disclosure আছে কিনা,
  আর একই টাইটেল দুবার ছাপা হয়েছে কিনা — লিখে দেয়
- গত ৭ দিনে কয়টা reject হয়েছে আর top কারণগুলো (যেমন `unsupported_number`) লিখে দেয়

রিপোর্ট যায় `brain/state/quality-report.md`-এ। তোমার কাজ: **সপ্তাহে একবার ওই
৫টা আর্টিকেল পড়ো** — সংখ্যা আর নামগুলো সোর্সে আছে কিনা, টাইটেল শরীরের সাথে মিলে
কিনা দেখো। কোনো কারণ বারবার আসলে (যেমন `unsupported_number` বাড়ছে) সেটা লেখক
মডেলের সমস্যা — তখন জানিও।

হাতে চালাতে চাইলে: Actions → weekly-quality → Run workflow। লোকালে:
```bash
python scripts/weekly_quality.py --brain brain            # শুধু দেখো
python scripts/weekly_quality.py --brain brain --write    # state/quality-report.md-এ লেখো
```

## ২. Evergreen তাজা রাখা — দাম পুরনো হলে ধরা
`scripts/evergreen_check.py` ৩০ দিনের পুরনো আর্টিকেলগুলোর মধ্যে যেগুলোতে দাম/অফারের
কথা আছে (৳, $, BDT, "দাম", "price") সেগুলো flag করে। দাম নিজে থেকে বদলায় না —
flag মানে শুধু "মানুষ যাচাই করো"।

```bash
# নিউজ brain:
python scripts/evergreen_check.py --brain brain
# একটা আলাদা নিশের brain (প্রতিটা নিশের আলাদা repo, তাই ওই নিশের checkout দাও):
python scripts/evergreen_check.py --brain /path/to/byteloom-brain-tech-gadgets --niche tech-gadgets
# শুধু shared-brain layout-এ (niches/<id>/ ভেতরে content থাকলে):
python scripts/evergreen_check.py --brain brain --all
```

এটা hourly workflow-তে যোগ করা হয়নি — ইচ্ছে করেই। দাম যাচাই মানুষের কাজ,
অটোমেটিক run-এর কাজ না। মাসে একবার চালালেই যথেষ্ট।

## ৩. নিউজ brain-এর config প্যাচ (আলাদা ফোল্ডার)
`news-brain-quality-patch/` দেখো — শুধু `clustering.embedding_threshold` 0.74 → 0.78
বদলেছে, duplicate গল্প কমাতে। বাকি সব আগের মতো। ওখানকার README-QUALITY-BN.md-তে
বসানোর নিয়ম আর একটা সত্যি কথা লেখা আছে (`min_confirmed_facts: 1` আগেই ছিল)।
