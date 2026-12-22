"""The part of a Linux desktop that shows notifications: prints each one it is given and clicks it after a while."""
import asyncio
import json

from dbus_fast.aio import MessageBus
from dbus_fast.service import ServiceInterface, dbus_method, dbus_signal


class Notifications(ServiceInterface):
    last = 0

    def __init__(self):
        super().__init__("org.freedesktop.Notifications")

    @dbus_method()
    def GetCapabilities(self) -> "as":
        return ["body", "actions"]

    @dbus_method()
    def GetServerInformation(self) -> "ssss":
        return ["check", "diablo", "1", "1.2"]

    @dbus_method()
    def CloseNotification(self, id: "u"):
        self.NotificationClosed(id, 3)

    @dbus_method()
    def Notify(self, app: "s", replaces: "u", icon: "s", summary: "s", body: "s", actions: "as", hints: "a{sv}", expire: "i") -> "u":
        self.last += 1
        print(json.dumps({"id": self.last, "title": summary, "actions": actions}), flush=True)
        asyncio.get_running_loop().call_later(4, self.ActionInvoked, self.last, "default")
        return self.last

    @dbus_signal()
    def ActionInvoked(self, id, action) -> "us":
        return [id, action]

    @dbus_signal()
    def NotificationClosed(self, id, reason) -> "uu":
        return [id, reason]


async def main():
    bus = await MessageBus().connect()
    bus.export("/org/freedesktop/Notifications", Notifications())
    await bus.request_name("org.freedesktop.Notifications")
    print(json.dumps({"ready": True}), flush=True)
    await bus.wait_for_disconnect()


asyncio.run(main())
