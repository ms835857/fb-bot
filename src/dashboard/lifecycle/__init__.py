"""Gate background claims and drain any work already admitted."""

import threading


class Lifecycle:
    def __init__(self, notifier):
        self.condition = threading.Condition()
        self.state = "starting"
        self.active = False
        self.notifier = notifier

    def _set(self, state):
        self.state = state
        self.condition.notify_all()

    def snapshot(self):
        with self.condition:
            return {"state": self.state, "job_active": self.active}

    def control(self, action):
        with self.condition:
            if action == "drain":
                self._set("draining" if self.active else "stopped")
            elif action == "pause" and self.state in ("running", "paused"):
                self._set("paused")
            elif action == "resume" and self.state in ("starting", "paused", "running"):
                self._set("running")
            else:
                raise ValueError("This scheduler action is unavailable in its current state.")
            return self.snapshot()

    def take(self, claim):
        with self.condition:
            self.condition.wait_for(lambda: self.state in ("running", "draining", "stopped"))
            if self.state != "running":
                return None
            job = claim()
            self.active = job is not None
            return job

    def finish(self):
        with self.condition:
            self.active = False
            if self.state == "draining":
                self._set("stopped")

    def wait(self):
        with self.condition:
            self.condition.wait_for(lambda: self.state != "running", timeout=10)
