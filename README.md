<p align="center">
  <img src="docs/assets/logo.svg" alt="Ton Gram Payment Logo" width="96" height="96">
</p>
<p align="center">
  <img src="docs/assets/banner.svg" alt="Ton Gram Payment — identity-verified crypto payments inside Telegram" width="100%">
</p>

<p align="center">
  <a href="https://github.com/Aryasamadi/Ton-Gram-Payment/actions/workflows/ci.yml"><img alt="CI" src="https://github.com/Aryasamadi/Ton-Gram-Payment/actions/workflows/ci.yml/badge.svg"></a>
  <img alt="Python" src="https://img.shields.io/badge/python-3.11%20%7C%203.12-3776AB">
  <img alt="PostgreSQL" src="https://img.shields.io/badge/PostgreSQL-16-336791">
  <img alt="Docker" src="https://img.shields.io/badge/deploy-Docker%20Compose-2496ED">
  <img alt="Languages" src="https://img.shields.io/badge/UI-fa%20%C2%B7%20en%20%C2%B7%20ru%20%C2%B7%20ar-0098EA">
</p>

<p align="center">
  <a href="#-overview">Overview</a> ·
  <a href="#-features">Features</a> ·
  <a href="#-quick-install-vps">Install</a> ·
  <a href="#%EF%B8%8F-configuration">Configuration</a> ·
  <a href="#%EF%B8%8F-running">Running</a> ·
  <a href="#-updating">Updating</a> ·
  <a href="#-backups">Backups</a> ·
  <a href="#-security">Security</a> ·
  <a href="#-contributing">Contributing</a> ·
  <a href="#-license">License</a>
</p>

---

## 📖 Overview

**Ton Gram Payment** is a self-hosted Telegram bot for receiving crypto payments with a payer identity you can prove.
A recipient verifies their wallet, creates a payment link, and shares it. The payer opens the link in Telegram and pays.
The bot then checks the **finalized transaction on the blockchain** before telling both sides the result.

- **Non-custodial:** the bot never asks for a private key or seed phrase, never holds funds, and never signs or sends a transaction.
- **Source of truth:** the final on-chain transaction, never a wallet's reply or a Telegram message.
- **Supported assets:** TON, USDT on TON, TRX and USDT (TRC-20) on TRON.
- **Interface languages:** Persian, English, Russian and Arabic, per user.

## ✨ Features

| | |
|---|---|
| 💳 **Payment links & Promo codes** | Fixed or open amount, priced in crypto or USD, with atomic merchant discount/promo codes (`max_uses`, expiry), limited seats, and HTTPS `return_url`. |
| 💎 **Telegram Mini App (`TonGram`)** | Liquid-glass Telegram WebApp (`/app`, wired to Telegram's Menu button via HMAC-verified `initData`) with live wallet portfolio balances, interactive 7/30-day revenue charts, live market prices, **POS Keypad Mode**, **In-App TON Connect 2.0 Send & Swap** (sign native TON/USDT transfers & STON.fi swaps directly inside the Mini App, with Tonkeeper/MyTonWallet/DeDust fallback), 1-tap synced history cleanup, and a collapsible **Advanced** developer section. |
| ⚡ **Telegram Inline Mode** | Type `@YourBot 10 TON`, `@YourBot $25`, or `@YourBot 5 USDT` in any Telegram chat to send an instant payment card without leaving the conversation (enable once in `@BotFather` → *Bot Settings* → *Inline Mode*). |
| 🎁 **Public Donate / Support Pages** | Creator-friendly glassy donate pages (`/d/<slug>` & `/start d_<slug>`) with preset amounts, custom crypto/USD amounts, bio, and 0% bot fee. |
| 🖼 **Verified Receipt Cards (SVG / PNG)** | Branded, privacy-safe on-chain receipt cards (`/api/o/<tracking>/receipt.svg`) with embedded verification QR and 1-tap 2× PNG download in Mini App, Web Checkout, and Bot. |
| 🔌 **Merchant API & Webhooks** | Generate AES-256-GCM encrypted Bearer API keys (`/api/v1/*`, revealable by owner) and SSRF-safe, HMAC-SHA256 signed webhooks ([Merchant API guide](docs/MERCHANT_API.md)), plus one-line website checkout (`/checkout.js`). |
| 🎟 **VIP Channel Paywall & Subscriptions** | Connect a private Telegram channel/group simply by forwarding a message from it; supports lifetime or timed 30/90-day plans with automatic invites, reminders, and expiry removal. |
| 🪪 **Privacy-First Proven Identity** | Wallet ownership verified via `signData` or micro-payment; counterparties see only your chosen alias by default (opt-in `@username` toggle, never numeric Telegram IDs). |
| ⛓️ **On-chain verification** | Finality, destination, asset, execution status, duplicates and bounces are checked; failover between Toncenter & TonAPI, plus automatic TronGrid system fallback. |
| 📥 **Direct transfers** | Money sent to a user's address without a payment link is reported clearly, naming the sender when they are a bot user with a verified wallet. |
| 🧾 **Analytics, reports & cleanup** | USD value locked at confirmation time, searchable history, 1-tap history cleanup presets synced between Bot & Mini App, Excel reports, and daily summaries. |
| 🛠️ **Admin panel in Telegram** | Users, payments, providers and API keys (encrypted), support tickets, system events, broadcasts — in the admin's language. |
| 🔒 **Hardened by default** | Secrets encrypted with AES-256-GCM, gzip HTTP compression, append-only audit log, read-only non-root containers, encrypted backups, internal `/healthz` and Prometheus `/metrics`. |
| 🔁 **Reliable worker** | PostgreSQL job queue with leases, retries with backoff, scan cursors and reconciliation, so a restart never loses a payment. |

## 🚀 Quick install (VPS)

**Requirements:** a Linux server (Ubuntu 22.04/24.04 or Debian 12; 1 vCPU, 1 GB RAM, 10 GB disk) and a bot token from
[@BotFather](https://t.me/BotFather). You also need your numeric Telegram ID for the admin account
(for example from [@userinfobot](https://t.me/userinfobot)).

**1. Install Docker and Git** (skip if already installed):

```bash
curl -fsSL https://get.docker.com | sudo sh
sudo apt-get install -y git
sudo usermod -aG docker "$USER" && newgrp docker
```

**2. Download and install:**

```bash
sudo mkdir -p /opt/ton-gram-payment && sudo chown "$USER" /opt/ton-gram-payment
git clone https://github.com/Aryasamadi/Ton-Gram-Payment.git /opt/ton-gram-payment
cd /opt/ton-gram-payment
chmod +x scripts/*.sh
./scripts/install.sh
```

`install.sh` creates `.env` (mode `600`) with freshly generated secrets, then asks for:

| Prompt | What to enter |
|---|---|
| `BOT_TOKEN` | The token from @BotFather (input is hidden). |
| Admin Telegram IDs | One or more numeric IDs, comma separated. |
| Public domain | Leave **empty** for polling mode (no open ports needed), or enter a domain for HTTPS webhook mode. |
| Toncenter API key | Recommended (input hidden); leave empty to skip. |

It then builds the image, runs the database migrations and starts all services.
Open your bot in Telegram and send `/start`.

> [!TIP]
> To enable **Inline Mode** (`@YourBot 10 TON` in any chat), open [@BotFather](https://t.me/BotFather) → `/mybots` → your bot → **Bot Settings** → **Inline Mode** → **Turn on** (optional placeholder: `10 TON or $25`).

> [!IMPORTANT]
> Copy `MASTER_KEY` and `BACKUP_PASSPHRASE` from `.env` into a password manager **outside the server** right away.
> Without them, stored API keys and backups cannot be decrypted.

**Webhook, Mini App & Web Checkout with HTTPS (optional):** point a domain's DNS `A` record at the server and open ports `80` and `443`.
Enter the domain at the prompt. Caddy then obtains a Let's Encrypt certificate automatically and exposes only `/telegram/webhook`, the Telegram Mini App (`/app`, `/app/*`, `/api/app/*`, `/tonconnect-manifest.json`, `/icon.svg`), Web Checkout & Donate (`/p/*`, `/o/*`, `/d/*`, `/api/o/*`, `/checkout.js`), and Merchant API (`/api/v1/*`).

**Other servers:** anything that runs Docker Engine with Compose v2 works the same way: cloud VMs, a home server, or Docker Desktop for local testing.
Behind your own reverse proxy (e.g. Nginx), proxy `/telegram/webhook`, `/app`, `/app/*`, `/api/app/*`, `/p/*`, `/o/*`, `/d/*`, `/api/o/*`, `/checkout.js`, `/tonconnect-manifest.json`, `/icon.svg`, and `/api/v1/*` to `127.0.0.1:8080` and leave Caddy off.
See [docs/INSTALL_VPS.md](docs/INSTALL_VPS.md) for details.

## ⚙️ Configuration

All settings live in `.env` (see [`.env.example`](.env.example) for every option with comments). The most important ones:

| Variable | Default | Purpose |
|---|---|---|
| `BOT_TOKEN` | — | Telegram bot token. |
| `ADMIN_IDS` | — | Comma-separated numeric Telegram IDs of admins. |
| `BOT_MODE` | `webhook` | `webhook` (HTTPS) or `polling` (set automatically by the installer). |
| `PUBLIC_DOMAIN` | — | Domain for HTTPS webhook mode. |
| `TONCENTER_API_KEY` | — | Strongly recommended; without it Toncenter allows about 1 request per second. |
| `TRONGRID_API_KEY` | — | Strongly recommended for TRON payments. |
| `ENABLED_ASSETS` | `TON,USDT_TON,TRX,USDT_TRON` | Assets users can create links in. |
| `CONFIRMATION_QUORUM` | `1` | `2` requires a second provider (TonAPI) to agree before confirming. |
| `MIN_AMOUNT_NANO` | `100000000` | Lowest order amount (0.1 TON). |
| `DB_POOL_MAX` | `10` | PostgreSQL connections per process. |
| `RETENTION_DAYS` | `90` | Operational data older than this is purged daily; financial records are never deleted. |

Provider API keys can also be added or replaced later from the admin panel (🔌), encrypted and without a restart.
After editing `.env`, apply the changes with `./scripts/start.sh`.

## ▶️ Running

| Task | Command |
|---|---|
| Start / apply config changes | `./scripts/start.sh` |
| Stop | `./scripts/stop.sh` |
| Follow logs | `./scripts/logs.sh` |
| Service status and health | `docker compose ps` |
| Run migrations manually | `./scripts/migrate.sh` (or `--check`) |

Services restart automatically (`unless-stopped`), logs are rotated, and containers run read-only as a non-root user.
Open the admin panel in Telegram with `/admin` from an account listed in `ADMIN_IDS`.

## 🔄 Updating

```bash
cd /opt/ton-gram-payment
./scripts/update.sh
```

`update.sh` takes an encrypted backup first, pulls the latest code (`git pull --ff-only`), rebuilds the image and restarts.
New database migrations run automatically. Read [CHANGELOG.md](CHANGELOG.md) before upgrading.

> [!WARNING]
> **2.0.0 is not compatible with 1.x installations** (project renamed; new database name and backup format).
> Start fresh: in the old folder run `docker compose down -v`, then install 2.0.0 as above.

## 💾 Backups

```bash
./scripts/backup.sh                                              # create an encrypted backup in ./backups
./scripts/restore.sh backups/tongrampayment-YYYYmmdd-HHMMSS.dump.enc  # restore (replaces current data)
```

Backups are `pg_dump` archives encrypted with AES-256-GCM using `BACKUP_PASSPHRASE`; the 30 most recent are kept.
Schedule a daily backup with cron (`crontab -e`):

```cron
30 3 * * * /opt/ton-gram-payment/scripts/backup.sh >> /var/log/ton-gram-payment-backup.log 2>&1
```

Copy `backups/` off the server regularly (for example with `scp` or `rclone`); a backup is useless without its passphrase.
Moving to a new server is covered in [docs/INSTALL_VPS.md](docs/INSTALL_VPS.md).

## 🔐 Security

- `.env` is never committed and is created with mode `600`; secrets are never printed by the installer.
- Provider API keys are stored encrypted (AES-256-GCM) with a key from `MASTER_KEY`; keys can be rotated.
- The Telegram webhook rejects requests without the secret token; only `/telegram/webhook`, Web Checkout / Mini App (`/p/*`, `/o/*`, `/checkout.js`), and Merchant API (`/api/v1/*`) are exposed publicly (health and Prometheus `/metrics` stay on loopback).
- Payments are confirmed only from finalized on-chain data; no payment is ever confirmed by amount or time alone.
- CI runs Ruff, Bandit, ShellCheck, dependency vulnerability audits and the full test suite on every pull request.

Threat model and controls: [docs/SECURITY.md](docs/SECURITY.md).
Please report vulnerabilities **privately** through
[GitHub security advisories](https://github.com/Aryasamadi/Ton-Gram-Payment/security/advisories/new), not in public issues.

## 🤝 Contributing

Contributions are welcome. To set up a development environment:

```bash
git clone https://github.com/Aryasamadi/Ton-Gram-Payment.git && cd Ton-Gram-Payment
python3 -m venv .venv && . .venv/bin/activate
pip install -r requirements-dev.txt
PYTHONPATH=src python -m unittest discover -s tests -t . -v   # tests run on a simulated chain, no network needed
ruff check src tests
```

- Open one pull request per change, with tests; CI must be green before merging.
- User-facing texts are written in Persian in the code and translated in `src/tongrampayment/i18n/` (see [docs/I18N.md](docs/I18N.md)).
- Never commit secrets, tokens or `.env` files.

Further reading: [merchant API & webhooks](docs/MERCHANT_API.md) · [architecture](docs/ARCHITECTURE.md) · [payment flow](docs/PAYMENT_FLOW.md) ·
[database](docs/DATABASE.md) · [admin panel](docs/ADMIN_PANEL.md) · [TRON](docs/TRON.md) · [USDT on TON](docs/USDT_TON.md) ·
[mainnet testing](docs/MAINNET_TESTING.md) · [troubleshooting](docs/TROUBLESHOOTING.md) · [known limitations](docs/KNOWN_LIMITATIONS.md)

## 📄 License

Released under the [MIT License](LICENSE). Copyright (c) 2026 Aryasamadi.

This software is provided "as is", without warranty. You are responsible for operating it and for complying with the laws that apply to you.
