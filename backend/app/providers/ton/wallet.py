"""Hot wallet signer (tonutils). The mnemonic is read from an encrypted file, never from logs/env."""

import asyncio
import base64
import contextlib
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Protocol

import structlog
from redis.exceptions import LockError
from ton_core import Address, Cell, ContractState, NetworkGlobalID, WalletV4Params, WalletV5Params
from tonutils.clients.http import TonapiClient
from tonutils.contracts.wallet import TONTransferBuilder, WalletV4R2, WalletV5R1

from app.core.config import get_settings
from app.core.errors import ProviderUnavailable, ProviderUncertain
from app.core.redis import get_redis
from app.core.security import decrypt, encrypt
from app.providers.ton.chain import TonApiChain

log = structlog.get_logger()
MESSAGE_TTL = 60  # seconds a signed transfer stays valid: after that it can never land
LANDING_GRACE = 20  # extra seconds for the indexer to catch up
LANDING_POLL = 2.0
FEE_RESERVE_NANO = 50_000_000


@dataclass(frozen=True)
class SentTransfer:
    tx_hash: str  # hash of the wallet transaction that is already on chain
    boc: str = ""


class TonSigner(Protocol):
    address: str

    def account_info(self) -> dict[str, str]: ...

    async def send(
        self,
        to: str,
        amount_nano: int,
        comment: str | None = None,
        body_b64: str | None = None,
        valid_until: int | None = None,
    ) -> SentTransfer: ...


def decode_payload(payload: str) -> Cell:
    """Fragment sends the message body as base64url without padding."""
    text = payload.strip().replace("-", "+").replace("_", "/")
    return Cell.one_from_boc(text + "=" * (-len(text) % 4))


def _wallet_cls(version: str):  # type: ignore[no-untyped-def]
    return WalletV4R2 if version.lower() in ("v4r2", "v4") else WalletV5R1


def _client() -> TonapiClient:
    s = get_settings()
    net = NetworkGlobalID.TESTNET if s.ton_network == "testnet" else NetworkGlobalID.MAINNET
    return TonapiClient(net, api_key=s.tonapi_key.get_secret_value() or None)


def generate_wallet_file(path: str | None = None) -> tuple[str, list[str]]:
    """Create a brand-new wallet, store the Fernet-encrypted mnemonic and return (address, mnemonic)."""
    s = get_settings()
    wallet, _, _, mnemonic = _wallet_cls(s.hot_wallet_version).create(_client())
    target = Path(path or s.hot_wallet_mnemonic_file)
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(encrypt(" ".join(mnemonic), s.encryption_key.get_secret_value()))
    target.chmod(0o600)
    return wallet.address.to_str(is_bounceable=False), mnemonic


class TonUtilsSigner:
    def __init__(self) -> None:
        s = get_settings()
        raw = decrypt(Path(s.hot_wallet_mnemonic_file).read_text(), s.encryption_key.get_secret_value())
        self.client = _client()
        self.wallet, self._public_key, *_ = _wallet_cls(s.hot_wallet_version).from_mnemonic(self.client, raw)
        self.address = self.wallet.address.to_str(is_bounceable=False)
        self.raw_address = self.wallet.address.to_str(is_user_friendly=False)
        self.chain = TonApiChain()

    def account_info(self) -> dict[str, str]:
        """TON Connect account payload."""
        state_init = self.wallet.state_init
        assert state_init is not None  # a wallet built from a mnemonic always has one
        return {
            "address": self.raw_address,
            "chain": str(self.client.network.value),
            "publicKey": self._public_key.as_hex,
            "walletStateInit": base64.b64encode(state_init.serialize().to_boc()).decode(),
        }

    async def send(
        self,
        to: str,
        amount_nano: int,
        comment: str | None = None,
        body_b64: str | None = None,
        valid_until: int | None = None,
    ) -> SentTransfer:
        """Send one transfer and return only once it is on chain.

        Raises ProviderUnavailable when it is certain that nothing left the wallet (safe to retry) and
        ProviderUncertain when that cannot be proven.
        """
        try:
            body: Cell | str | None = decode_payload(body_b64) if body_b64 else comment
            dest = Address(to)
        except Exception as exc:  # noqa: BLE001
            raise ProviderUnavailable(f"bad transfer data: {exc}") from exc
        # API and worker processes share the wallet: two transfers signed with one seqno would cancel each other
        lock = get_redis().lock("hot_wallet:send", timeout=300, blocking_timeout=150)
        if not await lock.acquire():
            raise ProviderUnavailable("hot wallet is busy")
        try:
            return await self._send_locked(dest, amount_nano, body, bool(body_b64), valid_until)
        finally:
            with contextlib.suppress(LockError):
                await lock.release()

    async def _state(self) -> tuple[int, int, int]:
        """(balance, seqno, last transaction lt) read from the chain; raises on any provider failure."""
        info = await self.client.get_info(self.wallet.address)
        seqno = int(await self.wallet.seqno()) if info.state == ContractState.ACTIVE else 0
        return info.balance, seqno, info.last_transaction_lt or 0

    async def _send_locked(
        self, dest: Address, amount_nano: int, body: Cell | str | None, is_invoice: bool, deadline: int | None
    ) -> SentTransfer:
        await self.client.connect()
        try:
            try:
                balance, seqno, last_lt = await self._state()
                if balance < amount_nano + FEE_RESERVE_NANO:
                    raise ProviderUnavailable(f"hot wallet balance too low: {balance / 1e9:.2f}")
                valid_until = int(time.time()) + MESSAGE_TTL
                if deadline is not None:
                    valid_until = min(valid_until, deadline)
                if valid_until <= time.time() + 5:
                    raise ProviderUnavailable("invoice expired")
                builder = TONTransferBuilder(
                    destination=dest, amount=amount_nano, body=body, bounce=None if is_invoice else False
                )
                params_cls = WalletV4Params if isinstance(self.wallet, WalletV4R2) else WalletV5Params
                external = await self.wallet.build_external_message(
                    [builder], params_cls(seqno=seqno, valid_until=valid_until)
                )
            except ProviderUnavailable:
                raise
            except Exception as exc:  # noqa: BLE001 - nothing has been broadcast yet
                raise ProviderUnavailable(f"cannot prepare transfer: {exc}") from exc
            try:
                await self.client.send_message(external.as_hex)
            except Exception as exc:  # noqa: BLE001 - it may still have been accepted: the chain decides below
                log.warning("broadcast_error", error=str(exc))
            tx_hash = await self._wait_landed(dest, amount_nano, seqno, last_lt, valid_until)
            return SentTransfer(tx_hash, external.as_b64)
        finally:
            await self.client.close()

    async def _wait_landed(self, dest: Address, amount_nano: int, seqno: int, last_lt: int, valid_until: int) -> str:
        raw_dest = dest.to_str(is_user_friendly=False)
        while time.time() < valid_until + LANDING_GRACE:
            await asyncio.sleep(LANDING_POLL)
            try:
                tx_hash = await self.chain.find_outgoing(self.raw_address, raw_dest, amount_nano, last_lt)
            except Exception as exc:  # noqa: BLE001 - keep looking until the message has expired
                log.warning("landing_check_failed", error=str(exc))
                continue
            if tx_hash:
                return tx_hash
        # The message has expired and can no longer be executed. An unchanged seqno proves that it never was.
        try:
            _, current, _ = await self._state()
        except Exception as exc:  # noqa: BLE001
            raise ProviderUncertain(f"transfer sent, chain unreachable: {exc}") from exc
        if current == seqno:
            raise ProviderUnavailable("transfer expired without being executed")
        raise ProviderUncertain("wallet seqno moved but the transfer was not found on chain")
