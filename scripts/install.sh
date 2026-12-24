#!/usr/bin/env bash
# First-time installation on a Linux VPS: checks Docker, creates .env with generated secrets,
# builds the image and starts the stack. Never prints secrets to the terminal.
# shellcheck source=lib.sh
source "$(dirname "$0")/lib.sh"
command -v docker >/dev/null || die "Docker is not installed. See docs/INSTALL_VPS.md"
"${DC[@]}" version >/dev/null || die "Docker Compose v2 is required"
umask 077
if [[ ! -f .env ]]; then
  cp .env.example .env
  rnd() { head -c "$1" /dev/urandom | base64 | tr -d '\n=+/' | cut -c1-"$2"; }
  set_kv() { sed -i "s|^$1=.*|$1=$2|" .env; }
  set_kv MASTER_KEY "$(head -c 32 /dev/urandom | base64 | tr -d '\n')"
  set_kv WEBHOOK_SECRET "$(rnd 64 64)"
  set_kv POSTGRES_PASSWORD "$(rnd 48 40)"
  set_kv BACKUP_PASSPHRASE "$(rnd 48 40)"
  read -r -s -p "BOT_TOKEN (input hidden): " tok; echo
  [[ "$tok" =~ ^[0-9]{5,12}:[A-Za-z0-9_-]{30,}$ ]] || die "BOT_TOKEN format is invalid"
  set_kv BOT_TOKEN "$tok"; unset tok
  read -r -p "Admin Telegram IDs (comma separated): " admins
  [[ "$admins" =~ ^[0-9]+(,[0-9]+)*$ ]] || die "ADMIN_IDS must be numeric IDs"
  set_kv ADMIN_IDS "$admins"
  read -r -p "Public domain for HTTPS webhook (empty = polling mode): " domain
  # Validated before it reaches sed or the Caddyfile: a hostname only (no scheme, path, port or spaces).
  [[ -z "$domain" || "$domain" =~ ^[A-Za-z0-9]([A-Za-z0-9-]{0,61}[A-Za-z0-9])?(\.[A-Za-z0-9]([A-Za-z0-9-]{0,61}[A-Za-z0-9])?)+$ ]] \
    || die "Domain must be a plain hostname such as pay.example.com (no https://, path or port)"
  if [[ -n "$domain" ]]; then
    set_kv PUBLIC_DOMAIN "$domain"; set_kv WEBHOOK_PUBLIC_URL "https://$domain"; set_kv BOT_MODE webhook
  else
    set_kv BOT_MODE polling
  fi
  read -r -s -p "Toncenter API key (recommended, input hidden, empty to skip): " tk; echo
  if [[ -n "$tk" ]]; then
    [[ "$tk" =~ ^[A-Za-z0-9_-]{16,128}$ ]] || die "Toncenter API key has an unexpected format"
    set_kv TONCENTER_API_KEY "$tk"
  fi
  unset tk
  chmod 600 .env
  log ".env created (mode 600). Back up MASTER_KEY and BACKUP_PASSPHRASE in a password manager NOW."
fi
mkdir -p backups
# Container runs as non-root uid/gid 10001 with cap_drop: ALL; ensure ./backups is writable by it.
if [[ "$(id -u)" -eq 0 ]]; then
  chown 10001:10001 backups
  chmod 700 backups
elif command -v sudo >/dev/null 2>&1 && sudo -n true 2>/dev/null; then
  sudo chown 10001:10001 backups
  sudo chmod 700 backups
else
  chmod 770 backups 2>/dev/null || true
  log "NOTE: ensure ./backups is writable by container uid 10001 (e.g. sudo chown 10001:10001 backups && chmod 700 backups)."
fi
log "Building image..."
"${DC[@]}" build
"$(dirname "$0")/start.sh"
