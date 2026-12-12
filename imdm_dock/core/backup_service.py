# Decompiled with PyLingual (https://pylingual.io)
# Internal filename: 'imdm_dock\\core\\backup_service.py'
# Bytecode version: 3.12.0rc2 (3531)
# Source timestamp: 1970-01-01 00:00:00 UTC (0)

"""Local connection fix for pymobiledevice3 10.1.0\'s shared connect Future.\n\nUpstream connect() sets an exception on its shared Future then raises it to the\ninitiator. Without a concurrent waiter, that Future\'s exception goes unobserved.\nKeep errors visible to callers without emitting a second, unhandled-Future error.\n"""
import asyncio
from pymobiledevice3.services.mobilebackup2 import Mobilebackup2Service
class ManagedMobilebackup2Service(Mobilebackup2Service):
    async def connect(self) -> None:
        if self._service is not None:
            return
        if self._connect_future is not None:
            return await asyncio.shield(self._connect_future)
        future = asyncio.get_running_loop().create_future()
        self._connect_future = future
        start_service = (
            self.lockdown.start_lockdown_developer_service
            if self._is_developer_service
            else self.lockdown.start_lockdown_service
        )
        try:
            self._service = await start_service(
                self.service_name, include_escrow_bag=self._include_escrow_bag
            )
            future.set_result(None)
        except BaseException as exc:
            self._connect_future = None
            if isinstance(exc, asyncio.CancelledError):
                future.cancel()
            else:
                future.set_exception(exc)
                future.exception()
            raise
