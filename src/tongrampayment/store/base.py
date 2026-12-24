"""Store interface. PostgreSQL (``pg.PgStore``) is the production implementation; ``memory.MemoryStore``
mirrors its uniqueness/atomicity guarantees for fast unit tests. The same test-suite runs against both
(tests/test_engine.py uses TEST_DATABASE_URL in CI)."""
from __future__ import annotations

from abc import ABC, abstractmethod
from typing import Any

from ..ton.models import ChainTx
from ..payments.verifier import Verdict
from .models import (ApplyResult, Challenge, Cursor, Intent, Job, MerchantApiKey, Notification, PaymentEvent,
                     PaymentLink, PromoCode, ProviderRow, SentReport, StoredTx, Ticket, User, VipMembership, Wallet,
                     WebhookDelivery)


class DuplicateError(Exception):
    """A uniqueness constraint was violated."""


class CapacityError(Exception):
    """A payment link has reached its max_uses capacity."""


class Store(ABC):
    # ---- updates / idempotency ------------------------------------------------
    @abstractmethod
    async def begin_update(self, update_id: int, kind: str, user_id: int | None) -> int:
        """Register an incoming Telegram update. 0 if it was already processed successfully, otherwise the attempt
        number (1 for the first delivery), counted durably so retries survive restarts and multiple processes."""

    @abstractmethod
    async def finish_update(self, update_id: int, ok: bool, error: str | None = None) -> None: ...

    # ---- users ----------------------------------------------------------------
    @abstractmethod
    async def upsert_user(self, telegram_id: int, username: str | None, first_name: str | None,
                          last_name: str | None) -> User: ...

    @abstractmethod
    async def get_user(self, telegram_id: int) -> User | None: ...

    @abstractmethod
    async def register_user(self, telegram_id: int, display_name: str) -> User: ...

    @abstractmethod
    async def set_user_status(self, telegram_id: int, status: str) -> None: ...

    @abstractmethod
    async def set_bot_blocked(self, telegram_id: int, blocked: bool) -> None: ...

    @abstractmethod
    async def set_user_state(self, telegram_id: int, state: str | None, data: dict[str, Any] | None = None,
                             ttl: float = 900) -> None: ...

    @abstractmethod
    async def get_user_state(self, telegram_id: int) -> tuple[str | None, dict[str, Any]]: ...

    # ---- wallets ----------------------------------------------------------------
    @abstractmethod
    async def add_wallet(self, user_id: int, address_raw: str, address_friendly: str, *, label: str | None,
                         status: str, method: str, public_key_hex: str | None = None) -> Wallet: ...

    @abstractmethod
    async def list_wallets(self, user_id: int, include_removed: bool = False) -> list[Wallet]: ...

    @abstractmethod
    async def get_wallet(self, wallet_id: int) -> Wallet | None: ...

    @abstractmethod
    async def set_default_wallet(self, user_id: int, wallet_id: int) -> bool: ...

    @abstractmethod
    async def remove_wallet(self, user_id: int, wallet_id: int) -> bool: ...

    @abstractmethod
    async def add_wallet_observation(self, user_id: int, address_raw: str, source: str, intent_id: str,
                                     tx_hash: str | None) -> None: ...

    @abstractmethod
    async def list_wallet_observations(self, user_id: int) -> list[dict[str, Any]]: ...

    # ---- sign challenges --------------------------------------------------------
    @abstractmethod
    async def create_challenge(self, ch: Challenge) -> Challenge: ...

    @abstractmethod
    async def get_challenge(self, challenge_id: str) -> Challenge | None: ...

    @abstractmethod
    async def set_challenge_message(self, challenge_id: str, chat_id: int, message_id: int) -> None: ...

    @abstractmethod
    async def consume_challenge_verify_wallet(self, challenge_id: str, user_id: int, now: float,
                                              address_raw: str, address_friendly: str,
                                              public_key_hex: str | None, method: str = "sign_data") -> Wallet | None:
        """Atomically mark an unused, unexpired challenge used and store the verified wallet.
        Returns None if the challenge was already used/expired/belongs to someone else."""

    @abstractmethod
    async def create_micropay_challenge(self, ch: Challenge, now: float) -> tuple[Challenge, str]:
        """Create a micro-payment challenge for ``ch.address_raw`` unless one is already open.
        At most one open (unused, unexpired) micro-payment challenge may exist per address, across all users,
        so nobody can pile up challenges for someone else's address. Returns (challenge, status) where status
        is "created", "existing" (the same user's open challenge is returned) or "busy" (another user's)."""

    @abstractmethod
    async def fail_challenge(self, challenge_id: str, result: str) -> None: ...

    # ---- payment links ---------------------------------------------------------
    @abstractmethod
    async def create_link(self, link: PaymentLink) -> PaymentLink: ...

    @abstractmethod
    async def get_link_by_code(self, code: str) -> PaymentLink | None: ...

    @abstractmethod
    async def get_link(self, link_id: int) -> PaymentLink | None: ...

    @abstractmethod
    async def list_links(self, owner_user_id: int) -> list[PaymentLink]: ...

    @abstractmethod
    async def set_link_status(self, link_id: int, owner_user_id: int | None, status: str) -> bool: ...

    # ---- intents ---------------------------------------------------------------
    @abstractmethod
    async def create_intent(self, intent: Intent, actor: str) -> Intent: ...

    @abstractmethod
    async def get_intent(self, intent_id: str) -> Intent | None: ...

    @abstractmethod
    async def get_intent_by_tracking(self, tracking_code: str) -> Intent | None: ...

    @abstractmethod
    async def get_intent_by_comment(self, comment: str) -> Intent | None: ...

    @abstractmethod
    async def find_open_intent(self, payer_user_id: int, link_id: int) -> Intent | None: ...

    @abstractmethod
    async def count_open_intents(self, payer_user_id: int) -> int: ...

    @abstractmethod
    async def reserve_attempt(self, intent_id: str, expected_valid_until: int | None, new_valid_until: int,
                              now: float) -> Intent | None:
        """CAS: set a new tx_valid_until if the current value equals ``expected_valid_until``;
        moves CREATED -> AWAITING_PAYMENT. Returns the updated intent or None on conflict."""

    @abstractmethod
    async def set_widget_message(self, intent_id: str, chat_id: int, message_id: int) -> None: ...

    @abstractmethod
    async def transition(self, intent_id: str, to_status: str, reason: str | None, actor: str,
                         *, expected: set[str] | None = None, notify: list[tuple[str, int, str]] | None = None
                         ) -> Intent | None:
        """Validated status change (state machine). ``notify`` items are (kind, user_id, ...)."""

    @abstractmethod
    async def list_events(self, intent_id: str) -> list[PaymentEvent]: ...

    @abstractmethod
    async def list_expirable(self, now: float, limit: int = 100) -> list[Intent]: ...

    @abstractmethod
    async def list_scan_accounts(self) -> list[tuple[str, bool]]:
        """Distinct recipient accounts to monitor: (account_raw, has_open_intents)."""

    @abstractmethod
    async def list_user_payments(self, user_id: int, limit: int = 10) -> list[Intent]: ...

    @abstractmethod
    async def open_intents_to_account(self, recipient_address_raw: str, asset: str, limit: int = 3) -> list[Intent]:
        """Open top-level orders (any payer) to this recipient address in this asset, newest first. ``limit`` 3 is
        enough to tell "exactly one" from "ambiguous"."""

    @abstractmethod
    async def page_user_payments(self, user_id: int, offset: int, limit: int) -> tuple[list[Intent], int]:
        """One page of the user's payments (payer or recipient), newest first, and the total (capped at 1000)."""

    @abstractmethod
    async def settled_orders_to(self, payer_user_id: int, recipient_address_raw: str, asset: str,
                                statuses: frozenset[str], limit: int = 2) -> list[Intent]:
        """Top-level orders of this payer to this address in this asset that already have a matched transfer and
        one of ``statuses``. ``limit`` 2 is enough to tell "exactly one" from "ambiguous"."""

    @abstractmethod
    async def purge_operational(self, keep_days: int) -> None:
        """Delete old operational rows (update dedup, events, expired states, finished jobs). Never financial data."""

    # ---- support tickets (/man, v1.3.2)
    @abstractmethod
    async def open_ticket(self, user_id: int, body: str) -> Ticket | None:
        """Create the user's open ticket; None when the user already has one open (one at a time)."""

    @abstractmethod
    async def get_ticket(self, ticket_id: int) -> Ticket | None: ...

    @abstractmethod
    async def list_user_tickets(self, user_id: int, limit: int = 5) -> list[Ticket]: ...

    @abstractmethod
    async def list_tickets(self, status: str, offset: int, limit: int) -> list[Ticket]: ...

    @abstractmethod
    async def answer_ticket(self, ticket_id: int, admin_id: int, answer: str) -> Ticket | None:
        """Answer an open ticket exactly once; None when it is not open (already answered or closed)."""

    @abstractmethod
    async def close_ticket(self, ticket_id: int) -> bool: ...

    @abstractmethod
    async def search_user_payments(self, user_id: int, query: str, limit: int = 60) -> list[Intent]:
        """The user's own payments (as payer or recipient) matching a tracking code, a counterpart's display
        name or @username, or a counterpart's numeric Telegram ID. Never returns other people's payments."""

    @abstractmethod
    async def accept_terms(self, telegram_id: int, now: float) -> None: ...

    @abstractmethod
    async def set_language(self, telegram_id: int, language: str) -> None: ...

    @abstractmethod
    async def set_show_username(self, telegram_id: int, show: bool) -> None: ...

    @abstractmethod
    async def get_jetton_wallet(self, master_raw: str, owner_raw: str) -> str | None: ...

    @abstractmethod
    async def save_jetton_wallet(self, master_raw: str, owner_raw: str, wallet_raw: str) -> None: ...

    @abstractmethod
    async def count_link_paid(self, link_id: int) -> int:
        """Number of successful (confirmed/overpaid) payments made through a link."""

    @abstractmethod
    async def count_links_paid(self, link_ids: list[int]) -> dict[int, int]:
        """Batched count of successful (confirmed/overpaid) payments per link_id (avoids N+1 queries)."""

    @abstractmethod
    async def verified_wallet_owners(self, address_raw: str) -> list[int]:
        """Telegram IDs of users who verified control of ``address_raw`` (normally zero or one)."""

    @abstractmethod
    async def open_intents_for(self, payer_user_id: int, recipient_address_raw: str) -> list[Intent]:
        """Open (unpaid, unexpired-status) intents of a payer towards one recipient address."""

    # ---- sent reports ----------------------------------------------------------
    @abstractmethod
    async def record_sent_report(self, intent_id: str, user_id: int, msg_hash: str, wallet_raw: str,
                                 query_id: str | None, now: float) -> tuple[SentReport, bool]: ...

    @abstractmethod
    async def get_sent_report(self, report_id: int) -> SentReport | None: ...

    @abstractmethod
    async def list_sent_reports(self, intent_id: str) -> list[SentReport]: ...

    @abstractmethod
    async def set_report_status(self, report_id: int, status: str, detail: str | None) -> None: ...

    # ---- chain evidence --------------------------------------------------------
    @abstractmethod
    async def get_tx(self, tx_hash: str, account_raw: str | None = None) -> StoredTx | None: ...

    @abstractmethod
    async def apply_verdict(self, intent_id: str, tx: ChainTx | None, verdict: Verdict, *, attested: bool,
                            allow_comment_only: bool, actor: str, admin_ids: frozenset[int],
                            report_id: int | None = None, ext_msg_hash: str | None = None,
                            now: float, wallet_verified: bool = False, bind_review_tx: bool = False) -> ApplyResult:
        """Atomically record evidence and apply the decision (see payments.decisions.decide).

        ``wallet_verified``: the sender is a wallet the payer verified in the bot (identity 'wallet_verified')."""

    @abstractmethod
    async def record_unsolicited(self, tx: ChainTx, recipient_user_id: int | None, reason: str,
                                 admin_ids: frozenset[int], alert: bool, now: float, *,
                                 sender_user_id: int | None = None,
                                 sender_name: str | None = None,
                                 recipient_name: str | None = None) -> ApplyResult | None:
        """Record an incoming transfer that matches no order (status ``anonymous``: "no order"; idempotent).

        v2.0.0: ``sender_user_id`` is the bot user who verified control of the sending wallet. The record then
        names that user as the payer (identity ``wallet_verified``) so the recipient is told who sent it; it is
        still not a payment of any order or link."""

    @abstractmethod
    async def get_cursor(self, account_raw: str) -> Cursor | None: ...

    @abstractmethod
    async def save_cursor(self, cursor: Cursor) -> None: ...

    @abstractmethod
    async def recipient_user_for_account(self, account_raw: str) -> int | None: ...

    # ---- jobs --------------------------------------------------------------------
    @abstractmethod
    async def enqueue_job(self, kind: str, ref: str, run_at: float, created_at: float | None = None) -> Job: ...

    @abstractmethod
    async def has_open_job(self, kind: str, ref_prefix: str) -> bool:
        """True if a queued or running job of ``kind`` has a ref starting with ``ref_prefix``."""

    @abstractmethod
    async def claim_jobs(self, now: float, limit: int, lease: float) -> list[Job]: ...

    @abstractmethod
    async def finish_job(self, job_id: int, done: bool, error: str | None, next_run_at: float | None,
                         dead: bool = False) -> None: ...

    # ---- notifications -------------------------------------------------------
    @abstractmethod
    async def add_notifications(self, intent_id: str, items: list[tuple[str, int]]) -> None: ...

    @abstractmethod
    async def set_pending_link(self, telegram_id: int, code: str | None) -> None:
        """Remember (or forget, with None) the payment link this user opened."""

    @abstractmethod
    async def get_pending_link(self, telegram_id: int, max_age: float) -> str | None:
        """The remembered payment link code if it is younger than ``max_age`` seconds."""

    @abstractmethod
    async def user_report_rows(self, user_id: int, since: float, until: float, limit: int = 20000) -> list[Intent]:
        """v1.7.0 report: the user's top-level payments (received or sent) created in [since, until), oldest first."""

    @abstractmethod
    async def set_link_amount(self, link_id: int, amount: int | None, usd_cents: int | None) -> None:
        """v1.8.0: new fixed amount (smallest units) or USD price for future orders of this link (one of them)."""

    @abstractmethod
    async def name_taken(self, display_name: str, except_user: int) -> bool:
        """v1.8.0: another user already has this display name (case and surrounding spaces ignored)."""

    @abstractmethod
    async def hide_payments(self, user_id: int, intent_ids: list[str]) -> int:
        """v1.7.0: hide these payments (only ones this user is part of) from the user's own history. Returns count."""

    @abstractmethod
    async def payments_in_range(self, user_id: int, since: float, until: float, limit: int = 20000) -> list[str]:
        """Ids of the user's visible top-level payments created in [since, until) (for a range cleanup)."""

    @abstractmethod
    async def create_broadcast(self, admin_id: int, text: str) -> int: ...

    @abstractmethod
    async def get_broadcast(self, broadcast_id: int) -> dict[str, Any] | None: ...

    @abstractmethod
    async def next_broadcast_batch(self, limit: int) -> tuple[dict[str, Any], list[User]] | None:
        """The oldest queued/sending broadcast and its next users (registered, not blocked) after ``last_user``."""

    @abstractmethod
    async def advance_broadcast(self, broadcast_id: int, last_user: int, sent: int, failed: int, done: bool) -> None: ...

    @abstractmethod
    async def claim_setting(self, key: str, value: Any) -> bool:
        """Atomically set ``key`` to ``value`` unless it already has that value. True for the one caller that set it."""

    @abstractmethod
    async def user_income(self, user_id: int, since: float, until: float) -> list[Intent]:
        """v1.8.0: the user's confirmed income (confirmed/overpaid, top-level) confirmed in [since, until)."""

    @abstractmethod
    async def daily_income(self, since: float, until: float) -> list[Intent]:
        """v1.7.0 daily summary: confirmed/overpaid top-level payments confirmed in [since, until), all users."""

    @abstractmethod
    async def set_usd_rate(self, intent_id: str, rate: str) -> None:
        """Store the USD rate of the confirmation moment (only if none is stored yet)."""

    @abstractmethod
    async def told_payment_status(self, intent_id: str, user_id: int) -> str | None:
        """The last payment outcome this user was sent a message about, or None."""

    @abstractmethod
    async def claim_payment_message(self, intent_id: str, user_id: int, status: str) -> bool:
        """True if ``user_id`` has not yet been told outcome ``status`` of this payment (and records it)."""

    @abstractmethod
    async def due_notifications(self, now: float, limit: int, lease: float = 60.0) -> list[Notification]: ...

    @abstractmethod
    async def mark_notification(self, notif_id: int, status: str, error: str | None, next_at: float | None) -> None: ...

    # ---- audit / settings ------------------------------------------------------
    @abstractmethod
    async def audit(self, actor: int | None, action: str, target_type: str, target_id: str | None,
                    details: dict[str, Any] | None = None) -> None: ...

    @abstractmethod
    async def get_setting(self, key: str) -> Any: ...

    @abstractmethod
    async def set_setting(self, key: str, value: Any, actor: int | None = None) -> None: ...

    @abstractmethod
    async def log_reconciliation(self, intent_id: str | None, provider: str | None, action: str, result: str,
                                 details: dict[str, Any] | None = None) -> None: ...

    # ---- admin / operations (implemented by PgStore; MemoryStore has simple versions) ----
    async def admin_search_users(self, query: str, limit: int = 10) -> list[User]:
        raise NotImplementedError

    async def admin_list_users(self, status: str, offset: int, limit: int) -> list[User]:
        raise NotImplementedError

    async def admin_find_payments(self, field: str, value: str, limit: int = 10) -> list[Intent]:
        raise NotImplementedError

    async def admin_counts(self) -> dict[str, Any]:
        raise NotImplementedError

    async def admin_list_payments_in(self, statuses: list[str] | None, offset: int, limit: int) -> tuple[list[Intent], int]:
        """Newest first, filtered by any of ``statuses`` (None = all); returns (page, total)."""
        raise NotImplementedError

    async def admin_list_jobs(self, limit: int = 15) -> list[Job]:
        raise NotImplementedError

    async def admin_failed_notifications(self, limit: int = 15) -> list[Notification]:
        raise NotImplementedError

    async def admin_recon_logs(self, intent_id: str, limit: int = 8) -> list[dict[str, Any]]:
        raise NotImplementedError

    async def list_audit(self, limit: int = 20) -> list[dict[str, Any]]:
        raise NotImplementedError

    async def add_system_event(self, level: str, source: str, message: str) -> None:
        raise NotImplementedError

    async def list_system_events(self, limit: int = 20) -> list[dict[str, Any]]:
        raise NotImplementedError

    async def export_payments(self, since: float) -> list[dict[str, Any]]:
        raise NotImplementedError

    async def ping(self) -> float:
        raise NotImplementedError

    async def list_providers(self) -> list[ProviderRow]:
        raise NotImplementedError

    async def get_provider(self, provider_id: int) -> ProviderRow | None:
        raise NotImplementedError

    async def add_provider(self, row: ProviderRow) -> ProviderRow:
        raise NotImplementedError

    async def update_provider(self, provider_id: int, **fields: Any) -> None:
        raise NotImplementedError

    async def delete_provider(self, provider_id: int) -> None:
        raise NotImplementedError

    async def provider_health(self, provider_id: int, ok: bool, error: str | None, rate_limited: bool) -> None:
        raise NotImplementedError

    # ---- v2.1.0: merchant webhooks, API keys, and VIP channel paywall ----------
    async def set_link_webhook(self, link_id: int, owner_user_id: int, url: str | None,
                               secret_enc: bytes | None) -> bool:
        raise NotImplementedError

    async def set_link_vip(self, link_id: int, owner_user_id: int, chat_id: int | None,
                           title: str | None, duration_days: int | None = None) -> bool:
        raise NotImplementedError

    async def set_link_options(self, link_id: int, owner_user_id: int, *, return_url: str | None = None,
                               max_uses: int | None = None, update_return_url: bool = False,
                               update_max_uses: bool = False) -> bool:
        raise NotImplementedError

    async def add_vip_membership(self, intent_id: str, link_id: int, chat_id: int, user_id: int,
                                 expires_at: float) -> VipMembership | None:
        raise NotImplementedError

    async def due_vip_reminders(self, now: float, lead_seconds: float, limit: int = 50) -> list[VipMembership]:
        raise NotImplementedError

    async def mark_vip_reminded(self, membership_id: int) -> None:
        raise NotImplementedError

    async def due_vip_removals(self, now: float, limit: int = 50) -> list[VipMembership]:
        raise NotImplementedError

    async def mark_vip_removed(self, membership_id: int) -> None:
        raise NotImplementedError

    async def user_analytics(self, user_id: int, since: float) -> dict[str, Any]:
        raise NotImplementedError

    async def create_api_key(self, user_id: int, label: str, key_hash: str, key_hint: str,
                             key_enc: bytes | None = None) -> MerchantApiKey:
        raise NotImplementedError

    async def get_api_key(self, user_id: int, key_id: int) -> MerchantApiKey | None:
        raise NotImplementedError

    async def list_api_keys(self, user_id: int) -> list[MerchantApiKey]:
        raise NotImplementedError

    async def revoke_api_key(self, user_id: int, key_id: int) -> bool:
        raise NotImplementedError

    async def authenticate_api_key(self, key_hash: str) -> MerchantApiKey | None:
        raise NotImplementedError

    async def enqueue_webhook(self, intent_id: str, link_id: int, event: str, url: str,
                              payload: dict[str, Any], now: float) -> WebhookDelivery | None:
        raise NotImplementedError

    async def due_webhooks(self, now: float, limit: int, lease: float = 60.0) -> list[WebhookDelivery]:
        raise NotImplementedError

    async def mark_webhook(self, delivery_id: int, status: str, http_status: int | None,
                           error: str | None, next_at: float | None) -> None:
        raise NotImplementedError

    # ---- v2.2.0: public donate pages and merchant promo codes ------------------
    async def set_donate_profile(self, telegram_id: int, slug: str | None, bio: str | None) -> User:
        raise NotImplementedError

    async def get_user_by_donate_slug(self, slug: str) -> User | None:
        raise NotImplementedError

    async def create_promo_code(self, owner_user_id: int, code: str, discount_percent: int,
                                *, max_uses: int | None = None, expires_at: float | None = None) -> PromoCode:
        raise NotImplementedError

    async def list_promo_codes(self, owner_user_id: int) -> list[PromoCode]:
        raise NotImplementedError

    async def get_promo_code(self, owner_user_id: int, code: str) -> PromoCode | None:
        raise NotImplementedError

    async def consume_promo_code(self, owner_user_id: int, code: str, now: float) -> PromoCode | None:
        raise NotImplementedError

    async def release_promo_code(self, owner_user_id: int, code: str) -> None:
        raise NotImplementedError

    async def delete_promo_code(self, owner_user_id: int, promo_id: int) -> bool:
        raise NotImplementedError

