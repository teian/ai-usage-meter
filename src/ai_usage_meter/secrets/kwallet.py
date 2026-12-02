"""KWallet secret backend.

Talks to KWallet's D-Bus compatibility interface (``org.kde.KWallet``), which
KDE Plasma 6 exposes on ``org.kde.kwalletd6`` (Plasma 5: ``kwalletd5``). Values
are written as ``Stream`` entries (raw bytes), so a UTF-8 JSON blob is stored
verbatim and is visible/manageable in KWallet Manager.

The wallet is opened lazily. If it is closed, KWallet may show its unlock or
access dialog; that is expected and the call waits for the user. The handle is
cached for the life of the process and reopened if KWallet closes it.

Only the wallet's own API is used; this module never reads another
application's wallet entries.
"""

from __future__ import annotations

import asyncio
from typing import TYPE_CHECKING

from .base import SecretError, SecretStore

if TYPE_CHECKING:  # dbus-next is optional for the bundled, stdlib-only applet.
    from dbus_next import Message
    from dbus_next.aio import MessageBus

APP_ID = "aiusagemeter"
DEFAULT_WALLET = "kdewallet"
DEFAULT_FOLDER = "AI Usage Meter"

_DBUS = "org.freedesktop.DBus"
_DBUS_PATH = "/org/freedesktop/DBus"
_KWALLET_IFACE = "org.kde.KWallet"
_VERSIONS = (6, 5)


class KWalletUnavailable(SecretError):
    """No KWallet D-Bus service is present on the session bus."""


class KWalletError(SecretError):
    """KWallet rejected a call."""


async def _dbus_call(
    bus: MessageBus,
    destination: str,
    path: str,
    interface: str,
    member: str,
    signature: str = "",
    body: list | None = None,
):
    from dbus_next import Message, MessageType

    reply = await bus.call(
        Message(
            destination=destination,
            path=path,
            interface=interface,
            member=member,
            signature=signature,
            body=body or [],
        )
    )
    if reply.message_type == MessageType.ERROR:
        raise KWalletError(f"{member}: {reply.error_name}: {reply.body}")
    return reply.body


async def _name_available(bus: MessageBus, name: str) -> bool:
    body = await _dbus_call(
        bus, _DBUS, _DBUS_PATH, _DBUS, "NameHasOwner", "s", [name]
    )
    if body and body[0]:
        return True
    body = await _dbus_call(
        bus, _DBUS, _DBUS_PATH, _DBUS, "ListActivatableNames"
    )
    return bool(body) and name in body[0]


class KWalletStore(SecretStore):
    """A folder inside a KWallet wallet used as an async key/value store."""

    def __init__(
        self,
        wallet: str = DEFAULT_WALLET,
        folder: str = DEFAULT_FOLDER,
        app_id: str = APP_ID,
    ) -> None:
        self.wallet = wallet
        self.folder = folder
        self.app_id = app_id
        self._bus: MessageBus | None = None
        self._service: str | None = None
        self._path: str | None = None
        self._handle: int | None = None
        self._lock = asyncio.Lock()

    # -- discovery ---------------------------------------------------------

    @staticmethod
    async def is_available() -> bool:
        """True when a KWallet D-Bus service is running or activatable."""
        try:
            from dbus_next.aio import MessageBus

            bus = await MessageBus().connect()
        except Exception:
            return False
        try:
            return await KWalletStore._find_service(bus) is not None
        except Exception:
            return False
        finally:
            bus.disconnect()

    @staticmethod
    async def _find_service(bus: MessageBus) -> tuple[str, str] | None:
        for version in _VERSIONS:
            service = f"org.kde.kwalletd{version}"
            if await _name_available(bus, service):
                return service, f"/modules/kwalletd{version}"
        return None

    async def _connect(self) -> None:
        if self._bus is not None:
            return
        from dbus_next.aio import MessageBus

        bus = await MessageBus().connect()
        found = await self._find_service(bus)
        if found is None:
            bus.disconnect()
            raise KWalletUnavailable(
                "KWallet is not available on the session bus "
                "(is kwalletd6 installed and running?)"
            )
        self._bus = bus
        self._service, self._path = found

    async def _call(self, member: str, signature: str = "", body: list | None = None):
        await self._connect()
        assert self._bus is not None and self._service is not None and self._path is not None
        return await _dbus_call(
            self._bus,
            self._service,
            self._path,
            _KWALLET_IFACE,
            member,
            signature,
            body,
        )

    # -- wallet handle -----------------------------------------------------

    async def _ensure_open(self) -> int:
        async with self._lock:
            if self._handle is not None:
                is_open = await self._call("isOpen", "i", [self._handle])
                if is_open and is_open[0]:
                    return self._handle
                self._handle = None

            opened = await self._call("open", "sxs", [self.wallet, 0, self.app_id])
            handle = int(opened[0])
            if handle < 0:
                raise KWalletError(
                    f"could not open wallet {self.wallet!r} (handle {handle})"
                )
            self._handle = handle

            has_folder = await self._call(
                "hasFolder", "iss", [handle, self.folder, self.app_id]
            )
            if not (has_folder and has_folder[0]):
                created = await self._call(
                    "createFolder", "iss", [handle, self.folder, self.app_id]
                )
                if not (created and created[0]):
                    raise KWalletError(f"could not create folder {self.folder!r}")
            return handle

    # -- SecretStore -------------------------------------------------------

    async def get(self, key: str) -> bytes | None:
        handle = await self._ensure_open()
        found = await self._call(
            "hasEntry", "isss", [handle, self.folder, key, self.app_id]
        )
        if not (found and found[0]):
            return None
        body = await self._call(
            "readEntry", "isss", [handle, self.folder, key, self.app_id]
        )
        if not body:
            return None
        return bytes(body[0])

    async def set(self, key: str, value: bytes) -> None:
        if not isinstance(value, (bytes, bytearray)):
            raise TypeError("KWallet values must be bytes")
        handle = await self._ensure_open()
        result = await self._call(
            "writeEntry",
            "issays",
            [handle, self.folder, key, bytes(value), self.app_id],
        )
        if not result or int(result[0]) < 0:
            raise KWalletError(f"could not write {key!r} to wallet {self.wallet!r}")

    async def delete(self, key: str) -> None:
        handle = await self._ensure_open()
        result = await self._call(
            "removeEntry", "isss", [handle, self.folder, key, self.app_id]
        )
        if result and int(result[0]) < 0:
            raise KWalletError(f"could not remove {key!r} from wallet {self.wallet!r}")

    async def keys(self) -> list[str]:
        handle = await self._ensure_open()
        body = await self._call(
            "entryList", "iss", [handle, self.folder, self.app_id]
        )
        return list(body[0]) if body else []

    async def close(self) -> None:
        if self._handle is not None and self._bus is not None:
            try:
                await self._call(
                    "close", "ibs", [self._handle, False, self.app_id]
                )
            except Exception:
                pass
            self._handle = None
        if self._bus is not None:
            self._bus.disconnect()
            self._bus = None
            self._service = None
            self._path = None
