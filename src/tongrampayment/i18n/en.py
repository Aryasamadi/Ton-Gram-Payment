"""English translations. Keys are the Persian source texts, exactly as written in the code."""

T: dict[str, str] = {
    "❌ نام نامعتبر است (۱ تا ۳۲ نویسه، بدون &lt; و &gt;). دوباره بفرستید یا /cancel.":
        "❌ Invalid name (1 to 32 characters, no &lt; or &gt;). Send it again or /cancel.",
    ("⛔️ <b>قوانین پذیرفته نشد</b>\n\nتا وقتی قوانین را نپذیرید، ساخت لینک، ثبت کیف پول و پرداخت ممکن نیست.\nهر "
     "زمان خواستید دوباره مرور کنید."):
        ("⛔️ <b>Terms not accepted</b>\n\nUntil you accept the terms, you cannot create links, add wallets or pay.\n"
         "You can review them again at any time."),
    ("🗑 <b>حذف کیف پول؟</b>\n\n<blockquote>⚠️ با حذف، تأیید این آدرس از بین می‌رود و برای استفادهٔ دوباره باید "
     "دوباره تأییدش کنید. لینک‌های قبلی همچنان به همان آدرس پول دریافت می‌کنند؛ اگر نمی‌خواهید، آن‌ها را هم "
     "غیرفعال کنید.</blockquote>"):
        ("🗑 <b>Delete wallet?</b>\n\n<blockquote>⚠️ Deleting removes this address's verification; to use it again you "
         "must verify it again. Existing links keep receiving money at the same address; disable them too if you "
         "don't want that.</blockquote>"),
    "💸 <b>تأیید با پرداخت آزمایشی</b>\n\nکدام کیف پول را می‌خواهید تأیید کنید؟":
        "💸 <b>Verify with a test payment</b>\n\nWhich wallet do you want to verify?",
    "⏳ برای این آدرس یک درخواست تأیید باز از حساب دیگری وجود دارد. پس از پایان مهلت آن دوباره تلاش کنید.":
        "⏳ Another account already has an open verification request for this address. Try again after it expires.",
    ("⚠️ <b>تأیید با امضا فعلاً در دسترس نیست</b>\n\nتلگرام اجازهٔ ارسال Widget را به این چت نمی‌دهد و امضا "
     "(signData) فقط داخل Widget کار می‌کند.\n\n<blockquote>به‌جای آن از «💸 تأیید با پرداخت آزمایشی» استفاده "
     "کنید؛ بدون Widget و بدون امضا کار می‌کند.</blockquote>"):
        ("⚠️ <b>Signature verification is unavailable for now</b>\n\nTelegram does not allow sending a widget to this "
         "chat, and signing (signData) works only inside a widget.\n\n<blockquote>Use «💸 Verify with a test payment» "
         "instead; it works without a widget or signature.</blockquote>"),
    ("🗑 <b>حذف لینک؟</b>\n\n<blockquote>⚠️ لینک حذف‌شده دیگر کار نمی‌کند و قابل بازگرداندن نیست. تاریخچهٔ "
     "پرداخت‌های آن حفظ می‌شود. اگر فقط موقتاً نمی‌خواهید پول دریافت کنید، «غیرفعال‌سازی» را بزنید.</blockquote>"):
        ("🗑 <b>Delete link?</b>\n\n<blockquote>⚠️ A deleted link stops working and cannot be restored. Its payment "
         "history is kept. If you only want to pause receiving money, tap «Disable».</blockquote>"),
    "🔐 <b>کیف پول تأییدشده لازم است</b>\n\nبرای ساخت لینک پرداخت، اول یکی از کیف پول‌های خود را تأیید کنید.":
        "🔐 <b>A verified wallet is required</b>\n\nTo create a payment link, first verify one of your wallets.",
    "<blockquote>ابزار پرداخت داخل چت (Widget) در اینجا در دسترس نیست؛ از دکمه‌های زیر استفاده کنید.</blockquote>":
        "<blockquote>The in-chat payment tool (widget) is not available here; use the buttons below.</blockquote>",
    "❌ پردازش این درخواست ممکن نشد. لطفاً چند دقیقه بعد دوباره تلاش کنید.":
        "❌ This request could not be processed. Please try again in a few minutes.",
    "⏳ هنوز عضویت شما در کانال دیده نمی‌شود. پس از عضویت دوباره امتحان کنید.":
        "⏳ Your channel membership is not visible yet. Join and try again.",
    "ℹ️ در پروفایل تلگرام شما کیف پولی دیده نشد.\nآدرس کیف پول را دستی بفرستید.":
        "ℹ️ No wallet was found on your Telegram profile.\nSend the wallet address manually.",
    "✅ تأییدشده":
        "✅ Verified",
    "⚠️ تأییدنشده":
        "⚠️ Not verified",
    "حذف‌شده":
        "Deleted",
    "با امضای کیف پول":
        "by wallet signature",
    "با پرداخت آزمایشی از همین کیف پول":
        "by a test payment from this wallet",
    ("✅ حساب شما آماده است، <b>{p0}</b>.\n\n• برای <b>دریافت پول</b>: اول کیف پول خود را تأیید کنید، سپس لینک "
     "پرداخت بسازید.\n• برای <b>پرداخت</b>: لینک پرداختی را که دریافت‌کننده فرستاده باز کنید."):
        ("✅ Your account is ready, <b>{p0}</b>.\n\n• To <b>receive money</b>: verify your wallet first, then create a "
         "payment link.\n• To <b>pay</b>: open the payment link the receiver sent you."),
    "👛 <b>کیف پول‌های من</b>":
        "👛 <b>My wallets</b>",
    ("👛 <b>جزئیات کیف پول</b>\n\n<b>آدرس:</b>\n<code>{p0}</code>\n\n<b>وضعیت:</b> {p1}\n<b>روش تأیید:</b> {p2}\n"
     "<b>پیش‌فرض:</b> {p3}\n<b>ثبت:</b> {p4}"):
        ("👛 <b>Wallet details</b>\n\n<b>Address:</b>\n<code>{p0}</code>\n\n<b>Status:</b> {p1}\n<b>Verification "
         "method:</b> {p2}\n<b>Default:</b> {p3}\n<b>Added:</b> {p4}"),
    ("✅ <b>کیف پول اضافه شد</b>\n<code>{p0}</code>\n\nوضعیت: ⚠️ تأییدنشده\nبرای تأیید، یک «پرداخت آزمایشی» کوچک "
     "از همین کیف پول به خودش بفرستید. مبلغ به خودتان برمی‌گردد و فقط کارمزد شبکه کم می‌شود."):
        ("✅ <b>Wallet added</b>\n<code>{p0}</code>\n\nStatus: ⚠️ Not verified\nTo verify, send a small «test payment» "
         "from this wallet to itself. The amount comes back to you; only the network fee is deducted."),
    ("💸 <b>تأیید کیف پول با پرداخت آزمایشی</b>\n\n<b>از این کیف پول:</b>\n<code>{p0}</code>\n\n<b>دقیقاً این مبلغ "
     "را بفرستید:</b>\n<code>{p1}</code> TON\n\n<blockquote>• بهتر است به <b>آدرس خودتان</b> بفرستید تا مبلغ به "
     "خودتان برگردد و فقط کارمزد شبکه کم شود.\n• همهٔ ارقام اعشار را دقیق وارد کنید؛ همین مبلغ یکتا اثبات است. "
     "مبلغ گرد (مثلاً 0.1) پذیرفته نمی‌شود.\n• اگر کیف پول فیلد پیام (Comment) دارد، این کد را هم بنویسید "
     "(اختیاری): <code>{p2}</code>\n• مهلت: تا {p3}</blockquote>\n\nپس از ارسال، «بررسی پرداخت آزمایشی» را بزنید."):
        ("💸 <b>Verify wallet with a test payment</b>\n\n<b>From this wallet:</b>\n<code>{p0}</code>\n\n<b>Send "
         "exactly this amount:</b>\n<code>{p1}</code> TON\n\n<blockquote>• Best to send it to <b>your own "
         "address</b>, so the amount comes back and only the network fee is deducted.\n• Enter every decimal digit "
         "exactly; this unique amount is the proof. A round amount (such as 0.1) is not accepted.\n• If your wallet "
         "has a message (comment) field, also enter this code (optional): <code>{p2}</code>\n• Deadline: "
         "{p3}</blockquote>\n\nAfter sending, tap «Check test payment»."),
    "🔗 <b>لینک‌های پرداخت</b>":
        "🔗 <b>Payment links</b>",
    ("🔗 <b>جزئیات لینک پرداخت</b>\n\n<b>وضعیت:</b> {p0}\n<b>مبلغ:</b> {p1}\n<b>آدرس دریافت:</b>\n"
     "<code>{p2}</code>\n<b>پرداخت‌های موفق:</b> {p3}\n<b>ساخت:</b> {p4}\n\n<b>لینک:</b>\n<code>{p5}</code>"):
        ("🔗 <b>Payment link details</b>\n\n<b>Status:</b> {p0}\n<b>Amount:</b> {p1}\n<b>Receiving address:</b>\n"
         "<code>{p2}</code>\n<b>Successful payments:</b> {p3}\n<b>Created:</b> {p4}\n\n<b>Link:</b>\n<code>{p5}</code>"),
    ("✅ <b>لینک پرداخت ساخته شد</b>\n\n<b>مبلغ:</b> {p0}\n<b>لینک:</b>\n{p1}\n\n<blockquote>این لینک را منتشر "
     "کنید. آدرس دریافت آن ثابت است و تغییر نمی‌کند.</blockquote>"):
        ("✅ <b>Payment link created</b>\n\n<b>Amount:</b> {p0}\n<b>Link:</b>\n{p1}\n\n<blockquote>Share this link. "
         "Its receiving address is fixed and never changes.</blockquote>"),
    "🧾 <b>تاریخچهٔ پرداخت‌ها</b>":
        "🧾 <b>Payment history</b>",
    ("📢 <b>عضویت در کانال لازم است</b>\n\nبرای استفاده از ربات، ابتدا عضو کانال <b>{p0}</b> شوید و سپس دکمهٔ «عضو "
     "شدم» را بزنید."):
        ("📢 <b>Channel membership required</b>\n\nTo use the bot, first join the channel <b>{p0}</b>, then tap «I've "
         "joined»."),
    ("🔎 <b>کیف پول پروفایل شما پیدا شد</b>\n\n<code>{p0}</code>\n\nآیا این کیف پول Money تلگرام شماست؟\n"
     "<blockquote>برای تأیید، یک مبلغ کوچک و یکتا را از همین کیف پول به خودش می‌فرستید؛ پول به خودتان برمی‌گردد و "
     "فقط کارمزد شبکه کم می‌شود.</blockquote>"):
        ("🔎 <b>We found the wallet on your profile</b>\n\n<code>{p0}</code>\n\nIs this your Telegram Money wallet?\n"
         "<blockquote>To verify it, you send a small unique amount from this wallet to itself; the money comes back "
         "to you and only the network fee is deducted.</blockquote>"),
    "\nبرای مدیریت، روی کیف پول بزنید.":
        "\nTap a wallet to manage it.",
    "هنوز تأیید نشده":
        "Not verified yet",
    ("\n\n<blockquote>تا تأیید نشود، نمی‌توانید با این آدرس لینک پرداخت بسازید و پرداخت‌های شما از این کیف پول "
     "«اثبات‌نشده» ثبت می‌شوند.</blockquote>"):
        ("\n\n<blockquote>Until it is verified, you cannot create payment links with this address, and your payments "
         "from this wallet are recorded as «not proven».</blockquote>"),
    "🟢 فعال":
        "🟢 Active",
    "⏸ غیرفعال":
        "⏸ Disabled",
    "مبلغ آزاد":
        "Any amount",
    "\nبرای مشاهده و مدیریت، روی لینک بزنید.":
        "\nTap a link to view and manage it.",
    "<b>دریافت‌کننده:</b> {p0}":
        "<b>Receiver:</b> {p0}",
    "<b>عضو از:</b> {p0}":
        "<b>Member since:</b> {p0}",
    "<b>آدرس دریافت:</b>\n<code>{p0}</code>":
        "<b>Receiving address:</b>\n<code>{p0}</code>",
    ("\n<blockquote>نام دریافت‌کننده انتخابی خود اوست؛ مطمئن شوید همان کسی است که می‌خواهید به او پول "
     "بدهید.</blockquote>"):
        ("\n<blockquote>The receiver chose this name themselves; make sure it is the person you intend to "
         "pay.</blockquote>"),
    "اگر از <b>کیف پول تأییدشدهٔ خودتان</b> پرداخت کنید، Comment لازم نیست.":
        "If you pay from <b>your own verified wallet</b>, no comment is needed.",
    "⬆️ پرداخت به":
        "⬆️ Paid to",
    "⬇️ دریافت از":
        "⬇️ Received from",
    "ℹ️ <b>وضعیت پرداخت</b>":
        "ℹ️ <b>Payment status</b>",
    "<b>کد پیگیری:</b> <code>{p0}</code>":
        "<b>Tracking code:</b> <code>{p0}</code>",
    "<b>پرداخت‌کننده</b>":
        "<b>Payer</b>",
    "نام در ربات: <b>{p0}</b>":
        "Name in the bot: <b>{p0}</b>",
    "نام تلگرام: {p0}":
        "Telegram name: {p0}",
    "هویت: {p0}":
        "Identity: {p0}",
    "<b>دریافت‌کننده</b>":
        "<b>Receiver</b>",
    "آدرس: <code>{p0}</code>":
        "Address: <code>{p0}</code>",
    ("\n\nهنوز کیف پولی ثبت نکرده‌اید.\n\n<blockquote>برای دریافت پول، آدرس کیف پول TON خود را اضافه و سپس تأیید "
     "کنید. فرق کیف پول‌ها در /help توضیح داده شده است.</blockquote>"):
        ("\n\nYou have not added a wallet yet.\n\n<blockquote>To receive money, add your TON wallet address and then "
         "verify it. The difference between wallets is explained in /help.</blockquote>"),
    ("\n\nهنوز لینکی نساخته‌اید.\n\n<blockquote>لینک پرداخت را در کانال یا برای پرداخت‌کننده بفرستید؛ او با باز "
     "کردن لینک، نام و آدرس تأییدشدهٔ شما را می‌بیند و پرداخت می‌کند.</blockquote>"):
        ("\n\nYou have not created a link yet.\n\n<blockquote>Send the payment link in a channel or to the payer; "
         "when they open it, they see your name and verified address and pay.</blockquote>"),
    "<b>وضعیت آدرس:</b> ":
        "<b>Address status:</b> ",
    "\n\nهنوز پرداختی ندارید.":
        "\n\nYou have no payments yet.",
    " · صفحهٔ {p0} از {p1}":
        " · page {p0} of {p1}",
    "بله ⭐":
        "Yes ⭐",
    "خیر":
        "No",
    "✅ کنترل آن توسط دریافت‌کننده اثبات شده":
        "✅ The receiver has proven control of it",
    "⚠️ تأییدنشده — آدرس را با دریافت‌کننده چک کنید":
        "⚠️ Not verified — confirm the address with the receiver",
    "✅ نام شما به <b>{p0}</b> تغییر کرد.":
        "✅ Your name was changed to <b>{p0}</b>.",
    "⏸ غیرفعال‌سازی":
        "⏸ Disable",
    "▶️ فعال‌سازی دوباره":
        "▶️ Enable again",
    "🔗 <b>ساخت لینک پرداخت</b>\n\nپول به کدام آدرس واریز شود؟":
        "🔗 <b>Create a payment link</b>\n\nWhich address should receive the money?",
    "‹ تاریخچهٔ پرداخت‌ها":
        "‹ Payment history",
    "✅ عضو شدم":
        "✅ I've joined",
    "✅ نام شما ثبت شد: <b>{p0}</b>":
        "✅ Your name is saved: <b>{p0}</b>",
    "✅ قوانین پذیرفته شد. ادامهٔ پرداخت…":
        "✅ Terms accepted. Continuing the payment…",
    "⛔️ حساب شما مسدود است.":
        "⛔️ Your account is blocked.",
    "✖️ عملیات لغو شد.":
        "✖️ Cancelled.",
    "✍️ نام فعلی: <b>{p0}</b>\nنام جدید را بفرستید یا /cancel.":
        "✍️ Current name: <b>{p0}</b>\nSend a new name or /cancel.",
    "➕ افزودن کیف پول":
        "➕ Add wallet",
    "کیف پول یافت نشد.":
        "Wallet not found.",
    "🗑 حذف کیف پول":
        "🗑 Delete wallet",
    "✅ این کیف پول قبلاً تأیید شده است.":
        "✅ This wallet is already verified.",
    "این کیف پول قبلاً تأیید شده است.":
        "This wallet is already verified.",
    "همهٔ کیف پول‌های شما تأیید شده‌اند یا کیف پولی ندارید.":
        "All your wallets are verified, or you have no wallets.",
    "⏳ کمی صبر کنید و دوباره بررسی کنید.":
        "⏳ Please wait a moment and check again.",
    "✅ <b>{p0}</b>\n<code>{p1}</code>\n<b>تراکنش:</b> <code>{p2}</code>\n\nاکنون می‌توانید لینک پرداخت بسازید.":
        "✅ <b>{p0}</b>\n<code>{p1}</code>\n<b>Transaction:</b> <code>{p2}</code>\n\nYou can now create payment links.",
    "➕ ساخت لینک پرداخت":
        "➕ Create payment link",
    "لینک یافت نشد.":
        "Link not found.",
    "🗑 حذف لینک":
        "🗑 Delete link",
    "🗑 لینک حذف شد. تاریخچهٔ پرداخت‌های آن حفظ شده است.":
        "🗑 Link deleted. Its payment history is kept.",
    "❌ فقط کیف پول تأییدشده مجاز است.":
        "❌ Only a verified wallet is allowed.",
    "خطا در ساخت لینک؛ دوباره تلاش کنید.":
        "Could not create the link; please try again.",
    "⛔️ این لینک پرداخت فعال نیست.":
        "⛔️ This payment link is not active.",
    "⏳ تعداد درخواست‌ها زیاد است؛ کمی بعد تلاش کنید.":
        "⏳ Too many requests; please try again later.",
    "ℹ️ یک پرداخت باز برای این لینک دارید؛ همان ادامه می‌یابد تا دو بار پرداخت نکنید.":
        "ℹ️ You already have an open payment for this link; it continues so you don't pay twice.",
    "💎 پرداخت با Money تلگرام":
        "💎 Pay with Telegram Money",
    "📋 پرداخت دستی (هر کیف پول)":
        "📋 Manual payment (any wallet)",
    "🔄 بررسی وضعیت پرداخت":
        "🔄 Check payment status",
    "پرداخت یافت نشد.":
        "Payment not found.",
    "پرداختی با این کد برای شما یافت نشد.":
        "No payment with this code was found for you.",
    "ناشناس":
        "Anonymous",
    "📢 عضویت در کانال":
        "📢 Join the channel",
    "🏠 منوی اصلی":
        "🏠 Main menu",
    "💸 تأیید با پرداخت آزمایشی":
        "💸 Verify with a test payment",
    "🔐 تأیید با امضا (Widget)":
        "🔐 Verify with a signature (widget)",
    "⭐ انتخاب به‌عنوان پیش‌فرض":
        "⭐ Set as default",
    "✖️ انصراف":
        "✖️ Cancel",
    "❌ آدرس نامعتبر: {p0}\nدوباره بفرستید یا /cancel.":
        "❌ Invalid address: {p0}\nSend it again or /cancel.",
    "⏳ {p0}\n\n<blockquote>پس از ارسال، چند ثانیه صبر کنید؛ تراکنش باید روی بلاکچین نهایی شود.</blockquote>":
        ("⏳ {p0}\n\n<blockquote>After sending, wait a few seconds; the transaction must be finalized on the "
         "blockchain.</blockquote>"),
    "تأیید کنترل کیف پول تلگرام با signData":
        "Verify control of the Telegram wallet with signData",
    "📤 اشتراک‌گذاری لینک":
        "📤 Share link",
    "❌ کیف پول این لینک دیگر تأییدشده نیست؛ ابتدا آن را دوباره تأیید کنید.":
        "❌ This link's wallet is no longer verified; verify it again first.",
    "❌ مبلغ نامعتبر است. مثال: <code>1.5</code>":
        "❌ Invalid amount. Example: <code>1.5</code>",
    "❌ مبلغ نامعتبر است. مثال: <code>2.5</code> — یا /cancel":
        "❌ Invalid amount. Example: <code>2.5</code> — or /cancel",
    "🔄 بررسی دوباره":
        "🔄 Check again",
    "✅ قوانین را می‌پذیرم":
        "✅ I accept the terms",
    "✖️ نمی‌پذیرم":
        "✖️ I don't accept",
    "✍️ تغییر نام":
        "✍️ Change name",
    "✅ بله، کیف پول من است":
        "✅ Yes, it's my wallet",
    "✍️ آدرس دیگری دارم":
        "✍️ I have another address",
    "👛 کیف پول‌های من":
        "👛 My wallets",
    "💎 پرداخت به خودم با Money تلگرام":
        "💎 Pay myself with Telegram Money",
    "🔄 بررسی پرداخت آزمایشی":
        "🔄 Check test payment",
    "🔓 مبلغ آزاد":
        "🔓 Any amount",
    "🔗 مدیریت این لینک":
        "🔗 Manage this link",
    "🔗 لینک‌های پرداخت":
        "🔗 Payment links",
    "📜 مرور دوبارهٔ قوانین":
        "📜 Review the terms again",
    "💸 درخواست جدید":
        "💸 New request",
    "دستور ناشناخته است. راهنما: /help":
        "Unknown command. Guide: /help",
    "🗑 کیف پول حذف شد.":
        "🗑 Wallet deleted.",
    "🗑 بله، حذف شود":
        "🗑 Yes, delete",
    "🧾 تاریخچهٔ پرداخت‌ها":
        "🧾 Payment history",
    "👤 پروفایل من":
        "👤 My profile",
    "‹ قبلی":
        "‹ Previous",
    "بعدی ›":
        "Next ›",
    "🚨 <b>نیازمند توجه</b>: {p0}\nکد: <code>{p1}</code>\nعلت: {p2}":
        "🚨 <b>Needs attention</b>: {p0}\nCode: <code>{p1}</code>\nReason: {p2}",
    "مشاهده در پنل":
        "View in panel",
    "کیف پول با پرداخت آزمایشی تأیید شد":
        "Wallet verified with a test payment",
    "درخواست نامعتبر":
        "Invalid request",
    "درخواست تأیید یافت نشد":
        "Verification request not found",
    "این درخواست قبلاً استفاده شده است":
        "This request has already been used",
    "تراکنش هنوز روی بلاکچین دیده نشده (یا هنوز نهایی نشده است)":
        "The transaction is not visible on the blockchain yet (or not finalized yet)",
    "تراکنش پس از پایان مهلت ارسال شده است؛ یک درخواست جدید بسازید":
        "The transaction was sent after the deadline; create a new request",
    "این درخواست قبلاً استفاده شده یا منقضی شده است":
        "This request has already been used or has expired",
    "اتصال به بلاکچین موقتاً برقرار نیست؛ کمی بعد دوباره بررسی کنید":
        "The blockchain connection is temporarily unavailable; check again shortly",
    "مهلت این درخواست تمام شده است":
        "This request has expired",
    "کیف پول با امضای معتبر تأیید شد":
        "Wallet verified with a valid signature",
    "چالش یافت نشد":
        "Challenge not found",
    "این چالش قبلاً استفاده شده است":
        "This challenge has already been used",
    "مهلت چالش تمام شده است":
        "This challenge has expired",
    "این چالش قبلاً استفاده شده یا منقضی شده است":
        "This challenge has already been used or has expired",
    "تأیید ناموفق: {p0}":
        "Verification failed: {p0}",
    "ایجاد کد پیگیری ممکن نشد؛ دوباره تلاش کنید.":
        "Could not create a tracking code; please try again.",
    "این لینک پرداخت غیرفعال است.":
        "This payment link is disabled.",
    "حساب شما مسدود است.":
        "Your account is blocked.",
    "پرداخت به لینک خودتان مجاز نیست.":
        "You cannot pay to your own link.",
    "مبلغ این لینک ثابت است.":
        "This link has a fixed amount.",
    "مبلغ خارج از محدودهٔ مجاز است.":
        "The amount is out of the allowed range.",
    "تعداد پرداخت‌های باز شما زیاد است؛ ابتدا آن‌ها را تکمیل کنید یا منتظر انقضا بمانید.":
        "You have too many open payments; complete them first or wait for them to expire.",
    "در انتظار پرداخت":
        "Awaiting payment",
    "منوی اصلی":
        "Main menu",
    "کیف پول‌های من":
        "My wallets",
    "لینک‌های پرداخت":
        "Payment links",
    "تاریخچهٔ پرداخت‌ها":
        "Payment history",
    "راهنمای کامل":
        "Full guide",
    "لغو عملیات جاری":
        "Cancel the current action",
    "‹ بازگشت":
        "‹ Back",
    "✅ زبان ربات تغییر کرد.":
        "✅ Language changed.",
    "تغییر زبان":
        "Change language",
    "ورود دستی":
        "Manual entry",
    ("🧾 <b>آمادهٔ پرداخت</b>\n\n<b>مبلغ:</b> <code>{p0}</code> {p6}\n<b>به آدرس:</b>\n<code>{p1}</code>\n"
     "<b>متن پیام (Comment):</b> <code>{p2}</code>\n<b>کد پیگیری:</b> <code>{p3}</code>\n<b>مهلت:</b> تا {p4}\n\n{p7}\n\n"
     "<blockquote>{p5}\nکارمزد را شبکهٔ TON می‌گیرد، نه ربات. پس از پرداخت، «بررسی وضعیت» را بزنید.</blockquote>"):
        ("🧾 <b>Ready to pay</b>\n\n<b>Amount:</b> <code>{p0}</code> {p6}\n<b>To address:</b>\n<code>{p1}</code>\n"
         "<b>Comment:</b> <code>{p2}</code>\n<b>Tracking code:</b> <code>{p3}</code>\n<b>Deadline:</b> {p4}\n\n{p7}\n"
         "\n<blockquote>{p5}\nThe fee is taken by the TON network, not the bot. After paying, tap «Check "
         "status».</blockquote>"),
    ("<b>پرداخت USDT:</b> با دکمهٔ «💵 پرداخت USDT با Tonkeeper» یا هر کیف پولی که USDT روی شبکهٔ TON دارد، دقیقاً "
     "همین مبلغ USDT را به همین آدرس بفرستید و Comment را بنویسید. برای کارمزد شبکه کمی TON هم در کیف پول لازم "
     "است."):
        ("<b>Paying in USDT:</b> with the «💵 Pay USDT with Tonkeeper» button, or any wallet that holds USDT on the "
         "TON network, send exactly this USDT amount to this address and enter the comment. You also need a little "
         "TON in the wallet for the network fee."),
    ("کد پیگیری: <code>{p0}</code>\nمبلغ: <b>{p1} {p3}</b>\nبه: <code>{p2}</code>\nاگر Widget نمایش داده نمی‌شود، "
     "از دکمه‌های زیر استفاده کنید."):
        ("Tracking code: <code>{p0}</code>\nAmount: <b>{p1} {p3}</b>\nTo: <code>{p2}</code>\nIf the widget is not "
         "shown, use the buttons below."),
    ("📋 <b>پرداخت دستی با هر کیف پول TON</b>\n\n<b>آدرس:</b>\n<code>{p0}</code>\n<b>مبلغ دقیق:</b> "
     "<code>{p1}</code> {p4}\n<b>متن پیام (Comment):</b> <code>{p2}</code>\n\n<b>لینک انتقال:</b>\n<code>{p3}</code>\n\n"
     "<blockquote>روی هر مقدار بزنید تا کپی شود. بدون Comment، پرداخت فقط وقتی به نام شما ثبت می‌شود که از کیف "
     "پول تأییدشدهٔ خودتان باشد.</blockquote>"):
        ("📋 <b>Manual payment with any TON wallet</b>\n\n<b>Address:</b>\n<code>{p0}</code>\n<b>Exact amount:</b> "
         "<code>{p1}</code> {p4}\n<b>Comment:</b> <code>{p2}</code>\n\n<b>Transfer link:</b>\n<code>{p3}</code>\n\n"
         "<blockquote>Tap any value to copy it. Without the comment, the payment is recorded under your name only if "
         "it comes from your own verified wallet.</blockquote>"),
    "<b>مبلغ:</b> <code>{p0}</code> {p1}":
        "<b>Amount:</b> <code>{p0}</code> {p1}",
    "<b>مبلغ سفارش:</b> {p0} {p1}":
        "<b>Order amount:</b> {p0} {p1}",
    ("\n💸 مبلغ اضافه: <b>{p0} {p1}</b>. سفارش دوباره تأیید نمی‌شود. ربات به کیف پول‌ها دسترسی ندارد؛ بازگرداندن "
     "این مبلغ (در صورت لزوم) باید توسط دریافت‌کننده و خارج از ربات انجام شود."):
        ("\n💸 Excess amount: <b>{p0} {p1}</b>. The order is not confirmed again. The bot has no access to wallets; "
         "returning this amount (if needed) must be done by the receiver, outside the bot."),
    "💳 ادامهٔ پرداخت {p0}":
        "💳 Continue payment of {p0}",
    "❌ مبلغ باید بین {p0} و {p1} {p2} باشد.":
        "❌ The amount must be between {p0} and {p1} {p2}.",
    "💳 <b>پرداخت {p0}</b>\n":
        "💳 <b>{p0} payment</b>\n",
    "💰 مبلغ را به {p0} بفرستید (مثلاً <code>2.5</code>) یا /cancel.":
        "💰 Send the amount in {p0} (for example <code>2.5</code>) or /cancel.",
    ("💱 <b>ارز لینک</b>\n\nاین لینک به کدام ارز پول دریافت کند؟\n<blockquote>آدرس دریافت همان کیف پول تأییدشدهٔ "
     "شما روی شبکهٔ TON است. برای USDT فقط USDT اصلی (قرارداد رسمی Tether) پذیرفته می‌شود؛ توکن‌های هم‌نام جعلی "
     "نادیده گرفته می‌شوند.</blockquote>"):
        ("💱 <b>Link currency</b>\n\nWhich currency should this link receive?\n<blockquote>The receiving address is "
         "your verified wallet on the TON network. For USDT only genuine USDT (Tether's official contract) is "
         "accepted; fake tokens with the same name are ignored.</blockquote>"),
    "این ارز در حال حاضر فعال نیست.":
        "This currency is not enabled right now.",
    "💵 پرداخت USDT با Tonkeeper":
        "💵 Pay USDT with Tonkeeper",
    ("<blockquote>⚠️ فقط USDT اصلی روی شبکهٔ TON پذیرفته میشود. ارز USDT روی شبکههای دیگر (مثلاً TRON یا اتریوم) یا "
     "توکن جعلی هم‌نام به این آدرس نمی‌رسد یا پرداخت حساب نمی‌شود.</blockquote>"):
        ("<blockquote>⚠️ Only genuine USDT on the TON network is accepted. USDT on other networks (such as TRON or "
         "Ethereum) or a fake token with the same name does not reach this address or is not counted as "
         "payment.</blockquote>"),
    # v1.3.1: TRON
    ("برای پرداخت USDT روی ترون، اول کیف پول ترون خود را در ربات تأیید کنید؛ این انتقال متن پیام ندارد "
     "و فقط از کیف پول تأییدشدهٔ شما به نام شما ثبت میشود."):
        ("To pay in USDT on TRON, first verify your TRON wallet in the bot; this transfer carries no "
         "message and is recorded under your name only when it comes from your verified wallet."),
    ("یک پرداخت باز دیگر به همین آدرس ترون دارید؛ اول آن را کامل کنید یا منتظر پایان مهلتش بمانید تا دو "
     "پرداخت با هم اشتباه نشوند."):
        ("You already have another open payment to this TRON address; complete it first or wait until it "
         "expires, so the two payments are not confused."),
    ("\n\n<b>🔴 شبکهٔ ترون (TRON)</b>\n• ارزها: ارز TRX و تتر (USDT) روی TRC-20 (فقط قرارداد رسمی Tether).\n• "
     "تأیید کیف پول ترون: کمی USDT (حدود 0.1) را از همان کیف پول به خودش بفرستید؛ کارمزد شبکه با TRX "
     "پرداخت میشود.\n• پرداخت USDT روی ترون متن پیام ندارد؛ فقط از کیف پول ترون تأییدشدهٔ خودتان به نام "
     "شما ثبت میشود."):
        ("\n\n<b>🔴 TRON network</b>\n• Currencies: TRX and USDT on TRC-20 (Tether's official contract "
         "only).\n• Verify a TRON wallet: send a small amount of USDT (about 0.1) from that wallet to "
         "itself; the network fee is paid in TRX.\n• USDT payments on TRON carry no message; they are "
         "recorded under your name only when sent from your own verified TRON wallet."),
    ("💸 <b>تأیید کیف پول ترون با پرداخت آزمایشی</b>\n\n<b>از این کیف "
     "پول:</b>\n<code>{p0}</code>\n\n<b>دقیقاً این مقدار USDT (TRC-20) را "
     "بفرستید:</b>\n<code>{p1}</code> USDT\n\n<b>به همین آدرس (به "
     "خودتان):</b>\n<code>{p0}</code>\n\n<blockquote>• فقط USDT اصلی روی ترون (TRC-20) قبول است؛ TRX یا "
     "توکن دیگر حساب نمیشود.\n• همهٔ ارقام اعشار را دقیق وارد کنید؛ همین مبلغ یکتا اثبات است.\n• مبلغ "
     "به خودتان برمیگردد؛ فقط کارمزد شبکهٔ ترون (TRX یا Energy) کم میشود. کارمزد را شبکه میگیرد، نه "
     "ربات.\n• تأیید پس از نهایی شدن بلوک (حدود یک دقیقه) انجام میشود.\n• مهلت: تا "
     "{p2}</blockquote>\n\nپس از ارسال، «بررسی پرداخت آزمایشی» را بزنید."):
        ("💸 <b>Verify TRON wallet with a test payment</b>\n\n<b>From this "
         "wallet:</b>\n<code>{p0}</code>\n\n<b>Send exactly this amount of USDT "
         "(TRC-20):</b>\n<code>{p1}</code> USDT\n\n<b>To this same address (to "
         "yourself):</b>\n<code>{p0}</code>\n\n<blockquote>• Only genuine USDT on TRON (TRC-20) counts; TRX "
         "or any other token does not.\n• Enter every decimal digit exactly; this unique amount is the "
         "proof.\n• The amount comes back to you; only the TRON network fee (TRX or Energy) is deducted. "
         "The fee is taken by the network, not the bot.\n• Verification happens once the block is final "
         "(about one minute).\n• Deadline: {p2}</blockquote>\n\nAfter sending, tap «Check test payment»."),
    ("💱 <b>ارز لینک</b>\n\nاین لینک به کدام ارز پول دریافت کند؟\n<blockquote>آدرس دریافت همان کیف پول "
     "تأییدشدهٔ شما روی شبکهٔ ترون است. برای USDT فقط USDT اصلی (قرارداد رسمی Tether روی TRC-20) "
     "پذیرفته میشود؛ توکنهای همنام جعلی نادیده گرفته میشوند.</blockquote>"):
        ("💱 <b>Link currency</b>\n\nWhich currency should this link receive?\n<blockquote>The receiving "
         "address is your verified wallet on the TRON network. For USDT only genuine USDT (Tether's "
         "official TRC-20 contract) is accepted; fake tokens with the same name are ignored.</blockquote>"),
    ("🧾 <b>آمادهٔ پرداخت روی ترون</b>\n\n<b>مبلغ:</b> <code>{p0}</code> {p1}\n<b>به "
     "آدرس:</b>\n<code>{p2}</code>\n<b>کد پیگیری:</b> <code>{p3}</code>\n<b>مهلت:</b> تا "
     "{p4}\n\n{p5}\n\nپس از پرداخت و نهایی شدن بلوک (حدود یک دقیقه)، «بررسی وضعیت» را بزنید."):
        ("🧾 <b>Ready to pay on TRON</b>\n\n<b>Amount:</b> <code>{p0}</code> {p1}\n<b>To "
         "address:</b>\n<code>{p2}</code>\n<b>Tracking code:</b> <code>{p3}</code>\n<b>Deadline:</b> "
         "{p4}\n\n{p5}\n\nAfter paying and once the block is final (about one minute), tap «Check status»."),
    ("\n\n🔴 <b>کیف پول ترون</b>\nآدرس ترون (۳۴ نویسه، با <code>T</code> شروع میشود) را هم میتوانید "
     "بفرستید. برای تأیید آن باید کمی USDT روی ترون و مقداری TRX برای کارمزد شبکه داشته باشید."):
        ("\n\n🔴 <b>TRON wallet</b>\nYou can also send a TRON address (34 characters, starting with "
         "<code>T</code>). To verify it you need a little USDT on TRON and some TRX for the network fee."),
    ("<b>یادداشت (Memo):</b> <code>{p0}</code>\n\n<blockquote>• اگر کیف پول شما فیلد یادداشت "
     "(Memo/Note) دارد، همین کد را بنویسید؛ بدون آن، پرداخت فقط وقتی به نام شما ثبت میشود که از کیف پول "
     "ترون تأییدشدهٔ خودتان باشد.\n• دقیقاً همین مقدار TRX را بفرستید. کارمزد را شبکهٔ ترون میگیرد، نه "
     "ربات.</blockquote>"):
        ("<b>Memo:</b> <code>{p0}</code>\n\n<blockquote>• If your wallet has a memo (note) field, enter "
         "this code; without it, the payment is recorded under your name only if it comes from your own "
         "verified TRON wallet.\n• Send exactly this amount of TRX. The fee is taken by the TRON network, "
         "not the bot.</blockquote>"),
    ("<blockquote>• فقط USDT اصلی روی ترون (TRC-20) را <b>از کیف پول ترون تأییدشدهٔ خودتان</b> بفرستید؛ "
     "این انتقال متن پیام ندارد و فقط از همان کیف پول به نام شما ثبت میشود.\n• برای کارمزد شبکه کمی TRX "
     "(یا Energy) لازم است؛ کارمزد را شبکه میگیرد، نه ربات.</blockquote>"):
        ("<blockquote>• Send only genuine USDT on TRON (TRC-20) <b>from your own verified TRON wallet</b>; "
         "this transfer carries no message and is recorded under your name only from that wallet.\n• A "
         "little TRX (or Energy) is needed for the network fee; the fee is taken by the network, not the "
         "bot.</blockquote>"),
    ("<blockquote>⚠️ این آدرس روی شبکهٔ ترون (TRON) است. فقط از کیف پول ترون بفرستید؛ انتقال از شبکهٔ "
     "دیگر به این آدرس نمیرسد. برای USDT فقط USDT اصلی (قرارداد رسمی Tether روی TRC-20) حساب "
     "میشود.</blockquote>"):
        ("<blockquote>⚠️ This address is on the TRON network. Send only from a TRON wallet; a transfer from "
         "another network does not reach this address. For USDT only genuine USDT (Tether's official TRC-20 "
         "contract) is counted.</blockquote>"),

    # v1.3.2: payment search and explorer button
    "🔎 جستجوی دیگر":
        "🔎 Another search",
    "✖️ پاک کردن جستجو":
        "✖️ Clear search",
    "🔎 جستجوی پرداخت":
        "🔎 Search payments",
    "⏳ کمی صبر کنید و دوباره جستجو کنید.":
        "⏳ Please wait a moment and search again.",
    "🔍 مشاهدهٔ تراکنش در اکسپلورر":
        "🔍 View transaction in explorer",
    "🔎 نتیجهٔ جستجو برای: <code>{p0}</code>":
        "🔎 Search results for: <code>{p0}</code>",
    "\n\nپرداختی با این مشخصات پیدا نشد.":
        "\n\nNo payment matches this search.",
    ("🔎 <b>جستجوی پرداخت</b>\n\nیکی از اینها را بفرستید:\n• کد رهگیری، مثل <code>TPABCDEFGHJK</code>\n"
     "• نام طرف مقابل در ربات\n• نام کاربری تلگرام او، مثل <code>@name</code>\n"
     "• شناسهٔ عددی تلگرام او\n\n<blockquote>فقط پرداختهای خودتان جستجو میشود.</blockquote>"):
        ("🔎 <b>Search payments</b>\n\nSend one of these:\n• A tracking code, e.g. <code>TPABCDEFGHJK</code>\n"
         "• The other side's name in the bot\n• Their Telegram username, e.g. <code>@name</code>\n"
         "• Their numeric Telegram ID\n\n<blockquote>Only your own payments are searched.</blockquote>"),
    "<a href=\"{p0}\">🔍 مشاهدهٔ تراکنش در اکسپلورر</a>":
        "<a href=\"{p0}\">🔍 View transaction in explorer</a>",
    # v1.3.2: Persian-first label for the transaction id
    "<b>شناسهٔ تراکنش:</b> <code>{p0}</code>":
        "<b>Transaction ID:</b> <code>{p0}</code>",

    # v1.3.2: /man (contact the admins)
    ("ارتباط با مدیریت"):
        ("Contact the admins"),
    ("⏳ کمی صبر کنید و دوباره بفرستید."):
        ("⏳ Please wait a moment and send again."),
    ("❌ پیام باید ۵ تا ۱۰۰۰ نویسه باشد. دوباره بفرستید یا /cancel."):
        ("❌ The message must be 5 to 1000 characters. Send it again or /cancel."),
    ("✅ <b>پیام شما به مدیریت رسید.</b>\n<b>شمارهٔ پیگیری:</b> <code>#{p0}</code>\n"
     "\n<blockquote>پاسخ در همین چت برایتان فرستاده می‌شود. تا پاسخ نیامده، پیام تازه‌ای ثبت نمی‌شود.</blockquote>"):
        ("✅ <b>Your message reached the admins.</b>\n<b>Tracking number:</b> <code>#{p0}</code>\n"
         "\n<blockquote>The answer will be sent to you in this chat. Until it arrives, no new message can be filed.</blockquote>"),
    ("⏳ <b>پیام قبلی شما هنوز در انتظار پاسخ است.</b>\n<b>شمارهٔ پیگیری:</b> <code>#{p0}</code>\n"
     "\n<blockquote>بعد از پاسخ مدیریت می‌توانید پیام تازه بفرستید.</blockquote>"):
        ("⏳ <b>Your previous message is still waiting for an answer.</b>\n"
         "<b>Tracking number:</b> <code>#{p0}</code>\n\n<blockquote>You can send a new message after the admins "
         "answer.</blockquote>"),
    ("📬 <b>پاسخ مدیریت</b> · <code>#{p0}</code>\n\n<b>پیام شما:</b>\n<blockquote>{p1}</blockquote>\n"
     "<b>پاسخ:</b>\n{p2}\n\nبرای پیام تازه: /man"):
        ("📬 <b>Answer from the admins</b> · <code>#{p0}</code>\n\n<b>Your message:</b>\n"
         "<blockquote>{p1}</blockquote>\n<b>Answer:</b>\n{p2}\n\nNew message: /man"),

    # v1.4.0: admin panel (the panel now follows the admin's chosen language)
    ("✅ فعال"):
        ("✅ Active"),
    ("⚠️ مشکوک"):
        ("⚠️ Suspicious"),
    ("⛔ مسدود"):
        ("⛔ Blocked"),
    ("اصلی"):
        ("primary"),
    ("جایگزین"):
        ("fallback"),
    ("⏳ باز"):
        ("⏳ Open"),
    ("🔎 بررسی دستی"):
        ("🔎 Manual review"),
    ("✅ موفق"):
        ("✅ Successful"),
    ("📋 همه"):
        ("📋 All"),
    ("⚠️ مشکلدار"):
        ("⚠️ Problems"),
    ("👤 ناشناس"):
        ("👤 Anonymous"),
    ("⌛ منقضی یا ناموفق"):
        ("⌛ Expired or failed"),
    ("✉️ <b>پیام تازهٔ کاربر</b> · <code>#{p0}</code>\n<b>از:</b> {p1} · <code>{p2}</code>\n"
     "\n<blockquote>{p3}</blockquote>"):
        ("✉️ <b>New user message</b> · <code>#{p0}</code>\n<b>From:</b> {p1} · <code>{p2}</code>\n"
         "\n<blockquote>{p3}</blockquote>"),
    ("📢 <b>کانال اجباری</b>\n\n<b>وضعیت:</b> {p0}\n<b>کانال:</b> {p1}\n"
     "\n<blockquote>وقتی فعال است، کاربر تا عضو کانال نشود نمیتواند از ربات استفاده کند. مدیران مستثنا هستند. "
     "اگر بررسی عضویت با خطای تلگرام روبهرو شود، کاربر مسدود نمیشود.</blockquote>"):
        ("📢 <b>Required channel</b>\n\n<b>Status:</b> {p0}\n<b>Channel:</b> {p1}\n"
         "\n<blockquote>When enabled, a user cannot use the bot until they join the channel. Admins are exempt. "
         "If the membership check hits a Telegram error, the user is not locked out.</blockquote>"),
    ("تأخیر ایندکسر: —"):
        ("Indexer lag: —"),
    ("✉️ <b>پیامهای باز کاربران</b>"):
        ("✉️ <b>Open user messages</b>"),
    ("✉️ <b>پیام <code>#{p0}</code></b> · {p1}"):
        ("✉️ <b>Message <code>#{p0}</code></b> · {p1}"),
    ("<b>از:</b> {p0} · <code>{p1}</code>"):
        ("<b>From:</b> {p0} · <code>{p1}</code>"),
    ("<b>زمان:</b> {p0}"):
        ("<b>Time:</b> {p0}"),
    ("📤 پاسخ برای کاربر فرستاده شد."):
        ("📤 The answer was sent to the user."),
    ("<b>شناسهٔ تلگرام:</b> <code>{p0}</code>"):
        ("<b>Telegram ID:</b> <code>{p0}</code>"),
    ("<b>نام در ربات:</b> {p0}"):
        ("<b>Name in the bot:</b> {p0}"),
    ("<b>ثبتنام:</b> {p0}"):
        ("<b>Registered:</b> {p0}"),
    ("<b>وضعیت:</b> {p0} · <b>ربات را بلاک کرده:</b> {p1}"):
        ("<b>Status:</b> {p0} · <b>Blocked the bot:</b> {p1}"),
    ("قوانین: {p0}"):
        ("Rules: {p0}"),
    ("<b>کیف پولها:</b>"):
        ("<b>Wallets:</b>"),
    ("<b>آخرین پرداختها:</b>"):
        ("<b>Latest payments:</b>"),
    ("پرداختکننده: <code>{p0}</code> {p1}"):
        ("Payer: <code>{p0}</code> {p1}"),
    ("دریافتکننده: <code>{p0}</code>"):
        ("Receiver: <code>{p0}</code>"),
    ("آدرس گیرنده: <code>{p0}</code>"):
        ("Receiving address: <code>{p0}</code>"),
    ("فرستندهٔ واقعی: <code>{p0}</code>"):
        ("Actual sender: <code>{p0}</code>"),
    ("مبلغ: {p0} · دریافتی: {p1}"):
        ("Amount: {p0} · received: {p1}"),
    ("شبکه: {p0} · Comment: <code>{p1}</code>"):
        ("Network: {p0} · Comment: <code>{p1}</code>"),
    ("هش تراکنش (tx_hash): <code>{p0}</code>"):
        ("Transaction hash (tx_hash): <code>{p0}</code>"),
    ("سرویس (Provider): {p0} · زمان بلاکچین: {p1}"):
        ("Provider: {p0} · chain time: {p1}"),
    ("ایجاد: {p0} · ارسال: {p1} · انقضا: {p2}"):
        ("Created: {p0} · sent: {p1} · expires: {p2}"),
    ("علت و توضیح: {p0}"):
        ("Reason and details: {p0}"),
    ("<b>گزارشهای ارسال تراکنش (sent_transaction):</b>"):
        ("<b>Sent-transaction reports (sent_transaction):</b>"),
    ("<b>زمانبندی رویدادها:</b>"):
        ("<b>Event timeline:</b>"),
    ("🔌 <b>سرویسهای بلاکچین و کلیدهای API</b>"):
        ("🔌 <b>Blockchain services and API keys</b>"),
    ("💎 <b>شبکهٔ TON</b> — ارز TON و تتر (USDT) روی TON"):
        ("💎 <b>TON network</b> — TON and Tether (USDT) on TON"),
    ("🔴 <b>شبکهٔ ترون (TRON)</b> — ارز TRX و تتر (USDT) روی TRC-20"):
        ("🔴 <b>TRON network</b> — TRX and Tether (USDT) on TRC-20"),
    ("<blockquote>کلیدها رمزنگاریشده ذخیره میشوند و پیام حاوی کلید فوراً حذف میشود. پردازشگر و ربات ظرف حدود "
     "۱۵ ثانیه کلید تازه را بارگذاری میکنند.</blockquote>"):
        ("<blockquote>Keys are stored encrypted and the message containing a key is deleted at once. The worker "
         "and the bot load a new key within about 15 seconds.</blockquote>"),
    ("نشانی سرویس (URL): <code>{p0}</code>"):
        ("Service URL: <code>{p0}</code>"),
    ("کلید (Token): {p0} (نمایش کامل ممکن نیست)"):
        ("Key (token): {p0} (cannot be shown in full)"),
    ("نقش: {p0} · اولویت: {p1} · وضعیت: {p2} · RPS: {p3}"):
        ("Role: {p0} · priority: {p1} · status: {p2} · RPS: {p3}"),
    ("آخرین موفقیت: {p0}"):
        ("Last success: {p0}"),
    ("آخرین خطا: {p0} {p1}"):
        ("Last error: {p0} {p1}"),
    ("درخواستها: {p0} · خطاها: {p1} · Rate-limit: {p2} · خطای پیاپی: {p3}"):
        ("Requests: {p0} · errors: {p1} · rate-limited: {p2} · consecutive errors: {p3}"),
    ("🔴 بدون Heartbeat"):
        ("🔴 no heartbeat"),
    ("تأخیر ایندکسر ({p0}): {p1} عقبماندگی {p2}s"):
        ("Indexer lag ({p0}): {p1} behind by {p2}s"),
    ("⚙️ <b>وضعیت سیستم</b> · نسخه {p0}"):
        ("⚙️ <b>System status</b> · version {p0}"),
    ("ربات: 🟢 مدت فعالیت {p0} ثانیه"):
        ("Bot: 🟢 up for {p0} seconds"),
    ("پردازشگر (Worker): {p0}"):
        ("Worker: {p0}"),
    ("پایگاه داده: {p0}"):
        ("Database: {p0}"),
    ("در انتظار (باز): {p0}"):
        ("Pending (open): {p0}"),
    ("بررسی دستی: {p0} · ناشناس: {p1} · تکراری: {p2}"):
        ("Manual review: {p0} · anonymous: {p1} · duplicate: {p2}"),
    ("گزارشهای در حال تأیید: {p0}"):
        ("Reports being verified: {p0}"),
    ("صف کار: {p0} (تلاش دوباره: {p1}، متوقف: {p2})"):
        ("Job queue: {p0} (retrying: {p1}, stopped: {p2})"),
    ("اعلان در انتظار: {p0} · ناموفق: {p1}"):
        ("Pending notifications: {p0} · failed: {p1}"),
    ("خطاهای ۲۴ ساعت اخیر: {p0} · کاربران: {p1}"):
        ("Errors in the last 24 hours: {p0} · users: {p1}"),
    ("👥 کاربران"):
        ("👥 Users"),
    ("💳 پرداختها"):
        ("💳 Payments"),
    ("🔌 سرویسها و کلیدهای API"):
        ("🔌 Services & API keys"),
    ("⚙️ وضعیت سیستم"):
        ("⚙️ System status"),
    ("✉️ پیامهای کاربران"):
        ("✉️ User messages"),
    ("📢 کانال اجباری"):
        ("📢 Required channel"),
    ("📜 سابقهٔ عملیات"):
        ("📜 Audit log"),
    ("دسترسی مجاز نیست."):
        ("Access denied."),
    ("🛠 <b>پنل مدیریت</b> · نسخه {p0}"):
        ("🛠 <b>Admin panel</b> · version {p0}"),
    ("\n\nپیام بازی نیست."):
        ("\n\nNo open messages."),
    ("<b>پاسخ ({p0}):</b>"):
        ("<b>Answer ({p0}):</b>"),
    ("⚠️ پاسخ ثبت شد، اما کاربر ربات را بسته است و پیام به او نرسید."):
        ("⚠️ The answer was saved, but the user has blocked the bot and did not receive it."),
    ("<b>کیف پولهای مشاهدهشده در Widget:</b>"):
        ("<b>Wallets seen in the widget:</b>"),
    ("💳 <b>پرداختها</b> · صفحهٔ {p0} از 2\n\nیک فیلتر را انتخاب کنید."):
        ("💳 <b>Payments</b> · page {p0} of 2\n\nChoose a filter."),
    ("💳 <b>{p0}</b> · {p1} مورد"):
        ("💳 <b>{p0}</b> · {p1} items"),
    ("موردی نیست."):
        ("Nothing here."),
    ("شناسه سفارش: <code>{p0}</code>"):
        ("Order ID: <code>{p0}</code>"),
    ("<b>تطبیق و خطاها:</b>"):
        ("<b>Reconciliation and errors:</b>"),
    ("{p0} <b>{p1}</b> ({p2}) · {p3} · {p4} · کلید {p5}"):
        ("{p0} <b>{p1}</b> ({p2}) · {p3} · {p4} · key {p5}"),
    ("هیچ سرویسی تعریف نشده است."):
        ("No service is defined."),
    ("ذخیرهشده در پنل ({p0})"):
        ("saved in the panel ({p0})"),
    ("سرویس TronGrid · کلید: {p0}"):
        ("TronGrid service · key: {p0}"),
    ("ارزهای ترون در تنظیمات سرور غیرفعال است."):
        ("TRON currencies are disabled in the server settings."),
    ("تأیید نهایی پرداخت فقط با Providerی انجام میشود که شمارهٔ بلوک Masterchain را گزارش کند (Toncenter)."):
        ("A payment is finally confirmed only by a provider that reports the masterchain block number (Toncenter)."),
    ("🔴 {p0:.0f} ثانیه پیش"):
        ("🔴 {p0:.0f} seconds ago"),
    ("سرویسها: "):
        ("Services: "),
    ("📤 <b>ارسال این پاسخ به کاربر؟</b>\n\n<blockquote>{p0}</blockquote>"):
        ("📤 <b>Send this answer to the user?</b>\n\n<blockquote>{p0}</blockquote>"),
    ("✅ کلید TronGrid رمزنگاری و ذخیره شد و پیام حاوی آن حذف شد."):
        ("✅ The TronGrid key was encrypted and saved, and the message containing it was deleted."),
    ("نتیجهٔ جستجو"):
        ("Search result"),
    ("پیام یافت نشد."):
        ("Message not found."),
    ("⏳ در انتظار پاسخ"):
        ("⏳ awaiting answer"),
    ("✅ پاسخ داده شد"):
        ("✅ answered"),
    ("🗂 بسته"):
        ("🗂 closed"),
    ("👤 کاربر"):
        ("👤 User"),
    ("‹ پیامها"):
        ("‹ Messages"),
    ("این پیام قبلاً پاسخ داده یا بسته شده است."):
        ("This message was already answered or closed."),
    ("❌ ربات در این کانال ادمین نیست؛ ابتدا آن را ادمین کنید."):
        ("❌ The bot is not an admin in this channel; make it an admin first."),
    ("<b>{p0}</b>\n\nکاربری یافت نشد."):
        ("<b>{p0}</b>\n\nNo user found."),
    ("‹ کاربران"):
        ("‹ Users"),
    ("کاربر یافت نشد."):
        ("User not found."),
    ("✅ فعالسازی"):
        ("✅ Activate"),
    ("⚠️ علامت مشکوک"):
        ("⚠️ Mark suspicious"),
    ("⛔ مسدودسازی"):
        ("⛔ Block"),
    ("دیگر فیلترها ›"):
        ("More filters ›"),
    ("‹ فیلترهای اصلی"):
        ("‹ Main filters"),
    ("‹ پرداختها"):
        ("‹ Payments"),
    ("<b>{p0}</b>\n\nموردی نیست."):
        ("<b>{p0}</b>\n\nNothing here."),
    ("\nوالد: <code>{p0}</code>"):
        ("\nParent: <code>{p0}</code>"),
    ("🔁 بررسی دوبارهٔ زنجیره"):
        ("🔁 Re-check the chain"),
    ("🔎 انتقال به بررسی دستی"):
        ("🔎 Move to manual review"),
    ("❌ فقط پرداخت «بررسی دستی» با تراکنش تطبیقیافته و مبلغ دریافتی قابل تأیید است."):
        ("❌ Only a \"manual review\" payment with a matched transaction and a received amount can be approved."),
    ("❌ تراکنش ثبتشده با این پرداخت یافت نشد."):
        ("❌ No transaction recorded for this payment was found."),
    ("✅ وضعیت جدید: {p0}"):
        ("✅ New status: {p0}"),
    ("تغییر وضعیت ممکن نشد."):
        ("The status could not be changed."),
    ("➕ افزودن سرویس TON"):
        ("➕ Add a TON service"),
    ("از تنظیمات سرور (TRONGRID_API_KEY)"):
        ("from the server settings (TRONGRID_API_KEY)"),
    ("⚠️ بدون کلید (سرعت تأیید کم است)"):
        ("⚠️ no key (slow confirmation)"),
    ("سرویس یافت نشد."):
        ("Service not found."),
    ("{p0} پرداخت (۹۰ روز اخیر)"):
        ("{p0} payments (last 90 days)"),
    ("پشتیبانگیری (Backup) از داخل ربات در این استقرار فعال نیست؛ از scripts/backup.sh استفاده کنید."):
        ("Backups from inside the bot are not enabled in this deployment; use scripts/backup.sh."),
    ("💾 نسخهٔ پشتیبان رمزنگاریشده ساخته شد:\n<code>{p0}</code>"):
        ("💾 Encrypted backup created:\n<code>{p0}</code>"),
    ("🏠 پنل مدیریت"):
        ("🏠 Admin panel"),
    ("❌ پاسخ باید ۱ تا ۲۰۰۰ نویسه باشد."):
        ("❌ The answer must be 1 to 2000 characters."),
    ("❌ قالب کلید درست نیست؛ چیزی ذخیره نشد."):
        ("❌ The key format is invalid; nothing was saved."),
    ("✍️ پاسخ"):
        ("✍️ Answer"),
    ("🗂 بستن"):
        ("🗂 Close"),
    ("شناسهٔ کانال نامعتبر است."):
        ("Invalid channel ID."),
    ("❌ دسترسی به کانال ممکن نشد: {p0}\nربات را در کانال ادمین کنید و دوباره امتحان کنید."):
        ("❌ Could not access the channel: {p0}\nMake the bot an admin of the channel and try again."),
    ("بله"):
        ("yes"),
    ("پذیرفتهنشده"):
        ("not accepted"),
    ("🔎 جستجو"):
        ("🔎 Search"),
    ("✅ تأیید"):
        ("✅ Approve"),
    ("❌ رد"):
        ("❌ Reject"),
    ("🔑 کلید TronGrid"):
        ("🔑 TronGrid key"),
    ("فعال"):
        ("active"),
    ("غیرفعال"):
        ("disabled"),
    ("❌ پشتیبانگیری ناموفق بود: {p0}"):
        ("❌ Backup failed: {p0}"),
    ("شناسهٔ کانال را بفرستید: <code>@channel_username</code> یا شناسهٔ عددی <code>-100…</code>.\n"
     "<blockquote>ربات باید در آن کانال <b>ادمین</b> باشد تا بتواند عضویت کاربران را بررسی کند.</blockquote>"):
        ("Send the channel ID: <code>@channel_username</code> or a numeric ID <code>-100…</code>.\n"
         "<blockquote>The bot must be an <b>admin</b> of that channel to check users' membership.</blockquote>"),
    ("آدرس پایه (https) را بفرستید یا <code>-</code> برای پیشفرض ({p0}):"):
        ("Send the base URL (https), or <code>-</code> for the default ({p0}):"),
    ("✏️ تعیین کانال"):
        ("✏️ Set channel"),
    ("💳 پرداختهای این کاربر"):
        ("💳 This user's payments"),
    ("ندارد"):
        ("none"),
    ("🔑 تغییر یا حذف کلید"):
        ("🔑 Change or remove key"),
    ("🧪 آزمایش اتصال"):
        ("🧪 Test connection"),
    ("🗑 حذف سرویس"):
        ("🗑 Delete service"),
    ("‹ سرویسها"):
        ("‹ Services"),
    ("📜 خطاها و هشدارها"):
        ("📜 Errors & warnings"),
    ("🔁 صف تلاش دوباره"):
        ("🔁 Retry queue"),
    ("📨 اعلانهای ناموفق"):
        ("📨 Failed notifications"),
    ("🔄 بازخوانی سرویسها"):
        ("🔄 Reload services"),
    ("📤 خروجی CSV"):
        ("📤 CSV export"),
    ("💾 نسخهٔ پشتیبان"):
        ("💾 Backup"),
    ("↩️ بازگشت"):
        ("↩️ Back"),
    ("📤 بله، ارسال شود"):
        ("📤 Yes, send it"),
    ("✏️ ویرایش"):
        ("✏️ Edit"),
    ("کلید دسترسی (API Token) را بفرستید (پیام بلافاصله حذف میشود) یا <code>-</code> برای بدون Token:"):
        ("Send the API token (the message is deleted at once) or <code>-</code> for no token:"),
    ("▶️ فعالسازی"):
        ("▶️ Enable"),
    ("✏️ دوباره"):
        ("✏️ Try again"),
    ("‹ جزئیات پرداخت"):
        ("‹ Payment details"),
    ("⭐ سرویس اصلی"):
        ("⭐ Make primary"),
    ("↪️ سرویس جایگزین"):
        ("↪️ Make fallback"),
    ("ابتدا کانال را تعیین کنید."):
        ("Set the channel first."),
    ("👥 <b>مدیریت کاربران</b>\n\nجستجو یا یکی از فهرستها را انتخاب کنید."):
        ("👥 <b>User management</b>\n\nSearch or pick one of the lists."),
    ("‹ پیام"):
        ("‹ Message"),
    ("‹ کلید TronGrid"):
        ("‹ TronGrid key"),
    ("🔎 <b>جستجوی کاربر</b>\n\nشناسهٔ عددی تلگرام یا <code>@username</code> را بفرستید."):
        ("🔎 <b>Find a user</b>\n\nSend a numeric Telegram ID or <code>@username</code>."),
    ("کاربران"):
        ("Users"),
    ("✅ کلید (Token) رمزنگاری و ذخیره شد و پیام حاوی آن حذف شد."):
        ("✅ The key (token) was encrypted and saved, and the message containing it was deleted."),
    ("🔎 جزئیات"):
        ("🔎 Details"),
    ("🔎 جستجوی کاربر"):
        ("🔎 Find a user"),
    ("⚠️ مشکوکها"):
        ("⚠️ Suspicious"),
    ("⛔ مسدودها"):
        ("⛔ Blocked"),
    ("⚠️ کاربران مشکوک"):
        ("⚠️ Suspicious users"),
    ("⛔ کاربران مسدود"):
        ("⛔ Blocked users"),
    ("⛔ <b>مسدودسازی کاربر <code>{p0}</code>؟</b>\n\n<blockquote>کاربر مسدود دیگر نمیتواند از ربات استفاده کند؛ "
     "سوابق او حفظ میشود و هر زمان میتوانید دوباره فعالش کنید.</blockquote>"):
        ("⛔ <b>Block user <code>{p0}</code>?</b>\n\n<blockquote>A blocked user can no longer use the bot; their "
         "records are kept and you can reactivate them at any time.</blockquote>"),
    ("مسدودسازی مدیر مجاز نیست."):
        ("An admin cannot be blocked."),
    ("وضعیت کاربر: {p0}"):
        ("User status: {p0}"),
    ("پرداختهای کاربر {p0}"):
        ("Payments of user {p0}"),
    ("⛔ بله، مسدود شود"):
        ("⛔ Yes, block"),
    ("🔎 <b>جستجوی پرداخت</b>\n\nبر اساس چه چیزی؟"):
        ("🔎 <b>Find a payment</b>\n\nSearch by what?"),
    ("کد رهگیری"):
        ("Tracking code"),
    ("هش تراکنش"):
        ("Transaction hash"),
    ("هش پیام (msg_hash)"):
        ("Message hash (msg_hash)"),
    ("شناسهٔ عددی کاربر"):
        ("Numeric user ID"),
    ("🔎 <b>جستجوی پرداخت</b>\n\n{p0} را بفرستید."):
        ("🔎 <b>Find a payment</b>\n\nSend the {p0}."),
    ("هش پیام"):
        ("Message hash"),
    ("شناسهٔ کاربر"):
        ("User ID"),
    ("مقدار"):
        ("value"),
    ("🔁 بررسی مجدد: {p0}"):
        ("🔁 Re-check: {p0}"),
    ("به بررسی دستی منتقل شد."):
        ("Moved to manual review."),
    ("تغییر وضعیت ممکن نیست."):
        ("The status cannot be changed."),
    ("⚠️ تأیید دستی فقط برای پرداختی است که تراکنش روی بلاکچین آن تطبیق و ثبت شده است. ادامه؟"):
        ("⚠️ Manual approval is only for a payment whose on-chain transaction is matched and recorded. Continue?"),
    ("❌ <b>رد این پرداخت؟</b>\n\n<blockquote>وضعیت از «بررسی دستی» به «ناموفق» میرود و رسیدی صادر نمیشود.</blockquote>"):
        ("❌ <b>Reject this payment?</b>\n\n<blockquote>The status changes from \"manual review\" to \"failed\" and no "
         "receipt is issued.</blockquote>"),
    ("✅ بله، تأیید"):
        ("✅ Yes, approve"),
    ("رد شد."):
        ("Rejected."),
    ("فقط پرداختهای «بررسی دستی» قابل رد هستند."):
        ("Only \"manual review\" payments can be rejected."),
    ("❌ بله، رد شود"):
        ("❌ Yes, reject"),
    ("➕ <b>افزودن سرویس بلاکچین</b>\n\nنوع سرویس را انتخاب کنید."):
        ("➕ <b>Add a blockchain service</b>\n\nChoose the service type."),
    ("✍️ یک نام یکتا برای این سرویس بفرستید (حروف لاتین، عدد، <code>-</code> و <code>_</code>)."):
        ("✍️ Send a unique name for this service (Latin letters, digits, <code>-</code> and <code>_</code>)."),
    ("🔑 کلید (Token) جدید را بفرستید؛ پیام شما بلافاصله حذف میشود.\n"
     "برای حذف کلید: <code>-</code>"):
        ("🔑 Send the new key (token); your message is deleted at once.\n"
         "To remove the key: <code>-</code>"),
    ("سرویس Toncenter v3 (پیشنهادی)"):
        ("Toncenter v3 service (recommended)"),
    ("سرویس TonAPI v2 (فقط کمکی)"):
        ("TonAPI v2 service (helper only)"),
    ("🗑 <b>حذف این سرویس؟</b>\n\n<blockquote>کلید رمزنگاریشدهٔ آن هم پاک میشود. اگر سرویس دیگری فعال نباشد، "
     "تأیید پرداختها متوقف میشود.</blockquote>"):
        ("🗑 <b>Delete this service?</b>\n\n<blockquote>Its encrypted key is deleted too. If no other service is "
         "active, payment confirmation stops.</blockquote>"),
    ("🗑 سرویس حذف شد."):
        ("🗑 Service deleted."),
    ("🔑 <b>کلید سرویس TronGrid</b>\n\n<b>کلید فعلی:</b> {p0}\n\n<blockquote>کلید را از trongrid.io ← API Keys "
     "بسازید. بدون کلید، ترونگرید درخواستها را محدود میکند و پرداختهای ترون دیرتر تأیید میشوند (اشتباه ثبت "
     "نمیشوند).</blockquote>"):
        ("🔑 <b>TronGrid service key</b>\n\n<b>Current key:</b> {p0}\n\n<blockquote>Create the key at trongrid.io → "
         "API Keys. Without a key TronGrid limits requests and TRON payments are confirmed later (never wrongly).</blockquote>"),
    ("✏️ ثبت یا تغییر کلید"):
        ("✏️ Set or change key"),
    ("🔑 کلید TronGrid را بفرستید؛ پیام شما بلافاصله حذف میشود."):
        ("🔑 Send the TronGrid key; your message is deleted at once."),
    ("🗑 حذف کلید ذخیرهشده"):
        ("🗑 Delete saved key"),
    ("🗑 <b>حذف کلید TronGrid ذخیرهشده؟</b>\n\n<blockquote>بعد از حذف، اگر کلیدی در تنظیمات سرور باشد همان استفاده "
     "میشود؛ وگرنه بدون کلید و با سرعت کمتر.</blockquote>"):
        ("🗑 <b>Delete the saved TronGrid key?</b>\n\n<blockquote>After deletion, a key in the server settings is "
         "used if there is one; otherwise no key, at lower speed.</blockquote>"),
    ("🗑 کلید TronGrid حذف شد."):
        ("🗑 TronGrid key deleted."),
    ("از تنظیمات سرور"):
        ("from the server settings"),
    ("✍️ پاسخ پیام <code>#{p0}</code> را بفرستید (حداکثر ۲۰۰۰ نویسه)."):
        ("✍️ Send the answer to message <code>#{p0}</code> (up to 2000 characters)."),
    ("این پیام دیگر باز نیست."):
        ("This message is no longer open."),
    ("پیشنویس پاسخ پیدا نشد؛ دوباره بنویسید."):
        ("The answer draft was not found; write it again."),
    ("🗂 <b>بستن پیام <code>#{p0}</code> بدون پاسخ؟</b>\n\n<blockquote>به کاربر چیزی فرستاده نمیشود و او میتواند "
     "پیام تازه بفرستد.</blockquote>"):
        ("🗂 <b>Close message <code>#{p0}</code> without an answer?</b>\n"
         "\n<blockquote>Nothing is sent to the user, and they can send a new message.</blockquote>"),
    ("🗂 پیام بسته شد."):
        ("🗂 Message closed."),
    ("🗂 بله، بسته شود"):
        ("🗂 Yes, close it"),
    ("📜 <b>آخرین رویدادهای خطا و هشدار</b>"):
        ("📜 <b>Latest error and warning events</b>"),
    ("رویدادی ثبت نشده است."):
        ("No events recorded."),
    ("🔁 <b>صف Retry / کارهای در انتظار</b>"):
        ("🔁 <b>Retry queue / pending jobs</b>"),
    ("#{p0} {p1}({p2}) · {p3} · تلاش {p4} · بعدی {p5}"):
        ("#{p0} {p1}({p2}) · {p3} · attempt {p4} · next {p5}"),
    ("صف خالی است."):
        ("The queue is empty."),
    ("📨 <b>اعلانهای ناموفق</b>"):
        ("📨 <b>Failed notifications</b>"),
    ("‹ وضعیت سیستم"):
        ("‹ System status"),
    ("اعلان ناموفقی نیست."):
        ("No failed notifications."),
    ("🔄 بازخوانی سرویسها ثبت شد؛ پردازشگر ظرف چند ثانیه اعمال میکند."):
        ("🔄 Service reload requested; the worker applies it within a few seconds."),
    ("📜 <b>سابقهٔ عملیات (۲۰ مورد آخر)</b>"):
        ("📜 <b>Audit log (last 20)</b>"),
    ("⚠️ در خانهٔ «Comment» کیف پول <b>دقیقاً همین کد</b> را بنویسید: <code>{p0}</code> (روی آن بزنید تا کپی شود). نام، پیام یا هر "
     "متن دیگری <b>نیست</b>؛ بدون این کد پرداخت به نام شما شناخته نمی‌شود. برای پرداخت بدون Comment، اول کیف پول خود را در ربات "
     "تأیید کنید."):
        ("⚠️ In the wallet's \"Comment\" field write <b>exactly this code</b>: <code>{p0}</code> (tap it to copy). It is <b>not</b> your"
         " name, a message or any other text; without this code the payment is not recognised as yours. To pay without a Comment, first "
         "verify your wallet in the bot."),
    ("<b>پرداخت با Money تلگرام:</b> دکمهٔ «💎 پرداخت با Money تلگرام» فرم ارسال را با آدرس و مبلغ آماده باز میکند؛ این فرم Comment "
     "را خودش پر نمیکند، پس کد <code>{p0}</code> را در آن بچسبانید. با «📋 پرداخت دستی» لینک Tonkeeper کد را خودکار میگذارد."):
        ("<b>Pay with Telegram Money:</b> the \"💎 Pay with Telegram Money\" button opens the send form with the address and amount "
         "filled in; that form does not fill in the Comment, so paste the code <code>{p0}</code> into it. The \"📋 Manual payment\" "
         "Tonkeeper link adds the code automatically."),
    "✅ <b>پرداخت تأیید شد</b>":
        "✅ <b>Payment confirmed</b>",
    "✅ <b>پرداخت تأیید شد</b> (بیشتر از مبلغ سفارش رسید)":
        "✅ <b>Payment confirmed</b> (more than the order amount arrived)",
    "⚠️ <b>پرداخت ناقص؛ تأیید نشد</b>":
        "⚠️ <b>Underpaid; not confirmed</b>",
    "♻️ <b>پرداخت تکراری؛ دوباره تأیید نمیشود</b>":
        "♻️ <b>Duplicate payment; not confirmed again</b>",
    "❌ <b>پرداخت برگشت خورد؛ تأیید نشد</b>":
        "❌ <b>Payment bounced; not confirmed</b>",
    "❌ <b>پرداخت انجام نشد</b>":
        "❌ <b>Payment failed</b>",
    "مبلغ اضافه را ربات برنمیگرداند؛ دریافتکننده باید خودش برگرداند.":
        "The bot does not return the extra amount; the recipient has to return it.",
    "این سفارش قبلاً پرداخت شده بود. مبلغ اضافه را دریافتکننده باید برگرداند.":
        "This order was already paid. The recipient has to return the extra amount.",
    "کیف پول مقصد پول را پس فرستاد.":
        "The destination wallet sent the money back.",
    "تراکنش روی بلاکچین ناموفق بود.":
        "The transaction failed on the blockchain.",
    ("📥 <b>واریز مستقیم به کیف پول شما</b>\n\n"
     "<blockquote>💰 <b>مبلغ:</b> <code>{p2}</code> {p3}\n"
     "👤 <b>فرستنده:</b> کاربر <b>{p0}</b>\n"
     "🕒 <b>زمان:</b> {p5}</blockquote>\n\n"
     "📤 <b>از کیف پول:</b>\n<code>{p1}</code>\n"
     "📥 <b>به کیف پول:</b>\n<code>{p4}</code>\n\n"
     "<i>ℹ️ از لینک پرداخت ربات انجام نشده و به هیچ سفارشی وصل نیست (رسید پرداخت نیست).</i>"):
        ("📥 <b>Direct transfer to your wallet</b>\n\n"
         "<blockquote>💰 <b>Amount:</b> <code>{p2}</code> {p3}\n"
         "👤 <b>Sender:</b> User <b>{p0}</b>\n"
         "🕒 <b>Time:</b> {p5}</blockquote>\n\n"
         "📤 <b>From wallet:</b>\n<code>{p1}</code>\n"
         "📥 <b>To wallet:</b>\n<code>{p4}</code>\n\n"
         "<i>ℹ️ Not sent via a bot payment link or order (not a payment receipt).</i>"),
    ("📥 <b>واریز مستقیم به کیف پول شما</b>\n\n"
     "<blockquote>💰 <b>مبلغ:</b> <code>{p0}</code> {p1}\n"
     "👤 <b>فرستنده:</b> ناشناس (فرستنده معلوم نیست)\n"
     "🕒 <b>زمان:</b> {p4}</blockquote>\n\n"
     "📤 <b>از کیف پول:</b>\n<code>{p2}</code>\n"
     "📥 <b>به کیف پول:</b>\n<code>{p3}</code>\n\n"
     "<i>ℹ️ از لینک پرداخت ربات انجام نشده و به هیچ سفارشی وصل نیست (رسید پرداخت نیست).</i>"):
        ("📥 <b>Direct transfer to your wallet</b>\n\n"
         "<blockquote>💰 <b>Amount:</b> <code>{p0}</code> {p1}\n"
         "👤 <b>Sender:</b> Anonymous (the sender is unknown)\n"
         "🕒 <b>Time:</b> {p4}</blockquote>\n\n"
         "📤 <b>From wallet:</b>\n<code>{p2}</code>\n"
         "📥 <b>To wallet:</b>\n<code>{p3}</code>\n\n"
         "<i>ℹ️ Not sent via a bot payment link or order (not a payment receipt).</i>"),
    '🔗 <a href="{p0}">مشاهدهٔ دقیق تراکنش در اکسپلورر</a>':
        '🔗 <a href="{p0}">View exact transaction on explorer</a>',
    ("💎 <b>Ton Gram Payment</b>\n👋 سلام <b>{p0}</b>\n\n"
     "<blockquote>📊 <b>گزارش امروز</b>\n"
     "💰 دریافتی: {p1}\n"
     "⏳ سفارش‌های باز: {p2}\n"
     "🔗 لینک‌های فعال: {p3}</blockquote>\n\n"
     "<i>برای پرداخت، لینک پرداخت فرستاده‌شده را باز کنید.</i>\n"
     "<i>📘 راهنمای کامل: /help</i>"):
        ("💎 <b>Ton Gram Payment</b>\n👋 Welcome <b>{p0}</b>\n\n"
         "<blockquote>📊 <b>Today's Summary</b>\n"
         "💰 Received: {p1}\n"
         "⏳ Open orders: {p2}\n"
         "🔗 Active links: {p3}</blockquote>\n\n"
         "<i>To pay, simply open the payment link sent to you.</i>\n"
         "<i>📘 Full guide: /help</i>"),
    "👤 <b>پروفایل من</b>": "👤 <b>My Profile</b>",
    "🏷 <b>نام نمایشی:</b> {p0}": "🏷 <b>Display name:</b> {p0}",
    "🆔 <b>شناسهٔ تلگرام:</b> <code>{p0}</code>": "🆔 <b>Telegram ID:</b> <code>{p0}</code>",
    "📎 <b>نام کاربری:</b> {p0}": "📎 <b>Username:</b> {p0}",
    "📅 <b>عضویت از:</b> {p0}": "📅 <b>Member since:</b> {p0}",
    "🛡 <b>حریم خصوصی:</b> {p0}": "🛡 <b>Privacy:</b> {p0}",
    "📊 <b>وضعیت حساب</b>": "📊 <b>Account Overview</b>",
    "👛 کیف پول‌ها: <b>{p0}</b> ({p1} تأییدشده)": "👛 Wallets: <b>{p0}</b> ({p1} verified)",
    "💰 دریافتی امروز: <b>{p0}</b>": "💰 Today's income: <b>{p0}</b>",
    "\n\n💎 <b>موجودی کیف پول‌ها</b>\n<blockquote>هنوز کیف پول تأییدشده‌ای ندارید.</blockquote>":
        "\n\n💎 <b>Wallet Balances</b>\n<blockquote>You have no verified wallets yet.</blockquote>",
    "\n\n💎 <b>موجودی کیف پول‌ها</b>\n": "\n\n💎 <b>Wallet Balances</b>\n",
    "💵 <b>مجموع تقریبی:</b> <b>{p0}</b>": "💵 <b>Estimated total:</b> <b>{p0}</b>",
    "🔓 نمایش نام کاربری فعال شد: در رسیدها علاوه بر نام مستعار، یوزرنیم تلگرام شما هم نمایش داده می‌شود.":
        "🔓 Username visible: receipts now show both your alias and Telegram @username.",
    "🔒 حالت محرمانه فعال شد: در رسیدها فقط نام مستعار شما دیده می‌شود و یوزرنیم تلگرامتان مخفی است.":
        "🔒 Privacy enabled: receipts show only your alias; your Telegram @username stays hidden.",
    "ℹ️ <b>وضعیت پرداخت تغییر کرد</b>":
        "ℹ️ <b>Payment status changed</b>",
    ("⛔️ <b>این لینک پرداخت معتبر یا فعال نیست.</b>\n\nممکن است لینک قدیمی باشد، حذف یا غیرفعال شده باشد، یا کامل کپی نشده باشد. از "
     "دریافتکننده بخواهید لینک تازه بفرستد و همان را باز کنید."):
        ("⛔️ <b>This payment link is not valid or active.</b>\n\nThe link may be old, deleted or disabled, or was not copied completely."
         " Ask the recipient to send a new link and open that one."),
    "جزئیات فرستاده شد.":
        "Details sent.",
    "🔍 مشاهده در اکسپلورر":
        "🔍 View in explorer",
    "💎 مشاهده در Tonkeeper":
        "💎 View in Tonkeeper",
    "کمتر از مبلغ سفارش رسید. مابقی را با دریافتکننده هماهنگ کنید.":
        "Less than the order amount arrived. Settle the rest with the recipient.",
    "<b>پرداختکننده:</b> {p0}":
        "<b>Payer:</b> {p0}",
    "<b>مبلغ:</b> {p0} {p1}":
        "<b>Amount:</b> {p0} {p1}",
    "<a href=\"{p0}\">💎 مشاهدهٔ تراکنش در Tonkeeper</a>":
        "<a href=\"{p0}\">💎 View the transaction in Tonkeeper</a>",
    "ℹ️ جزئیات":
        "ℹ️ Details",
    ("💎 <b>به Ton Gram Payment خوش آمدید</b>\n"
     "\n"
     "پلتفرم <b>مدیریت درآمد، دارایی و تسویهٔ مستقیم رمزارزی</b> روی شبکه‌های <b>TON</b> و <b>TRON</b> در دل تلگرام. فرقی "
     "ندارد دریافت‌کننده باشید یا پرداخت‌کننده؛ هر انتقال بدون واسطه بین کیف پول‌ها انجام می‌شود، روی بلاکچین قطعی می‌گردد و "
     "با رسید رسمی برای هر دو طرف ثبت می‌شود.\n"
     "\n"
     "<blockquote>غیرامانی · کارمزد ۰٪ · شفاف و آنی</blockquote>\n"
     "📘 راهنما: /help"):
        ("💎 <b>Welcome to Ton Gram Payment</b>\n"
         "\n"
         "Your platform for <b>income, asset and direct crypto payment management</b> on <b>TON</b> and <b>TRON</b> inside "
         "Telegram. Whether you are receiving or paying, every transfer moves wallet-to-wallet with zero intermediaries, "
         "finalizes on-chain, and records an official receipt for both sides.\n"
         "\n"
         "<blockquote>Non-custodial · 0% fee · Instant & transparent</blockquote>\n"
         "📘 Guide: /help"),
    ("📜 <b>قوانین و شرایط استفاده از Ton Gram Payment</b>\n"
     "\n"
     "با استفاده از این پلتفرم برای <b>مدیریت درآمد، دارایی و تسویهٔ مستقیم رمزارزی</b>، شرایط زیر را می‌پذیرید:\n"
     "\n"
     "<b>۱. کاملاً غیرامانی و بدون کارمزد:</b> ربات هرگز وجهی نزد خود نگه نمی‌دارد، کارمزدی نمی‌گیرد و به کیف پول یا کلید "
     "خصوصی شما دسترسی ندارد؛ تمام انتقال‌ها مستقیم روی بلاکچین انجام می‌شود و فقط کارمزد عادی شبکه پرداخت می‌گردد.\n"
     "<b>۲. برگشت‌ناپذیری تراکنش‌ها:</b> مسئولیت بررسی دقیق آدرس، شبکه (TON یا TRON)، مبلغ و کد پیگیری (Memo) پیش از ارسال بر "
     "عهدهٔ کاربر است؛ تراکنش‌های بلاکچین قابل لغو یا بازگشت نیستند.\n"
     "<b>۳. ثبت سوابق و حریم خصوصی:</b> جزئیات سفارش و شناسهٔ تراکنش برای صدور رسید و گزارش‌های مالی ثبت می‌شود. طرف مقابل "
     "تنها نام نمایشی شما را می‌بیند و شناسهٔ عددی تلگرام شما هرگز به دیگران نمایش داده نمی‌شود.\n"
     "<b>۴. استفادهٔ قانونی:</b> استفاده از سرویس برای کلاهبرداری، فیشینگ، پول‌شویی یا هرگونه فعالیت غیرقانونی مجاز نیست؛ در "
     "صورت گزارش یا مشاهدهٔ تخلف، دسترسی به‌طور موقت محدود می‌شود و بررسی و رفع محدودیت توسط مدیریت انجام خواهد شد.\n"
     "\n"
     "<blockquote>برای شروع و استفاده از امکانات ربات، پذیرش این قوانین الزامی است.</blockquote>"):
        ("📜 <b>Terms of Use — Ton Gram Payment</b>\n"
         "\n"
         "By using this platform for <b>income, asset and direct crypto payment management</b>, you agree to the following:\n"
         "\n"
         "<b>1. Non-custodial & 0% fee:</b> The bot never holds funds, charges no fee, and never accesses your wallet or "
         "private keys; all transfers move directly on-chain and only standard network gas applies.\n"
         "<b>2. Irreversible transactions:</b> You are responsible for verifying the exact address, network (TON or TRON), "
         "amount, and tracking Memo before sending; blockchain transactions cannot be reversed.\n"
         "<b>3. Records & privacy:</b> Order details and transaction IDs are recorded for receipts and financial reports. "
         "Counterparties see only your display alias, and your numeric Telegram ID is never disclosed.\n"
         "<b>4. Lawful use:</b> Fraud, phishing, money laundering, or any unlawful activity is not permitted; if a violation "
         "is reported or detected, access may be temporarily restricted subject to admin review and reinstatement.\n"
         "\n"
         "<blockquote>Accepting these terms is required to start using the bot.</blockquote>"),
    ("➕ <b>افزودن کیف پول</b>\n\nآدرس کیف پول TON خود را بفرستید (با <code>UQ</code> یا <code>EQ</code> شروع میشود).\n"
     "<blockquote>کیف پول امانی (مثل @wallet) قابل تأیید نیست؛ /help را ببینید.</blockquote>"):
        ("➕ <b>Add wallet</b>\n\nSend your TON wallet address (it starts with <code>UQ</code> or <code>EQ</code>).\n<blockquote>A "
         "custodial wallet (like @wallet) cannot be verified; see /help.</blockquote>"),
    ("✉️ <b>ارتباط با مدیریت</b>\n\nپیام خود را در یک پیام کوتاه بفرستید (۵ تا ۱۰۰۰ نویسه). اگر دربارهٔ یک پرداخت است، کد پیگیری آن "
     "را هم بنویسید."):
        ("✉️ <b>Contact the admins</b>\n\nSend your message in one short message (5 to 1000 characters). If it is about a payment, "
         "include its tracking code."),
    ("📘 <b>Ton Gram Payment چیست؟</b>\n"
     "ابزار <b>مدیریت درآمد، دارایی و پرداخت مستقیم ارز دیجیتال</b> در تلگرام روی شبکه‌های <b>TON</b> و <b>TRON</b>.\n"
     "پول مستقیم به کیف پول خودتان می‌رود، کارمزد ربات <b>۰٪</b> است و هر پرداخت با تأیید قطعی بلاکچین و رسید رسمی ثبت "
     "می‌شود.\n"
     "\n"
     "<i>روی هر کادر بزنید تا باز شود 👇</i>\n"
     "\n"
     "<blockquote expandable>👛 <b>۱. کیف پول و تأیید مالکیت (TON و TRX)</b>\n"
     "• <b>هدف تأیید:</b> اثبات مالکیت آدرس بدون گرفتن کلید خصوصی یا ۱۲ کلمه.\n"
     "• <b>کیف پول‌های مجاز:</b> شخصی و غیرامانی مثل <code>Tonkeeper</code>، <code>MyTonWallet</code>، <code>Money</code> "
     "تلگرام و کیف پول <code>TRON</code>. کیف پول <code>@wallet</code> و صرافی‌ها تأیید نمی‌شوند.\n"
     "• <b>تأیید TON:</b> در «کیف پول‌های من» آدرس را ثبت و با امضا یا ارسال آزمایشی کوچک به خودتان تأیید کنید (پول به خودتان "
     "برمی‌گردد).\n"
     "• <b>تأیید TRON و لینک TRX:</b> آدرس ترون (<code>T...</code>) را ثبت و با ارسال مبلغ دقیق <code>USDT (TRC-20)</code> به "
     "خودتان تأیید کنید (کارمزد شبکه با <code>TRX</code>). پس از تأیید، ساخت لینک <code>TRX</code> و <code>USDT "
     "(TRC-20)</code> باز می‌شود.</blockquote>\n"
     "<blockquote expandable>💳 <b>۲. لینک پرداخت، قیمت دلاری و کد تخفیف</b>\n"
     "• <b>ساخت لینک:</b> مبلغ ثابت ارزی، <b>قیمت دلاری</b> (تبدیل خودکار با نرخ لحظه‌ای) یا مبلغ آزاد.\n"
     "• <b>کد تخفیف و ظرفیت:</b> تخفیف درصدی، سقف تعداد فروش و آدرس بازگشت <code>HTTPS</code>. اگر سفارشی منقضی شود، کد تخفیف "
     "دوباره آزاد می‌شود.\n"
     "• <b>ارسال فوری در چت:</b> در هر گفت‌وگو بنویسید <code>@TonGramPaymentBot 10 TON</code>، <code>@TonGramPaymentBot "
     "$25</code> یا <code>@TonGramPaymentBot 50 TRX</code> تا کارت پرداخت آنی ساخته شود.</blockquote>\n"
     "<blockquote expandable>💎 <b>۳. مینی‌اپ، مدیریت دارایی، POS و تبدیل</b>\n"
     "• <b>داشبورد درآمد و دارایی:</b> از دکمهٔ منو وارد مینی‌اپ شوید؛ موجودی زندهٔ کیف پول‌ها، نمودار درآمد ۷ و ۳۰ روزه، نرخ "
     "رمزارزها و سهام و هشدار قیمت یکجا در دسترس است.\n"
     "• <b>کارت‌خوان (POS):</b> مبلغ را به دلار، <code>TON</code>، <code>USDT</code> یا <code>TRX</code> بزنید تا QR فوری و "
     "تأیید زنده بگیرید.\n"
     "• <b>ارسال و Swap:</b> با <code>TON Connect</code> مستقیم از داخل مینی‌اپ ارز بفرستید یا روی <code>STON.fi</code> تبدیل "
     "کنید.</blockquote>\n"
     "<blockquote expandable>🎟 <b>۴. کانال VIP، حمایت (Donate) و سایت</b>\n"
     "• <b>کانال و گروه VIP:</b> ربات را با دسترسی ساخت لینک دعوت ادمین کنید و یک پیام از کانال بفرستید؛ لینک دعوت یک‌بارمصرف "
     "می‌سازد و اشتراک ۳۰ یا ۹۰ روزه را خودکار مدیریت می‌کند.\n"
     "• <b>صفحهٔ Donate:</b> لینک حمایت با مبالغ آماده و کارمزد ۰٪ در مینی‌اپ بسازید.\n"
     "• <b>سایت و API:</b> در بخش توسعه‌دهندگان کلید <code>API</code>، وب‌هوک <code>HMAC-SHA256</code> و کد یک‌خطی درگاه وب "
     "بگیرید.</blockquote>\n"
     "<blockquote expandable>⛓️ <b>۵. تأیید پرداخت، رسید و گزارش</b>\n"
     "• <b>معیار تأیید:</b> فقط تراکنش نهایی‌شده با مبلغ، آدرس و <b>کد پیگیری Memo</b> دقیق تأیید می‌شود؛ اسکرین‌شات اعتبار "
     "ندارد.\n"
     "• <b>نکتهٔ USDT روی TRON:</b> چون TRC-20 فیلد کامنت ندارد، برای ثبت خودکار فقط از داخل ربات و از کیف پول ترون تأییدشده "
     "بپردازید.\n"
     "• <b>رسید و حسابداری:</b> رسید تصویری <code>PNG</code> با QR، خروجی <code>Excel</code>، خلاصهٔ روزانه و گزارش واریز "
     "مستقیم بدون لینک.</blockquote>\n"
     "<blockquote expandable>🔒 <b>۶. سرعت، امنیت و سوالات رایج</b>\n"
     "• <b>سرعت تأیید:</b> معمولاً فقط چند ثانیه (حدود ۵ ثانیه پس از نهایی‌شدن در شبکه).\n"
     "• <b>کد پیگیری اشتباه یا مبلغ ناقص:</b> هیچ پولی گم نمی‌شود؛ سفارش به بررسی دستی می‌رود.\n"
     "• <b>امنیت و حریم خصوصی:</b> بدون دسترسی به پول یا کلید خصوصی. طرف مقابل فقط نام مستعار شما را می‌بیند؛ نمایش "
     "<code>@username</code> اختیاری و آیدی عددی همیشه مخفی است.</blockquote>\n"
     "\n"
     "📌 <b>دستورهای سریع</b>\n"
     "/start منو · /wallets کیف پول‌ها · /links لینک‌ها · /payments پرداخت‌ها\n"
     "/rates نرخ‌ها · /lang زبان · /cancel لغو\n"
     "\n"
     "✉️ <b>پشتیبانی و مدیریت:</b> /man"):
        ("📘 <b>What is Ton Gram Payment?</b>\n"
         "Your tool for <b>managing crypto income, assets, and direct payments</b> in Telegram on <b>TON</b> & <b>TRON</b>.\n"
         "Funds go straight to your wallet, bot fee is <b>0%</b>, and every payment confirms on-chain with an official "
         "receipt.\n"
         "\n"
         "<i>Tap any box to expand 👇</i>\n"
         "\n"
         "<blockquote expandable>👛 <b>1. Wallets & Ownership (TON & TRX)</b>\n"
         "• <b>Why verify:</b> Proves the address is yours without ever sharing a private key or seed phrase.\n"
         "• <b>Supported wallets:</b> Personal non-custodial wallets like <code>Tonkeeper</code>, <code>MyTonWallet</code>, "
         "Telegram <code>Money</code>, and <code>TRON</code> wallets. Custodial <code>@wallet</code> and exchanges are not "
         "supported.\n"
         "• <b>Verify TON:</b> Add your address in My Wallets and confirm via signature or a tiny self-transfer (funds return "
         "to you).\n"
         "• <b>Verify TRON & TRX links:</b> Add a TRON address (<code>T...</code>) and send the exact <code>USDT "
         "(TRC-20)</code> self-transfer (gas in <code>TRX</code>). Once verified, <code>TRX</code> and <code>USDT "
         "(TRC-20)</code> links unlock.</blockquote>\n"
         "<blockquote expandable>💳 <b>2. Payment Links, USD Pricing & Promos</b>\n"
         "• <b>Link types:</b> Fixed crypto amount, <b>USD price</b> (auto-converted at live rate), or open amount.\n"
         "• <b>Promos & seats:</b> Percentage discounts, seat limits, and <code>HTTPS</code> return URL. Expired unpaid orders "
         "release promo slots automatically.\n"
         "• <b>Instant chat billing:</b> Type <code>@TonGramPaymentBot 10 TON</code>, <code>@TonGramPaymentBot $25</code>, or "
         "<code>@TonGramPaymentBot 50 TRX</code> in any chat for an instant payment card.</blockquote>\n"
         "<blockquote expandable>💎 <b>3. Mini App, Assets, POS & Swap</b>\n"
         "• <b>Income & asset dashboard:</b> Open the Mini App from the Menu button for live wallet balances, 7d & 30d revenue "
         "charts, crypto & stock rates, and price alerts.\n"
         "• <b>In-person POS:</b> Enter an amount in USD, <code>TON</code>, <code>USDT</code>, or <code>TRX</code> for an "
         "instant QR and live confirmation.\n"
         "• <b>Send & Swap:</b> Connect <code>TON Connect</code> to send tokens or swap on <code>STON.fi</code> inside the "
         "Mini App.</blockquote>\n"
         "<blockquote expandable>🎟 <b>4. VIP Channels, Donate & Websites</b>\n"
         "• <b>VIP channels & groups:</b> Make the bot admin with invite-link permission and forward one message; it sends "
         "1-time invites and manages 30d or 90d subscriptions automatically.\n"
         "• <b>Donate page:</b> Create a 0%-fee public tip page with presets inside the Mini App.\n"
         "• <b>Website & API:</b> Get an <code>API</code> key, <code>HMAC-SHA256</code> webhooks, and a 1-line checkout embed "
         "in Developer settings.</blockquote>\n"
         "<blockquote expandable>⛓️ <b>5. Confirmation, Receipts & Reports</b>\n"
         "• <b>Confirmation rule:</b> Only finalized transactions matching exact amount, address, and <b>Memo code</b> "
         "confirm; screenshots are never trusted.\n"
         "• <b>USDT on TRON note:</b> TRC-20 has no memo field, so pay via the bot from your verified TRON wallet for "
         "automatic attribution.\n"
         "• <b>Receipts & accounting:</b> Visual <code>PNG</code> receipts with QR, <code>Excel</code> exports, daily digests, "
         "and direct-transfer alerts.</blockquote>\n"
         "<blockquote expandable>🔒 <b>6. Speed, Security & FAQ</b>\n"
         "• <b>Confirmation speed:</b> Usually just a few seconds (as fast as ~5 seconds after on-chain finality).\n"
         "• <b>Wrong memo or short amount:</b> No funds are lost; the order routes to manual review.\n"
         "• <b>Security & privacy:</b> Zero access to funds or keys. Others see only your alias; <code>@username</code> is "
         "optional and numeric IDs stay hidden.</blockquote>\n"
         "\n"
         "📌 <b>Quick Commands</b>\n"
         "/start Menu · /wallets Wallets · /links Links · /payments Payments\n"
         "/rates Rates · /lang Language · /cancel Cancel\n"
         "\n"
         "✉️ <b>Support & Admins:</b> /man"),
    "❌ قیمت دلاری باید بین {p0} و {p1} باشد.":
        "❌ The USD price must be between {p0} and {p1}.",
    "<b>قیمت:</b> {p0}":
        "<b>Price:</b> {p0}",
    ("💰 <b>مبلغ لینک</b>\n\n• مبلغ ثابت به {p0}: مثلاً <code>2.5</code>\n• قیمت به دلار: مثلاً <code>$10</code>؛ هنگام پرداخت با نرخ"
     " همان لحظه به {p0} تبدیل میشود.\n• یا «مبلغ آزاد» را بزنید تا پرداختکننده مبلغ را وارد کند."):
        ("💰 <b>Link amount</b>\n\n• A fixed amount in {p0}: e.g. <code>2.5</code>\n• A price in USD: e.g. <code>$10</code>; converted to"
         " {p0} at the rate of the moment of payment.\n• Or tap «Free amount» so the payer enters the amount."),
    "<b>نرخ دلار در زمان پرداخت:</b> 1 {p0} = {p1}":
        "<b>USD rate at payment time:</b> 1 {p0} = {p1}",
    "این لینک قیمت دلاری ندارد.":
        "This link has no USD price.",
    "قیمت لحظهای دلار در دسترس نیست؛ چند دقیقه بعد دوباره تلاش کنید.":
        "The current USD rate is unavailable; try again in a few minutes.",
    "در این بازه پرداختی نیست.":
        "No payments in this period.",
    "📊 گزارش Excel":
        "📊 Excel report",
    "۷ روز اخیر":
        "Last 7 days",
    "۳۰ روز اخیر":
        "Last 30 days",
    "۹۰ روز اخیر":
        "Last 90 days",
    "امسال":
        "This year",
    "همه":
        "All",
    "📅 بازهٔ دلخواه":
        "📅 Custom range",
    "تاریخ (UTC)":
        "Date (UTC)",
    "جهت":
        "Direction",
    "وضعیت":
        "Status",
    "طرف مقابل: نام تلگرام":
        "Other side: Telegram name",
    "طرف مقابل: نام در ربات":
        "Other side: name in the bot",
    "نام کاربری":
        "Username",
    "ارز":
        "Currency",
    "مبلغ سفارش":
        "Order amount",
    "مبلغ دریافتشده":
        "Amount received",
    "معادل دلاری (زمان پرداخت)":
        "USD value (at payment time)",
    "کد پیگیری":
        "Tracking code",
    "شناسهٔ تراکنش":
        "Transaction ID",
    "کیف پول فرستنده":
        "Sender wallet",
    "گزارش پرداختها":
        "Payment report",
    "از (UTC)":
        "From (UTC)",
    "تا (UTC)":
        "To (UTC)",
    "تعداد پرداختها":
        "Number of payments",
    "دریافتیهای تأییدشده":
        "Confirmed income",
    "تعداد":
        "Count",
    "مبلغ":
        "Amount",
    "معادل دلاری":
        "USD value",
    "جمع کل دلاری":
        "Total in USD",
    "پرداختهای تأییدشدهٔ من":
        "My confirmed payments",
    "برخی پرداختها نرخ دلار ذخیرهشده ندارند و در جمع دلاری حساب نشدهاند.":
        "Some payments have no stored USD rate and are not in the USD total.",
    "خلاصه":
        "Summary",
    "پرداختها":
        "Payments",
    "دریافت":
        "Received",
    "پرداخت":
        "Paid",
    ("📊 <b>گزارش Excel پرداختها</b>\n\nبازهٔ زمانی را انتخاب کنید. فایل شامل جمع درآمد هر ارز و معادل دلاری آن، و جزئیات هر پرداخت "
     "(تاریخ، نام پرداختکننده، شناسهٔ تلگرام، مبلغ، کد پیگیری و تراکنش) است."):
        ("📊 <b>Excel payment report</b>\n\nChoose a period. The file has the total income per currency with its USD value, and the "
         "details of every payment (date, payer name, Telegram ID, amount, tracking code and transaction)."),
    "📅 <b>بازهٔ دلخواه</b>\n\nتاریخ شروع و پایان را به میلادی بفرستید، مثلاً:\n<code>2026-01-01 2026-03-31</code>":
        "📅 <b>Custom range</b>\n\nSend the start and end dates, for example:\n<code>2026-01-01 2026-03-31</code>",
    "❌ تاریخ نامعتبر است. مثال: <code>2026-01-01 2026-03-31</code> — یا /cancel":
        "❌ Invalid date. Example: <code>2026-01-01 2026-03-31</code> — or /cancel",
    "📊 گزارش پرداختها: {p0} پرداخت\nدریافتی تأییدشده: {p1}":
        "📊 Payment report: {p0} payments\nConfirmed income: {p1}",
    "🔄 بهروزرسانی":
        "🔄 Refresh",
    "\n\n<b>💰 داراییها</b>\nهنوز کیف پول تأییدشدهای ندارید.":
        "\n\n<b>💰 Assets</b>\nYou have no verified wallet yet.",
    "<b>جمع تقریبی:</b> {p0}":
        "<b>Approximate total:</b> {p0}",
    "📊 <b>خلاصهٔ دریافتیهای {p0}</b>":
        "📊 <b>Income summary for {p0}</b>",
    "\n<b>جمع دلاری:</b> {p0}":
        "\n<b>Total in USD:</b> {p0}",
    "• {p0}: {p1} پرداخت · {p2}":
        "• {p0}: {p1} payments · {p2}",
    "📣 پیام همگانی":
        "📣 Broadcast",
    "📣 <b>پیشنمایش پیام همگانی</b>\n\nبرای همهٔ کاربرانی که قوانین را پذیرفتهاند فرستاده میشود.\n\n<blockquote>{p0}</blockquote>":
        "📣 <b>Broadcast preview</b>\n\nIt will be sent to every user who accepted the terms.\n\n<blockquote>{p0}</blockquote>",
    "📣 <b>پیام همگانی</b>\n\nمتن پیام را بفرستید (۱ تا ۳۵۰۰ نویسه). قبل از ارسال پیشنمایش نشان داده میشود.":
        "📣 <b>Broadcast</b>\n\nSend the message text (1 to 3500 characters). A preview is shown before sending.",
    "❌ متن باید ۱ تا ۳۵۰۰ نویسه باشد.":
        "❌ The text must be 1 to 3500 characters.",
    "✅ پیام همگانی در صف ارسال قرار گرفت (شمارهٔ {p0}). ارسال آرام و مرحلهای انجام میشود.":
        "✅ The broadcast is queued (no. {p0}). It is sent gradually.",
    "پیشنمایشی برای ارسال نیست.":
        "There is no preview to send.",
    "🗑 حذف از تاریخچهٔ من":
        "🗑 Remove from my history",
    "✅ از تاریخچهٔ شما حذف شد.":
        "✅ Removed from your history.",
    "🧹 پاکسازی تاریخچه":
        "🧹 Clear history",
    "✅ {p0} پرداخت از تاریخچهٔ شما حذف شد.":
        "✅ {p0} payments removed from your history.",
    ("🗑 <b>حذف از تاریخچهٔ من؟</b>\n\nپرداخت <code>{p0}</code> از تاریخچه، جستجو و گزارشهای شما حذف میشود. رسید طرف مقابل و ثبت روی "
     "بلاکچین دستنخورده میماند. این کار برگشت ندارد."):
        ("🗑 <b>Remove from my history?</b>\n\nPayment <code>{p0}</code> is removed from your history, search and reports. The other "
         "side's receipt and the blockchain record stay. This cannot be undone."),
    ("🧹 <b>پاکسازی تاریخچه</b>\n\nبازهٔ تاریخ را به میلادی بفرستید، مثلاً:\n<code>2026-01-01 2026-03-31</code>\n\n<blockquote>برای "
     "حذف یک پرداخت، آن را از تاریخچه باز کنید و «حذف از تاریخچهٔ من» را بزنید.</blockquote>"):
        ("🧹 <b>Clear history</b>\n\nSend the date range, for example:\n<code>2026-01-01 2026-03-31</code>\n\n<blockquote>To remove a "
         "single payment, open it from your history and tap «Remove from my history».</blockquote>"),
    ("🧹 <b>{p0} پرداخت در این بازه</b>\n<code>{p1}</code>\n\nهمه از تاریخچه، جستجو و گزارشهای شما حذف میشوند. رسید طرف مقابل "
     "دستنخورده میماند. این کار برگشت ندارد."):
        ("🧹 <b>{p0} payments in this range</b>\n<code>{p1}</code>\n\nAll are removed from your history, search and reports. The other "
         "side's receipt stays. This cannot be undone."),
    "✅ تأییدشده (پرداخت از داخل تلگرام)":
        "✅ Verified (paid inside Telegram)",
    "✅ تأییدشده (از کیف پول تأییدشدهٔ خودش)":
        "✅ Verified (from their own verified wallet)",
    "☑️ کاربر ربات (با کد پیگیری پرداخت کرد)":
        "☑️ Bot user (paid with the tracking code)",
    "❔ ناشناس":
        "❔ Unknown",
    "🕐 <b>در انتظار پرداخت</b>":
        "🕐 <b>Waiting for payment</b>",
    "🔄 <b>پرداخت ارسال شد؛ در حال بررسی</b>":
        "🔄 <b>Payment sent; being checked</b>",
    "🔄 <b>در حال بررسی روی بلاکچین</b>":
        "🔄 <b>Being checked on the blockchain</b>",
    "📥 <b>واریز بدون سفارش</b>":
        "📥 <b>Deposit without an order</b>",
    "هنوز پولی نرسیده است.":
        "No money has arrived yet.",
    "چند لحظه صبر کنید؛ نتیجه خودکار اعلام میشود.":
        "Please wait a moment; the result is announced automatically.",
    "پولی به این آدرس رسید که به هیچ سفارشی وصل نیست. این رسید پرداخت نیست.":
        "Money arrived at this address that is not linked to any order. This is not a payment receipt.",
    "⏳ <b>در حال بررسی</b>":
        "⏳ <b>Being checked</b>",
    "⌛ <b>لغو شد: مهلت پرداخت تمام شد</b>":
        "⌛ <b>Cancelled: payment time ran out</b>",
    "پول روی بلاکچین رسیده و در حال بررسی است. نیازی به پرداخت دوباره نیست.":
        "The money arrived on the blockchain and is being checked. No need to pay again.",
    "در مهلت تعیینشده پولی نرسید و سفارش خودکار لغو شد. اگر هنوز میخواهید پرداخت کنید، لینک را دوباره باز کنید.":
        "No money arrived in time and the order was cancelled automatically. If you still want to pay, open the link again.",
    "ناشناس (به هیچ کاربر ربات وصل نیست)":
        "Unknown (not linked to any bot user)",
    "<b>زمان پرداخت:</b> {p0}":
        "<b>Paid at:</b> {p0}",
    "<b>ساخته شده:</b> {p0}":
        "<b>Created:</b> {p0}",
    "از کیف پول: <code>{p0}</code>":
        "From wallet: <code>{p0}</code>",
    "<b>مبلغ رسیده:</b> {p0} {p1}":
        "<b>Received:</b> {p0} {p1}",
    "در حال بررسی":
        "Being checked",
    "تأیید شد":
        "Confirmed",
    "ناقص":
        "Underpaid",
    "تأیید شد (بیشتر از مبلغ)":
        "Confirmed (more than the amount)",
    "تکراری":
        "Duplicate",
    "انجام نشد":
        "Failed",
    "برگشت خورد":
        "Bounced",
    "لغو شد (مهلت تمام شد)":
        "Cancelled (time ran out)",
    "بدون سفارش":
        "No order",
    ("👤 <b>پروفایل من</b>\n\n<b>نام در ربات:</b> {p0}\n<b>شناسهٔ تلگرام:</b> <code>{p1}</code>\n<b>نام کاربری تلگرام:</b> {p2}\n"
     "<b>عضویت از:</b> {p3}\n<b>کیف پول‌ها:</b> {p4} ({p5} تأییدشده)"):
        ("👤 <b>My profile</b>\n\n<b>Name in the bot:</b> {p0}\n<b>Telegram ID:</b> <code>{p1}</code>\n<b>Telegram username:</b> {p2}\n"
         "<b>Member since:</b> {p3}\n<b>Wallets:</b> {p4} ({p5} verified)"),
    "\n\n<b>💰 داراییها</b>":
        "\n\n<b>💰 Assets</b>",
    " (≈ {p0} به نرخ فعلی)":
        " (≈ {p0} at the current rate)",
    "\n<b>دریافتی امروز:</b> {p0}":
        "\n<b>Received today:</b> {p0}",
    "‹ پروفایل من":
        "‹ My profile",
    ("✍️ <b>نام شما در ربات</b>\n\nنامی را بفرستید که طرف مقابل در رسیدها ببیند (۱ تا ۳۲ نویسه). نام مستعار هم مجاز است.\n"
     "<blockquote>نام هر کاربر یکتاست و هر ۱۴ روز یک بار قابل تغییر است.</blockquote>"):
        ("✍️ <b>Your name in the bot</b>\n\nSend the name the other side will see on receipts (1 to 32 characters). A nickname is fine."
         "\n<blockquote>Each user's name is unique and can be changed once every 14 days.</blockquote>"),
    "❌ این نام را کاربر دیگری انتخاب کرده است. نام دیگری بفرستید یا /cancel.":
        "❌ Another user already has this name. Send a different name or /cancel.",
    "ℹ️ نام شما همین است و تغییری نکرد.":
        "ℹ️ That is already your name; nothing changed.",
    "⏳ نام را هر ۱۴ روز فقط یک بار میتوانید تغییر دهید.\nتغییر بعدی از {p0} ممکن است.":
        "⏳ You can change your name only once every 14 days.\nThe next change is possible from {p0}.",
    "✏️ ویرایش مبلغ":
        "✏️ Edit amount",
    "✅ مبلغ لینک به {p0} تغییر کرد.":
        "✅ The link amount is now {p0}.",
    "⚙️ ابزارها":
        "⚙️ Tools",
    ("💎 <b>Ton Gram Payment</b>\n👋 سلام <b>{p0}</b>\n\n📊 <b>گزارش امروز</b>\n💰 دریافتی: {p1}\n⏳ پرداختهای باز: {p2}\n🔗 لینکهای فعال: "
     "{p3}\n\n<blockquote>برای پرداخت، لینکی را که دریافتکننده فرستاده باز کنید.</blockquote>"):
        ("💎 <b>Ton Gram Payment</b>\n👋 Hello <b>{p0}</b>\n\n📊 <b>Today</b>\n"
         "💰 Received: {p1}\n⏳ Open payments: {p2}\n🔗 Active links: {p3}"
         "\n\n<blockquote>To pay, open the link the recipient sent you.</blockquote>"),
    "⚙️ <b>ابزارهای تاریخچه</b>\n\nجستجو، گزارش Excel یا پاکسازی تاریخچه را انتخاب کنید.":
        "⚙️ <b>History tools</b>\n\nChoose search, Excel report or clear history.",
    ("✏️ <b>ویرایش مبلغ لینک</b>\n\n<b>مبلغ فعلی:</b> {p0}\n\nمبلغ تازه را به {p1} بفرستید (مثلاً <code>2.5</code>) یا قیمت دلاری "
     "مثل <code>$10</code>.\n<blockquote>پرداختهایی که قبلاً شروع شدهاند با همان مبلغ قبلی میمانند.</blockquote>"):
        ("✏️ <b>Edit link amount</b>\n\n<b>Current amount:</b> {p0}\n\nSend the new amount in {p1} (e.g. <code>2.5</code>) or a USD "
         "price like <code>$10</code>.\n<blockquote>Payments already started keep their previous amount.</blockquote>"),
    "<b>لینک وب (بدون نیاز به تلگرام):</b>\n<code>{p0}</code>":
        "<b>Web link (no Telegram needed):</b>\n<code>{p0}</code>",
    "<b>🌐 وب‌هوک:</b> <code>{p0}</code>":
        "<b>🌐 Webhook:</b> <code>{p0}</code>",
    "<b>🎟 کانال VIP:</b> {p0}":
        "<b>🎟 VIP channel:</b> {p0}",
    "📱 کد QR":
        "📱 QR code",
    "🌐 وب‌هوک سایت":
        "🌐 Site webhook",
    "🎟 کانال VIP":
        "🎟 VIP channel",
    "🔑 کلید API فروشگاه":
        "🔑 Merchant API keys",
    "🌐 صفحهٔ پرداخت وب":
        "🌐 Web checkout page",
    "✅ کد QR ارسال شد.":
        "✅ QR code sent.",
    "📱 <b>کد QR لینک پرداخت</b>\n<b>مبلغ:</b> {p0}\n<code>{p1}</code>":
        "📱 <b>Payment link QR code</b>\n<b>Amount:</b> {p0}\n<code>{p1}</code>",
    "📱 <b>کد QR پرداخت</b>\n<b>مبلغ:</b> <code>{p0}</code>\n<b>کد پیگیری (Comment):</b> <code>{p1}</code>":
        "📱 <b>Payment QR code</b>\n<b>Amount:</b> <code>{p0}</code>\n<b>Tracking code (Comment):</b> <code>{p1}</code>",
    "تنظیم نشده":
        "Not configured",
    ("🌐 <b>وب‌هوک سایت (Merchant Webhook)</b>\n\n<b>آدرس فعلی:</b> {p0}\n\n"
     "<blockquote>با تنظیم آدرس HTTPS سایت یا فروشگاه خود، به محض تأیید پرداخت روی بلاکچین، درخواست JSON "
     "امضاشده با HMAC-SHA256 (هدر <code>X-TGP-Signature</code>) به سرور شما ارسال می‌شود.</blockquote>"):
        ("🌐 <b>Merchant Webhook</b>\n\n<b>Current URL:</b> {p0}\n\n"
         "<blockquote>Set an HTTPS URL for your store or server to receive HMAC-SHA256 signed JSON events "
         "(header <code>X-TGP-Signature</code>) as soon as a payment is confirmed on-chain.</blockquote>"),
    "✏️ تنظیم آدرس وب‌هوک":
        "✏️ Set webhook URL",
    "🧪 ارسال تست":
        "🧪 Send test",
    "🗑 حذف وب‌هوک":
        "🗑 Remove webhook",
    "🌐 آدرس وب‌هوک HTTPS سرور خود را بفرستید (مثلاً <code>https://shop.example.com/webhook</code>) یا /cancel.":
        "🌐 Send your server's HTTPS webhook URL (e.g. <code>https://shop.example.com/webhook</code>) or /cancel.",
    "❌ آدرس وب‌هوک نامعتبر است: {p0}\nآدرس باید با <code>https://</code> شروع شود.":
        "❌ Invalid webhook URL: {p0}\nURL must start with <code>https://</code>.",
    ("✅ <b>وب‌هوک ذخیره شد</b>\n\n<b>آدرس:</b> <code>{p0}</code>\n"
     "<b>کلید امضای HMAC (فقط همین یک بار نمایش داده می‌شود):</b>\n<code>{p1}</code>\n\n"
     "<blockquote>امضا در هدر <code>X-TGP-Signature</code> با قالب <code>sha256=HMAC(secret, timestamp + '.' + body)</code> "
     "ارسال می‌شود.</blockquote>"):
        ("✅ <b>Webhook saved</b>\n\n<b>URL:</b> <code>{p0}</code>\n"
         "<b>HMAC signing secret (shown once):</b>\n<code>{p1}</code>\n\n"
         "<blockquote>Signatures are sent in <code>X-TGP-Signature</code> as <code>sha256=HMAC(secret, timestamp + '.' + body)</code>."
         "</blockquote>"),
    "🌐 مدیریت وب‌هوک":
        "🌐 Manage webhook",
    "وب‌هوکی تنظیم نشده است.":
        "No webhook is configured.",
    "سرویس ارسال وب‌هوک در این محیط فعال نیست.":
        "Webhook delivery is not enabled in this environment.",
    "✅ تست وب‌هوک موفق بود ({p0}).":
        "✅ Webhook test succeeded ({p0}).",
    "❌ تست وب‌هوک ناموفق بود: {p0}":
        "❌ Webhook test failed: {p0}",
    "🗑 وب‌هوک حذف شد.":
        "🗑 Webhook removed.",
    "متصل نیست":
        "Not connected",
    ("🎟 <b>کانال یا گروه VIP (دعوت خودکار پس از پرداخت)</b>\n\n<b>وضعیت فعلی:</b> {p0}\n\n"
     "<blockquote>اگر کانال یا گروه خصوصی خود را به این لینک متصل کنید، ربات پس از تأیید پرداخت روی بلاکچین "
     "به‌طور خودکار یک <b>لینک دعوت یک‌بارمصرف</b> برای پرداخت‌کننده می‌سازد و در رسیدش می‌فرستد.</blockquote>"):
        ("🎟 <b>VIP Channel / Group (Auto-Invite)</b>\n\n<b>Current:</b> {p0}\n\n"
         "<blockquote>Connect a private channel or group to this link and the bot will automatically generate "
         "a <b>single-use invite link</b> in the payer's receipt once payment confirms on-chain.</blockquote>"),
    "➕ اتصال کانال/گروه VIP":
        "➕ Connect VIP channel or group",
    "🗑 حذف اتصال VIP":
        "🗑 Disconnect VIP",
    ("🎟 شناسهٔ کانال یا گروه خصوصی را بفرستید: <code>@channel</code> یا <code>-100…</code>\n"
     "<blockquote>ربات باید با دسترسی ساخت لینک دعوت در آن کانال/گروه ادمین باشد.</blockquote>"):
        ("🎟 Send the private channel or group ID: <code>@channel</code> or <code>-100…</code>\n"
         "<blockquote>The bot must be an admin with invite-link permission in that chat.</blockquote>"),
    "❌ شناسهٔ کانال/گروه نامعتبر است. مثال: <code>@mychannel</code> یا <code>-1001234567890</code>":
        "❌ Invalid channel or group ID. Example: <code>@mychannel</code> or <code>-1001234567890</code>",
    "❌ دسترسی به کانال/گروه ممکن نشد: {p0}\nابتدا ربات را با دسترسی ساخت لینک دعوت ادمین کنید.":
        "❌ Could not access the chat: {p0}\nMake the bot an admin with invite-link permission first.",
    "❌ ربات در این کانال/گروه ادمین نیست؛ ابتدا آن را ادمین کنید.":
        "❌ The bot is not an admin in this chat; promote it first.",
    "✅ کانال/گروه VIP متصل شد: <b>{p0}</b>":
        "✅ VIP chat connected: <b>{p0}</b>",
    "🗑 اتصال کانال VIP حذف شد.":
        "🗑 VIP chat disconnected.",
    "🎟 <b>دسترسی VIP آماده است:</b> لینک دعوت یک‌بارمصرف شما برای <b>{p0}</b> ساخته شد.":
        "🎟 <b>VIP access ready:</b> your single-use invite link for <b>{p0}</b> has been generated.",
    "🎟 ورود به {p0}":
        "🎟 Join {p0}",
    "🔑 <b>کلیدهای API فروشگاه (Merchant API)</b>":
        "🔑 <b>Merchant API keys</b>",
    "<b>نشانی پایه:</b> <code>{p0}</code>":
        "<b>Base URL:</b> <code>{p0}</code>",
    "🗑 لغو {p0}":
        "🗑 Revoke {p0}",
    "هنوز کلید API نساخته‌اید.":
        "You have no active API keys yet.",
    ("<blockquote>با این کلید می‌توانید از سایت، وردپرس یا ربات دیگر لینک و سفارش پرداخت بسازید "
     "(هدر <code>Authorization: Bearer &lt;key&gt;</code>).</blockquote>"):
        ("<blockquote>Use this key from your website, store, or external bot to create links and orders "
         "(header <code>Authorization: Bearer &lt;key&gt;</code>).</blockquote>"),
    "➕ ساخت کلید API جدید":
        "➕ Create new API key",
    "حداکثر ۵ کلید API فعال می‌توانید داشته باشید.":
        "You can have at most 5 active API keys.",
    ("✅ <b>کلید API جدید ساخته شد</b>\n\n"
     "<b>کلید (فقط همین یک بار نمایش داده می‌شود):</b>\n<code>{p0}</code>\n\n"
     "<blockquote>این کلید را در جای امن نگه دارید و در کد فرانت‌اند قرار ندهید.</blockquote>"):
        ("✅ <b>New API key created</b>\n\n"
         "<b>Key (shown once):</b>\n<code>{p0}</code>\n\n"
         "<blockquote>Store this key safely and never expose it in frontend code.</blockquote>"),
    "🔑 مدیریت کلیدهای API":
        "🔑 Manage API keys",
    "✅ کلید API ساخته شد.":
        "✅ API key created.",
    "🗑 کلید API لغو شد.":
        "🗑 API key revoked.",
    "کلید یافت نشد.":
        "Key not found.",
    "پرداخت USDT روی ترون فقط از طریق ربات تلگرام (با کیف پول تأییدشده) ممکن است.":
        "USDT on TRON can only be paid through the Telegram bot (from a verified TRON wallet).",
    "این لینک پرداخت معتبر نیست یا حذف شده است.":
        "This payment link is invalid or has been removed.",
    "ادامه در تلگرام":
        "Continue in Telegram",
    "مبلغ ({p0})":
        "Amount ({p0})",
    "نام یا ایمیل شما (اختیاری)":
        "Your name or email (optional)",
    "پرداخت داخل تلگرام":
        "Pay inside Telegram",
    "ادامه و دریافت آدرس پرداخت":
        "Continue to payment address",
    "باز کردن در کیف پول":
        "Open in wallet",
    "کپی":
        "Copy",
    "آدرس کیف پول":
        "Wallet address",
    "کد پیگیری (Memo / Comment)":
        "Tracking code (Memo / Comment)",
    ("کد پیگیری را دقیقاً در فیلد Comment / Memo تراکنش وارد کنید. این صفحه به‌صورت خودکار وضعیت تأیید روی بلاکچین را "
     "بررسی می‌کند."):
        ("Enter the tracking code exactly in the Comment / Memo field. This page automatically checks blockchain "
         "confirmation status."),
    ("\n💸 مبلغ اضافه: <b>{p0} {p1}</b>. سفارش دوباره تأیید نمیشود. ربات به کیف پولها دسترسی ندارد؛ "
     "بازگرداندن این مبلغ (در صورت لزوم) باید توسط دریافتکننده و خارج از ربات انجام شود."):
        ("\n💸 Excess amount: <b>{p0} {p1}</b>. The order will not be confirmed again. The bot has no access to "
         "wallets; any refund must be sent by the recipient outside the bot."),
    "<b>💰 مجموع دریافتی به تفکیک ارز:</b>":
        "<b>💰 Total received by asset:</b>",
    "{p0} از {p1}":
        "{p0} of {p1}",
    "{p0} روزه (حذف خودکار پس از انقضا)":
        "{p0} days (auto-removed on expiry)",
    "بازگشت به فروشگاه":
        "Return to store",
    "برای استفاده از ربات باید قوانین را بپذیرید.":
        "You must accept the terms to use the bot.",
    "دائمی":
        "Lifetime",
    "در این بازه هنوز پرداخت موفقی ثبت نشده است.":
        "No confirmed payments in this period yet.",
    "زمان باقی‌مانده":
        "Time remaining",
    "ظرفیت این لینک پرداخت تکمیل شده است.":
        "This payment link has reached its maximum capacity.",
    "مبلغ دقیق":
        "Exact amount",
    "مشاهده در اکسپلورر":
        "View in explorer",
    "نامحدود":
        "Unlimited",
    "کپی شد ✓":
        "Copied ✓",
    "۳۰ روزه":
        "30 days",
    "۷ روزه":
        "7 days",
    "• نرخ تبدیل: <b>{p0}%</b>":
        "• Conversion rate: <b>{p0}%</b>",
    "• پرداخت‌های موفق: <b>{p0}</b>":
        "• Confirmed payments: <b>{p0}</b>",
    "• کل سفارش‌ها: <b>{p0}</b>":
        "• Total orders: <b>{p0}</b>",
    "‹ تاریخچهٔ پرداختها":
        "‹ Payment history",
    "⌛ <b>پایان اشتراک VIP</b>\n\nمدت اشتراک شما در <b>{p0}</b> به پایان رسید. در هر زمان می‌توانید با تمدید، دوباره وارد شوید.":
        "⌛ <b>VIP subscription ended</b>\n\nYour access to <b>{p0}</b> has expired. You can renew and rejoin anytime.",
    "⏳ <b>یادآوری اشتراک VIP</b>\n\nاشتراک شما در <b>{p0}</b> حدود <b>{p1} روز</b> دیگر منقضی می‌شود.":
        "⏳ <b>VIP renewal reminder</b>\n\nYour access to <b>{p0}</b> expires in about <b>{p1} day(s)</b>.",
    "⏳ تعداد درخواستها زیاد است؛ کمی بعد تلاش کنید.":
        "⏳ Too many requests; please try again shortly.",
    "⏳ تغییر نام هر ۱۴ روز یک بار ممکن است. تاریخ آزادسازی: {p0}":
        "⏳ Name can be changed once every 14 days. Available on: {p0}",
    "⏸ لینک غیرفعال شد.":
        "⏸ Link disabled.",
    "♾ حذف سقف ظرفیت":
        "♾ Remove capacity limit",
    "♾ دائمی":
        "♾ Lifetime",
    "♾ سقف ظرفیت حذف شد.":
        "♾ Capacity limit removed.",
    ("⚙️ <b>تنظیمات پیشرفتهٔ لینک</b>\n\n<b>آدرس بازگشت پس از پرداخت:</b> {p0}\n"
     "<b>ظرفیت فروش (تعداد مجاز):</b> {p1}\n\n"
     "<blockquote>با تنظیم آدرس بازگشت (HTTPS)، مشتری پس از تأیید پرداخت در صفحهٔ وب یا مینی‌اپ می‌تواند "
     "مستقیم به سایت شما برگردد. با تنظیم ظرفیت، پس از تکمیل فروش دیگر سفارش جدیدی ثبت نمی‌شود.</blockquote>"):
        ("⚙️ <b>Advanced link settings</b>\n\n<b>Return URL:</b> {p0}\n"
         "<b>Max uses (capacity):</b> {p1}\n\n"
         "<blockquote>With an HTTPS Return URL, buyers can jump straight back to your site after confirmation. "
         "With a capacity limit, new orders stop once sold out.</blockquote>"),
    "⚙️ تنظیمات پیشرفتهٔ لینک":
        "⚙️ Advanced link settings",
    "⚙️ ظرفیت و بازگشت":
        "⚙️ Capacity & Return",
    "⚠️ آیا از حذف اتصال کانال VIP این لینک مطمئن هستید؟":
        "⚠️ Are you sure you want to disconnect the VIP channel from this link?",
    "⚠️ آیا از حذف وب‌هوک این لینک مطمئن هستید؟":
        "⚠️ Are you sure you want to remove the webhook from this link?",
    "⚠️ آیا از لغو دائمی این کلید API مطمئن هستید؟ سایت‌هایی که از این کلید استفاده می‌کنند قطع می‌شوند.":
        "⚠️ Are you sure you want to permanently revoke this API key? Integrations using it will stop working.",
    "⚠️ هنوز در کانال عضو نشده‌اید؛ لطفاً ابتدا عضو شوید و دوباره بزنید.":
        "⚠️ You have not joined the channel yet; please join first and try again.",
    "⛔️ فقط مدیر یا مالک کانال/گروه می‌تواند آن را به لینک پرداخت متصل کند.":
        "⛔️ Only an administrator or owner of the channel or group can attach it to a payment link.",
    "✅ آدرس بازگشت ذخیره شد: <code>{p0}</code>":
        "✅ Return URL saved: <code>{p0}</code>",
    "✅ سقف ظرفیت لینک روی <b>{p0}</b> پرداخت تنظیم شد.":
        "✅ Link capacity set to <b>{p0}</b> payments.",
    "✅ عضویت شما تأیید شد.":
        "✅ Membership verified.",
    "✅ قوانین پذیرفته شد.":
        "✅ Terms accepted.",
    "✅ لینک فعال شد.":
        "✅ Link enabled.",
    "✅ مدت اشتراک VIP به‌روزرسانی شد.":
        "✅ VIP duration updated.",
    "✅ پرداخت شما روی بلاکچین تأیید شد!":
        "✅ Your payment is confirmed on-chain!",
    "❌ آدرس نامعتبر است: {p0}\nآدرس باید با <code>https://</code> شروع شود.":
        "❌ Invalid URL: {p0}\nURL must start with <code>https://</code>.",
    "❌ ربات دسترسی ساخت لینک دعوت (Invite Users) را در این کانال/گروه ندارد.":
        "❌ The bot does not have the Invite Users permission in this channel or group.",
    "❌ یک عدد صحیح بین ۱ تا ۱٬۰۰۰٬۰۰۰ بفرستید یا /cancel.":
        "❌ Send a whole number between 1 and 1,000,000, or /cancel.",
    "⭐ به عنوان کیف پول پیش‌فرض تنظیم شد.":
        "⭐ Set as default wallet.",
    "🎟 <b>دسترسی VIP آماده است ({p1} روزه):</b> لینک دعوت یک‌بارمصرف شما برای <b>{p0}</b> ساخته شد.":
        "🎟 <b>VIP access ready ({p1} days):</b> Your one-time invite link for <b>{p0}</b> is ready.",
    ("🎟 <b>کانال یا گروه VIP (دعوت خودکار پس از پرداخت)</b>\n\n<b>کانال متصل:</b> {p0}\n<b>مدت اشتراک:</b> {p1}\n\n"
     "<blockquote>اگر کانال یا گروه خصوصی خود را به این لینک متصل کنید، ربات پس از تأیید پرداخت روی بلاکچین "
     "به‌طور خودکار یک <b>لینک دعوت یک‌بارمصرف</b> برای پرداخت‌کننده می‌سازد و در رسیدش می‌فرستد.</blockquote>"):
        ("🎟 <b>VIP channel or group (auto-invite after payment)</b>\n\n<b>Connected chat:</b> {p0}\n<b>Duration:</b> {p1}\n\n"
         "<blockquote>Attach your private channel or group and the bot will automatically generate a <b>one-time invite "
         "link</b> on payment confirmation.</blockquote>"),
    "🎟 مدیریت VIP و مدت اشتراک":
        "🎟 Manage VIP & duration",
    "🎫 تنظیم سقف ظرفیت":
        "🎫 Set capacity limit",
    "🎫 حداکثر تعداد پرداخت موفق مجاز برای این لینک را بفرستید (مثلاً <code>50</code>) یا /cancel.":
        "🎫 Send the maximum number of confirmed payments allowed for this link (e.g. <code>50</code>) or /cancel.",
    "💎 صفحهٔ پرداخت (مینی‌اپ)":
        "💎 Payment Page (Mini App)",
    "💎 پیش‌نمایش صفحهٔ پرداخت (مینی‌اپ)":
        "💎 Preview Checkout (Mini App)",
    "📊 <b>آمار فروش ({p0} روز گذشته)</b>":
        "📊 <b>Sales Analytics (last {p0} days)</b>",
    "📊 آمار فروش":
        "📊 Analytics",
    "🔄 تمدید اشتراک":
        "🔄 Renew subscription",
    "🔄 تمدید و ورود مجدد":
        "🔄 Renew & rejoin",
    "🔄 وضعیت: {p0}":
        "🔄 Status: {p0}",
    "🔗 آدرس HTTPS بازگشت پس از پرداخت را بفرستید (مثلاً <code>https://shop.example.com/thanks</code>) یا /cancel.":
        "🔗 Send the HTTPS return URL after payment (e.g. <code>https://shop.example.com/thanks</code>) or /cancel.",
    "🔗 تنظیم آدرس بازگشت":
        "🔗 Set return URL",
    "🗑 آدرس بازگشت حذف شد.":
        "🗑 Return URL removed.",
    "🗑 بله، لغو شود":
        "🗑 Yes, revoke",
    "🗑 حذف آدرس بازگشت":
        "🗑 Remove return URL",
    "🗑 لینک حذف شد.":
        "🗑 Link deleted.",
    "🗓 ۳۰ روز":
        "🗓 30 days",
    "🗓 ۹۰ روز":
        "🗓 90 days",
    "این پرداخت دیگر قابل لغو نیست.":
        "This payment can no longer be cancelled.",
    "تراکنش این سفارش در حال بررسی روی بلاکچین است و قابل لغو نیست.":
        "A transaction for this order is being verified on-chain and cannot be cancelled.",
    "دقیقاً همین مبلغ USDT (شبکهٔ TON) را ارسال کنید و کد <code>{p0}</code> را در Comment بگذارید.":
        "Send this exact USDT amount (TON network) and put <code>{p0}</code> in the Comment field.",
    ("کد <code>{p0}</code> را در فیلد Comment قرار دهید (در «پرداخت دستی» خودکار پر می‌شود). "
     "پس از ارسال، «بررسی وضعیت» را بزنید."):
        ("Put <code>{p0}</code> in the Comment field (auto-filled in Manual Pay). "
         "After sending, tap Check Status."),
    "کیف پول شما تأییدشده است؛ بدون Comment هم می‌توانید واریز کنید. پس از ارسال، «بررسی وضعیت» را بزنید.":
        "Your wallet is verified; you may also pay without a Comment. After sending, tap Check Status.",
    ("⚠️ <b>لغو پرداخت</b>\n\nآیا از لغو سفارش <code>{p0}</code> مطمئن هستید؟\n"
     "<blockquote>اگر قبلاً وجهی واریز کرده‌اید، این سفارش را لغو نکنید و منتظر تأیید بمانید.</blockquote>"):
        ("⚠️ <b>Cancel payment</b>\n\nCancel order <code>{p0}</code>?\n"
         "<blockquote>If you already sent funds, do not cancel — wait for on-chain confirmation.</blockquote>"),
    "✖️ <b>پرداخت لغو شد</b>\n\nسفارش <code>{p0}</code> با موفقیت لغو شد.":
        "✖️ <b>Payment cancelled</b>\n\nOrder <code>{p0}</code> has been cancelled.",
    "✖️ بله، لغو شود":
        "✖️ Yes, cancel",
    "✖️ لغو پرداخت":
        "✖️ Cancel payment",
    "✖️ پرداخت لغو شد.":
        "✖️ Payment cancelled.",
    "🌐 صفحهٔ پرداخت":
        "🌐 Payment Page",
    "💎 صفحهٔ پرداخت":
        "💎 Payment Page",
    ("💎 <b>آمادهٔ پرداخت</b>\n\n<b>مبلغ:</b> <code>{p0}</code> {p1}\n<b>آدرس مقصد:</b>\n<code>{p2}</code>\n"
     "<b>کد پیگیری (Comment):</b> <code>{p3}</code>\n<b>مهلت پرداخت:</b> {p4}\n\n<blockquote>{p5}</blockquote>"):
        ("💎 <b>Ready to pay</b>\n\n<b>Amount:</b> <code>{p0}</code> {p1}\n<b>Destination:</b>\n<code>{p2}</code>\n"
         "<b>Tracking code (Comment):</b> <code>{p3}</code>\n<b>Expires:</b> {p4}\n\n<blockquote>{p5}</blockquote>"),
    ("📋 <b>پرداخت دستی</b>\n\n<b>آدرس:</b>\n<code>{p0}</code>\n<b>مبلغ دقیق:</b> <code>{p1}</code> {p4}\n"
     "<b>کد پیگیری (Comment):</b> <code>{p2}</code>\n\n<b>لینک انتقال:</b>\n<code>{p3}</code>\n\n"
     "<blockquote>روی هر مقدار بزنید تا کپی شود.</blockquote>"):
        ("📋 <b>Manual payment</b>\n\n<b>Address:</b>\n<code>{p0}</code>\n<b>Exact amount:</b> <code>{p1}</code> {p4}\n"
         "<b>Tracking code (Comment):</b> <code>{p2}</code>\n\n<b>Transfer link:</b>\n<code>{p3}</code>\n\n"
         "<blockquote>Tap any value to copy it.</blockquote>"),
    "📋 پرداخت دستی":
        "📋 Manual Pay",
    "🔑 <b>کلیدهای API فروشگاه</b>":
        "🔑 <b>Merchant API Keys</b>",
    "🙈 مخفی":
        "🙈 Hide",
    "👁 نمایش":
        "👁 Show",
    "🗑 لغو":
        "🗑 Revoke",
    "<blockquote>هدر احراز هویت: <code>Authorization: Bearer &lt;key&gt;</code></blockquote>":
        "<blockquote>Auth header: <code>Authorization: Bearer &lt;key&gt;</code></blockquote>",
    "نرخ لحظه‌ای ارزها":
        "Live crypto prices",
    "📈 نرخ لحظه‌ای ارزها":
        "📈 Live Crypto Prices",
    "📈 <b>نرخ لحظه‌ای ارزهای دیجیتال</b>":
        "📈 <b>Live Crypto Market Prices</b>",
    "⏳ دریافت قیمت لحظه‌ای ممکن نشد؛ کمی بعد دوباره تلاش کنید.":
        "⏳ Could not fetch live prices right now; please try again shortly.",
    "💎 <b>ارزهای پشتیبانی‌شده در درگاه</b>":
        "💎 <b>Supported Gateway Assets</b>",
    "🌐 <b>ارزهای اصلی بازار</b>":
        "🌐 <b>Major Cryptocurrencies</b>",
    "🔄 بروزرسانی":
        "🔄 Refresh",
    ("🔑 <b>نام کلید API جدید (اختیاری)</b>\n\n"
     "یک نام دلخواه برای این کلید بفرستید (مثلاً <code>فروشگاه اصلی</code>) یا دکمهٔ «رد کردن» را بزنید."):
        ("🔑 <b>New API Key Name (Optional)</b>\n\n"
         "Send a custom name for this key (e.g. <code>Main Store</code>) or tap Skip."),
    "⏭ رد کردن":
        "⏭ Skip",
    ("✍️ <b>نام شما در ربات</b>\n\nنامی را بفرستید که طرف مقابل در رسیدها ببیند (۱ تا ۳۲ نویسه). "
     "نام مستعار هم مجاز است.\n<blockquote>نام هر کاربر یکتاست و هر ۳ روز یک بار قابل تغییر است.</blockquote>"):
        ("✍️ <b>Your name in the bot</b>\n\nSend the name the other party will see on receipts "
         "(1–32 characters). A nickname is fine.\n"
         "<blockquote>Each name is unique and can be changed once every 3 days.</blockquote>"),
    "⏳ نام را هر ۳ روز فقط یک بار میتوانید تغییر دهید.\nتغییر بعدی از {p0} ممکن است.":
        "⏳ You can change your name once every 3 days.\nNext change available from {p0}.",
    "⏳ تغییر نام هر ۳ روز یک بار ممکن است. تاریخ آزادسازی: {p0}":
        "⏳ Name changes are allowed once every 3 days. Available again: {p0}",
    "\n<b>حریم خصوصی در رسیدها:</b> {p0}":
        "\n<b>Privacy in receipts:</b> {p0}",
    "🔒 فقط نام مستعار (هویت تلگرام مخفی)":
        "🔒 Alias only (Telegram identity hidden)",
    "🔓 نام مستعار + نام کاربری":
        "🔓 Alias + @username",
    "🔒 حریم خصوصی: فقط نام مستعار":
        "🔒 Privacy: Alias Only",
    "🔓 نمایش نام کاربری: فعال":
        "🔓 Show @username: ON",
    "🔒 هویت تلگرام مخفی شد؛ طرف مقابل فقط نام مستعار شما را می‌بیند.":
        "🔒 Telegram identity hidden; counterparties see only your alias.",
    "🔓 نام کاربری شما کنار نام مستعار در رسیدها نمایش داده می‌شود.":
        "🔓 Your @username will appear next to your alias on receipts.",
    "⚙️ پیشرفته":
        "⚙️ Advanced",
    "🔗 بازگشت و ظرفیت":
        "🔗 Return & Capacity",
    ("⚙️ <b>تنظیمات پیشرفتهٔ لینک</b>\n\n"
     "<blockquote>مخصوص برنامه‌نویسان، طراحان سایت و صاحبان فروشگاه‌های اینترنتی — "
     "کاربران عادی نیازی به تغییر این بخش ندارند.</blockquote>\n\n"
     "<b>🌐 وب‌هوک سایت:</b> {p0}\n<b>🔗 آدرس بازگشت:</b> {p1}\n<b>🎫 ظرفیت فروش:</b> {p2}"):
        ("⚙️ <b>Advanced Link Settings</b>\n\n"
         "<blockquote>For developers, web designers, and online store owners — "
         "regular users do not need to change anything here.</blockquote>\n\n"
         "<b>🌐 Website Webhook:</b> {p0}\n<b>🔗 Return URL:</b> {p1}\n<b>🎫 Sales Capacity:</b> {p2}"),
    "\n<b>🌍 صفحهٔ وب (خارج از تلگرام):</b>\n<code>{p0}</code>":
        "\n<b>🌍 Web Checkout Page:</b>\n<code>{p0}</code>",
    ("🎟 <b>یک پیام از کانال یا گروه خصوصی خود را به این چت فوروارد کنید</b>\n"
     "یا <code>@channel</code>، لینک پست کانال خصوصی یا <code>-100…</code> را بفرستید.\n\n"
     "<blockquote>ربات باید با دسترسی ساخت لینک دعوت در آن کانال/گروه ادمین باشد.</blockquote>"):
        ("🎟 <b>Forward any message from your private channel or group here</b>\n"
         "or send <code>@channel</code>, a private post link, or <code>-100…</code>.\n\n"
         "<blockquote>The bot must be an admin with Invite Users permission in that chat.</blockquote>"),
    ("ℹ️ تلگرام شناسهٔ کانال خصوصی را از روی لینک دعوت برنمی‌گرداند.\n\n"
     "برای اتصال فوری کافی است <b>یک پیام از آن کانال یا گروه خصوصی را به همین چت فوروارد کنید</b> "
     "(یا لینک یکی از پست‌هایش یا شناسهٔ عددی <code>-100…</code> را بفرستید)."):
        ("ℹ️ Telegram cannot resolve a private chat ID from an invite link.\n\n"
         "To connect instantly, <b>forward any message from that private channel or group to this chat</b> "
         "(or send a post link or numeric ID <code>-100…</code>)."),
    ("❌ شناسهٔ کانال/گروه نامعتبر است. یک پیام از کانال/گروه فوروارد کنید، "
     "یا <code>@mychannel</code> یا <code>-1001234567890</code> بفرستید."):
        ("❌ Invalid channel or group identifier. Forward a message from it, "
         "or send <code>@mychannel</code> or <code>-1001234567890</code>."),
    ("🧹 <b>پاکسازی سریع تاریخچه</b>\n\n"
     "بازهٔ مورد نظر را با یک لمس انتخاب کنید (فقط از تاریخچهٔ شما پاک می‌شود؛ "
     "رسید طرف مقابل و ثبت روی بلاکچین دست‌نخورده می‌ماند).\n\n"
     "<blockquote>همچنین می‌توانید بازهٔ دلخواه به میلادی بفرستید، مثلاً: <code>2026-01-01 2026-03-31</code></blockquote>"):
        ("🧹 <b>Quick History Cleanup</b>\n\n"
         "Pick a range in one tap (hides from your history only; "
         "the other party's receipt and on-chain record stay intact).\n\n"
         "<blockquote>You can also type a custom UTC date range, e.g. <code>2026-01-01 2026-03-31</code></blockquote>"),
    "امروز":
        "Today",
    "قدیمی‌تر از ۳۰ روز":
        "Older than 30 days",
    "همهٔ تاریخچه":
        "All history",
    "‹ پاکسازی تاریخچه":
        "‹ History cleanup",
    # ---- Phase 2: Promo codes, Donate pages, Receipt cards, Inline Mode ----
    "<b>شناسه:</b> <code>{p0}</code>":
        "<b>Handle:</b> <code>{p0}</code>",
    "<b>صفحهٔ وب:</b> <code>{p0}</code>":
        "<b>Web page:</b> <code>{p0}</code>",
    "<b>لینک ربات:</b> <code>{p0}</code>":
        "<b>Bot link:</b> <code>{p0}</code>",
    "<b>معرفی:</b> {p0}":
        "<b>Bio:</b> {p0}",
    "ادامه و حمایت مستقیم":
        "Continue & Support Directly",
    "ارز پرداختی":
        "Payment Asset",
    "ارسال فاکتور فوری برای {p0}":
        "Send instant invoice for {p0}",
    "حمایت از {p0}":
        "Support {p0}",
    "حمایت داخل تلگرام":
        "Support in Telegram",
    "دانلود رسید (PNG)":
        "Download Receipt (PNG)",
    "دریافت حمایت مستقیم با TON / USDT":
        "Direct tips & support in TON / USDT",
    "صفحهٔ دونیت مورد نظر یافت نشد.":
        "Donate page not found.",
    "ظرفیت استفاده از این کد تخفیف تکمیل شده است.":
        "This promo code has reached its usage limit.",
    "مبلغ حمایت (دلار USD)":
        "Support Amount (USD)",
    "مبلغ حمایت خود را انتخاب کنید (۰٪ کارمزد ربات، واریز مستقیم به کیف پول گیرنده):":
        "Choose your support amount (0% bot fee, sent directly to the creator's wallet):",
    "مبلغ دلاری باید مثبت باشد.":
        "USD amount must be positive.",
    "مبلغ دلخواه ({p0})":
        "Custom amount ({p0})",
    "مبلغ پس از اعمال تخفیف خارج از محدودهٔ مجاز است.":
        "Discounted amount is outside the allowed range.",
    "مبلغ:":
        "Amount:",
    "مهلت این کد تخفیف به پایان رسیده است.":
        "This promo code has expired.",
    "نام یا پیام کوتاه شما (اختیاری)":
        "Your name or short note (optional)",
    "پرداخت به صفحهٔ خودتان مجاز نیست.":
        "You cannot pay your own page.",
    "پرداخت مستقیم و امن روی بلاکچین (۰٪ کارمزد ربات)":
        "Direct non-custodial on-chain payment (0% bot fee)",
    "پرداخت مستقیم و بدون واسطه روی بلاکچین":
        "Direct peer-to-peer on-chain support",
    "کد تخفیف دارید؟":
        "Have a promo code?",
    "کد تخفیف نامعتبر یا غیرفعال است.":
        "Invalid or inactive promo code.",
    "کیف پول انتخاب‌شده با شبکهٔ این ارز همخوانی ندارد.":
        "Selected wallet does not match this asset's network.",
    "کیف پول تأییدشده برای دریافت این ارز یافت نشد.":
        "No verified wallet found for this asset.",
    "گیرنده هنوز کیف پول تأییدشده ندارد.":
        "Recipient does not have a verified wallet yet.",
    "گیرنده:":
        "Recipient:",
    "✅ تصویر رسید ارسال شد.":
        "✅ Receipt card sent.",
    "✏️ تغییر شناسه":
        "✏️ Change Handle",
    "✏️ مبلغ دلخواه ({p0})":
        "✏️ Custom Amount ({p0})",
    "✨ فعال‌سازی صفحهٔ دونیت":
        "✨ Enable Donate Page",
    "❌ این شناسه قبلاً ثبت شده است؛ شناسهٔ دیگری انتخاب کنید.":
        "❌ This handle is already taken; please choose another one.",
    ("❌ شناسه باید ۳ تا ۳۲ کاراکتر انگلیسی کوچک، عدد، خط تیره یا زیرخط باشد "
     "(مثلاً <code>sara_art</code>)."):
        ("❌ Handle must be 3–32 lowercase letters, digits, hyphens, or underscores "
         "(e.g. <code>sara_art</code>)."),
    "❌ صفحهٔ دونیت مورد نظر یافت نشد.":
        "❌ Donate page not found.",
    "❌ کیف پول گیرنده یافت نشد.":
        "❌ Recipient wallet not found.",
    "❌ گیرنده هنوز کیف پول تأییدشده ندارد.":
        "❌ Recipient has no verified wallet yet.",
    "❌ گیرنده یافت نشد.":
        "❌ Recipient not found.",
    "🎁 <b>حمایت از {p0}</b>":
        "🎁 <b>Support {p0}</b>",
    ("🎁 <b>شناسهٔ صفحهٔ دونیت خود را بفرستید</b>\n"
     "بین ۳ تا ۳۲ کاراکتر انگلیسی کوچک، عدد، خط تیره یا زیرخط "
     "(مثلاً <code>sara_art</code>) — یا /cancel."):
        ("🎁 <b>Send your donate page handle</b>\n"
         "3–32 lowercase letters, digits, hyphens, or underscores "
         "(e.g. <code>sara_art</code>) — or /cancel."),
    ("🎁 <b>صفحهٔ حمایت و دونیت</b>\n\n"
     "با ساخت یک شناسهٔ اختصاصی، لینک دونیت ربات و صفحهٔ وب شیشه‌ای دریافت کنید تا "
     "کاربران بدون نیاز به ساخت لینک جداگانه از شما حمایت کنند."):
        ("🎁 <b>Public Donate Page</b>\n\n"
         "Pick a personal handle to get a Telegram bot donate link and glassy web page "
         "so supporters can tip you directly."),
    ("🎁 <b>صفحهٔ حمایت و دونیت</b>\n\n"
     "برای فعال‌سازی صفحهٔ دونیت، ابتدا یک کیف پول تأییدشده اضافه کنید."):
        ("🎁 <b>Public Donate Page</b>\n\n"
         "Add and verify a wallet first to enable your donate page."),
    "🎁 <b>صفحهٔ دونیت شما فعال است</b>":
        "🎁 <b>Your Donate Page is Active</b>",
    "🎁 حمایت / دونیت":
        "🎁 Support / Donate",
    "🎁 صفحهٔ دونیت من":
        "🎁 My Donate Page",
    "🎁 صفحهٔ دونیت من ({p0})":
        "🎁 My Donate Page ({p0})",
    "💎 ابتدا کیف پول خود را در ربات ثبت کنید":
        "💎 Register a wallet in the bot first",
    "💳 پرداخت":
        "💳 Pay",
    "💳 پرداخت {p0}":
        "💳 Pay {p0}",
    "💵 حمایت با USDT (TON)":
        "💵 Support with USDT (TON)",
    "📝 <b>توضیح کوتاه صفحهٔ دونیت را بفرستید</b> (حداکثر ۲۰۰ کاراکتر) یا /cancel.":
        "📝 <b>Send a short bio for your donate page</b> (max 200 chars) or /cancel.",
    "📝 ویرایش معرفی":
        "📝 Edit Bio",
    "📤 اشتراک‌گذاری لینک دونیت":
        "📤 Share Donate Link",
    "🖼 تصویر رسید":
        "🖼 Receipt Card",
    "🖼 رسید پرداخت {p0}":
        "🖼 Payment Receipt {p0}",
    "🗑 صفحهٔ دونیت غیرفعال شد.":
        "🗑 Donate page disabled.",
    "🗑 غیرفعال‌سازی":
        "🗑 Disable",
    "🧾 <b>درخواست پرداخت</b>\n\n<b>گیرنده:</b> {p0}\n<b>مبلغ:</b> <code>{p1}</code>":
        "🧾 <b>Payment Request</b>\n\n<b>Recipient:</b> {p0}\n<b>Amount:</b> <code>{p1}</code>",
    "📝 <b>بابت:</b> {p0}":
        "📝 <b>For:</b> {p0}",
    "💰 <b>مبلغ:</b> <code>{p0}</code>":
        "💰 <b>Amount:</b> <code>{p0}</code>",
    "👤 <b>گیرنده:</b> <b>{p0}</b> · ✅":
        "👤 <b>Recipient:</b> <b>{p0}</b> · ✅",
    "🌐 <b>شبکه:</b> {p0} · <b>کارمزد ربات:</b> ۰٪":
        "🌐 <b>Network:</b> {p0} · <b>Bot fee:</b> 0%",
    "🔒 پرداخت مستقیم و غیرحضانتی روی بلاکچین":
        "🔒 Direct non-custodial on-chain payment",
    "🚀 مینی‌اپ TonGram":
        "🚀 TonGram Mini App",
    "🚀 باز کردن مینی‌اپ TonGram":
        "🚀 Open TonGram Mini App",
    ("💎 <b>Ton Gram Payment</b>\n"
     "<blockquote>برای مدیریت کیف پول‌ها، ساخت لینک پرداخت، مشاهدهٔ آمار و تبدیل ارز وارد مینی‌اپ شوید.</blockquote>"):
        ("💎 <b>Ton Gram Payment</b>\n"
         "<blockquote>Open the Mini App to manage wallets, create payment links, view analytics, and swap assets.</blockquote>"),
    "💎 صفحهٔ پرداخت مستقیم":
        "💎 Direct Payment Page",
    "🎁 حمایت {p0}":
        "🎁 Donate {p0}",
    "🎁 دونیت {p0}":
        "🎁 Donate {p0}",
    "دریافت حمایت مستقیم برای {p0}":
        "Direct on-chain tip for {p0}",
    "🎁 <b>حمایت از {p0}</b>\n\n<b>مبلغ:</b> <code>{p1}</code>":
        "🎁 <b>Support {p0}</b>\n\n<b>Amount:</b> <code>{p1}</code>",
    "🎁 ادامهٔ حمایت {p0}":
        "🎁 Continue Donation {p0}",
    "💎 مدیریت در Mini App":
        "💎 Manage in Mini App",
    "🔑 کلیدهای API":
        "🔑 API Keys",
    ("🔑 <b>کلید API جدید ساخته شد</b> ({p0})\n\n"
     "<code>{p1}</code>\n\n"
     "⚠️ این کلید فقط همین یک‌بار در چت نمایش داده می‌شود؛ آن را کپی کنید و در جای امن نگه دارید."):
        ("🔑 <b>New API Key Created</b> ({p0})\n\n"
         "<code>{p1}</code>\n\n"
         "⚠️ This key is shown only once in chat; copy and store it safely."),
}
