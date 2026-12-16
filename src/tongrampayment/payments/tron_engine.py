"""TRON payments (v1.3.1): scanning recipient accounts and attributing transfers. Same guarantees as TON.

* Only solidified (irreversible) transactions are read as evidence; a transaction that is not solidified yet
  stops the cursor so it is read again later (fail closed).
* USDT counts only when the Transfer event is emitted by the official Tether contract (see tron.transfers).
* Attribution is by IDENTITY, never by amount or time: a tracking code in the TRX memo, or a sender that is a
  wallet whose control a bot user proved (and who signed the transaction), with exactly one matching order.
  A tracking code from an unverified wallet goes to manual review, exactly like TON.
* A transfer for an order that is already paid becomes a "duplicate" record and is never credited twice.
"""
from __future__ import annotations

import logging
from typing import TYPE_CHECKING

from ..assets import USDT_TRON_CONTRACT_HEX
from ..payments.codes import TRACKING_RE
from ..payments.states import PAID
from ..store.models import Cursor, Intent
from ..ton.comment import normalize_comment
from ..ton.providers.base import ProviderError
from ..tron.transfers import TronTransfer, fetch_transfers, merge_for
from .verifier import Expected, evaluate_tron

if TYPE_CHECKING:  # pragma: no cover
    from .engine import PaymentEngine

log = logging.getLogger(__name__)
PROVIDER = "trongrid"
# Orders that already have a matched on-chain transfer: a further transfer from the same payer is a duplicate.
SETTLED = frozenset({s.value for s in PAID} | {"underpaid"})


class TronPayments:
    def __init__(self, engine: "PaymentEngine") -> None:
        self.e = engine

    async def scan(self, account: str, max_pages: int = 5) -> int:
        e = self.e
        tron = e.tron
        if tron is None:
            return 0
        now = e.clock()
        cur = await e.store.get_cursor(account)
        if cur is None:
            cur = Cursor(account, 0, None, min_utime=int(now - e.s.intent_ttl_seconds - 3600))
        since_ms = cur.last_lt if cur.last_lt > 0 else cur.min_utime * 1000
        cands: list[tuple[str, int]] = []
        complete = True
        try:
            if "TRX" in e.s.enabled_assets:
                items, ok = await tron.list_trx_in(account, since_ms, max_pages)
                cands += items
                complete = complete and ok
            if "USDT_TRON" in e.s.enabled_assets:
                items, ok = await tron.list_usdt(account, since_ms, "to", max_pages)
                cands += items
                complete = complete and ok
            _head, head_ts = await tron.solid_head()
        except ProviderError as exc:
            await e.store.log_reconciliation(None, PROVIDER, "tron_scan", "provider_failed",
                                             {"account": account, "error": str(exc)})
            await e.store.save_cursor(cur)
            return 0
        processed = 0
        last_ms = since_ms
        stopped = False
        for txid, ts in sorted(set(cands), key=lambda x: (x[1], x[0])):
            if await e.store.get_tx(txid):
                last_ms = max(last_ms, ts * 1000)
                continue
            try:
                transfers, status = await fetch_transfers(tron, txid, USDT_TRON_CONTRACT_HEX)
            except ProviderError as exc:
                await e.store.log_reconciliation(None, PROVIDER, "tron_scan", "evidence_unreadable",
                                                 {"tx": txid, "error": str(exc)})
                stopped = True
                break
            if transfers is None:
                stopped = True  # not solidified yet: never move the cursor past it
                break
            t = merge_for(transfers, account)
            if t is None:
                await e.store.log_reconciliation(None, PROVIDER, "tron_scan", f"ignored_{status}",
                                                 {"tx": txid, "account": account})
            else:
                await self.process(t, account, now)
            processed += 1
            last_ms = max(last_ms, ts * 1000)
        cur.last_lt = int(last_ms)
        if complete and not stopped:
            # Coverage is claimed only up to the solidified head the same service reported, minus a margin.
            covered = min(now - 5, head_ts - e.s.tron_lag_margin_seconds)
            cur.scanned_until = max(cur.scanned_until, covered)
        await e.store.save_cursor(cur)
        return processed

    async def process(self, t: TronTransfer, account: str, now: float) -> str:
        e = self.e
        if not t.success:
            await e.store.log_reconciliation(None, PROVIDER, "tron_scan", "failed_transfer_ignored",
                                             {"tx": t.txid, "account": account})
            return "done"
        if t.sender is not None and t.sender == account and t.owner == account:
            # v1.4.3: a transfer this address signed to itself (TRON wallet ownership proof, any self-send): never a
            # third-party deposit, so no anonymous alert or record.
            await e.store.log_reconciliation(None, PROVIDER, "tron_scan", "self_transfer", {"tx": t.txid, "account": account})
            return "done"
        tx = t.chain_tx(PROVIDER)
        comment = normalize_comment(t.memo)
        tracking = bool(comment and TRACKING_RE.match(comment))
        it = await e.store.get_intent_by_comment(comment) if tracking and comment else None
        # The sender counts as a known wallet only if it also signed the transaction (owner_address). A TRC-20
        # transferFrom by an approved spender has a different signer and is never attributed by identity.
        signed_by_sender = t.sender is not None and t.owner == t.sender
        owners = await e.store.verified_wallet_owners(t.sender) if signed_by_sender and t.sender else []
        by_wallet = False
        if it is None and not tracking:
            it = await self._identity_match(owners, account, t.asset)
            by_wallet = it is not None
        recipient_user = await e.store.recipient_user_for_account(account)
        if it is None:
            reason = "anonymous: " + ("unknown tracking code" if tracking else
                                      "no tracking code and no single order from a verified wallet")
            await e.store.record_unsolicited(tx, recipient_user, reason, e.s.admin_ids, alert=tracking, now=now)
            return "done"
        if it.recipient_address_raw != account:
            await e.store.record_unsolicited(
                tx, recipient_user, f"anonymous: tracking code {it.tracking_code} belongs to another recipient",
                e.s.admin_ids, alert=True, now=now)
            return "done"
        verdict = evaluate_tron(t, Expected(account, it.amount_nano, None if by_wallet else it.comment,
                                            asset=it.asset))
        wallet_verified = it.payer_user_id is not None and it.payer_user_id in owners
        await e.store.apply_verdict(it.id, tx, verdict, attested=False,
                                    allow_comment_only=e.s.allow_comment_only_confirmation, actor="scanner",
                                    admin_ids=e.s.admin_ids, now=now, wallet_verified=wallet_verified)
        return "done"

    async def _identity_match(self, owners: list[int], account: str, asset: str) -> Intent | None:
        """The payer's single open order to this account in this asset; if none is open, the single order that
        already has a matched transfer (paid or underpaid), so a repeated transfer is recorded as a duplicate
        instead of being credited. Ambiguous: None (stays anonymous for review)."""
        e = self.e
        open_: list[Intent] = []
        for owner in owners:
            open_ += [x for x in await e.store.open_intents_for(owner, account) if x.asset == asset]
        if len(open_) == 1:
            return open_[0]
        if open_:
            return None
        paid: list[Intent] = []
        for owner in owners:  # v1.4.0: an exact indexed query (it read the payer's last 300 orders and filtered)
            paid += await e.store.settled_orders_to(owner, account, asset, SETTLED, limit=2)
            if len(paid) > 1:
                return None
        return paid[0] if len(paid) == 1 else None
