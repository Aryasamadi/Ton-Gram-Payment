"""v1.2.0: interface languages (fa/en/ru/ar), language picker at /start, /lang, English commands."""
import json
import re
import unittest

from tests.test_bot_flows import Base
from tongrampayment.app import COMMANDS
from tongrampayment.bot import texts as T
from tongrampayment.i18n import CATALOGS, LANGS, set_lang, tr, tr_in
from tongrampayment.i18n import ar, en, ru
from tongrampayment.services.notifier import Notifier
from tongrampayment.store.models import Notification
from tests.fakes import settings

_PH = re.compile(r"\{p\d+[^{}]*\}")
_TAG = re.compile(r"</?[a-z]+[^>]*>")


class CatalogTests(unittest.TestCase):
    def test_all_catalogs_have_the_same_keys(self):
        self.assertEqual(set(en.T), set(ru.T))
        self.assertEqual(set(en.T), set(ar.T))

    def test_placeholders_and_html_tags_are_preserved(self):
        for cat in (en.T, ru.T, ar.T):
            for src, dst in cat.items():
                self.assertEqual(sorted(_PH.findall(src)), sorted(_PH.findall(dst)), src[:40])
                self.assertEqual(sorted(_TAG.findall(src)), sorted(_TAG.findall(dst)), src[:40])

    def test_commands_stay_english_in_every_language(self):
        for cat in (en.T, ru.T, ar.T):
            for src, dst in cat.items():
                self.assertEqual(re.findall(r"/[a-z]+", src), re.findall(r"/[a-z]+", dst), src[:40])
        for name, _ in COMMANDS:
            self.assertRegex(name, r"^[a-z]+$")
        self.assertIn("lang", [c for c, _ in COMMANDS])

    def test_translations_do_not_contain_persian(self):
        for cat in (en.T, ru.T):
            for dst in cat.values():
                self.assertNotRegex(dst, r"[\u0600-\u06FF]", dst[:40])

    def test_tr_falls_back_to_persian_and_fills_placeholders(self):
        set_lang("en")
        try:
            self.assertEqual(tr("متن بدون ترجمه {p0}", p0=5), "متن بدون ترجمه 5")
            self.assertEqual(tr("✅ نام شما ثبت شد: <b>{p0}</b>", p0="A"), "✅ Your name is saved: <b>A</b>")
        finally:
            set_lang(None)
        self.assertEqual(tr_in("ru", "✅ نام شما ثبت شد: <b>{p0}</b>", p0="A"), "✅ Ваше имя сохранено: <b>A</b>")
        self.assertEqual(set(CATALOGS), set(LANGS) - {"fa"})

    def test_help_fits_telegram_limit_in_every_language(self):
        from html.parser import HTMLParser

        class _Checker(HTMLParser):
            def __init__(self) -> None:
                super().__init__()
                self.stack: list[str] = []
                self.expandable = 0

            def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
                if tag == "blockquote" and any(k == "expandable" for k, _ in attrs):
                    self.expandable += 1
                self.stack.append(tag)

            def handle_endtag(self, tag: str) -> None:
                if not self.stack or self.stack[-1] != tag:
                    raise AssertionError(f"Mismatched </{tag}> with stack {self.stack}")
                self.stack.pop()

        for lang in LANGS:
            set_lang(lang)
            try:
                body = T.HELP()
            finally:
                set_lang(None)
            self.assertLess(len(body.encode("utf-16-le")) // 2, 4096, lang)
            self.assertIn("/lang", body)
            self.assertIn("TON", body)
            self.assertIn("TRX", body)
            chk = _Checker()
            chk.feed(body)
            self.assertEqual(chk.stack, [], lang)
            self.assertEqual(chk.expandable, 6, lang)


class LanguageFlowTests(Base):
    async def test_first_start_asks_language_then_welcome_in_that_language(self):
        await self.text(60, "/start")
        self.assertIn("Choose your language", self.api.last_text())
        mk = json.dumps(self.api.sent[-1][2])
        for code in LANGS:
            self.assertIn(f"lg:set:{code}", mk)
        await self.cb(60, "lg:set:en")
        u = await self.store.get_user(60)
        self.assertEqual(u.language, "en")
        texts = " ".join(x[1] for x in self.api.sent[-3:]) + " ".join(x[2] for x in self.api.edited[-3:])
        self.assertIn("Welcome to Ton Gram Payment", texts)
        self.assertIn("income, asset and direct crypto payment", texts)
        self.assertNotIn("Your name in the bot", texts)  # v1.3.2: the name is asked at payment time only

    async def test_nothing_works_before_language_is_chosen(self):
        await self.text(61, "/wallets")
        self.assertIn("Choose your language", self.api.last_text())

    async def test_lang_command_switches_whole_interface(self):
        await self.onboard(62, "Ali")
        await self.text(62, "/lang")
        self.assertIn("lg:chg:ru", json.dumps(self.api.sent[-1][2]))
        await self.cb(62, "lg:chg:ru")
        self.assertEqual((await self.store.get_user(62)).language, "ru")
        await self.text(62, "/wallets")
        self.assertIn("Мои кошельки", self.api.last_text())
        await self.text(62, "/help")
        self.assertIn("Справка Ton Gram Payment", self.api.last_text())
        await self.cb(62, "lg:chg:ar")
        await self.text(62, "/payments")
        self.assertIn("سجل المدفوعات", self.api.last_text())

    async def test_home_menu_has_no_language_button(self):
        """v1.3.2: /lang is the only way to change the language; the home menu stays four buttons."""
        await self.onboard(63, "Sara", lang="en")
        await self.text(63, "/start")
        mk = json.dumps(self.api.sent[-1][2], ensure_ascii=False)
        self.assertNotIn("lg:", mk)
        self.assertIn("My wallets", mk)

    async def test_invalid_language_code_is_ignored(self):
        await self.text(64, "/start")
        await self.cb(64, "lg:set:xx")
        self.assertIsNone((await self.store.get_user(64)).language)

    async def test_each_side_reads_receipt_in_own_language(self):
        _, link = await self.make_receiver()  # receiver 2: Persian
        await self.store.set_language(1, "en")  # payer 1: English
        await self.text(1, f"/start {link.code}")
        await self.cb(1, f"pay:go:{link.id}")
        intents = [i for i in self.store.intents.values() if i.payer_user_id == 1]
        it = intents[-1]
        it.status = "confirmed"
        notifier = Notifier(self.api, self.store, self.s, clock=self.clock)
        n0 = len(self.api.sent)
        await notifier.deliver(Notification(1, it.id, 1, "payer_receipt"))
        await notifier.deliver(Notification(2, it.id, 2, "recipient_receipt"))
        payer_msg, recv_msg = self.api.sent[n0][1], self.api.sent[n0 + 1][1]
        self.assertIn("Payment confirmed", payer_msg)
        self.assertIn("پرداخت تأیید شد", recv_msg)

    async def test_link_opened_before_language_resumes_after_slash_command(self):
        _, link = await self.make_receiver()
        await self.text(65, f"/start {link.code}")
        await self.text(65, "/help")  # a command in between must not lose the remembered link
        await self.cb(65, "lg:set:ar")
        await self.cb(65, "t:ok")
        await self.text(65, "Omar")
        self.assertIn("pay:go:", json.dumps(self.api.sent[-1][2]))


# v1.3.2: Persian and Arabic sentences never start with a Latin word (it breaks right-to-left layout).
_SENTENCE_START = re.compile(r"(?:^|\n|[.!؟?]\s+|•\s*|<blockquote>)\s*((?:<[^>]+>|[^\w\s<{/@])*\s*)([A-Za-z][A-Za-z0-9_.\-]*)")
_RTL = re.compile(r"[\u0600-\u06FF]")


def latin_sentence_starts(text: str) -> list[str]:
    if not _RTL.search(text):
        return []
    return [text[m.start(2):m.start(2) + 40] for m in _SENTENCE_START.finditer(text)
            if _RTL.search(text[m.start(2):m.start(2) + 60])]


class RtlSentenceTests(unittest.TestCase):
    def _sources(self):
        import ast
        import pathlib
        root = pathlib.Path(__file__).resolve().parents[1] / "src" / "tongrampayment"
        for path in [*root.glob("bot/*.py"), *root.glob("services/*.py"), *root.glob("payments/*.py"), root / "app.py"]:
            tree = ast.parse(path.read_text(encoding="utf-8"))
            for node in ast.walk(tree):
                if isinstance(node, ast.Constant) and isinstance(node.value, str):
                    yield path.name, node.value
                elif isinstance(node, ast.JoinedStr):
                    yield path.name, "".join(v.value if isinstance(v, ast.Constant) else "{x}" for v in node.values)

    def test_persian_sources_and_admin_panel(self):
        bad = [(name, hit) for name, text in self._sources() for hit in latin_sentence_starts(text)
               if not text.startswith(("\U0001f310 <b>", "🌐 <b>"))]  # the 4-language picker is exempt
        self.assertEqual(bad, [])

    def test_arabic_translations(self):
        bad = [hit for value in ar.T.values() for hit in latin_sentence_starts(value)]
        self.assertEqual(bad, [])


class PaymentLinkNamingTests(unittest.TestCase):
    """v1.4.0: the feature is called "payment link" everywhere; "receive link" wording must never come back."""

    _BAD = re.compile(r"لینک(?:\u200c?\s?های)?\s?دریافت(?!\u200c?کننده)|receiv\w* link|receiver's link|"
                      r"ссылк\w* получател|ссылк\w* (?:для )?получени|رابط (?:ال)?استلام|روابط (?:ال)?استلام|رابط المستلم",
                      re.IGNORECASE)

    def test_no_receive_link_wording_in_any_language(self):
        import ast
        import pathlib
        root = pathlib.Path(__file__).resolve().parents[1] / "src" / "tongrampayment"
        found = []
        for path in root.rglob("*.py"):
            for node in ast.walk(ast.parse(path.read_text(encoding="utf-8"))):
                if isinstance(node, ast.Constant) and isinstance(node.value, str) and self._BAD.search(node.value):
                    found.append((path.name, node.value[:60]))
        self.assertEqual(found, [])


class AdminLanguageTests(Base):
    """v1.4.0: the admin panel follows the admin's chosen language, like the user side."""

    async def test_admin_panel_in_each_language(self):
        expect = {"en": ("Admin panel", "Users", "Payments"), "ru": ("Панель администратора", "Пользователи", "Платежи"),
                  "ar": ("لوحة الإدارة", "المستخدمون", "الدفعات"), "fa": ("پنل مدیریت", "کاربران", "پرداخت")}
        for lang, (title, users, pays) in expect.items():
            await self.store.set_language(999, lang)
            await self.text(999, "/admin")
            body, mk = self.api.last_text(), json.dumps(self.api.sent[-1][2], ensure_ascii=False)
            self.assertIn(title, body, lang)
            self.assertIn(users, mk, lang)
            self.assertIn(pays, mk, lang)
            for data in ("ad:p:0", "ad:p:1", "ad:sys", "ad:u", "ad:pr", "ad:tk:0", "ad:au"):
                await self.cb(999, data)
                if lang in ("en", "ru"):
                    shown = self.api.last_text() + json.dumps(self.api.sent[-1][2], ensure_ascii=False)
                    self.assertNotRegex(shown, r"[\u0600-\u06FF]", f"{lang} {data}")

    async def test_new_ticket_alert_reaches_each_admin_in_their_language(self):
        self.admin.s = settings(bot_username="TonGramPaymentTestBot", admin_ids=frozenset({999, 998}))
        await self.store.upsert_user(998, "admin2", "Admin2", None)
        await self.store.set_language(998, "ru")
        await self.store.set_language(999, "en")
        await self.onboard(90, "Asker")
        await self.text(90, "/man")
        await self.text(90, "please check my payment status")
        to = {c: t for c, t, _ in self.api.sent if c in (998, 999)}
        self.assertIn("New user message", to[999])
        self.assertIn("Новое сообщение пользователя", to[998])

