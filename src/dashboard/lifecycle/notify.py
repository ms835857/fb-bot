"""Notify the systemd user manager when it supervises this process."""

import logging
import os
import socket
import time


class Notifier:
    def __init__(self):
        address = os.environ.get("NOTIFY_SOCKET", "")
        self.address = "\0" + address[1:] if address.startswith("@") else address
        self.interval = 0
        self.next_ping = 0
        try:
            pid = int(os.environ.get("WATCHDOG_PID") or os.getpid())
            if pid == os.getpid():
                self.interval = max(0, int(os.environ.get("WATCHDOG_USEC", "0"))) / 2_000_000
        except ValueError:
            pass

    def send(self, message):
        if self.address:
            try:
                with socket.socket(socket.AF_UNIX, socket.SOCK_DGRAM) as sock:
                    sock.settimeout(1)
                    sock.sendto(message.encode(), self.address)
            except OSError:
                logging.getLogger(__name__).warning("Could not notify the systemd manager.")

    def tick(self):
        now = time.monotonic()
        if self.interval and now >= self.next_ping:
            self.next_ping = now + self.interval
            self.send("WATCHDOG=1")
