# unzip.yml — DELETE (at the very end, before going live)

## Why (engine/.github/workflows/unzip.yml:22-35)
```yaml
unzip -o -q "$file" -x ".git/*" -d .; rm "$file"; git add -A; git commit -m "Auto extracted zip files"; git push
```
Only `.git/*` is excluded. A zip can overwrite `.github/workflows/*.yml`, `scripts/*.py`,
`.gitignore`, plant symlinks, with no allowlist, no `../` / symlink check, no size/count
limit, no branch/actor restriction. The next run executes it with all secrets.
Push access already implies code execution on main — but a binary zip bypasses diff review.

## User decision (recorded)
The user will delete unzip.yml at the very end. Do it BEFORE the first public/live deploy,
not after — until it is deleted the risk is live.

## Safe replacement spec (only if zip upload is still needed later)
- Replace `unzip` with Python `zipfile`: allowlist expected top-level dirs only
  (e.g. `brain-template/`, `newsbot/`, `site/`), reject `..`, absolute paths, symlinks,
  `.github/`, `*.env`, files > ~50 MB total, > 500 files.
- Require a PR + human review instead of direct push to main; use a token that
  cannot change workflow files.
- Delete the zip after extraction and log the file list (names only, no content).
