"""Modular UI extensions (i18n, CSS, and client-side JS) for the Telegram Mini App.

Provides:
- Infinite bidirectional auto-scrolling & draggable crypto + Top 15 Stocks marquees
- Daily green/red SVG sparklines on every coin and stock card
- Advanced interactive crosshair charts (1H/24H/7D/30D/90D/1Y for crypto; 1D/5D/1M/3M/1Y for stocks)
- Watchlist favorites & client-side price alerts
- RTL-aware horizontal swipe navigation between tabs
- Multi-wallet linking & on-chain micro-payment verification modal (synced with bot)
- Multi-format announcements renderer (ticker, banner, card, popup)
- Full-access Admin Command Center (Overview, Announcements, Users, Payments, Tickets, System/Broadcast)
"""
# ruff: noqa: E501
from __future__ import annotations

EXTRA_I18N: dict[str, dict[str, str]] = {
    "en": {
        "stk_title": "Top 15 Global Stocks", "stk_all": "All Stocks", "stk_err": "Stock prices unavailable",
        "stk_search": "Search symbol or company…",
        "h1": "1H", "d5": "5D", "m1": "1M", "m3": "3M", "y1": "1Y",
        "chart_open": "Open", "chart_avg": "Avg", "chart_vol": "Range",
        "scrub_hint": "Drag across chart to inspect prices",
        "fav_saved": "Saved to watchlist", "fav_removed": "Removed from watchlist", "fav_only": "Watchlist",
        "alert_btn": "Alert", "alert_title": "Price Alert", "alert_ph": "Target USD price",
        "alert_set": "Price alert active", "alert_del": "Alert removed", "alert_hit": "Target reached",
        "add_wallet": "Add Wallet", "w_addr_lbl": "Wallet Address (TON or TRON)",
        "w_addr_ph": "UQ... or T...", "w_lbl_lbl": "Label (optional)", "w_lbl_ph": "e.g. Main Store",
        "w_import_tc": "Use Connected TON Wallet", "w_verify": "Verify", "w_set_def": "Set Default",
        "w_del_confirm": "Remove this wallet from your account?", "w_added": "Wallet added",
        "w_ver_title": "Verify Wallet Ownership",
        "w_ver_desc": "Send the exact micro-amount below FROM this wallet to itself to prove ownership on-chain.",
        "w_ver_amt": "Exact amount", "w_ver_addr": "Your wallet address",
        "w_ver_pay_tc": "Pay via TON Connect", "w_ver_pay_tg": "Pay with Telegram Money",
        "w_ver_pay_ton": "Open TON Wallet", "w_ver_check": "Check Verification",
        "w_ver_ok": "Wallet verified on-chain!", "w_ver_copy_amt": "Copy Amount",
        "w_tron_note": "Send exact USDT (TRC-20) to your own TRON address, then tap Check.",
        "adm_btn": "Admin", "adm_title": "Admin Command Center",
        "adm_ov": "Overview", "adm_ann": "Ads & Notices", "adm_usr": "Users",
        "adm_pay": "Payments", "adm_tkt": "Tickets", "adm_sys": "System",
        "adm_users": "Users", "adm_paid": "Paid", "adm_open": "Open", "adm_rev": "Review",
        "adm_tkt_open": "Open Tickets", "adm_db": "DB Ping", "adm_provs": "Providers",
        "adm_24h": "24h Volume", "adm_export": "Export CSV (30d)",
        "ann_new": "New Notice / Ad", "ann_kind": "Display Mode", "ann_place": "Placement",
        "ann_style": "Theme", "ann_lang": "Language", "ann_title_lbl": "Title",
        "ann_body_lbl": "Message", "ann_cta_t": "Button Text (optional)", "ann_cta_u": "Button HTTPS URL",
        "ann_img_u": "Image HTTPS URL (card)", "ann_pin": "Pin to top", "ann_save": "Publish Notice",
        "ann_empty": "No announcements configured yet.", "ann_saved": "Announcement saved",
        "k_banner": "Top Banner", "k_card": "Featured Card", "k_popup": "Popup Modal", "k_ticker": "Ticker Bar",
        "p_both": "Mini App + Web", "p_app": "Mini App Only", "p_web": "Website Only",
        "s_info": "Blue Info", "s_promo": "Promo", "s_warn": "Warning", "s_success": "Success",
        "adm_search_u": "Search ID, @username, name…", "adm_block": "Block", "adm_unblock": "Unblock",
        "adm_inspect": "Inspect", "adm_search_p": "Search tracking, comment, tx, user…",
        "adm_approve": "Approve", "adm_reject": "Reject", "adm_events": "Timeline",
        "adm_reply": "Send Reply", "adm_reply_ph": "Type answer to send to user…", "adm_close_tk": "Close",
        "adm_sent_tg": "Reply saved & sent to Telegram",
        "adm_bc_title": "Telegram Broadcast", "adm_bc_ph": "Message to all active bot users…",
        "adm_bc_send": "Queue Broadcast", "adm_bc_ok": "Broadcast queued",
        "adm_ch_title": "Required Channel", "adm_ch_ph": "@channel or -100...", "adm_ch_save": "Save Channel",
        "adm_audit": "Audit Log", "adm_sys_ev": "System Events", "adm_provs_hd": "Blockchain Providers",
        "adm_cfm_app": "Approve and confirm this payment?", "adm_cfm_rej": "Reject this payment?",
        "adm_cfm_blk": "Change this user's access status?", "adm_cfm_del_ann": "Delete this announcement?",
        "adm_cfm_bc": "Queue this broadcast to ALL active bot users?",
    },
    "fa": {
        "stk_title": "۱۵ سهام برتر شرکت‌های جهان", "stk_all": "همهٔ سهام‌ها", "stk_err": "قیمت سهام‌ها موقتاً در دسترس نیست",
        "stk_search": "جستجوی نماد یا شرکت…",
        "h1": "۱ س", "d5": "۵ روز", "m1": "۱ ماه", "m3": "۳ ماه", "y1": "۱ سال",
        "chart_open": "شروع", "chart_avg": "میانگین", "chart_vol": "نوسان",
        "scrub_hint": "برای دیدن قیمت دقیق، انگشت را روی نمودار بکشید",
        "fav_saved": "به علاقه‌مندی‌ها اضافه شد", "fav_removed": "از علاقه‌مندی‌ها حذف شد", "fav_only": "علاقه‌مندی",
        "alert_btn": "هشدار", "alert_title": "هشدار قیمت", "alert_ph": "قیمت هدف به دلار",
        "alert_set": "هشدار قیمت فعال شد", "alert_del": "هشدار حذف شد", "alert_hit": "به قیمت هدف رسید",
        "add_wallet": "افزودن کیف پول", "w_addr_lbl": "آدرس کیف پول (TON یا TRON)",
        "w_addr_ph": "UQ... یا T...", "w_lbl_lbl": "نام دلخواه (اختیاری)", "w_lbl_ph": "مثلاً کیف پول اصلی",
        "w_import_tc": "افزودن کیف پول متصل TON Connect", "w_verify": "تأیید کیف پول", "w_set_def": "پیش‌فرض",
        "w_del_confirm": "این کیف پول از حساب شما حذف شود؟", "w_added": "کیف پول اضافه شد",
        "w_ver_title": "تأیید مالکیت کیف پول",
        "w_ver_desc": "دقیقاً مبلغ آزمایشی زیر را از همین کیف پول به خودش بفرستید تا مالکیت شما روی بلاکچین تأیید شود (همگام با ربات).",
        "w_ver_amt": "مبلغ دقیق", "w_ver_addr": "آدرس کیف پول شما",
        "w_ver_pay_tc": "پرداخت با TON Connect", "w_ver_pay_tg": "پرداخت با Money تلگرام",
        "w_ver_pay_ton": "باز کردن کیف پول TON", "w_ver_check": "بررسی و تأیید پرداخت",
        "w_ver_ok": "کیف پول با موفقیت روی بلاکچین تأیید شد!", "w_ver_copy_amt": "کپی مبلغ",
        "w_tron_note": "دقیقاً مبلغ تتر (TRC-20) را به آدرس ترون خودتان بفرستید و سپس بررسی را بزنید.",
        "adm_btn": "مدیریت", "adm_title": "پنل مدیریت پیشرفته",
        "adm_ov": "نمای کلی", "adm_ann": "اعلامیه و تبلیغ", "adm_usr": "کاربران",
        "adm_pay": "پرداخت‌ها", "adm_tkt": "تیکت‌ها", "adm_sys": "سیستم و ارسال",
        "adm_users": "کاربران", "adm_paid": "موفق", "adm_open": "باز", "adm_rev": "بررسی دستی",
        "adm_tkt_open": "تیکت باز", "adm_db": "پینگ دیتابیس", "adm_provs": "سرویس‌ها",
        "adm_24h": "حجم ۲۴ ساعت", "adm_export": "خروجی CSV (۳۰ روز)",
        "ann_new": "اعلامیه / تبلیغ جدید", "ann_kind": "نحوهٔ نمایش", "ann_place": "محل نمایش",
        "ann_style": "رنگ‌بندی", "ann_lang": "زبان", "ann_title_lbl": "عنوان",
        "ann_body_lbl": "متن پیام", "ann_cta_t": "متن دکمه (اختیاری)", "ann_cta_u": "لینک دکمه (https://)",
        "ann_img_u": "لینک تصویر (ویژهٔ کارت)", "ann_pin": "سنجاق در بالا", "ann_save": "انتشار اعلامیه",
        "ann_empty": "هنوز اعلامیه یا تبلیغی ثبت نشده است.", "ann_saved": "اعلامیه ذخیره و منتشر شد",
        "k_banner": "بنر بالا", "k_card": "کارت ویژه", "k_popup": "پاپ‌آپ", "k_ticker": "نوار متحرک",
        "p_both": "مینی‌اپ و سایت", "p_app": "فقط مینی‌اپ", "p_web": "فقط سایت",
        "s_info": "آبی اطلاعاتی", "s_promo": "تبلیغاتی ویژه", "s_warn": "هشدار", "s_success": "موفقیت",
        "adm_search_u": "جستجوی شناسه، یوزرنیم یا نام…", "adm_block": "مسدود", "adm_unblock": "رفع مسدودی",
        "adm_inspect": "بررسی", "adm_search_p": "جستجوی کد پیگیری، کامنت، هش یا کاربر…",
        "adm_approve": "تأیید پرداخت", "adm_reject": "رد پرداخت", "adm_events": "خط زمانی",
        "adm_reply": "ارسال پاسخ", "adm_reply_ph": "پاسخ خود را برای ارسال به کاربر بنویسید…", "adm_close_tk": "بستن",
        "adm_sent_tg": "پاسخ ثبت و به تلگرام کاربر ارسال شد",
        "adm_bc_title": "ارسال همگانی تلگرام", "adm_bc_ph": "متن پیام همگانی به تمام کاربران ربات…",
        "adm_bc_send": "ثبت در صف ارسال", "adm_bc_ok": "ارسال همگانی در صف قرار گرفت",
        "adm_ch_title": "کانال اجباری", "adm_ch_ph": "@channel یا -100...", "adm_ch_save": "ذخیره کانال",
        "adm_audit": "گزارش عملیات مدیران", "adm_sys_ev": "رویدادهای سیستم", "adm_provs_hd": "سرویس‌های بلاکچین",
        "adm_cfm_app": "این پرداخت به‌صورت دستی تأیید شود؟", "adm_cfm_rej": "این پرداخت رد شود؟",
        "adm_cfm_blk": "وضعیت دسترسی این کاربر تغییر داده شود؟", "adm_cfm_del_ann": "این اعلامیه حذف شود؟",
        "adm_cfm_bc": "این پیام همگانی برای تمام کاربران فعال ربات در صف ارسال قرار بگیرد؟",
    },
    "ru": {
        "stk_title": "Топ-15 мировых акций", "stk_all": "Все акции", "stk_err": "Котировки акций недоступны",
        "stk_search": "Поиск тикера или компании…",
        "h1": "1Ч", "d5": "5Д", "m1": "1М", "m3": "3М", "y1": "1Г",
        "chart_open": "Откр.", "chart_avg": "Сред.", "chart_vol": "Диапазон",
        "scrub_hint": "Проведите по графику для точной цены",
        "fav_saved": "Добавлено в избранное", "fav_removed": "Удалено из избранного", "fav_only": "Избранное",
        "alert_btn": "Сигнал", "alert_title": "Ценовой сигнал", "alert_ph": "Целевая цена USD",
        "alert_set": "Сигнал активирован", "alert_del": "Сигнал удалён", "alert_hit": "Цель достигнута",
        "add_wallet": "Добавить кошелёк", "w_addr_lbl": "Адрес кошелька (TON или TRON)",
        "w_addr_ph": "UQ... или T...", "w_lbl_lbl": "Метка (необязательно)", "w_lbl_ph": "Напр. Основной",
        "w_import_tc": "Использовать подключённый TON", "w_verify": "Подтвердить", "w_set_def": "Основной",
        "w_del_confirm": "Удалить этот кошелёк из аккаунта?", "w_added": "Кошелёк добавлен",
        "w_ver_title": "Подтверждение кошелька",
        "w_ver_desc": "Отправьте точную микросумму ниже с ЭТОГО кошелька на него же для проверки в блокчейне.",
        "w_ver_amt": "Точная сумма", "w_ver_addr": "Адрес кошелька",
        "w_ver_pay_tc": "Оплатить через TON Connect", "w_ver_pay_tg": "Оплатить в Telegram Money",
        "w_ver_pay_ton": "Открыть TON-кошелёк", "w_ver_check": "Проверить оплату",
        "w_ver_ok": "Кошелёк подтверждён в сети!", "w_ver_copy_amt": "Копировать сумму",
        "w_tron_note": "Отправьте точную сумму USDT (TRC-20) на свой TRON-адрес и нажмите Проверить.",
        "adm_btn": "Админ", "adm_title": "Панель администратора",
        "adm_ov": "Обзор", "adm_ann": "Объявления", "adm_usr": "Пользователи",
        "adm_pay": "Платежи", "adm_tkt": "Тикеты", "adm_sys": "Система",
        "adm_users": "Польз.", "adm_paid": "Оплачено", "adm_open": "Открытые", "adm_rev": "Проверка",
        "adm_tkt_open": "Открытые тикеты", "adm_db": "БД пинг", "adm_provs": "Провайдеры",
        "adm_24h": "Объём 24ч", "adm_export": "Экспорт CSV (30д)",
        "ann_new": "Новое объявление", "ann_kind": "Формат", "ann_place": "Где показать",
        "ann_style": "Стиль", "ann_lang": "Язык", "ann_title_lbl": "Заголовок",
        "ann_body_lbl": "Текст", "ann_cta_t": "Кнопка (необяз.)", "ann_cta_u": "HTTPS-ссылка",
        "ann_img_u": "HTTPS-картинка", "ann_pin": "Закрепить", "ann_save": "Опубликовать",
        "ann_empty": "Объявлений пока нет.", "ann_saved": "Объявление сохранено",
        "k_banner": "Баннер", "k_card": "Карточка", "k_popup": "Попап", "k_ticker": "Бегущая строка",
        "p_both": "Мини-апп + Сайт", "p_app": "Только мини-апп", "p_web": "Только сайт",
        "s_info": "Инфо", "s_promo": "Промо", "s_warn": "Внимание", "s_success": "Успех",
        "adm_search_u": "ID, @username или имя…", "adm_block": "Блок", "adm_unblock": "Разблок",
        "adm_inspect": "Детали", "adm_search_p": "Код, комментарий, tx, user…",
        "adm_approve": "Одобрить", "adm_reject": "Отклонить", "adm_events": "События",
        "adm_reply": "Ответить", "adm_reply_ph": "Ответ пользователю…", "adm_close_tk": "Закрыть",
        "adm_sent_tg": "Ответ отправлен в Telegram",
        "adm_bc_title": "Рассылка Telegram", "adm_bc_ph": "Сообщение всем пользователям бота…",
        "adm_bc_send": "Запустить рассылку", "adm_bc_ok": "Рассылка в очереди",
        "adm_ch_title": "Обязательный канал", "adm_ch_ph": "@channel или -100...", "adm_ch_save": "Сохранить",
        "adm_audit": "Аудит-лог", "adm_sys_ev": "Системные события", "adm_provs_hd": "Блокчейн-провайдеры",
        "adm_cfm_app": "Подтвердить этот платёж вручную?", "adm_cfm_rej": "Отклонить этот платёж?",
        "adm_cfm_blk": "Изменить статус доступа пользователя?", "adm_cfm_del_ann": "Удалить это объявление?",
        "adm_cfm_bc": "Отправить рассылку ВСЕМ активным пользователям?",
    },
    "ar": {
        "stk_title": "أفضل 15 سهماً عالمياً", "stk_all": "كل الأسهم", "stk_err": "أسعار الأسهم غير متاحة",
        "stk_search": "ابحث بالرمز أو الشركة…",
        "h1": "1س", "d5": "5أ", "m1": "1ش", "m3": "3ش", "y1": "1سنة",
        "chart_open": "الافتتاح", "chart_avg": "المتوسط", "chart_vol": "المدى",
        "scrub_hint": "اسحب على الرسم لعرض السعر الدقيق",
        "fav_saved": "تم الحفظ في المفضلة", "fav_removed": "تمت الإزالة من المفضلة", "fav_only": "المفضلة",
        "alert_btn": "تنبيه", "alert_title": "تنبيه السعر", "alert_ph": "السعر المستهدف بالدولار",
        "alert_set": "تم تفعيل التنبيه", "alert_del": "تم حذف التنبيه", "alert_hit": "تم بلوغ السعر المستهدف",
        "add_wallet": "إضافة محفظة", "w_addr_lbl": "عنوان المحفظة (TON أو TRON)",
        "w_addr_ph": "UQ... أو T...", "w_lbl_lbl": "تسمية (اختياري)", "w_lbl_ph": "مثلاً المحفظة الرئيسية",
        "w_import_tc": "استخدام محفظة TON Connect", "w_verify": "توثيق", "w_set_def": "افتراضي",
        "w_del_confirm": "هل تريد إزالة هذه المحفظة؟", "w_added": "تمت إضافة المحفظة",
        "w_ver_title": "توثيق ملكية المحفظة",
        "w_ver_desc": "أرسل المبلغ التجريبي الدقيق أدناه من هذه المحفظة إلى نفسها لإثبات الملكية على الشبكة.",
        "w_ver_amt": "المبلغ الدقيق", "w_ver_addr": "عنوان محفظتك",
        "w_ver_pay_tc": "الدفع عبر TON Connect", "w_ver_pay_tg": "الدفع عبر Telegram Money",
        "w_ver_pay_ton": "فتح محفظة TON", "w_ver_check": "تحقق من الدفع",
        "w_ver_ok": "تم توثيق المحفظة بنجاح!", "w_ver_copy_amt": "نسخ المبلغ",
        "w_tron_note": "أرسل مبلغ USDT (TRC-20) الدقيق إلى عنوان TRON الخاص بك ثم اضغط تحقق.",
        "adm_btn": "الإدارة", "adm_title": "لوحة الإدارة المتقدمة",
        "adm_ov": "نظرة عامة", "adm_ann": "الإعلانات", "adm_usr": "المستخدمون",
        "adm_pay": "المدفوعات", "adm_tkt": "التذاكر", "adm_sys": "النظام",
        "adm_users": "المستخدمون", "adm_paid": "مكتملة", "adm_open": "مفتوحة", "adm_rev": "مراجعة",
        "adm_tkt_open": "تذاكر مفتوحة", "adm_db": "استجابة القاعدة", "adm_provs": "المزودون",
        "adm_24h": "حجم 24 ساعة", "adm_export": "تصدير CSV",
        "ann_new": "إعلان / تنويه جديد", "ann_kind": "نوع العرض", "ann_place": "المكان",
        "ann_style": "النمط", "ann_lang": "اللغة", "ann_title_lbl": "العنوان",
        "ann_body_lbl": "الرسالة", "ann_cta_t": "نص الزر (اختياري)", "ann_cta_u": "رابط HTTPS",
        "ann_img_u": "رابط الصورة (اختياري)", "ann_pin": "تثبيت بالأعلى", "ann_save": "نشر الإعلان",
        "ann_empty": "لا توجد إعلانات حالياً.", "ann_saved": "تم حفظ الإعلان",
        "k_banner": "شريط علوي", "k_card": "بطاقة مميزة", "k_popup": "نافذة منبثقة", "k_ticker": "شريط متحرك",
        "p_both": "الميني أب + الموقع", "p_app": "الميني أب فقط", "p_web": "الموقع فقط",
        "s_info": "معلومات", "s_promo": "ترويجي", "s_warn": "تحذير", "s_success": "نجاح",
        "adm_search_u": "بحث بالمعرف أو الاسم…", "adm_block": "حظر", "adm_unblock": "إلغاء الحظر",
        "adm_inspect": "تفاصيل", "adm_search_p": "بحث برمز التتبع أو المعاملة…",
        "adm_approve": "موافقة", "adm_reject": "رفض", "adm_events": "السجل",
        "adm_reply": "إرسال الرد", "adm_reply_ph": "اكتب الرد لإرساله للمستخدم…", "adm_close_tk": "إغلاق",
        "adm_sent_tg": "تم إرسال الرد عبر تيليجرام",
        "adm_bc_title": "بث جماعي", "adm_bc_ph": "رسالة لجميع مستخدمي البوت…",
        "adm_bc_send": "إرسال للبث", "adm_bc_ok": "تمت جدولة البث",
        "adm_ch_title": "القناة الإلزامية", "adm_ch_ph": "@channel أو -100...", "adm_ch_save": "حفظ القناة",
        "adm_audit": "سجل العمليات", "adm_sys_ev": "أحداث النظام", "adm_provs_hd": "مزودو البلوكشين",
        "adm_cfm_app": "الموافقة على هذه الدفعة وتأكيدها يدوياً؟", "adm_cfm_rej": "رفض هذه الدفعة؟",
        "adm_cfm_blk": "تغيير حالة وصول هذا المستخدم؟", "adm_cfm_del_ann": "حذف هذا الإعلان؟",
        "adm_cfm_bc": "جدولة هذا البث لجميع مستخدمي البوت النشطين؟",
    },
}

EXTRA_CSS = """
/* Infinite Auto-Scrolling & Draggable Market / Stock Marquees */
.marquee-vp{
  position:relative;overflow:hidden;padding:3px 0 6px;min-height:104px;
  touch-action:pan-y;user-select:none;-webkit-user-select:none;cursor:grab;
  direction:ltr;
  -webkit-mask-image:linear-gradient(90deg,transparent 0,#000 18px,#000 calc(100% - 18px),transparent 100%);
  mask-image:linear-gradient(90deg,transparent 0,#000 18px,#000 calc(100% - 18px),transparent 100%);
}
.marquee-vp.dragging{cursor:grabbing}
.marquee-track{display:flex;gap:9px;width:max-content;will-change:transform;align-items:stretch}
.mkt-tile{
  min-width:136px;padding:10px 11px 8px;display:flex;flex-direction:column;justify-content:space-between;
  position:relative;overflow:hidden;
  box-shadow:inset 0 1px 0 rgba(255,255,255,.52),0 6px 18px rgba(10,36,88,.07);
  transition:transform .22s cubic-bezier(.22,1,.36,1),box-shadow .22s cubic-bezier(.22,1,.36,1),border-color .22s;
}
.mkt-tile::after{
  content:"";position:absolute;inset:0;pointer-events:none;border-radius:inherit;
  background:linear-gradient(155deg,rgba(255,255,255,.32) 0%,rgba(255,255,255,0) 44%);
}
.mkt-tile:active{transform:scale(.965)}
.mkt-spark{width:100%;height:24px;display:block;margin-top:6px;overflow:visible}
.stk-sector{font-size:.63rem;color:var(--mu);font-weight:700;margin-top:1px;white-space:nowrap;overflow:hidden;text-overflow:ellipsis}
@keyframes tgpShimmer{0%{background-position:200% 0}100%{background-position:-200% 0}}
.tgp-skel{
  height:14px;border-radius:9px;margin:7px 0;
  background:linear-gradient(90deg,rgba(148,163,184,.12) 25%,rgba(56,189,248,.22) 50%,rgba(148,163,184,.12) 75%);
  background-size:200% 100%;animation:tgpShimmer 1.35s ease-in-out infinite;
}
.adm-kpi,.adm-card{
  box-shadow:inset 0 1px 0 rgba(255,255,255,.45),var(--sh-sm);
  transition:transform .2s cubic-bezier(.22,1,.36,1),border-color .2s;
}
.adm-kpi:active{transform:scale(.97)}
.btn-busy{opacity:.66;pointer-events:none;position:relative}

/* ===== Phase P2: Liquid Glass 4-Orb Quick Dock & Tactile Artistry ===== */
.qdock{
  display:grid;grid-template-columns:repeat(4,1fr);gap:8px;margin-bottom:13px;
}
.qorb{
  position:relative;overflow:hidden;border:1px solid var(--glass-bd);border-radius:20px;
  padding:11px 6px 10px;background:var(--glass-strong);color:var(--tx);cursor:pointer;
  display:flex;flex-direction:column;align-items:center;justify-content:center;gap:7px;
  box-shadow:var(--sh-sm),inset 0 1.5px 0 rgba(255,255,255,.62);
  transition:transform .24s cubic-bezier(.34,1.56,.64,1),box-shadow .22s,border-color .22s;
  --mx:50%;--my:30%;
}
.qorb::after{
  content:"";position:absolute;inset:0;pointer-events:none;border-radius:inherit;opacity:0;
  background:radial-gradient(circle 54px at var(--mx) var(--my),rgba(56,189,248,.34),transparent 72%);
  transition:opacity .26s ease;
}
.qorb:active{transform:scale(.91) translateY(1px)}
.qorb:active::after{opacity:1}
.qorb-ic{
  width:40px;height:40px;border-radius:14px;display:inline-flex;align-items:center;justify-content:center;
  box-shadow:0 8px 18px rgba(0,118,230,.18),inset 0 1.5px 0 rgba(255,255,255,.65);
  transition:transform .26s cubic-bezier(.34,1.56,.64,1);
}
.qorb-ic svg{width:19px;height:19px}
.qorb:active .qorb-ic{transform:scale(.9) rotate(-4deg)}
.qorb-lbl{
  font-size:.71rem;font-weight:800;letter-spacing:-.01em;text-align:center;line-height:1.2;
  white-space:nowrap;overflow:hidden;text-overflow:ellipsis;max-width:100%;
}
.qorb.pri{
  background:linear-gradient(155deg,rgba(0,176,255,.22),var(--glass-strong) 72%);
  border-color:rgba(0,152,234,.36);
}
.qorb.pri .qorb-ic{background:linear-gradient(135deg,#29b6ff,#007ce8);color:#fff}
.qorb.pos{
  background:linear-gradient(155deg,rgba(16,185,129,.17),var(--glass-strong) 72%);
  border-color:rgba(16,185,129,.30);
}
.qorb.pos .qorb-ic{background:linear-gradient(135deg,#34d399,#059669);color:#fff;box-shadow:0 8px 18px rgba(5,150,105,.24),inset 0 1.5px 0 rgba(255,255,255,.55)}
.qorb.snd{
  background:linear-gradient(155deg,rgba(56,189,248,.18),var(--glass-strong) 72%);
  border-color:rgba(56,189,248,.32);
}
.qorb.snd .qorb-ic{background:linear-gradient(135deg,#38bdf8,#0284c7);color:#fff;box-shadow:0 8px 18px rgba(2,132,199,.24),inset 0 1.5px 0 rgba(255,255,255,.55)}
.qorb.swp{
  background:linear-gradient(155deg,rgba(99,102,241,.17),var(--glass-strong) 72%);
  border-color:rgba(99,102,241,.30);
}
.qorb.swp .qorb-ic{background:linear-gradient(135deg,#818cf8,#4f46e5);color:#fff;box-shadow:0 8px 18px rgba(79,70,229,.24),inset 0 1.5px 0 rgba(255,255,255,.55)}

/* Liquid Glass Caustic Refraction Sweep */
@keyframes tgpCaustic{
  0%{transform:translate3d(-140%,0,0) skewX(-20deg);opacity:0}
  22%{opacity:.52}
  58%{transform:translate3d(175%,0,0) skewX(-20deg);opacity:0}
  100%{transform:translate3d(175%,0,0) skewX(-20deg);opacity:0}
}
.bal-card,.qorb.pri{position:relative;overflow:hidden}
.bal-card::before,.qorb.pri::before{
  content:"";position:absolute;top:0;bottom:0;left:0;width:44%;pointer-events:none;
  background:linear-gradient(90deg,transparent 0%,rgba(255,255,255,.30) 50%,transparent 100%);
  animation:tgpCaustic 7.8s cubic-bezier(.4,0,.2,1) infinite;
}
.qorb.pri::before{animation-duration:6.2s}

/* Floating Dock Active Crystal Beacon & Modal Grab Handle */
.dock button.on::after{
  content:"";position:absolute;bottom:3px;left:50%;transform:translateX(-50%);
  width:14px;height:3px;border-radius:999px;
  background:linear-gradient(90deg,var(--ac2),var(--ac));
  box-shadow:0 0 8px rgba(0,168,255,.65);
}
.sheet{position:relative}
.sheet::before{
  content:"";display:block;width:38px;height:4.5px;border-radius:999px;
  background:rgba(100,116,139,.34);margin:-8px auto 14px;
}
.view.on .card,.view.on .item,.view.on .qdock{
  animation:tgpLift .24s cubic-bezier(.22,1,.36,1);
}
@keyframes tgpLift{
  0%{transform:translateY(5px)}
  100%{transform:translateY(0)}
}

/* Tactile Crystal Celebration Sparkle Burst */
.tgp-burst{position:fixed;inset:0;pointer-events:none;z-index:9999;overflow:hidden}
.tgp-spark{
  position:fixed;width:7px;height:7px;border-radius:2px;pointer-events:none;
  box-shadow:0 0 11px rgba(56,189,248,.70);
  animation:tgpSparkFly .76s cubic-bezier(.16,1,.3,1) forwards;
}
@keyframes tgpSparkFly{
  0%{transform:translate3d(0,0,0) scale(1.1) rotate(0deg);opacity:1}
  100%{transform:translate3d(var(--dx),var(--dy),0) scale(.18) rotate(var(--rot));opacity:0}
}
@media (prefers-reduced-motion:reduce){
  .bal-card::before,.qorb.pri::before,.tgp-skel,.tgp-spark,.view.on .card,.view.on .item,.view.on .qdock{animation:none!important}
}

/* Advanced Interactive Chart */
.cchart-wrap{position:relative;touch-action:none;user-select:none;-webkit-user-select:none}
.cchart-rng{display:flex;gap:4px;overflow-x:auto;scrollbar-width:none;padding:3px;border-radius:14px;background:var(--glass-in);border:1px solid var(--glass-bd);margin-bottom:10px}
.cchart-rng::-webkit-scrollbar{display:none}
.cchart-rng button{
  flex:1;min-width:44px;border:0;background:transparent;color:var(--mu);padding:6px 8px;border-radius:10px;
  font-size:.74rem;font-weight:800;cursor:pointer;transition:all .16s;
}
.cchart-rng button.on{background:linear-gradient(135deg,var(--ac2),var(--ac));color:#fff;box-shadow:0 4px 12px rgba(0,136,232,.26)}
.cchart-stats.four{grid-template-columns:repeat(4,1fr)}
.cchart-acts{display:flex;gap:6px;align-items:center}
.star-btn{
  border:1px solid var(--glass-bd);background:var(--glass-strong);color:var(--mu);
  border-radius:11px;padding:6px 9px;font-size:.78rem;font-weight:800;cursor:pointer;
  display:inline-flex;align-items:center;gap:4px;box-shadow:var(--sh-sm);transition:transform .16s;
}
.star-btn.on{color:#d97706;border-color:rgba(217,119,6,.36);background:rgba(245,158,11,.14)}
.star-btn:active{transform:scale(.92)}
.cchart-hint{font-size:.68rem;color:var(--mu);text-align:center;margin-top:4px}

/* Announcements & Ads (Banner / Card / Ticker) */
.ann-stack{display:flex;flex-direction:column;gap:8px;margin-bottom:12px}
.ann{
  position:relative;display:flex;align-items:flex-start;gap:10px;padding:11px 32px 11px 13px;
  border-radius:18px;border:1px solid var(--glass-bd);background:var(--glass-strong);
  box-shadow:var(--sh-sm);overflow:hidden;
}
html[dir="rtl"] .ann{padding:11px 13px 11px 32px}
.ann-info{border-color:rgba(0,152,234,.32);background:linear-gradient(135deg,rgba(0,168,255,.14),var(--glass-strong))}
.ann-promo{border-color:rgba(124,58,237,.32);background:linear-gradient(135deg,rgba(124,58,237,.15),rgba(0,152,234,.10),var(--glass-strong))}
.ann-warn{border-color:rgba(217,119,6,.34);background:linear-gradient(135deg,rgba(245,158,11,.16),var(--glass-strong))}
.ann-success{border-color:rgba(5,150,105,.32);background:linear-gradient(135deg,rgba(16,185,129,.15),var(--glass-strong))}
.ann-cnt{flex:1;min-width:0}
.ann-cnt b{display:block;font-size:.86rem;font-weight:900;line-height:1.35}
.ann-cnt p{margin:3px 0 0;font-size:.77rem;color:var(--mu);line-height:1.5;white-space:pre-line}
.ann-img{width:54px;height:54px;border-radius:13px;object-fit:cover;flex-shrink:0;border:1px solid var(--glass-bd)}
.ann-cta{
  display:inline-flex;align-items:center;gap:5px;margin-top:7px;padding:5px 11px;border-radius:10px;
  background:linear-gradient(135deg,var(--ac2),var(--ac));color:#fff;font-size:.74rem;font-weight:800;
  text-decoration:none;border:0;cursor:pointer;box-shadow:0 4px 12px rgba(0,136,232,.24);
}
.ann-x{
  position:absolute;top:7px;inset-inline-end:8px;width:22px;height:22px;border-radius:999px;
  border:0;background:rgba(100,116,139,.14);color:var(--mu);font-size:14px;line-height:1;
  cursor:pointer;display:flex;align-items:center;justify-content:center;
}
.ann-ticker{padding:8px 32px 8px 12px;align-items:center}
html[dir="rtl"] .ann-ticker{padding:8px 12px 8px 32px}
.ann-tick-in{display:flex;align-items:center;gap:8px;flex-wrap:wrap;font-size:.77rem;font-weight:800;min-width:0}
.ann-tick-in .ann-cta{margin-top:0;padding:3px 9px;font-size:.71rem}

/* Admin Panel Button & Command Center */
.admin-pill-btn{
  display:none;align-items:center;gap:5px;padding:6px 10px;border-radius:12px;border:1px solid var(--glass-bd);
  background:var(--glass-in);color:var(--ac);font-size:.72rem;font-weight:800;cursor:pointer;
}
.admin-pill-btn svg{width:14px;height:14px}
.admin-pill-btn.show{display:inline-flex}
.admin-pill-btn:active{transform:scale(.94)}
.adm-tabs{
  display:flex;gap:5px;overflow-x:auto;scrollbar-width:none;padding:4px;border-radius:15px;
  background:var(--glass-in);border:1px solid var(--glass-bd);margin-bottom:12px;
}
.adm-tabs::-webkit-scrollbar{display:none}
.adm-tabs button{
  flex:0 0 auto;border:0;background:transparent;color:var(--mu);padding:7px 11px;border-radius:11px;
  font-size:.76rem;font-weight:800;cursor:pointer;white-space:nowrap;
}
.adm-tabs button.on{background:linear-gradient(135deg,var(--ac2),var(--ac));color:#fff;box-shadow:0 4px 12px rgba(0,136,232,.25)}
.adm-kpi-grid{display:grid;grid-template-columns:repeat(3,1fr);gap:7px;margin-bottom:11px}
.adm-kpi{
  background:var(--glass-in);border:1px solid var(--glass-bd);border-radius:14px;padding:9px 8px;text-align:center;
}
.adm-kpi small{display:block;font-size:.67rem;color:var(--mu);font-weight:700}
.adm-kpi b{display:block;font-size:1.02rem;font-weight:900;margin-top:2px;direction:ltr}
.adm-card{
  background:var(--glass-in);border:1px solid var(--glass-bd);border-radius:16px;padding:11px 12px;margin-bottom:8px;
}
.adm-card-hd{display:flex;align-items:center;justify-content:space-between;gap:8px;margin-bottom:5px}
.adm-card-hd b{font-size:.86rem;font-weight:800;word-break:break-word}
.adm-sub{font-size:.74rem;color:var(--mu);line-height:1.48;word-break:break-word}
.adm-row{display:flex;gap:6px;margin-bottom:8px;align-items:center}
.adm-row input,.adm-row select{flex:1;min-width:0}
.adm-log-row{font-size:.73rem;padding:7px 9px;border-radius:11px;background:var(--glass-strong);border:1px solid var(--glass-bd);margin-bottom:5px;line-height:1.45;word-break:break-word}
/* ===== Admin Command Center (scoped, theme-colored) ===== */
.adm-sheet .modal-hd{margin-bottom:10px}
.adm-hero{
  display:flex;align-items:center;gap:11px;padding:12px 13px;border-radius:18px;margin-bottom:11px;position:relative;overflow:hidden;
  background:linear-gradient(135deg,rgba(0,152,234,.20),rgba(56,189,248,.07) 60%,rgba(255,255,255,.04));
  border:1px solid var(--glass-bd);
}
.adm-hero::after{content:"";position:absolute;inset:auto -30px -40px auto;width:120px;height:120px;border-radius:50%;
  background:radial-gradient(circle,rgba(0,152,234,.22),transparent 70%);pointer-events:none}
.adm-hero .hi{width:40px;height:40px;border-radius:13px;display:grid;place-items:center;flex-shrink:0;color:#fff;
  background:linear-gradient(135deg,var(--ac2),var(--ac));box-shadow:0 6px 16px rgba(0,136,232,.32)}
.adm-hero .hi svg{width:21px;height:21px}
.adm-hero b{display:block;font-size:.98rem;font-weight:900}
.adm-hero small{display:flex;align-items:center;gap:5px;font-size:.7rem;color:var(--mu);font-weight:700}
.adm-hero small i{width:7px;height:7px;border-radius:50%;background:var(--ok);box-shadow:0 0 0 3px rgba(34,197,94,.2)}
.adm-hero .icon-btn{margin-inline-start:auto;position:relative;z-index:1}
.adm-sheet .adm-tabs{padding:4px;border-radius:16px;gap:3px;position:sticky;top:0;z-index:2}
.adm-sheet .adm-tabs button{padding:8px 12px;border-radius:12px;transition:background .18s,color .18s}
.adm-sheet .adm-kpi{position:relative;overflow:hidden;text-align:start;padding:10px 11px 10px 13px;border-radius:16px}
.adm-sheet .adm-kpi::before{content:"";position:absolute;inset-block:9px;inset-inline-start:0;width:3px;border-radius:3px;background:var(--ac)}
.adm-sheet .adm-kpi:nth-child(2)::before{background:var(--ok)}
.adm-sheet .adm-kpi:nth-child(4)::before{background:var(--wn)}
.adm-sheet .adm-kpi:nth-child(5)::before{background:#8b5cf6}
.adm-sheet .adm-kpi b{font-size:1.18rem}
.adm-sheet .adm-card{border-radius:18px;padding:13px;position:relative}
.adm-sheet .adm-card>b{font-size:.88rem;display:block}
.adm-sheet input:not([type=checkbox]),.adm-sheet select,.adm-sheet textarea{
  width:100%;box-sizing:border-box;padding:11px 13px;border-radius:14px;font:inherit;font-size:.84rem;font-weight:600;color:var(--tx);
  background:var(--glass-strong);border:1.5px solid var(--glass-bd);outline:none;
  box-shadow:inset 0 1px 2px rgba(0,40,90,.07);transition:border-color .16s,box-shadow .16s,background .16s;
  -webkit-appearance:none;appearance:none;
}
.adm-sheet textarea{min-height:84px;resize:vertical;line-height:1.55}
.adm-sheet select{
  padding-inline-end:34px;cursor:pointer;
  background-image:url("data:image/svg+xml,%3Csvg xmlns='http://www.w3.org/2000/svg' width='12' height='8' viewBox='0 0 12 8'%3E%3Cpath d='M1 1.5l5 5 5-5' fill='none' stroke='%230098ea' stroke-width='2' stroke-linecap='round' stroke-linejoin='round'/%3E%3C/svg%3E");
  background-repeat:no-repeat;background-position:right 12px center;
}
html[dir="rtl"] .adm-sheet select{background-position:left 12px center}
.adm-sheet input::placeholder,.adm-sheet textarea::placeholder{color:var(--mu);opacity:.75;font-weight:600}
.adm-sheet input:focus,.adm-sheet select:focus,.adm-sheet textarea:focus{
  border-color:var(--ac);background:var(--glass-in);box-shadow:0 0 0 4px rgba(0,152,234,.16);
}
.adm-sheet input[type=checkbox]{width:20px;height:20px;accent-color:var(--ac);flex-shrink:0}
.adm-sheet input[type=color]{padding:3px;height:42px;width:56px;flex:0 0 56px;cursor:pointer}
.adm-sheet input[type=datetime-local],.adm-sheet input[type=date]{min-height:42px}
.adm-sheet label{font-size:.74rem;font-weight:800;color:var(--mu)}
.adm-sheet .adm-row{gap:8px;margin-bottom:9px;flex-wrap:wrap}
.adm-sheet .adm-row>*{flex:1 1 120px}
.adm-sheet .adm-row>button,.adm-sheet .adm-row>.chip{flex:0 0 auto}
.adm-sheet .adm-row>label{flex:0 0 auto}
.adm-sheet .btn-main,.adm-sheet .btn-sec{border-radius:14px;padding:12px;font-weight:900}
.adm-sheet .adm-log-row{border-radius:13px}
.adm-sheet .chip{border-radius:11px;padding:7px 11px;font-weight:800}
"""

EXTRA_JS = r"""
(function(){
  var _mqStates = {};
  var _mqRaf = null;
  var _mqLastTs = 0;

  function _readStore(key, fallback){
    try{ var raw = localStorage.getItem(key); return raw ? JSON.parse(raw) : fallback; }catch(_e){ return fallback; }
  }
  function _writeStore(key, val){
    try{ localStorage.setItem(key, JSON.stringify(val)); }catch(_e){}
  }

  window.__TGP_INIT_EXT = function(ctx){
    var S = ctx.S, t = ctx.t, esc = ctx.esc, fmtUsd = ctx.fmtUsd, api = ctx.api;
    var haptic = ctx.haptic, toast = ctx.toast, copyText = ctx.copyText;
    var openModal = ctx.openModal, closeModal = ctx.closeModal;
    var openBubbleModal = ctx.openBubbleModal, closeBubbleModal = ctx.closeBubbleModal;
    var openExternal = ctx.openExternal, svgIcon = ctx.svgIcon, coinIcon = ctx.coinIcon;
    var loadBootstrap = ctx.loadBootstrap, render = ctx.render, setTab = ctx.setTab, confirmSheet = ctx.confirmSheet;

    S.stocks = S.stocks || [];
    S.announcements = S.announcements || [];
    S.favs = _readStore("tgp_favs_v1", {});
    S.alerts = _readStore("tgp_alerts_v1", {});
    S.dismissedAnns = _readStore("tgp_ann_dismissed_v1", {});

    // ---- Stock brand icons (15 global leaders) ----
    function stockIcon(sym, sz){
      var s = Number(sz || 24), k = String(sym || "").toUpperCase();
      var brands = {
        "AAPL":  ["#111827", '<path d="M19.8 17.6c-.4.9-.8 1.7-1.4 2.4-.7.9-1.4 1.4-2.1 1.4-.5 0-1.1-.3-1.8-.3-.7 0-1.4.3-1.9.3-.7 0-1.4-.6-2.2-1.5-1.5-1.9-2.4-4.7-1.5-7 .6-1.5 1.8-2.4 3.2-2.4.8 0 1.6.5 2.1.5.5 0 1.4-.6 2.4-.5.4 0 1.6.2 2.4 1.3-2 1.2-1.7 3.9.8 4.8zM16.8 9.6c.4-.6.8-1.4.7-2.2-.8.1-1.7.5-2.2 1.2-.5.6-.8 1.4-.7 2.2.9.1 1.7-.4 2.2-1.2z" fill="#fff"/>'],
        "MSFT":  ["#0F172A", '<rect x="8.5" y="8.5" width="6.8" height="6.8" rx="1" fill="#F25022"/><rect x="16.7" y="8.5" width="6.8" height="6.8" rx="1" fill="#7FBA00"/><rect x="8.5" y="16.7" width="6.8" height="6.8" rx="1" fill="#00A4EF"/><rect x="16.7" y="16.7" width="6.8" height="6.8" rx="1" fill="#FFB900"/>'],
        "NVDA":  ["#76B900", '<path d="M8 16.2c2.2-3.6 5.2-5.3 8.8-5.3 2.7 0 5 1.1 6.7 3.3-1.8 2.4-4.2 3.8-7 3.8-2 0-3.5-.9-4.2-2.2 1-1.3 2.5-2 4.2-2 1.3 0 2.5.4 3.4 1.2-.9.9-2 1.3-3.3 1.3-.9 0-1.7-.3-2.3-.9-.5.5-.7 1.1-.6 1.7.9 1.3 2.4 2.1 4.3 2.1 2.5 0 4.8-1.1 6.6-3.1l1.1 1.1c-2.1 2.7-5 4.2-8.4 4.2-3.9 0-7.2-1.8-9.3-5.2z" fill="#fff"/>'],
        "GOOGL": ["#2563EB", '<path d="M23 16.3c0-.6-.1-1.1-.2-1.6H16v3.1h3.9c-.2 1-.8 1.9-1.7 2.4v2h2.7c1.6-1.5 2.1-3.6 2.1-5.9z" fill="#fff"/><path d="M16 23.4c2 0 3.6-.7 4.9-1.8l-2.7-2c-.7.5-1.5.7-2.2.7-1.9 0-3.5-1.2-4-2.9H9.2v2.1c1.3 2.5 3.8 3.9 6.8 3.9z" fill="#BAE6FD"/><path d="M12 17.4c-.2-.5-.2-1-.2-1.4s.1-1 .2-1.4v-2.1H9.2c-.6 1.1-.9 2.3-.9 3.5s.3 2.4.9 3.5l2.8-2.1z" fill="#E0F2FE"/><path d="M16 11.7c1.1 0 2 .4 2.8 1.1l2.1-2.1C19.6 9.5 18 8.6 16 8.6c-3 0-5.5 1.5-6.8 3.9l2.8 2.1c.5-1.7 2.1-2.9 4-2.9z" fill="#fff"/>'],
        "AMZN":  ["#FF9900", '<path d="M10.5 18.8c3.6 2.5 8.1 2.5 11.6.1m-1.5-1.5l2.1.3-.6 2.1" stroke="#fff" stroke-width="2" fill="none" stroke-linecap="round" stroke-linejoin="round"/><text x="16" y="16.2" text-anchor="middle" fill="#fff" font-size="11.5" font-weight="900" font-family="sans-serif">a</text>'],
        "META":  ["#0668E1", '<path d="M10.6 19.8c-1.5 0-2.3-1.2-2.3-2.9 0-2.7 1.8-6.1 4-6.1 1.4 0 2.5 1.1 3.7 3.1 1.2-2 2.3-3.1 3.7-3.1 2.2 0 4 3.4 4 6.1 0 1.7-.8 2.9-2.3 2.9-1.4 0-2.5-1.2-3.8-3.4l-1.6-2.5-1.6 2.5c-1.3 2.2-2.4 3.4-3.8 3.4z" stroke="#fff" stroke-width="2" fill="none" stroke-linejoin="round"/>'],
        "TSLA":  ["#E31937", '<path d="M8.5 11.2c4.5-1.4 10.5-1.4 15 0l-.8 1.8c-2.2-.6-4.4-.8-6.7-.8s-4.5.2-6.7.8l-.8-1.8zm7.5 1.9l2.4 1-2.4 9.5-2.4-9.5 2.4-1z" fill="#fff"/>'],
        "BRK-B": ["#1E3A8A", '<text x="16" y="20" text-anchor="middle" fill="#fff" font-size="10.5" font-weight="900" font-family="serif">BH</text>'],
        "AVGO":  ["#CC092F", '<path d="M8.5 17.5h3.2l1.6-4.5 2.4 7.5 2.3-6.2 1.6 3.2h3.9" stroke="#fff" stroke-width="2.1" fill="none" stroke-linecap="round" stroke-linejoin="round"/>'],
        "JPM":   ["#0F4C81", '<path d="M12.2 9.5h7.6l2.7 2.7v7.6l-2.7 2.7h-7.6l-2.7-2.7v-7.6l2.7-2.7zm1.4 3.4v6.2h4.8v-6.2h-4.8z" fill="#fff"/>'],
        "V":     ["#1A1F71", '<path d="M9.6 11.2h2.9l2.4 9.2 3.8-9.2h2.8l-5.3 11.6h-2.9l-3.7-11.6z" fill="#fff"/><path d="M9 11.2h3l-.8 1.9H9z" fill="#F7B600"/>'],
        "LLY":   ["#D52B1E", '<text x="16" y="20" text-anchor="middle" fill="#fff" font-size="11" font-style="italic" font-weight="900" font-family="serif">Lilly</text>'],
        "WMT":   ["#0071CE", '<g stroke="#FFC220" stroke-width="2.3" stroke-linecap="round"><line x1="16" y1="8.2" x2="16" y2="12"/><line x1="16" y1="20" x2="16" y2="23.8"/><line x1="9.2" y1="12.1" x2="12.5" y2="14"/><line x1="19.5" y1="18" x2="22.8" y2="19.9"/><line x1="22.8" y1="12.1" x2="19.5" y2="14"/><line x1="12.5" y1="18" x2="9.2" y2="19.9"/></g>'],
        "ORCL":  ["#C74634", '<rect x="8.2" y="12.2" width="15.6" height="7.6" rx="3.8" stroke="#fff" stroke-width="2.4" fill="none"/>'],
        "NFLX":  ["#E50914", '<path d="M11.6 22.8V9.2h2.7l3.4 8.5V9.2h2.7v13.6h-2.7l-3.4-8.5v8.5h-2.7z" fill="#fff"/>']
      };
      var cfg = brands[k];
      if (!cfg){
        return '<span class="coin-ic" style="width:'+s+'px;height:'+s+'px"><svg width="'+s+'" height="'+s+'" viewBox="0 0 32 32"><circle cx="16" cy="16" r="15" fill="#0369A1"/><text x="16" y="20" text-anchor="middle" fill="#fff" font-size="10" font-weight="800">'+esc(k.slice(0,3))+'</text></svg></span>';
      }
      return '<span class="coin-ic" style="width:'+s+'px;height:'+s+'px"><svg width="'+s+'" height="'+s+'" viewBox="0 0 32 32"><circle cx="16" cy="16" r="15" fill="'+cfg[0]+'"/>'+cfg[1]+'</svg></span>';
    }

    // ---- Daily SVG sparkline (green up, red down, no axes) ----
    function sparklineSvg(vals, chg, uid){
      var arr = Array.isArray(vals) ? vals.map(Number).filter(function(n){ return isFinite(n) && n > 0; }) : [];
      if (arr.length < 2) return '<div class="mkt-spark"></div>';
      var up = Number(chg || 0) >= 0;
      var col = up ? "#10b981" : "#f43f5e";
      var lo = Math.min.apply(null, arr), hi = Math.max.apply(null, arr);
      var span = (hi - lo) || Math.max(lo * 0.002, 1e-6);
      var W = 112, H = 24, P = 2, n = arr.length, step = (W - P * 2) / (n - 1);
      var pts = [];
      for (var i = 0; i < n; i++){
        var x = (P + i * step).toFixed(1);
        var y = (H - P - ((arr[i] - lo) / span) * (H - P * 2)).toFixed(1);
        pts.push(x + "," + y);
      }
      var poly = pts.join(" ");
      var area = P + "," + H + " " + poly + " " + (W - P).toFixed(1) + "," + H;
      var gid = "spg-" + String(uid || "x").replace(/[^a-zA-Z0-9_-]/g, "");
      return '<svg class="mkt-spark" viewBox="0 0 '+W+' '+H+'" preserveAspectRatio="none" aria-hidden="true">'
        + '<defs><linearGradient id="'+gid+'" x1="0" y1="0" x2="0" y2="1">'
        + '<stop offset="0%" stop-color="'+col+'" stop-opacity=".28"/><stop offset="100%" stop-color="'+col+'" stop-opacity="0"/>'
        + '</linearGradient></defs>'
        + '<polygon points="'+area+'" fill="url(#'+gid+')"/>'
        + '<polyline points="'+poly+'" fill="none" stroke="'+col+'" stroke-width="1.9" stroke-linecap="round" stroke-linejoin="round"/>'
        + '</svg>';
    }

    function marketTileHtml(m, copyIdx){
      var ch = Number(m.change_24h || 0), cls = ch > 0 ? "up" : (ch < 0 ? "dn" : "fl"), sg = ch > 0 ? "+" : "";
      return '<div class="mkt-tile" data-coin-chart="'+esc(m.symbol)+'">'
        + '<div class="mkt-top"><span class="mkt-id">'+coinIcon(m.symbol, 22)+'<span class="mkt-sym">'+esc(m.symbol)+'</span></span>'
        + '<span class="mkt-chg '+cls+'">'+sg+ch.toFixed(2)+'%</span></div>'
        + '<div class="mkt-px">'+esc(fmtUsd(m.price))+'</div>'
        + sparklineSvg(m.sparkline, ch, "c-"+m.symbol+"-"+(copyIdx||0))
        + '</div>';
    }

    function stockTileHtml(st, copyIdx){
      var ch = Number(st.change_24h || 0), cls = ch > 0 ? "up" : (ch < 0 ? "dn" : "fl"), sg = ch > 0 ? "+" : "";
      return '<div class="mkt-tile" data-stock-chart="'+esc(st.symbol)+'">'
        + '<div class="mkt-top"><span class="mkt-id">'+stockIcon(st.symbol, 22)+'<span class="mkt-sym">'+esc(st.symbol)+'</span></span>'
        + '<span class="mkt-chg '+cls+'">'+sg+ch.toFixed(2)+'%</span></div>'
        + '<div class="mkt-px">'+esc(fmtUsd(st.price))+'</div>'
        + sparklineSvg(st.sparkline, ch, "s-"+st.symbol+"-"+(copyIdx||0))
        + '</div>';
    }

    function buildMarketStrip(){
      var items = S.markets || [];
      var track = items.length
        ? (items.map(function(m){ return marketTileHtml(m, 0); }).join("") + items.map(function(m){ return marketTileHtml(m, 1); }).join(""))
        : '<div style="font-size:.78rem;color:var(--mu);padding:14px 8px">'+esc(t("mkt_err"))+'</div>';
      return '<div class="sec-hd"><div style="display:flex;align-items:center;gap:6px"><h2>'+esc(t("mkt_title"))+'</h2>'
        + '<button type="button" class="info-btn" id="mkt-info" aria-label="Info">i</button></div>'
        + '<div style="display:flex;gap:6px"><button type="button" id="mkt-ref" aria-label="Refresh">'+svgIcon("refresh")+'</button>'
        + '<button type="button" id="mkt-all">'+esc(t("mkt_all"))+'</button></div></div>'
        + '<div class="marquee-vp" id="mkt-strip" data-mq="crypto"><div class="marquee-track">'+track+'</div></div>';
    }

    function buildStocksStrip(){
      var items = S.stocks || [];
      var track = items.length
        ? (items.map(function(st){ return stockTileHtml(st, 0); }).join("") + items.map(function(st){ return stockTileHtml(st, 1); }).join(""))
        : '<div style="font-size:.78rem;color:var(--mu);padding:14px 8px">'+esc(t("stk_err"))+'</div>';
      return '<div class="sec-hd"><h2>'+esc(t("stk_title"))+'</h2>'
        + '<div style="display:flex;gap:6px"><button type="button" id="stk-ref" aria-label="Refresh">'+svgIcon("refresh")+'</button>'
        + '<button type="button" id="stk-all">'+esc(t("stk_all"))+'</button></div></div>'
        + '<div class="marquee-vp" id="stk-strip" data-mq="stocks"><div class="marquee-track">'+track+'</div></div>';
    }

    // ---- Seamless Infinite Auto-Scroll & Free Bidirectional Drag Engine ----
    function _wrapOffset(x, half){
      if (half <= 10) return 0;
      x = x % half;
      if (x > 0) x -= half;
      return x;
    }

    var _mqTimer = null;
    function _mqPaused(){
      return document.hidden || S.modalOpen || S.bubbleOpen;
    }
    function _mqSchedule(){
      if (_mqRaf || _mqTimer) return;
      if (_mqPaused()){
        _mqTimer = setTimeout(function(){ _mqTimer = null; _mqLastTs = 0; _mqSchedule(); }, 700);
        return;
      }
      _mqRaf = requestAnimationFrame(_tickMarquees);
    }
    function _tickMarquees(ts){
      _mqRaf = null;
      if (_mqPaused()){ _mqLastTs = 0; _mqSchedule(); return; }
      if (!_mqLastTs) _mqLastTs = ts;
      var elapsed = ts - _mqLastTs;
      // cap at ~30fps: halves the CPU/GPU work, imperceptible for a slow ticker
      if (elapsed < 16){ _mqRaf = requestAnimationFrame(_tickMarquees); return; }
      var dt = Math.min(0.06, elapsed / 1000);
      _mqLastTs = ts;
      var activeAny = false;
      var now = Date.now();
      var reducedMotion = !!(window.matchMedia && window.matchMedia("(prefers-reduced-motion: reduce)").matches);
      Object.keys(_mqStates).forEach(function(key){
        var st = _mqStates[key];
        var vp = document.getElementById(st.id);
        if (!vp) return;
        var track = vp.firstElementChild;
        if (!track || track.children.length < 2) return;
        activeAny = true;
        if (st.visible === false && !st.dragging) return;
        // measuring scrollWidth forces layout: do it at most once per second, never per frame
        if (!st.half || now - (st.halfAt || 0) > 1000 || st.track !== track){
          st.half = track.scrollWidth / 2; st.halfAt = now; st.track = track;
        }
        var half = st.half;
        if (half < 40) return;
        if (!st.dragging){
          if (Math.abs(st.vel) > 4){
            st.x += st.vel * dt;
            st.vel *= Math.pow(0.04, dt);
          } else if (!reducedMotion && now >= st.resumeAt){
            st.x += st.dir * st.speed * dt;
          }
        }
        st.x = _wrapOffset(st.x, half);
        track.style.transform = "translate3d(" + st.x.toFixed(1) + "px,0,0)";
      });
      if (activeAny){
        _mqRaf = requestAnimationFrame(_tickMarquees);
      } else {
        _mqLastTs = 0;
      }
    }
    document.addEventListener("visibilitychange", function(){ if (!document.hidden){ _mqLastTs = 0; _mqSchedule(); } });

    function mountMarquee(key, id, dir, speed){
      var vp = document.getElementById(id);
      if (!vp) return;
      var prev = _mqStates[key];
      var st = prev || {id: id, dir: dir, speed: speed, x: 0, vel: 0, dragging: false, resumeAt: 0, moved: 0, visible: true};
      st.id = id; st.dir = dir; st.speed = speed;
      _mqStates[key] = st;

      if (!vp.dataset.mqBound){
        vp.dataset.mqBound = "1";
        var startX = 0, lastX = 0, lastT = 0, pid = null;
        vp.addEventListener("pointerdown", function(e){
          if (e.button && e.button !== 0) return;
          pid = e.pointerId;
          st.dragging = true;
          st.vel = 0;
          st.moved = 0;
          startX = lastX = e.clientX;
          lastT = performance.now();
          var trk = vp.firstElementChild;
          if (trk) st.half = trk.scrollWidth / 2;
          vp.classList.add("dragging");
          try{ vp.setPointerCapture(pid); }catch(_e){}
        });
        vp.addEventListener("pointermove", function(e){
          if (!st.dragging || e.pointerId !== pid) return;
          var dx = e.clientX - lastX;
          var nowT = performance.now();
          var dt = Math.max(4, nowT - lastT) / 1000;
          st.x += dx;
          st.moved += Math.abs(dx);
          st.vel = dx / dt;
          lastX = e.clientX;
          lastT = nowT;
          var track = vp.firstElementChild;
          if (track){
            var half = st.half || (track.scrollWidth / 2);
            st.x = _wrapOffset(st.x, half);
            track.style.transform = "translate3d(" + st.x.toFixed(2) + "px,0,0)";
          }
        });
        function endDrag(e){
          if (!st.dragging || (pid !== null && e.pointerId !== pid)) return;
          st.dragging = false;
          st.resumeAt = Date.now() + 1100;
          vp.classList.remove("dragging");
          try{ vp.releasePointerCapture(pid); }catch(_e){}
          pid = null;
        }
        vp.addEventListener("pointerup", endDrag);
        vp.addEventListener("pointercancel", endDrag);
      }
      // D-03: always re-attach IntersectionObserver when DOM re-render replaces `vp`,
      // otherwise the detached old node leaves `st.visible = false` forever and freezes the strip!
      if (st.vp !== vp){
        if (st.io){ try{ st.io.disconnect(); }catch(_e){} st.io = null; }
        st.vp = vp;
        st.visible = true;
        if ("IntersectionObserver" in window){
          st.io = new IntersectionObserver(function(en){
            if (en && en[0]) st.visible = en[0].isIntersecting;
          }, {threshold: 0});
          st.io.observe(vp);
        }
      }
      st.half = 0;
      _mqLastTs = 0;
      _mqSchedule();
    }

    function wasDragged(key){
      var st = _mqStates[key];
      return !!(st && st.moved > 9);
    }

    // ---- Watchlist & Price Alerts ----
    function favKey(kind, sym){ return kind + ":" + String(sym || "").toUpperCase(); }
    function toggleFav(kind, sym){
      var k = favKey(kind, sym);
      if (S.favs[k]){ delete S.favs[k]; toast(t("fav_removed")); }
      else { S.favs[k] = 1; toast(t("fav_saved")); }
      _writeStore("tgp_favs_v1", S.favs);
      haptic("sel");
      return !!S.favs[k];
    }
    function openAlertBubble(kind, sym, curPrice){
      var k = favKey(kind, sym), ex = S.alerts[k];
      openBubbleModal(
        '<h4>🔔 '+esc(t("alert_title"))+' · '+esc(sym)+'</h4>'
        +'<div class="fld"><label>'+esc(t("alert_ph"))+' ('+esc(fmtUsd(curPrice))+')</label>'
        +'<input id="al-val" inputmode="decimal" value="'+(ex ? esc(ex.target) : '')+'" placeholder="'+esc(String(curPrice||''))+'"></div>'
        +'<div style="display:flex;gap:8px;margin-top:8px">'
        +'<button class="btn-main" id="al-save" type="button">'+esc(t("save"))+'</button>'
        +(ex ? '<button class="btn-sec" id="al-del" type="button" style="color:var(--er)">'+esc(t("del"))+'</button>' : '')
        +'</div>', true);
      document.getElementById("al-save").onclick = function(){
        var v = parseFloat(document.getElementById("al-val").value);
        if (!isFinite(v) || v <= 0){ toast("Invalid price"); return; }
        S.alerts[k] = {target: v, dir: v >= Number(curPrice||0) ? "up" : "dn", sym: sym, kind: kind};
        _writeStore("tgp_alerts_v1", S.alerts);
        haptic("ok"); toast(t("alert_set")); closeBubbleModal();
      };
      var dl = document.getElementById("al-del");
      if (dl) dl.onclick = function(){
        delete S.alerts[k]; _writeStore("tgp_alerts_v1", S.alerts);
        haptic("tap"); toast(t("alert_del")); closeBubbleModal();
      };
    }
    function checkPriceAlerts(kind, items){
      (items || []).forEach(function(it){
        var k = favKey(kind, it.symbol), al = S.alerts[k];
        if (!al || !it.price) return;
        var hit = (al.dir === "up" && it.price >= al.target) || (al.dir === "dn" && it.price <= al.target);
        if (hit){
          delete S.alerts[k];
          _writeStore("tgp_alerts_v1", S.alerts);
          haptic("ok");
          celebrate();
          toast("🔔 " + it.symbol + " " + t("alert_hit") + " (" + fmtUsd(it.price) + ")");
        }
      });
    }

    // ---- Advanced Interactive Crosshair Chart (Crypto & Stocks) ----
    function openAdvancedChart(kind, symbol, onBack){
      var isStock = kind === "stock";
      var sym = String(symbol || (isStock ? "AAPL" : "TON")).toUpperCase();
      var list = isStock ? (S.stocks || []) : (S.markets || []);
      var item = list.find(function(x){ return x.symbol === sym; }) || {symbol: sym, name: sym, price: 0, change_24h: 0};
      var ranges = isStock
        ? [["1d", t("d1")], ["5d", t("d5")], ["1mo", t("m1")], ["3mo", t("m3")], ["1y", t("y1")]]
        : [["0", t("h1")], ["1", t("d1")], ["7", t("d7")], ["30", t("d30")], ["90", t("d90")], ["365", t("y1")]];
      var curRng = isStock ? "1d" : "1";

      function renderBody(data){
        var box = document.getElementById("cc-body");
        var stats = document.getElementById("cc-stats");
        var pxEl = document.getElementById("cc-px");
        var chgEl = document.getElementById("cc-chg");
        if (!box) return;
        if (!data || !Array.isArray(data.points) || data.points.length < 2){
          box.innerHTML = '<div style="text-align:center;font-size:.82rem;color:var(--mu);padding:44px 8px">'+esc(t("chart_err"))+'</div>';
          return;
        }
        var pts = data.points, lo = Number(data.min), hi = Number(data.max), chg = Number(data.change_pct || 0);
        var op = Number(data.open || pts[0].price || 0);
        var up = chg >= 0, stroke = up ? "#059669" : "#e11d48", gradId = "ccg-"+kind+"-"+sym.replace(/[^A-Z0-9]/g,"")+"-"+curRng;
        if (pxEl) pxEl.textContent = fmtUsd(data.price);
        if (chgEl){ chgEl.className = "mkt-chg " + (chg > 0 ? "up" : (chg < 0 ? "dn" : "fl")); chgEl.textContent = (chg > 0 ? "+" : "") + chg.toFixed(2) + "%"; }

        var W = 320, H = 158, PX = 8, PY = 14, n = pts.length, span = (hi - lo) || Math.max(lo * 0.01, 1e-6);
        var step = (W - PX * 2) / (n - 1), coords = [];
        for (var i = 0; i < n; i++){
          var x = PX + i * step;
          var y = H - PY - ((Number(pts[i].price) - lo) / span) * (H - PY * 2);
          coords.push({x: x, y: y, p: pts[i]});
        }
        var openY = H - PY - ((op - lo) / span) * (H - PY * 2);
        var line = "M " + coords[0].x.toFixed(1) + " " + coords[0].y.toFixed(1);
        for (var j = 1; j < coords.length; j++){
          var a = coords[j - 1], b = coords[j], mx = ((a.x + b.x) / 2).toFixed(1);
          line += " C " + mx + " " + a.y.toFixed(1) + ", " + mx + " " + b.y.toFixed(1) + ", " + b.x.toFixed(1) + " " + b.y.toFixed(1);
        }
        var area = line + " L " + coords[n - 1].x.toFixed(1) + " " + (H - 4) + " L " + coords[0].x.toFixed(1) + " " + (H - 4) + " Z";
        var lastC = coords[n - 1];
        var firstL = pts[0].label, midL = pts[Math.floor(n / 2)].label, lastL = pts[n - 1].label;

        box.innerHTML =
          '<div style="display:flex;justify-content:space-between;align-items:center;margin-bottom:6px">'
          + '<span style="font-size:.71rem;color:var(--mu)">UTC</span>'
          + '<span class="chart-readout" id="cc-rd">'+esc(lastL)+' · '+esc(fmtUsd(data.price))+'</span></div>'
          + '<div class="cchart-wrap" id="cc-wrap">'
          + '<svg class="cchart-svg" id="cc-svg" viewBox="0 0 '+W+' '+H+'" preserveAspectRatio="none">'
          + '<defs><linearGradient id="'+gradId+'" x1="0" y1="0" x2="0" y2="1">'
          + '<stop offset="0%" stop-color="'+stroke+'" stop-opacity=".32"/><stop offset="100%" stop-color="'+stroke+'" stop-opacity="0"/>'
          + '</linearGradient></defs>'
          + '<line x1="'+PX+'" y1="'+openY.toFixed(1)+'" x2="'+(W-PX)+'" y2="'+openY.toFixed(1)+'" stroke="rgba(100,116,139,.34)" stroke-dasharray="3 4"/>'
          + '<path d="'+area+'" fill="url(#'+gradId+')"/>'
          + '<path d="'+line+'" fill="none" stroke="'+stroke+'" stroke-width="2.5" stroke-linecap="round" stroke-linejoin="round"/>'
          + '<line id="cc-xh" x1="'+lastC.x.toFixed(1)+'" y1="4" x2="'+lastC.x.toFixed(1)+'" y2="'+(H-4)+'" stroke="'+stroke+'" stroke-opacity=".45" stroke-dasharray="2 3" style="display:none"/>'
          + '<circle id="cc-dot" cx="'+lastC.x.toFixed(1)+'" cy="'+lastC.y.toFixed(1)+'" r="4.6" fill="'+stroke+'" stroke="#fff" stroke-width="2"/>'
          + '</svg></div>'
          + '<div class="chart-foot"><span>'+esc(firstL)+'</span><span>'+esc(midL)+'</span><span>'+esc(lastL)+'</span></div>'
          + '<div class="cchart-hint">'+esc(t("scrub_hint"))+'</div>';

        if (stats){
          var vol = data.volatility_pct != null ? Number(data.volatility_pct).toFixed(2) + "%" : "—";
          stats.className = "cchart-stats four";
          stats.innerHTML =
            '<div class="cchart-stat"><small>'+esc(t("chart_lo"))+'</small><b>'+esc(fmtUsd(lo))+'</b></div>'
            + '<div class="cchart-stat"><small>'+esc(t("chart_hi"))+'</small><b>'+esc(fmtUsd(hi))+'</b></div>'
            + '<div class="cchart-stat"><small>'+esc(t("chart_open"))+'</small><b>'+esc(fmtUsd(op))+'</b></div>'
            + '<div class="cchart-stat"><small>'+esc(t("chart_vol"))+'</small><b style="color:'+stroke+'">'+esc(vol)+'</b></div>';
        }

        var wrap = document.getElementById("cc-wrap"), svg = document.getElementById("cc-svg");
        var xh = document.getElementById("cc-xh"), dot = document.getElementById("cc-dot"), rd = document.getElementById("cc-rd");
        var lastIdx = -1;
        function inspectAt(clientX){
          if (!svg) return;
          var rect = svg.getBoundingClientRect();
          var ratio = Math.max(0, Math.min(1, (clientX - rect.left) / Math.max(1, rect.width)));
          var idx = Math.round(ratio * (coords.length - 1));
          var c = coords[idx];
          if (!c) return;
          if (xh){ xh.setAttribute("x1", c.x.toFixed(1)); xh.setAttribute("x2", c.x.toFixed(1)); xh.style.display = "block"; }
          if (dot){ dot.setAttribute("cx", c.x.toFixed(1)); dot.setAttribute("cy", c.y.toFixed(1)); }
          var dPct = op > 0 ? (((Number(c.p.price) - op) / op) * 100) : 0;
          var dStr = (dPct >= 0 ? "+" : "") + dPct.toFixed(2) + "%";
          if (rd) rd.textContent = c.p.label + " · " + fmtUsd(c.p.price) + " (" + dStr + ")";
          if (pxEl) pxEl.textContent = fmtUsd(c.p.price);
          if (idx !== lastIdx){ lastIdx = idx; haptic("sel"); }
        }
        if (wrap){
          var scrubbing = false;
          wrap.addEventListener("pointerdown", function(e){ scrubbing = true; inspectAt(e.clientX); try{ wrap.setPointerCapture(e.pointerId); }catch(_e){} });
          wrap.addEventListener("pointermove", function(e){ if (scrubbing || e.pointerType === "mouse") inspectAt(e.clientX); });
          wrap.addEventListener("pointerup", function(){ scrubbing = false; });
          wrap.addEventListener("pointerleave", function(){
            scrubbing = false;
            if (xh) xh.style.display = "none";
            if (pxEl) pxEl.textContent = fmtUsd(data.price);
            if (rd) rd.textContent = lastL + " · " + fmtUsd(data.price);
          });
        }
      }

      function fetchChart(rng){
        curRng = rng;
        var box = document.getElementById("cc-body");
        if (box) box.innerHTML = '<div style="text-align:center;font-size:.82rem;color:var(--mu);padding:44px 8px">'+esc(t("chart_loading"))+'</div>';
        var url = isStock
          ? ("/api/app/stocks/" + encodeURIComponent(sym) + "/chart?range=" + encodeURIComponent(rng))
          : ("/api/app/markets/" + encodeURIComponent(sym) + "/chart?days=" + encodeURIComponent(rng));
        fetch(url).then(function(r){ return r.ok ? r.json() : null; })
          .then(function(j){ if (curRng === rng) renderBody(j); })
          .catch(function(){ if (curRng === rng) renderBody(null); });
      }

      var ch0 = Number(item.change_24h || 0), cls0 = ch0 > 0 ? "up" : (ch0 < 0 ? "dn" : "fl"), sg0 = ch0 > 0 ? "+" : "";
      var isFav = !!S.favs[favKey(kind, sym)], hasAl = !!S.alerts[favKey(kind, sym)];
      var iconHtml = isStock ? stockIcon(sym, 38) : coinIcon(sym, 38);
      var subTxt = isStock ? (sym + (item.sector ? " · " + item.sector : " · NASDAQ/NYSE")) : (sym + " / USD");
      var rngBtns = ranges.map(function(r){
        return '<button type="button" data-cr="'+esc(r[0])+'" class="'+(r[0]===curRng?"on":"")+'">'+esc(r[1])+'</button>';
      }).join("");

      openModal(
        '<div class="cchart-hd"><div class="cchart-id">'+iconHtml+'<div><b>'+esc(item.name || sym)+'</b><small>'+esc(subTxt)+'</small></div></div>'
        + '<div class="cchart-acts">'
        + '<button type="button" class="star-btn '+(isFav?"on":"")+'" id="cc-fav">'+(isFav?"★":"☆")+'</button>'
        + '<button type="button" class="star-btn '+(hasAl?"on":"")+'" id="cc-al">🔔</button>'
        + '</div></div>'
        + '<div class="cchart-px-row"><span class="cchart-px" id="cc-px">'+esc(item.price ? fmtUsd(item.price) : "—")+'</span>'
        + '<span class="mkt-chg '+cls0+'" id="cc-chg">'+sg0+ch0.toFixed(2)+'%</span></div>'
        + '<div class="cchart-rng" id="cc-rng">'+rngBtns+'</div>'
        + '<div class="cchart-box" id="cc-body"><div style="text-align:center;font-size:.82rem;color:var(--mu);padding:44px 8px">'+esc(t("chart_loading"))+'</div></div>'
        + '<div class="cchart-stats four" id="cc-stats"></div>'
        + '<button class="btn-sec" id="cc-cl" type="button">'+esc(onBack ? t("back") : t("close"))+'</button>'
      );
      document.getElementById("cc-cl").onclick = function(){ if (onBack) onBack(); else closeModal(); };
      document.getElementById("cc-fav").onclick = function(){
        var on = toggleFav(kind, sym);
        this.classList.toggle("on", on);
        this.textContent = on ? "★" : "☆";
      };
      document.getElementById("cc-al").onclick = function(){
        openAlertBubble(kind, sym, item.price);
      };
      document.querySelectorAll("#cc-rng button").forEach(function(b){
        b.onclick = function(){
          var r = b.getAttribute("data-cr"); haptic("sel");
          document.querySelectorAll("#cc-rng button").forEach(function(x){ x.classList.toggle("on", x === b); });
          fetchChart(r);
        };
      });
      fetchChart(curRng);
    }

    function openStocksSheet(){
      var items = S.stocks || [];
      function draw(q, favOnly){
        var ql = String(q || "").trim().toLowerCase();
        var filt = items.filter(function(st){
          if (favOnly && !S.favs[favKey("stock", st.symbol)]) return false;
          if (!ql) return true;
          return st.symbol.toLowerCase().indexOf(ql) >= 0 || (st.name || "").toLowerCase().indexOf(ql) >= 0 || (st.sector || "").toLowerCase().indexOf(ql) >= 0;
        });
        filt.sort(function(a, b){
          var fa = S.favs[favKey("stock", a.symbol)] ? 1 : 0;
          var fb = S.favs[favKey("stock", b.symbol)] ? 1 : 0;
          return fb - fa;
        });
        var box = document.getElementById("stk-list");
        if (!box) return;
        box.innerHTML = filt.map(function(st){
          var ch = Number(st.change_24h || 0), cls = ch > 0 ? "up" : (ch < 0 ? "dn" : "fl"), sg = ch > 0 ? "+" : "";
          var star = S.favs[favKey("stock", st.symbol)] ? " ★" : "";
          return '<div class="mkt-row" data-stk-row="'+esc(st.symbol)+'"><div class="l">'+stockIcon(st.symbol, 34)
            + '<div class="meta"><b>'+esc(st.name)+star+'</b><small>'+esc(st.symbol)+' · '+esc(st.sector || "")+'</small></div></div>'
            + '<div style="width:66px;flex-shrink:0">'+sparklineSvg(st.sparkline, ch, "sr-"+st.symbol)+'</div>'
            + '<div class="r"><b style="font-size:.9rem">'+esc(fmtUsd(st.price))+'</b><div><span class="mkt-chg '+cls+'">'+sg+ch.toFixed(2)+'%</span></div></div></div>';
        }).join("") || '<div class="empty">'+esc(t("stk_err"))+'</div>';
        box.querySelectorAll("[data-stk-row]").forEach(function(el){
          el.onclick = function(){ haptic("tap"); openAdvancedChart("stock", el.getAttribute("data-stk-row"), openStocksSheet); };
        });
      }
      var favOnly = false;
      openModal(
        '<div class="modal-hd"><h3>'+esc(t("stk_title"))+'</h3><button type="button" class="star-btn" id="stk-fav-f">☆ '+esc(t("fav_only"))+'</button></div>'
        + '<div class="adm-row"><input id="stk-q" placeholder="'+esc(t("stk_search"))+'"></div>'
        + '<div id="stk-list"></div>'
        + '<button class="btn-sec" id="stk-cl" type="button" style="margin-top:10px">'+esc(t("close"))+'</button>'
      );
      document.getElementById("stk-cl").onclick = closeModal;
      var qIn = document.getElementById("stk-q"), ff = document.getElementById("stk-fav-f");
      qIn.oninput = function(){ draw(qIn.value, favOnly); };
      ff.onclick = function(){
        favOnly = !favOnly; haptic("sel");
        ff.classList.toggle("on", favOnly);
        ff.textContent = (favOnly ? "★ " : "☆ ") + t("fav_only");
        draw(qIn.value, favOnly);
      };
      draw("", false);
    }

    function loadStocks(force){
      var hdrs = (force && S.initData) ? {"X-Telegram-Init-Data": S.initData} : {};
      fetch("/api/app/stocks" + (force ? "?force=1" : ""), {headers: hdrs})
        .then(function(r){ return r.json(); })
        .then(function(j){
          if (j && Array.isArray(j.items) && !j.items.length && !(S.stocks && S.stocks.length)){
            clearTimeout(S._stkRetry); S._stkRetry = setTimeout(function(){ loadStocks(true); }, 9000);
          }
          if (j && Array.isArray(j.items) && j.items.length){
            S.stocks = j.items;
            checkPriceAlerts("stock", S.stocks);
            var vp = document.getElementById("stk-strip");
            if (vp && vp.firstElementChild){
              vp.firstElementChild.innerHTML = S.stocks.map(function(st){ return stockTileHtml(st, 0); }).join("")
                + S.stocks.map(function(st){ return stockTileHtml(st, 1); }).join("");
              bindMarketAndStockStrips();
            }
          }
        }).catch(function(){});
    }

    function bindMarketAndStockStrips(){
      mountMarquee("crypto", "mkt-strip", -1, 26);
      mountMarquee("stocks", "stk-strip", 1, 20);
      var ma = document.getElementById("mkt-all"), mr = document.getElementById("mkt-ref"), mi = document.getElementById("mkt-info");
      if (ma) ma.onclick = function(){ haptic("tap"); ctx.openMarketsSheet(); };
      if (mr) mr.onclick = function(){ haptic("tap"); ctx.loadMarkets(true); };
      if (mi) mi.onclick = function(){ haptic("tap"); ctx.openInfoSheet("mkt"); };
      var sa = document.getElementById("stk-all"), sr = document.getElementById("stk-ref");
      if (sa) sa.onclick = function(){ haptic("tap"); openStocksSheet(); };
      if (sr) sr.onclick = function(){ haptic("tap"); loadStocks(true); };
      document.querySelectorAll("[data-coin-chart]").forEach(function(el){
        el.onclick = function(){
          if (wasDragged("crypto")) return;
          haptic("tap"); openAdvancedChart("crypto", el.getAttribute("data-coin-chart"));
        };
      });
      document.querySelectorAll("[data-stock-chart]").forEach(function(el){
        el.onclick = function(){
          if (wasDragged("stocks")) return;
          haptic("tap"); openAdvancedChart("stock", el.getAttribute("data-stock-chart"));
        };
      });
    }

    // ---- Announcements rendering (Banner / Card / Ticker / Popup) ----
    function buildAnnouncementsHtml(){
      var list = (S.announcements || []).filter(function(a){
        return a && a.kind !== "popup" && !S.dismissedAnns[a.id];
      });
      if (!list.length) return "";
      return '<div class="ann-stack">' + list.map(function(a){
        var st = a.style || "info", k = a.kind || "banner";
        var cta = (a.cta_text && a.cta_url) ? '<button type="button" class="ann-cta" data-ann-url="'+esc(a.cta_url)+'">'+esc(a.cta_text)+'</button>' : '';
        var xbtn = '<button type="button" class="ann-x" data-ann-dismiss="'+esc(a.id)+'" aria-label="Close">&times;</button>';
        if (k === "ticker"){
          var txt = (a.title && a.body) ? (a.title + " — " + a.body) : (a.title || a.body);
          return '<div class="ann ann-ticker ann-'+esc(st)+'"><div class="ann-tick-in"><span>📢 '+esc(txt)+'</span>'+cta+'</div>'+xbtn+'</div>';
        }
        var img = (k === "card" && a.image_url) ? '<img class="ann-img" src="'+esc(a.image_url)+'" alt="" loading="lazy">' : '';
        return '<div class="ann ann-'+esc(k)+' ann-'+esc(st)+'">'+img+'<div class="ann-cnt">'
          + (a.title ? '<b>'+esc(a.title)+'</b>' : '')
          + (a.body ? '<p>'+esc(a.body)+'</p>' : '')
          + cta + '</div>'+xbtn+'</div>';
      }).join("") + '</div>';
    }

    function bindAnnouncements(){
      document.querySelectorAll("[data-ann-dismiss]").forEach(function(b){
        b.onclick = function(){
          var id = b.getAttribute("data-ann-dismiss");
          S.dismissedAnns[id] = 1;
          _writeStore("tgp_ann_dismissed_v1", S.dismissedAnns);
          haptic("tap");
          var card = b.closest(".ann");
          if (card) card.remove();
        };
      });
      document.querySelectorAll("[data-ann-url]").forEach(function(b){
        b.onclick = function(){ haptic("tap"); openExternal(b.getAttribute("data-ann-url")); };
      });
    }

    var _shownPopupId = null;
    function maybeShowPopupAnnouncement(){
      if (S.modalOpen || S.bubbleOpen) return;
      var pop = (S.announcements || []).find(function(a){
        return a && a.kind === "popup" && !S.dismissedAnns[a.id] && a.id !== _shownPopupId;
      });
      if (!pop) return;
      _shownPopupId = pop.id;
      var cta = (pop.cta_text && pop.cta_url)
        ? '<button class="btn-main" id="pop-cta" type="button" style="margin-bottom:8px">'+esc(pop.cta_text)+'</button>' : '';
      openBubbleModal(
        (pop.image_url ? '<img src="'+esc(pop.image_url)+'" style="width:100%;max-height:150px;object-fit:cover;border-radius:14px;margin-bottom:10px" alt="">' : '')
        + '<h4>'+esc(pop.title || "Notice")+'</h4>'
        + (pop.body ? '<p style="font-size:.82rem;color:var(--mu);line-height:1.6;margin:0 0 12px;white-space:pre-line">'+esc(pop.body)+'</p>' : '')
        + cta
        + '<button class="btn-sec" id="pop-ok" type="button">'+esc(t("close"))+'</button>', true
      );
      var dismiss = function(){
        S.dismissedAnns[pop.id] = 1;
        _writeStore("tgp_ann_dismissed_v1", S.dismissedAnns);
        closeBubbleModal();
      };
      var ok = document.getElementById("pop-ok"); if (ok) ok.onclick = dismiss;
      var pc = document.getElementById("pop-cta"); if (pc) pc.onclick = function(){ dismiss(); openExternal(pop.cta_url); };
    }

    // ---- Swipe Navigation Across Main Tabs (RTL-aware, zero marquee/chart conflicts) ----
    var _swipeBound = false;
    function initSwipeNav(){
      if (_swipeBound) return;
      _swipeBound = true;
      var sx = 0, sy = 0, tracking = false;
      document.addEventListener("touchstart", function(e){
        if (!S.data || S.modalOpen || S.bubbleOpen || e.touches.length !== 1) return;
        var el = e.target;
        if (el && el.closest && el.closest(".marquee-vp,.cchart-wrap,.chart-card,input,textarea,select,.modal-bg,.bubble-bg")) return;
        sx = e.touches[0].clientX;
        sy = e.touches[0].clientY;
        tracking = true;
      }, {passive: true});
      document.addEventListener("touchend", function(e){
        if (!tracking) return;
        tracking = false;
        if (!e.changedTouches || !e.changedTouches.length) return;
        var dx = e.changedTouches[0].clientX - sx;
        var dy = e.changedTouches[0].clientY - sy;
        if (Math.abs(dx) < 62 || Math.abs(dx) < Math.abs(dy) * 1.45) return;
        var rtl = document.documentElement.dir === "rtl";
        var step = (dx < 0 ? 1 : -1) * (rtl ? -1 : 1);
        var next = S.tab + step;
        if (next >= 0 && next <= 3) setTab(next);
      }, {passive: true});
    }

    // ---- Multi-Wallet Linking & On-Chain Verification UI ----
    function openAddWalletModal(){
      var tcBtn = S.tcAddr
        ? '<button type="button" class="btn-sec" id="aw-tc" style="margin-bottom:10px">💎 '+esc(t("w_import_tc"))+' ('+esc(S.tcAddr.slice(0,6)+'…'+S.tcAddr.slice(-4))+')</button>'
        : '';
      openModal(
        '<h3>'+esc(t("add_wallet"))+'</h3>'
        + tcBtn
        + '<div class="fld"><label>'+esc(t("w_addr_lbl"))+'</label><input id="aw-addr" placeholder="'+esc(t("w_addr_ph"))+'" style="direction:ltr"></div>'
        + '<div class="fld"><label>'+esc(t("w_lbl_lbl"))+'</label><input id="aw-lbl" maxlength="48" placeholder="'+esc(t("w_lbl_ph"))+'"></div>'
        + '<button class="btn-main" id="aw-go" type="button">'+esc(t("add_wallet"))+'</button>'
        + '<button class="btn-sec" id="aw-cl" type="button" style="margin-top:8px">'+esc(t("close"))+'</button>'
      );
      document.getElementById("aw-cl").onclick = closeModal;
      function submitWallet(addr, source){
        var lbl = (document.getElementById("aw-lbl").value || "").trim();
        api("POST", "/api/app/wallets", {address: addr, label: lbl || null, source: source}).then(function(res){
          haptic("ok");
          toast(t("w_added"));
          closeModal();
          loadBootstrap();
          if (res && res.wallet && !res.already_verified){
            setTimeout(function(){ openVerifyWalletModal(res.wallet.id); }, 250);
          }
        }).catch(function(e){ toast(e.message); });
      }
      var tc = document.getElementById("aw-tc");
      if (tc) tc.onclick = function(){ submitWallet(S.tcAddr, "tonconnect"); };
      document.getElementById("aw-go").onclick = function(){
        var addr = (document.getElementById("aw-addr").value || "").trim();
        if (!addr){ toast("Enter address"); return; }
        submitWallet(addr, "manual");
      };
    }

    function openVerifyWalletModal(walletId){
      openModal('<h3>'+esc(t("w_ver_title"))+'</h3><div class="empty">'+esc(t("chart_loading"))+'</div>');
      api("POST", "/api/app/wallets/" + walletId + "/verify/start").then(function(ch){
        if (ch.status === "already_verified"){
          toast(t("w_ver_ok")); closeModal(); loadBootstrap(); return;
        }
        var isTron = ch.chain === "tron";
        var payBtns = "";
        if (!isTron){
          payBtns =
            (S.tcAddr ? '<button class="btn-main" id="wv-tc" type="button" style="margin-bottom:8px">💎 '+esc(t("w_ver_pay_tc"))+'</button>' : '')
            + (ch.money_url ? '<button class="btn-sec" id="wv-tg" type="button" style="margin-bottom:8px">✈️ '+esc(t("w_ver_pay_tg"))+'</button>' : '')
            + (ch.ton_url ? '<button class="btn-sec" id="wv-ton" type="button" style="margin-bottom:8px">👛 '+esc(t("w_ver_pay_ton"))+'</button>' : '');
        } else {
          payBtns = '<div class="adv-note">'+esc(t("w_tron_note"))+'</div>';
        }
        openModal(
          '<h3>'+esc(t("w_ver_title"))+'</h3>'
          + '<p style="font-size:.8rem;color:var(--mu);line-height:1.55;margin:0 0 10px">'+esc(t("w_ver_desc"))+'</p>'
          + '<div class="adm-card"><div class="adm-sub">'+esc(t("w_ver_amt"))+'</div>'
          + '<div style="display:flex;justify-content:space-between;align-items:center;gap:8px;margin-top:4px">'
          + '<b style="font-size:1.12rem;direction:ltr;color:var(--ac)">'+esc(ch.amount_formatted)+'</b>'
          + '<button class="chip pri" id="wv-cp-amt" type="button">'+svgIcon("copy")+esc(t("w_ver_copy_amt"))+'</button></div></div>'
          + '<div class="adm-card"><div class="adm-sub">'+esc(t("w_ver_addr"))+'</div>'
          + '<div style="display:flex;justify-content:space-between;align-items:center;gap:8px;margin-top:4px">'
          + '<code style="font-size:.75rem;word-break:break-all;direction:ltr">'+esc(ch.address)+'</code>'
          + '<button class="chip" id="wv-cp-adr" type="button">'+svgIcon("copy")+'</button></div></div>'
          + payBtns
          + '<button class="btn-main" id="wv-chk" type="button">🔄 '+esc(t("w_ver_check"))+'</button>'
          + '<div id="wv-msg" style="font-size:.78rem;color:var(--mu);text-align:center;margin-top:8px"></div>'
          + '<button class="btn-sec" id="wv-cl" type="button" style="margin-top:8px">'+esc(t("close"))+'</button>'
        );
        document.getElementById("wv-cl").onclick = closeModal;
        document.getElementById("wv-cp-amt").onclick = function(){ copyText(ch.amount_plain); };
        document.getElementById("wv-cp-adr").onclick = function(){ copyText(ch.address); };
        var btg = document.getElementById("wv-tg"); if (btg) btg.onclick = function(){ openExternal(ch.money_url); };
        var bton = document.getElementById("wv-ton"); if (bton) bton.onclick = function(){ openExternal(ch.ton_url); };
        var btc = document.getElementById("wv-tc");
        if (btc) btc.onclick = function(){
          var ui = ctx.getTcUI && ctx.getTcUI();
          if (!ui){ toast("TON Connect not ready"); return; }
          ui.sendTransaction({
            validUntil: Math.floor(Date.now() / 1000) + 600,
            messages: [{address: ch.address, amount: String(ch.amount_units)}]
          }).then(function(){
            haptic("ok");
            var m = document.getElementById("wv-msg");
            if (m) m.textContent = "⏳ Transaction submitted! Wait ~10s and tap Check.";
          }).catch(function(e){ toast(e && e.message ? e.message : "Cancelled"); });
        };
        document.getElementById("wv-chk").onclick = function(){
          var btn = this, m = document.getElementById("wv-msg");
          btn.disabled = true;
          api("POST", "/api/app/wallets/" + walletId + "/verify/check", {challenge_id: ch.challenge_id}).then(function(res){
            btn.disabled = false;
            if (res.status === "verified"){
              haptic("ok"); celebrate(); toast(t("w_ver_ok")); closeModal(); loadBootstrap();
            } else {
              haptic("tap");
              if (m) m.textContent = "⏳ " + (res.message || res.status);
            }
          }).catch(function(e){ btn.disabled = false; toast(e.message); });
        };
      }).catch(function(e){
        toast(e.message); closeModal();
      });
    }

    function walletActionsHtml(w){
      var ver = w.status === "verified";
      return '<div class="acts">'
        + (!ver ? '<button class="chip pri" data-w-ver="'+w.id+'" type="button">🛡️ '+esc(t("w_verify"))+'</button>' : '')
        + (ver && !w.is_default ? '<button class="chip" data-w-def="'+w.id+'" type="button">⭐ '+esc(t("w_set_def"))+'</button>' : '')
        + '<button class="chip" data-copy="'+esc(w.address)+'" type="button">'+svgIcon("copy")+esc(t("copy"))+'</button>'
        + '<button class="chip er" data-w-del="'+w.id+'" type="button">'+svgIcon("trash")+esc(t("del"))+'</button>'
        + '</div>';
    }

    function bindWalletActions(r){
      var addBtn = document.getElementById("btn-add-wallet");
      if (addBtn) addBtn.onclick = function(){ haptic("tap"); openAddWalletModal(); };
      r.querySelectorAll("[data-w-ver]").forEach(function(b){
        b.onclick = function(){ haptic("tap"); openVerifyWalletModal(Number(b.getAttribute("data-w-ver"))); };
      });
      r.querySelectorAll("[data-w-def]").forEach(function(b){
        b.onclick = function(){
          var id = Number(b.getAttribute("data-w-def"));
          api("POST", "/api/app/wallets/" + id + "/default").then(function(){ haptic("ok"); loadBootstrap(); }).catch(function(e){ toast(e.message); });
        };
      });
      r.querySelectorAll("[data-w-del]").forEach(function(b){
        b.onclick = function(){
          var id = Number(b.getAttribute("data-w-del"));
          confirmSheet(t("w_del_confirm"), function(){
            api("DELETE", "/api/app/wallets/" + id).then(function(){ haptic("ok"); closeBubbleModal(); loadBootstrap(); }).catch(function(e){ toast(e.message); });
          });
        };
      });
    }

    // ---- Full-Access Admin Command Center (Admins Only) ----
    function openAdminPanel(initTab){
      if (!S.data || !S.data.user || !S.data.user.is_admin) return;
      var curTab = initTab || "ov";
      var tabs = [
        ["ov", t("adm_ov")], ["ann", t("adm_ann")], ["usr", t("adm_usr")],
        ["pay", t("adm_pay")], ["tkt", t("adm_tkt")], ["sys", t("adm_sys")]
      ];
      openModal(
        '<div class="adm-hero"><div class="hi"><svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><path d="M12 3l8 3v6c0 4.5-3.4 8-8 9-4.6-1-8-4.5-8-9V6l8-3z"/><path d="M9 12l2 2 4-4"/></svg></div>'
        + '<div><b>'+esc(t("adm_title"))+'</b><small><i></i>Live · Bot sync</small></div>'
        + '<button class="icon-btn" id="adm-ref" type="button" aria-label="Refresh">'+svgIcon("refresh")+'</button></div>'
        + '<div class="adm-tabs" id="adm-tabs">'
        + tabs.map(function(tb){ return '<button type="button" data-at="'+tb[0]+'" class="'+(tb[0]===curTab?"on":"")+'">'+esc(tb[1])+'</button>'; }).join("")
        + '</div><div id="adm-body"><div class="empty">'+esc(t("chart_loading"))+'</div></div>'
        + '<button class="btn-sec" id="adm-cl" type="button" style="margin-top:10px">'+esc(t("close"))+'</button>'
      );
      var sh = document.getElementById("modal-sheet"); if (sh) sh.classList.add("adm-sheet");
      document.getElementById("adm-cl").onclick = closeModal;
      document.getElementById("adm-ref").onclick = function(){ haptic("tap"); loadTab(curTab); };
      document.querySelectorAll("#adm-tabs button").forEach(function(b){
        b.onclick = function(){
          curTab = b.getAttribute("data-at"); haptic("sel");
          document.querySelectorAll("#adm-tabs button").forEach(function(x){ x.classList.toggle("on", x === b); });
          loadTab(curTab);
        };
      });

      function setBody(h){ var el = document.getElementById("adm-body"); if (el) el.innerHTML = h; }
      function skelHtml(){
        return '<div class="adm-card"><div class="tgp-skel" style="width:48%"></div><div class="tgp-skel" style="width:86%"></div><div class="tgp-skel" style="width:64%"></div></div>'
          + '<div class="adm-card"><div class="tgp-skel" style="width:55%"></div><div class="tgp-skel" style="width:78%"></div></div>';
      }
      function withBusy(btn, fn){
        if (!btn || btn.disabled) return;
        btn.disabled = true; btn.classList.add("btn-busy");
        Promise.resolve().then(fn).finally(function(){
          if (btn){ btn.disabled = false; btn.classList.remove("btn-busy"); }
        });
      }

      function loadTab(tab){
        setBody(skelHtml());
        if (tab === "ov") loadOverview();
        else if (tab === "ann") loadAnns();
        else if (tab === "usr") loadUsers("", "all");
        else if (tab === "pay") loadPayments("", "all");
        else if (tab === "tkt") loadTickets("open");
        else if (tab === "sys") loadSystem();
      }

      function loadOverview(){
        api("GET", "/api/app/admin/overview").then(function(ov){
          var vol = (ov.daily_24h_volume || []).map(function(v){ return v.formatted; }).join(" · ") || "0";
          setBody(
            '<div class="adm-kpi-grid">'
            + '<div class="adm-kpi"><small>'+esc(t("adm_users"))+'</small><b>'+ov.users+'</b></div>'
            + '<div class="adm-kpi"><small>'+esc(t("adm_paid"))+'</small><b style="color:var(--ok)">'+ov.paid_orders+'</b></div>'
            + '<div class="adm-kpi"><small>'+esc(t("adm_open"))+'</small><b style="color:var(--ac)">'+ov.open_orders+'</b></div>'
            + '<div class="adm-kpi"><small>'+esc(t("adm_rev"))+'</small><b style="color:var(--wn)">'+ov.review_orders+'</b></div>'
            + '<div class="adm-kpi"><small>'+esc(t("adm_tkt_open"))+'</small><b>'+ov.open_tickets+'</b></div>'
            + '<div class="adm-kpi"><small>'+esc(t("adm_db"))+'</small><b>'+ov.db_ping_ms+'ms</b></div>'
            + '</div>'
            + '<div class="adm-card"><div class="adm-card-hd"><b>'+esc(t("adm_24h"))+'</b><span class="badge ok">'+ov.daily_24h_count+' tx</span></div>'
            + '<div class="adm-sub" style="direction:ltr;font-weight:800">'+esc(vol)+'</div></div>'
            + '<div class="adm-card"><div class="adm-card-hd"><b>'+esc(t("adm_provs"))+'</b><span class="badge">'
            + ov.providers_healthy+'/'+ov.providers_total+' OK</span></div>'
            + '<div class="adm-sub">Ads: '+ov.announcements_active+'/'+ov.announcements_total
            + ' · Jobs: '+ov.jobs_queued+' (dead: '+ov.jobs_dead+') · Errors 24h: '+ov.errors_24h+'</div></div>'
            + '<button class="btn-sec" id="adm-exp" type="button">📥 '+esc(t("adm_export"))+'</button>'
          );
          document.getElementById("adm-exp").onclick = function(){
            var btn = this;
            withBusy(btn, function(){
              return fetch("/api/app/admin/export?days=30", {headers: {"X-Telegram-Init-Data": S.initData}})
                .then(function(r){ if (!r.ok) throw new Error("HTTP " + r.status); return r.blob(); })
                .then(function(blob){
                  var u = URL.createObjectURL(blob), a = document.createElement("a");
                  a.href = u; a.download = "tgp-payments-30d.csv"; a.click();
                  setTimeout(function(){ URL.revokeObjectURL(u); }, 2000);
                  haptic("ok");
                }).catch(function(){ toast("Export failed"); });
            });
          };
        }).catch(function(e){ setBody('<div class="empty">'+esc(e.message)+'</div>'); });
      }

      function loadAnns(){
        api("GET", "/api/app/admin/announcements").then(function(res){
          var items = res.items || [];
          var formHtml =
            '<div class="adm-card"><b>➕ '+esc(t("ann_new"))+'</b>'
            + '<div class="fld" style="margin-top:8px"><label>'+esc(t("ann_title_lbl"))+'</label><input id="an-ti" maxlength="120"></div>'
            + '<div class="fld"><label>'+esc(t("ann_body_lbl"))+'</label><textarea id="an-bd" rows="2" maxlength="600" style="width:100%;padding:9px;border-radius:12px;border:1px solid var(--glass-bd);background:var(--glass-strong);color:var(--tx);font-family:inherit"></textarea></div>'
            + '<div class="adm-row">'
            + '<select id="an-kd"><option value="banner">'+esc(t("k_banner"))+'</option><option value="card">'+esc(t("k_card"))+'</option><option value="popup">'+esc(t("k_popup"))+'</option><option value="ticker">'+esc(t("k_ticker"))+'</option></select>'
            + '<select id="an-pl"><option value="both">'+esc(t("p_both"))+'</option><option value="app">'+esc(t("p_app"))+'</option><option value="web">'+esc(t("p_web"))+'</option></select>'
            + '</div>'
            + '<div class="adm-row">'
            + '<select id="an-st"><option value="info">'+esc(t("s_info"))+'</option><option value="promo">'+esc(t("s_promo"))+'</option><option value="warn">'+esc(t("s_warn"))+'</option><option value="success">'+esc(t("s_success"))+'</option></select>'
            + '<select id="an-lg"><option value="all">ALL</option><option value="fa">FA</option><option value="en">EN</option><option value="ru">RU</option><option value="ar">AR</option></select>'
            + '</div>'
            + '<div class="adm-row"><input id="an-ct" placeholder="'+esc(t("ann_cta_t"))+'"><input id="an-cu" placeholder="'+esc(t("ann_cta_u"))+'" style="direction:ltr"></div>'
            + '<div class="fld"><input id="an-im" placeholder="'+esc(t("ann_img_u"))+'" style="direction:ltr"></div>'
            + '<label style="display:flex;align-items:center;gap:7px;font-size:.78rem;margin:6px 0 10px"><input type="checkbox" id="an-pin" style="width:auto"> '+esc(t("ann_pin"))+'</label>'
            + '<button class="btn-main" id="an-save" type="button">'+esc(t("ann_save"))+'</button></div>';
          var listHtml = items.map(function(a){
            return '<div class="adm-card"><div class="adm-card-hd"><b>'+esc(a.title || a.body.slice(0,40))+'</b>'
              + '<span class="badge '+(a.active?"ok":"wn")+'">'+esc(a.kind)+' · '+esc(a.placement)+'</span></div>'
              + '<div class="adm-sub">'+esc(a.body || "")+'</div>'
              + '<div class="acts" style="margin-top:8px">'
              + '<button class="chip" data-an-tog="'+esc(a.id)+'" type="button">'+(a.active ? "⏸" : "▶️")+'</button>'
              + '<button class="chip er" data-an-del="'+esc(a.id)+'" type="button">'+esc(t("del"))+'</button>'
              + '</div></div>';
          }).join("") || '<div class="empty">'+esc(t("ann_empty"))+'</div>';
          setBody(formHtml + listHtml);
          document.getElementById("an-save").onclick = function(){
            var btn = this;
            var payload = {
              title: document.getElementById("an-ti").value,
              body: document.getElementById("an-bd").value,
              kind: document.getElementById("an-kd").value,
              placement: document.getElementById("an-pl").value,
              style: document.getElementById("an-st").value,
              lang: document.getElementById("an-lg").value,
              cta_text: document.getElementById("an-ct").value,
              cta_url: document.getElementById("an-cu").value,
              image_url: document.getElementById("an-im").value,
              pinned: document.getElementById("an-pin").checked,
              active: true
            };
            withBusy(btn, function(){
              return api("POST", "/api/app/admin/announcements", payload).then(function(){
                haptic("ok"); toast(t("ann_saved")); loadAnns(); loadBootstrap();
              }).catch(function(e){ toast(e.message); });
            });
          };
          document.querySelectorAll("[data-an-tog]").forEach(function(b){
            b.onclick = function(){
              withBusy(b, function(){
                return api("POST", "/api/app/admin/announcements/" + encodeURIComponent(b.getAttribute("data-an-tog")) + "/toggle")
                  .then(function(){ haptic("ok"); loadAnns(); loadBootstrap(); }).catch(function(e){ toast(e.message); });
              });
            };
          });
          document.querySelectorAll("[data-an-del]").forEach(function(b){
            b.onclick = function(){
              var aid = b.getAttribute("data-an-del");
              confirmSheet(t("adm_cfm_del_ann"), function(){
                withBusy(b, function(){
                  return api("DELETE", "/api/app/admin/announcements/" + encodeURIComponent(aid))
                    .then(function(){ haptic("ok"); closeBubbleModal(); loadAnns(); loadBootstrap(); }).catch(function(e){ toast(e.message); });
                });
              });
            };
          });
        }).catch(function(e){ setBody('<div class="empty">'+esc(e.message)+'</div>'); });
      }

      function loadUsers(q, st){
        api("GET", "/api/app/admin/users?status="+encodeURIComponent(st)+"&q="+encodeURIComponent(q)).then(function(res){
          var rows = (res.users || []).map(function(u){
            var blk = u.status === "blocked";
            return '<div class="adm-card"><div class="adm-card-hd"><b>'+esc(u.display_name || String(u.telegram_id))+'</b>'
              + '<span class="badge '+(blk?"er":"ok")+'">'+esc(u.status)+'</span></div>'
              + '<div class="adm-sub">ID: '+u.telegram_id+(u.username ? " · @"+esc(u.username) : "")+' · '+esc(u.language || "—")+'</div>'
              + '<div class="acts" style="margin-top:7px">'
              + '<button class="chip pri" data-u-ins="'+u.telegram_id+'" type="button">'+esc(t("adm_inspect"))+'</button>'
              + '<button class="chip '+(blk?"ok":"er")+'" data-u-st="'+u.telegram_id+'" data-ns="'+(blk?"active":"blocked")+'" type="button">'+esc(blk ? t("adm_unblock") : t("adm_block"))+'</button>'
              + '</div></div>';
          }).join("") || '<div class="empty">—</div>';
          setBody(
            '<div class="adm-row"><input id="au-q" value="'+esc(q)+'" placeholder="'+esc(t("adm_search_u"))+'">'
            + '<select id="au-s" style="max-width:110px"><option value="all"'+(st==="all"?" selected":"")+'>All</option>'
            + '<option value="active"'+(st==="active"?" selected":"")+'>Active</option>'
            + '<option value="blocked"'+(st==="blocked"?" selected":"")+'>Blocked</option></select>'
            + '<button class="chip pri" id="au-go" type="button">🔍</button></div>' + rows
          );
          document.getElementById("au-go").onclick = function(){ loadUsers(document.getElementById("au-q").value, document.getElementById("au-s").value); };
          document.querySelectorAll("[data-u-st]").forEach(function(b){
            b.onclick = function(){
              var uid = b.getAttribute("data-u-st"), ns = b.getAttribute("data-ns");
              confirmSheet(t("adm_cfm_blk") + " (" + uid + " → " + ns + ")", function(){
                withBusy(b, function(){
                  return api("POST", "/api/app/admin/users/"+uid+"/status", {status: ns})
                    .then(function(){ haptic("ok"); closeBubbleModal(); loadUsers(q, st); }).catch(function(e){ toast(e.message); });
                });
              });
            };
          });
          document.querySelectorAll("[data-u-ins]").forEach(function(b){
            b.onclick = function(){
              withBusy(b, function(){
                return api("GET", "/api/app/admin/users/"+b.getAttribute("data-u-ins")).then(function(d){
                  var ws = (d.wallets||[]).map(function(w){ return w.chain.toUpperCase()+" ["+w.status+"] "+w.address; }).join("\n") || "—";
                  openBubbleModal(
                    '<h4>👤 '+esc(d.user.display_name)+' ('+d.user.telegram_id+')</h4>'
                    + '<div class="adm-sub">Wallets ('+(d.wallets||[]).length+') · Links ('+(d.links||[]).length+') · Orders ('+d.orders_total+')</div>'
                    + '<div class="codebox" style="margin-top:8px;white-space:pre-wrap">'+esc(ws)+'</div>'
                    + '<button class="btn-sec" id="ui-cl" type="button">'+esc(t("close"))+'</button>', true
                  );
                  document.getElementById("ui-cl").onclick = closeBubbleModal;
                }).catch(function(e){ toast(e.message); });
              });
            };
          });
        }).catch(function(e){ setBody('<div class="empty">'+esc(e.message)+'</div>'); });
      }

      function loadPayments(q, grp){
        api("GET", "/api/app/admin/payments?group="+encodeURIComponent(grp)+"&q="+encodeURIComponent(q)).then(function(res){
          var rows = (res.items || []).map(function(p){
            return '<div class="adm-card"><div class="adm-card-hd"><b>'+esc(p.formatted_amount)+' · '+esc(p.tracking_code)+'</b>'
              + '<span class="badge">'+esc(p.status_label)+'</span></div>'
              + '<div class="adm-sub">'+esc(p.payer_name)+' → '+esc(p.recipient_name)+'</div>'
              + '<div class="acts" style="margin-top:7px">'
              + '<button class="chip" data-p-ins="'+esc(p.id)+'" type="button">'+esc(t("adm_events"))+'</button>'
              + (p.can_approve ? '<button class="chip pri" data-p-app="'+esc(p.id)+'" data-p-code="'+esc(p.tracking_code)+'" type="button">✅ '+esc(t("adm_approve"))+'</button>' : '')
              + (p.can_reject ? '<button class="chip er" data-p-rej="'+esc(p.id)+'" data-p-code="'+esc(p.tracking_code)+'" type="button">❌ '+esc(t("adm_reject"))+'</button>' : '')
              + '</div></div>';
          }).join("") || '<div class="empty">—</div>';
          setBody(
            '<div class="adm-row"><input id="ap-q" value="'+esc(q)+'" placeholder="'+esc(t("adm_search_p"))+'">'
            + '<select id="ap-g" style="max-width:110px">'
            + ["all","review","open","done","bad"].map(function(g){ return '<option value="'+g+'"'+(g===grp?" selected":"")+'>'+g.toUpperCase()+'</option>'; }).join("")
            + '</select><button class="chip pri" id="ap-go" type="button">🔍</button></div>'
            + '<div class="adm-sub" style="margin-bottom:6px">Total: '+res.total+'</div>' + rows
          );
          document.getElementById("ap-go").onclick = function(){ loadPayments(document.getElementById("ap-q").value, document.getElementById("ap-g").value); };
          document.querySelectorAll("[data-p-app]").forEach(function(b){
            b.onclick = function(){
              var pid = b.getAttribute("data-p-app"), code = b.getAttribute("data-p-code") || "";
              confirmSheet(t("adm_cfm_app") + (code ? " (" + code + ")" : ""), function(){
                withBusy(b, function(){
                  return api("POST", "/api/app/admin/payments/"+encodeURIComponent(pid)+"/approve")
                    .then(function(){ haptic("ok"); closeBubbleModal(); loadPayments(q, grp); }).catch(function(e){ toast(e.message); });
                });
              });
            };
          });
          document.querySelectorAll("[data-p-rej]").forEach(function(b){
            b.onclick = function(){
              var pid = b.getAttribute("data-p-rej"), code = b.getAttribute("data-p-code") || "";
              confirmSheet(t("adm_cfm_rej") + (code ? " (" + code + ")" : ""), function(){
                withBusy(b, function(){
                  return api("POST", "/api/app/admin/payments/"+encodeURIComponent(pid)+"/reject")
                    .then(function(){ haptic("ok"); closeBubbleModal(); loadPayments(q, grp); }).catch(function(e){ toast(e.message); });
                });
              });
            };
          });
          document.querySelectorAll("[data-p-ins]").forEach(function(b){
            b.onclick = function(){
              withBusy(b, function(){
                return api("GET", "/api/app/admin/payments/"+encodeURIComponent(b.getAttribute("data-p-ins"))).then(function(d){
                  var evs = (d.events||[]).map(function(e){ return (e.from||"—")+" → "+e.to+" ("+(e.actor||"")+") "+(e.reason||""); }).join("\n") || "—";
                  openBubbleModal(
                    '<h4>💳 '+esc(d.payment.tracking_code)+'</h4>'
                    + '<div class="adm-sub">'+esc(d.payment.formatted_amount)+' · '+esc(d.payment.status_label)+'</div>'
                    + (d.payment.matched_tx_hash ? '<div class="codebox" style="margin-top:6px">TX: '+esc(d.payment.matched_tx_hash)+'</div>' : '')
                    + '<div class="codebox" style="margin-top:6px;white-space:pre-wrap">'+esc(evs)+'</div>'
                    + '<button class="btn-sec" id="pi-cl" type="button">'+esc(t("close"))+'</button>', true
                  );
                  document.getElementById("pi-cl").onclick = closeBubbleModal;
                }).catch(function(e){ toast(e.message); });
              });
            };
          });
        }).catch(function(e){ setBody('<div class="empty">'+esc(e.message)+'</div>'); });
      }

      function loadTickets(st){
        api("GET", "/api/app/admin/tickets?status="+encodeURIComponent(st)).then(function(res){
          var rows = (res.tickets || []).map(function(tk){
            return '<div class="adm-card"><div class="adm-card-hd"><b>#'+tk.id+' · '+esc(tk.user_name)+'</b>'
              + '<span class="badge '+(tk.status==="open"?"wn":"ok")+'">'+esc(tk.status)+'</span></div>'
              + '<div class="adm-sub" style="margin-bottom:7px">'+esc(tk.body)+'</div>'
              + (tk.answer ? '<div class="adm-sub" style="color:var(--ok)">↳ '+esc(tk.answer)+'</div>' : '')
              + (tk.status === "open"
                ? '<div class="adm-row" style="margin-top:7px"><input id="tk-ans-'+tk.id+'" placeholder="'+esc(t("adm_reply_ph"))+'">'
                  + '<button class="chip pri" data-tk-ans="'+tk.id+'" type="button">'+esc(t("adm_reply"))+'</button>'
                  + '<button class="chip er" data-tk-cl="'+tk.id+'" type="button">'+esc(t("adm_close_tk"))+'</button></div>'
                : '')
              + '</div>';
          }).join("") || '<div class="empty">—</div>';
          setBody(
            '<div class="adm-row"><select id="at-s">'
            + ["open","answered","closed","all"].map(function(s){ return '<option value="'+s+'"'+(s===st?" selected":"")+'>'+s.toUpperCase()+'</option>'; }).join("")
            + '</select></div>' + rows
          );
          document.getElementById("at-s").onchange = function(){ loadTickets(this.value); };
          document.querySelectorAll("[data-tk-ans]").forEach(function(b){
            b.onclick = function(){
              var id = b.getAttribute("data-tk-ans");
              var txt = (document.getElementById("tk-ans-"+id).value || "").trim();
              if (!txt) return;
              withBusy(b, function(){
                return api("POST", "/api/app/admin/tickets/"+id+"/answer", {answer: txt}).then(function(){
                  haptic("ok"); toast(t("adm_sent_tg")); loadTickets(st);
                }).catch(function(e){ toast(e.message); });
              });
            };
          });
          document.querySelectorAll("[data-tk-cl]").forEach(function(b){
            b.onclick = function(){
              withBusy(b, function(){
                return api("POST", "/api/app/admin/tickets/"+b.getAttribute("data-tk-cl")+"/close")
                  .then(function(){ haptic("ok"); loadTickets(st); }).catch(function(e){ toast(e.message); });
              });
            };
          });
        }).catch(function(e){ setBody('<div class="empty">'+esc(e.message)+'</div>'); });
      }

      function loadSystem(){
        Promise.all([
          api("GET", "/api/app/admin/channel"),
          api("GET", "/api/app/admin/providers"),
          api("GET", "/api/app/admin/logs")
        ]).then(function(arr){
          var ch = (arr[0] && arr[0].channel) || {};
          var provs = (arr[1] && arr[1].providers) || [];
          var logs = arr[2] || {};
          var pHtml = provs.map(function(p){
            return '<div class="adm-log-row" style="display:flex;justify-content:space-between;align-items:center;gap:8px">'
              + '<span><b>'+esc(p.name)+'</b> ('+esc(p.kind)+') · fails: '+p.consecutive_failures+'</span>'
              + '<button class="chip '+(p.enabled?"ok":"wn")+'" data-pr-tog="'+p.id+'" type="button">'+(p.enabled?"ON":"OFF")+'</button></div>';
          }).join("") || '<div class="adm-sub">—</div>';
          var auHtml = (logs.audit || []).slice(0, 12).map(function(a){
            return '<div class="adm-log-row"><b>'+esc(a.action)+'</b> · actor '+esc(a.actor_telegram_id || a.actor || "sys")+' · '+esc(a.target_type || "")+' '+esc(a.target_id || "")+'</div>';
          }).join("") || '<div class="adm-sub">—</div>';
          var evHtml = (logs.events || []).slice(0, 10).map(function(e){
            return '<div class="adm-log-row"><b>['+esc(e.level)+'] '+esc(e.source)+'</b>: '+esc(e.message)+'</div>';
          }).join("") || '<div class="adm-sub">—</div>';

          setBody(
            '<div class="adm-card"><b>📣 '+esc(t("adm_bc_title"))+'</b>'
            + '<textarea id="bc-txt" rows="3" maxlength="3500" placeholder="'+esc(t("adm_bc_ph"))+'" style="width:100%;margin:8px 0;padding:9px;border-radius:12px;border:1px solid var(--glass-bd);background:var(--glass-strong);color:var(--tx);font-family:inherit"></textarea>'
            + '<button class="btn-main" id="bc-go" type="button">'+esc(t("adm_bc_send"))+'</button></div>'
            + '<div class="adm-card"><b>📢 '+esc(t("adm_ch_title"))+'</b>'
            + '<div class="adm-row" style="margin-top:8px"><input id="ch-id" value="'+esc(ch.chat || "")+'" placeholder="'+esc(t("adm_ch_ph"))+'" style="direction:ltr">'
            + '<label style="display:inline-flex;align-items:center;gap:4px;font-size:.76rem"><input type="checkbox" id="ch-en" '+(ch.enabled?"checked":"")+' style="width:auto"> ON</label></div>'
            + '<button class="btn-sec" id="ch-save" type="button">'+esc(t("adm_ch_save"))+'</button></div>'
            + '<div class="adm-card"><b>🔌 '+esc(t("adm_provs_hd"))+'</b><div style="margin-top:8px">'+pHtml+'</div></div>'
            + '<div class="adm-card"><b>📜 '+esc(t("adm_audit"))+'</b><div style="margin-top:8px">'+auHtml+'</div></div>'
            + '<div class="adm-card"><b>⚙️ '+esc(t("adm_sys_ev"))+'</b><div style="margin-top:8px">'+evHtml+'</div></div>'
          );
          document.getElementById("bc-go").onclick = function(){
            var btn = this;
            var txt = (document.getElementById("bc-txt").value || "").trim();
            if (!txt) return;
            confirmSheet(t("adm_cfm_bc"), function(){
              withBusy(btn, function(){
                return api("POST", "/api/app/admin/broadcast", {text: txt}).then(function(r){
                  haptic("ok"); closeBubbleModal(); toast(t("adm_bc_ok") + " (#" + r.id + ")");
                  document.getElementById("bc-txt").value = "";
                }).catch(function(e){ toast(e.message); });
              });
            });
          };
          document.getElementById("ch-save").onclick = function(){
            var btn = this;
            withBusy(btn, function(){
              return api("POST", "/api/app/admin/channel", {
                chat: document.getElementById("ch-id").value,
                enabled: document.getElementById("ch-en").checked
              }).then(function(){ haptic("ok"); toast("Saved"); }).catch(function(e){ toast(e.message); });
            });
          };
          document.querySelectorAll("[data-pr-tog]").forEach(function(b){
            b.onclick = function(){
              withBusy(b, function(){
                return api("POST", "/api/app/admin/providers/"+b.getAttribute("data-pr-tog")+"/toggle")
                  .then(function(){ haptic("ok"); loadSystem(); }).catch(function(e){ toast(e.message); });
              });
            };
          });
        }).catch(function(e){ setBody('<div class="empty">'+esc(e.message)+'</div>'); });
      }

      loadTab(curTab);
    }

    function celebrate(x, y){
      if (window.matchMedia && window.matchMedia("(prefers-reduced-motion: reduce)").matches) return;
      var cx = (typeof x === "number" && isFinite(x)) ? x : (window.innerWidth / 2);
      var cy = (typeof y === "number" && isFinite(y)) ? y : (window.innerHeight * 0.36);
      var wrap = document.createElement("div");
      wrap.className = "tgp-burst";
      var cols = ["#0098ea", "#38bdf8", "#ffffff", "#60a5fa", "#10b981", "#818cf8"];
      for (var i = 0; i < 14; i++){
        var sp = document.createElement("span");
        sp.className = "tgp-spark";
        var ang = (Math.PI * 2 * i) / 14 + (Math.random() * 0.22);
        var dist = 46 + Math.random() * 50;
        sp.style.left = cx + "px";
        sp.style.top = cy + "px";
        sp.style.background = cols[i % cols.length];
        sp.style.setProperty("--dx", (Math.cos(ang) * dist).toFixed(1) + "px");
        sp.style.setProperty("--dy", (Math.sin(ang) * dist - 16).toFixed(1) + "px");
        sp.style.setProperty("--rot", (Math.round(Math.random() * 260 - 130)) + "deg");
        wrap.appendChild(sp);
      }
      document.body.appendChild(wrap);
      setTimeout(function(){ wrap.remove(); }, 820);
    }

    // Native-feeling swipe-down-to-dismiss gesture for Liquid Glass bottom sheets
    var _sheetDismissBound = false;
    function initSheetDismiss(){
      if (_sheetDismissBound) return;
      _sheetDismissBound = true;
      var sy = 0, dy = 0, dragging = false;
      document.addEventListener("touchstart", function(e){
        if (!S.modalOpen || S.bubbleOpen || e.touches.length !== 1) return;
        var sh = document.getElementById("modal-sheet");
        if (!sh || !e.target || !sh.contains(e.target) || sh.scrollTop > 2) return;
        if (e.target.closest && e.target.closest(".cchart-wrap,input,textarea,select")) return;
        sy = e.touches[0].clientY; dy = 0; dragging = true;
      }, {passive: true});
      document.addEventListener("touchmove", function(e){
        if (!dragging || !e.touches.length) return;
        var sh = document.getElementById("modal-sheet");
        if (!sh) return;
        dy = e.touches[0].clientY - sy;
        if (dy > 6){
          sh.style.transition = "none";
          sh.style.transform = "translateY(" + Math.min(180, dy * 0.65).toFixed(1) + "px)";
        }
      }, {passive: true});
      document.addEventListener("touchend", function(){
        if (!dragging) return;
        dragging = false;
        var sh = document.getElementById("modal-sheet");
        if (!sh) return;
        sh.style.transition = "transform .24s cubic-bezier(.22,1,.36,1)";
        if (dy > 82){
          sh.style.transform = "";
          haptic("tap");
          closeModal();
        } else {
          sh.style.transform = "";
        }
        dy = 0;
      }, {passive: true});
    }

    // Zero-overhead pointer-reactive specular glow on tactile Liquid Glass orbs
    var _specBound = false;
    function initSpecularTouch(){
      if (_specBound) return;
      _specBound = true;
      document.addEventListener("pointerdown", function(e){
        var el = e.target && e.target.closest ? e.target.closest(".qorb") : null;
        if (!el) return;
        var r = el.getBoundingClientRect();
        if (r.width > 0 && r.height > 0){
          el.style.setProperty("--mx", (((e.clientX - r.left) / r.width) * 100).toFixed(1) + "%");
          el.style.setProperty("--my", (((e.clientY - r.top) / r.height) * 100).toFixed(1) + "%");
        }
      }, {passive: true});
    }

    initSwipeNav();
    initSheetDismiss();
    initSpecularTouch();

    return {
      stockIcon: stockIcon,
      sparklineSvg: sparklineSvg,
      marketTileHtml: marketTileHtml,
      stockTileHtml: stockTileHtml,
      buildMarketStrip: buildMarketStrip,
      buildStocksStrip: buildStocksStrip,
      bindMarketAndStockStrips: bindMarketAndStockStrips,
      openAdvancedChart: openAdvancedChart,
      openStocksSheet: openStocksSheet,
      loadStocks: loadStocks,
      checkPriceAlerts: checkPriceAlerts,
      buildAnnouncementsHtml: buildAnnouncementsHtml,
      bindAnnouncements: bindAnnouncements,
      maybeShowPopupAnnouncement: maybeShowPopupAnnouncement,
      openAddWalletModal: openAddWalletModal,
      openVerifyWalletModal: openVerifyWalletModal,
      walletActionsHtml: walletActionsHtml,
      bindWalletActions: bindWalletActions,
      openAdminPanel: openAdminPanel,
      celebrate: celebrate
    };
  };
})();
"""
