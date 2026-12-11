#!/usr/bin/env bash
# privacy-audit.sh — generic anti-leak gate for this repository.
#
# The repository is a personal project: it must not carry private network
# addresses, hardware identifiers, credentials, personal contact data or
# absolute local paths. Any match fails the gate.
#
# Usage: ./scripts/privacy-audit.sh [repo-root]   (default: cwd)

set -uo pipefail
ROOT="${1:-.}"
cd "$ROOT" || exit 1

FAIL=0
HITS=""

check() { # check <description> <extended-regex>
  local label="$1"
  shift
  local out
  out=$(git grep -I -n -E "$1" -- . \
    ":(exclude)scripts/privacy-audit.sh" \
    ":(exclude).github" 2>/dev/null)
  if [ -n "$out" ]; then
    FAIL=1
    HITS+="--- $label ---"$'\n'"$out"$'\n'
  fi
}

echo "== privacy-audit: tracked tree of $ROOT =="

# 1) Private network addresses
check "private IP 192.168.x.x" "192\.168\.[0-9]+\.[0-9]+"
check "private IP 10.x.x.x"    "\b10\.[0-9]+\.[0-9]+\.[0-9]+\b"
check "private IP 172.16-31.x" "\b172\.(1[6-9]|2[0-9]|3[01])\.[0-9]+\.[0-9]+\b"

# 2) Hardware identifiers
check "MAC address with colons" "\b[0-9A-Fa-f]{2}(:[0-9A-Fa-f]{2}){5}\b"

# 3) Workstation hostnames
check "workstation hostname" "DESKTOP-[A-Z0-9]+"

# 4) Personal contact data
check "personal phone" "\+54[0-9 ()-]{6,}"
check "absolute home path" "/home/[a-z]|C:\\\\Users|~/"

# 5) Credentials
check "API key or token" "sk-[A-Za-z0-9]{16,}|ghp_[A-Za-z0-9]{20,}|xox[abp]-|BEGIN (RSA|OPENSSH) PRIVATE KEY"

# 6) Any email except the GitHub noreply address
EMAILS=$(git grep -I -n -E "[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}" -- . \
  ":(exclude)scripts/privacy-audit.sh" \
  ":(exclude).github" 2>/dev/null \
  | grep -v "users.noreply.github.com" || true)
if [ -n "$EMAILS" ]; then
  FAIL=1
  HITS+="--- email other than GitHub noreply ---"$'\n'"$EMAILS"$'\n'
fi

if [ -n "$HITS" ]; then
  echo ""
  echo "PRIVACY GATE: FAIL — sensitive matches detected:"
  echo "$HITS"
  echo "Do not push. Fix the content before publishing."
  exit 1
fi

echo "OK: no sensitive matches in $(git ls-files | wc -l) tracked files."
exit 0
