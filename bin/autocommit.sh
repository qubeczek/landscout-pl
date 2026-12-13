#!/usr/bin/env bash
# Automatyczny commit + push zmian w kodzie (uruchamiany co 1 h przez timer systemd
# landscout-autocommit.timer). Dane prywatne (oferty, zdjęcia, .env, profil FB) są w .gitignore,
# więc nie trafiają do repo. Gdy nie ma zmian, nic nie robi.
set -euo pipefail
cd "$(dirname "$0")/.."

git_dir=$(git rev-parse --git-dir)
# nie wchodź w drogę trwającemu merge/rebase/cherry-pick
for f in MERGE_HEAD REBASE_HEAD CHERRY_PICK_HEAD rebase-merge rebase-apply; do
  [ -e "$git_dir/$f" ] && { echo "autocommit: trwa operacja git ($f) — pomijam"; exit 0; }
done

branch=$(git symbolic-ref --short HEAD 2>/dev/null) || { echo "autocommit: odłączony HEAD — pomijam"; exit 0; }

if [ -n "$(git status --porcelain)" ]; then
  git add -A
  # bezpiecznik: nic, co wygląda na sekret, nie idzie do repo
  bad=$(git diff --cached --name-only | grep -E '(^|/)\.env($|\.)|\.pem$|\.key$|id_rsa|fb_cookies|\.fb_profile/' | grep -v '\.env\.example$' || true)
  if [ -n "$bad" ]; then
    git reset -q
    echo "autocommit: wstrzymane — pliki wyglądające na sekrety:"; echo "$bad"; exit 1
  fi
  files=$(git diff --cached --name-only | head -20)
  n=$(git diff --cached --name-only | wc -l)
  git commit -q -m "Auto-commit $(date '+%Y-%m-%d %H:%M') — $n plik(ów)" -m "$files"
  echo "autocommit: zacommitowano $n plik(ów) na $branch"
fi

# wypchnij wszystko, co nie jest jeszcze na origin (także ręczne commity)
if [ -n "$(git log "origin/$branch..$branch" --oneline 2>/dev/null)" ] || ! git rev-parse -q --verify "origin/$branch" >/dev/null; then
  git push -q origin "$branch"
  echo "autocommit: wypchnięto $branch"
fi
