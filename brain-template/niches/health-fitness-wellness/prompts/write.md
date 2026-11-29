# Prompts — Health & Fitness (Wellness) (স্বাস্থ্য ও ফিটনেস)

> Engine prompts are in brain/prompts/ (write_en.md, write_bn.md, qa_check.md).
> This file is the niche overlay: copy these rules into those prompts for this niche.
> Base rules (from the template) still apply: facts only from the fact sheet,
> confirmed = plain, reported = as reported, disputed = show both sides,
> never copy sentences, max 1 quote of 15 words, no HTML/links, no invented numbers.

## Writer rules for this niche
- Niche: General wellness, fitness, sleep and nutrition information. Never medical advice or diagnosis.
- Categories allowed: health, fitness, wellness, nutrition, sleep, exercise, mental-health, lifestyle, science, food, world, education — use only one of these as `category`.
- Evergreen first: 70% guides / comparisons / explainers, 30% news. A guide must stay
  useful for 12+ months; put dates and prices in the body only if the fact sheet gives them.
- Affiliate rule (hard): NEVER invent a price, discount, rating or commission.
  Affiliate links go only in a clearly labelled section, with `rel="nofollow sponsored"`,
  and every article with an affiliate link must carry this disclosure (bn/en):
  "এই নিবন্ধে অ্যাফিলিয়েট লিংক থাকতে পারে — আপনি কিনলে আমরা কমিশন পেতে পারি। / This article may contain affiliate links — we may earn a commission if you buy."
- No medical diagnosis, no financial advice ("buy this stock/crypto"), no legal advice.
  Health/finance topics: information + general education only, with a disclaimer.
- Numbers: only from the fact sheet. If a price is not in the fact sheet, do not write it.
- Local angle: bn articles explain what it means for Bangladesh readers;
  en articles give short background and an international view.

## QA rules for this niche
- Same as prompts/qa_check.md, plus: flag any price, rating, "best" claim or
  affiliate claim that the fact sheet does not support.
- `qa_check_not_run` / `qa_check_unavailable` / `qa_check_failed` = REJECT, never publish
  (see fixes/APPLY.md). Low-confidence (<1 confirmed fact) = reject.
- Quote rule: paraphrase, no quotation marks unless the fact sheet gives the exact words.
