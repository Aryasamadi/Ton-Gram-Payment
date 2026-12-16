# TRON (v1.3.1): TRX and USDT TRC-20

Both currencies are **enabled by default** (`ENABLED_ASSETS=TON,USDT_TON,TRX,USDT_TRON`).

## TronGrid API key (strongly recommended)
1. Open https://www.trongrid.io and sign up / log in.
2. Dashboard → **API Keys** → create a key, copy it.
3. Put it in `.env` on the server: `TRONGRID_API_KEY=<key>`, then `./scripts/update.sh` (or restart).
The key is sent only in the `TRON-PRO-API-KEY` header and is redacted from logs. Without a key TronGrid
rate-limits hard; TRON payments then confirm slowly (nothing is credited wrongly, only later).

## Guarantees (same as TON)
* **Irreversible evidence only**: a payment is read only from `/walletsolidity/*` (solidified blocks; a block is
  solidified when more than 2/3 of the Super Representatives built on it, about one minute). A transfer that is
  listed but not yet solidified stops the scanner; it is read again later and never skipped.
* **Genuine USDT only**: counted only from a `Transfer` event emitted by the official Tether contract
  `TR7NHqjeKQxGTCi8q8ZY4pL8otSzgjLj6t` with receipt `SUCCESS`. The call input is never trusted; a token
  with the same name from another contract is ignored.
* **Attribution by identity, never by amount or time**:
  * TRX: the tracking code in the transaction memo, or a sender that is the payer's verified TRON wallet with
    exactly one open order to this address. A tracking code from an unverified wallet → manual review.
  * USDT TRC-20 has no memo: a USDT order can only be created by a payer with a verified TRON wallet, only one
    open USDT order per payer and address is allowed, and the transfer must be signed by that wallet
    (`owner_address` = sender; a `transferFrom` by an approved spender is never attributed).
* Underpaid / overpaid / duplicate / anonymous are handled exactly like TON; receipts go to both sides.
* The bot never holds money or keys and charges no fee; the TRON network fee (TRX / Energy) is paid by the sender.

## TRON wallet verification (decided: USDT self-transfer)
The user sends a unique amount **0.100001–0.109999 USDT (TRC-20)** from the wallet to itself. Proof = a
solidified, successful Transfer event of the official contract FROM the wallet, signed by the wallet, of exactly
that amount, after the challenge. Only the key holder can sign it. The USDT comes back; only the fee is spent.
Needs a little USDT and some TRX (or Energy) for the fee.

## Not supported / known limits
* No in-chat widget and no deep link for TRON (none is documented); the payer copies address, amount and memo.
* Many TRON wallets do not show a memo field: TRX payments without a memo are attributed only through a
  verified wallet; otherwise they are recorded as anonymous for review.
* Exchange (custodial) TRON addresses cannot be verified (shared hot wallets).

## Mainnet checks still required (not done by the sandbox tests, which are SIMULATED)
1. Verify a TRON wallet with a real USDT self-transfer (Tronlink/Trust): status becomes verified, txid shown.
2. Confirm that a self-transfer of USDT is accepted by the network and wallets (TRX self-transfer is believed
   to be rejected by TRON; that is why USDT is used).
3. TRX payment with memo from a verified wallet → confirmed, receipts to both sides, Tronscan link works.
4. TRX payment with memo from an unverified wallet → manual review.
5. USDT payment from the verified wallet (exact, less, again) → confirmed / underpaid / duplicate.
6. Fake "USDT" token sent to the receiving address → ignored.
7. Check timing: confirmation appears about 1 minute after sending (solidification).
8. Check behaviour without `TRONGRID_API_KEY` (slower, no wrong credit) and with the key.
