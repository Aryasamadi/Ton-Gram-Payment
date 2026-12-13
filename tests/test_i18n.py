"""v1.2.0: interface languages (fa/en/ru/ar), language picker at /start, /lang, English commands."""
import json
import re
import unittest

from tests.test_bot_flows import Base
from tonpay.app import COMMANDS
from tonpay.bot import texts as T
from tonpay.i18n import CATALOGS, LANGS, set_lang, tr, tr_in
from tonpay.i18n import ar, en, ru
from tonpay.services.notifier import Notifier
from tonpay.store.models import Notification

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
        for lang in LANGS:
            set_lang(lang)
            try:
                body = T.HELP()
            finally:
                set_lang(None)
            self.assertLess(len(body.encode("utf-16-le")) // 2, 4096, lang)
            self.assertIn("/lang", body)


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
        self.assertIn("Welcome to CrypTon Manage", texts)
        self.assertIn("What does this bot do?", texts)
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
        self.assertIn("Руководство CrypTon Manage", self.api.last_text())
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
        self.assertIn("Payment receipt", payer_msg)
        self.assertIn("رسید پرداخت", recv_msg)

    async def test_link_opened_before_language_resumes_after_slash_command(self):
        _, link = await self.make_receiver()
        await self.text(65, f"/start {link.code}")
        await self.text(65, "/help")  # a command in between must not lose the remembered link
        await self.cb(65, "lg:set:ar")
        await self.cb(65, "t:ok")
        await self.text(65, "Omar")
        self.assertIn("pay:go:", json.dumps(self.api.sent[-1][2]))
