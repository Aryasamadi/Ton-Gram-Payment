# Ton Gram Payment — ربات تلگرامی پرداخت ارز دیجیتال با هویت قابل‌اثبات

ربات تلگرامی مستقل برای ثبت کاربران، مدیریت کیف پول‌ها، ساخت لینک پرداخت با **آدرس ثابت دریافت‌کننده**،
پرداخت از طریق **Telegram Widgets** (کیف پول داخلی تلگرام / Telegram Money)، **تأیید مستقل روی بلاکچین TON** و
صدور رسید دوطرفه — به‌همراه پنل مدیریت کامل داخل خود تلگرام.

**نسخه:** 1.8.0 · **ارزها:** ارز TON، تتر (USDT) روی TON، ارز TRX و تتر (USDT) روی ترون (TRC-20) · **زبان‌ها:** فارسی، انگلیسی، روسی، عربی

> ربات هرگز کلید خصوصی یا عبارت بازیابی نمی‌گیرد، پول کسی را نگه نمی‌دارد و هیچ تراکنشی امضا یا ارسال نمی‌کند.
> منبع نهایی تأیید هر پرداخت، تراکنش نهایی‌شده روی بلاکچین است؛ نه پاسخ کیف پول و نه پیام تلگرام.

## ویژگی‌های اصلی
- پرداخت با Widget در چت خصوصی (Bot API 10.5: `sendWidget`، `widget_query`، `answerWidgetQuery`، `editMessageWidgetData`)
- اتصال **اثبات‌شده** Telegram ID ↔ کیف پول فرستنده فقط برای پرداخت‌هایی که `sent_transaction` آن از تلگرام رسیده و
  زنجیرهٔ `msg_hash → تراکنش فرستنده → پیام خروجی → تراکنش گیرنده` روی بلاکچین تطبیق داده شده است
- تأیید کنترل کیف پول با `signData` و challenge یکبارمصرف (domain، timestamp، StateInit، کلید عمومی روی زنجیره)
- روش جایگزین Tonkeeper / `ton://transfer` با Comment؛ هویت تلگرامی این روش «اثبات‌نشده» ثبت می‌شود
- State Machine کامل: Created، Awaiting Payment، Submitted، Pending Verification، Confirmed، Underpaid، Overpaid،
  Duplicate، Failed، Bounced، Expired، Anonymous، Manual Review
- Worker پایدار با صف کار در PostgreSQL، Retry با Backoff، Failover بین Providerها، Reconciliation و Cursor
- Token سرویس‌ها با AES-256-GCM و Master Key محیطی رمز می‌شوند؛ Audit Log فقط-افزودنی
- Docker Compose، نصب یک‌مرحله‌ای، Backup رمزنگاری‌شده، Restore و راهنمای مهاجرت VPS
- شبکهٔ ترون: ارز TRX و تتر TRC-20 با تأیید فقط از داده‌های solidified و رویداد قرارداد رسمی Tether
- رابط کاربری تک‌پیامی: هر دکمه همان پیام را ویرایش می‌کند، هر صفحه دکمهٔ بازگشت دارد، فهرست‌ها شش‌تایی‌اند و
  خطاهای کوتاه به‌صورت پنجرهٔ وسط چت نمایش داده می‌شوند
- تاریخچهٔ پرداخت با جستجو (کد رهگیری، نام، `@username`، شناسهٔ عددی) و دکمهٔ مشاهدهٔ تراکنش در اکسپلورر
- `/man` برای ارتباط با مدیریت (یک پیام باز برای هر کاربر، پاسخ با تأیید)
- پنل مدیر چهارزبانه (به زبان انتخابی هر مدیر) با منوی پرداخت دوصفحهای و چیدمان ۲×۲
- کلید API هر شبکه از پنل مدیر (Toncenter/TonAPI برای TON، TronGrid برای ترون)، رمزنگاری‌شده و بدون Restart
- حداقل مبلغ هر سفارش ۰٫۱ واحد ارز؛ پاک‌سازی روزانهٔ داده‌های عملیاتی (هرگز داده‌های مالی)
- **مدیریت دارایی و دریافتی‌ها (1.7.0):** قیمت لینک به دلار، معادل دلاری هر پرداخت با نرخ زمان پرداخت، گزارش Excel با انتخاب بازه،
  خلاصهٔ روزانهٔ دریافتی‌ها (فقط وقتی دریافتی بوده)، موجودی کیف پول‌های تأییدشده در «پروفایل من»، پاکسازی تاریخچهٔ خود کاربر
  (تکی یا بازهٔ تاریخ) و پیام همگانی از پنل مدیر
- تأیید کاملاً خودکار پرداخت‌ها بدون مدیر (1.6.0)؛ یک پیام کوتاه برای هر نتیجه با دکمهٔ «جزئیات»
- GitHub Actions: Lint، تست واحد/سناریو، تست با PostgreSQL واقعی، بررسی آسیب‌پذیری، ساخت Image و ZIP

## شروع سریع (VPS لینوکس)
```bash
unzip ton-gram-payment-1.8.0.zip && cd ton-gram-payment
./scripts/install.sh        # .env را با Secretهای تصادفی می‌سازد و سرویس‌ها را بالا می‌آورد
./scripts/logs.sh           # مشاهدهٔ Log
```
جزئیات: [docs/INSTALL_VPS.md](docs/INSTALL_VPS.md)

## مستندات
| فایل | موضوع |
|---|---|
| [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md) | معماری، انتخاب زبان (Rust یا Python) و دلیل آن |
| [docs/PAYMENT_FLOW.md](docs/PAYMENT_FLOW.md) | جریان پرداخت، قالب Queryها، قواعد تأیید، State Machine |
| [docs/DATABASE.md](docs/DATABASE.md) | جداول، Constraintها، سیاست نگهداری داده |
| [docs/ADMIN_PANEL.md](docs/ADMIN_PANEL.md) | راهنمای پنل مدیریت |
| [docs/INSTALL_VPS.md](docs/INSTALL_VPS.md) | نصب، Webhook/HTTPS، مهاجرت، تغییر Token، بازیابی |
| [docs/GITHUB_ACTIONS.md](docs/GITHUB_ACTIONS.md) | راه‌اندازی CI و Secrets |
| [docs/MAINNET_TESTING.md](docs/MAINNET_TESTING.md) | آزمایش واقعی Mainnet با مبلغ بسیار کم |
| [docs/SECURITY.md](docs/SECURITY.md) | مدل تهدید و کنترل‌های امنیتی |
| [docs/TROUBLESHOOTING.md](docs/TROUBLESHOOTING.md) | رفع خطا |
| [docs/KNOWN_LIMITATIONS.md](docs/KNOWN_LIMITATIONS.md) | محدودیت‌های شناخته‌شده |
| [docs/TEST_REPORT.md](docs/TEST_REPORT.md) | گزارش شفاف تست‌ها |
| [docs/USDT_TON.md](docs/USDT_TON.md) | تتر (USDT) روی TON: فعال‌سازی و آزمایش Mainnet |
| [docs/TRON.md](docs/TRON.md) | شبکهٔ ترون: ارز TRX و تتر TRC-20، کلید TronGrid |
| [docs/I18N.md](docs/I18N.md) | چندزبانه و قاعدهٔ راست‌به‌چپ |
| [docs/SOURCES.md](docs/SOURCES.md) | مستندات رسمی بررسی‌شده |

## ساختار پروژه
```
ton-gram-payment/
├── src/tongrampayment/            # نام داخلی بستهٔ Python (برای سازگاری استقرار تغییر نکرد)
│   ├── ton/            # آدرس، Cell/BoC، Comment، StateInit، signData، Providerها (Toncenter v3, TonAPI v2)
│   ├── tron/           # آدرس ترون، کلاینت TronGrid، خواندن انتقال‌ها
│   ├── i18n/           # ترجمه‌های انگلیسی، روسی و عربی
│   ├── payments/       # State Machine، قواعد تأیید (pure)، تصمیم‌گیری، موتور پرداخت
│   ├── store/          # PostgreSQL (asyncpg) + نسخهٔ حافظه‌ای برای تست
│   ├── telegram/       # کلاینت مستقیم Bot API و HTML ویجت‌ها
│   ├── bot/            # Handlerها، متن‌ها، پنل مدیریت
│   ├── services/       # تأیید کیف پول، رسید، قیمت دلار، موجودی، گزارش Excel، خلاصهٔ روزانه، پیام همگانی
│   ├── tools/          # Backup رمزنگاری‌شده، چرخش کلید، ابزار تأیید زنده
│   ├── worker.py       # Monitor Worker
│   └── app.py          # راه‌اندازی Bot (Webhook/Polling) و Worker
├── migrations/         # Migrationهای SQL نسخه‌بندی‌شده
├── tests/              # 312 تابع تست (سناریوهای موتور در CI روی PostgreSQL هم دوباره اجرا می‌شوند)
├── scripts/            # install/start/stop/backup/restore/update/release
├── deploy/Caddyfile    # HTTPS خودکار
├── .github/workflows/  # CI، Release، تست زنده Provider، تأیید دستی Mainnet
├── Dockerfile, docker-compose.yml, .env.example
└── docs/
```

## دستورات CLI
```
python -m tongrampayment bot | worker | migrate [--check] | healthcheck bot|worker
python -m tongrampayment backup create | restore FILE | verify FILE
python -m tongrampayment gen-secrets | rotate-master-key
python -m tongrampayment provider-smoke --account ADDR          # فقط خواندنی، داده واقعی
python -m tongrampayment verify-tx --msg-hash .. --wallet .. --recipient .. --amount-nano .. --comment ..
```
