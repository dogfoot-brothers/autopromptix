"""Tells other systems about test runs and other events with an HTTP request.

The body is JSON. ``X-AutoPromptix-Signature`` proves that it comes from here:
``sha256=`` and the HMAC of ``<X-AutoPromptix-Timestamp>.<body>`` with the
webhook's secret.
"""

import hashlib
import hmac
import logging
import secrets
import time
import urllib.error
import urllib.request
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
from typing import Any, Callable
from urllib.parse import urlsplit

from .storage import StorageManager
from .test_runner import TestRunReport
from .values import check_known, to_json

logger = logging.getLogger(__name__)

EVENTS = (
    "run.passed",
    "run.failed",
    "prompt.improved",
    "optimization.completed",
    "comment.added",
    "alert.opened",
    "alert.resolved",
    "budget.warning",
    "budget.exceeded",
)
TIMEOUT_SECONDS = 10
RETRY_AFTER_SECONDS = (1, 4)


class _NoRedirects(urllib.request.HTTPRedirectHandler):
    """The receiver must not be able to send the request on to another address."""

    def redirect_request(self, *args):
        return None


class Webhooks:
    """Registers receivers and sends events to them in the background."""

    def __init__(self, storage: StorageManager):
        self._storage = storage
        self._opener = urllib.request.build_opener(_NoRedirects)
        # Python waits for these threads at exit, so the command line loses no event.
        self._pool = ThreadPoolExecutor(4, "autopromptix-webhooks")
        self._listeners: list[Callable[[str, str, dict[str, Any]], None]] = []

    def add_listener(self, listener: Callable[[str, str, dict[str, Any]], None]):
        """Call ``listener(event, text, data)`` in this process for every event."""
        self._listeners.append(listener)

    def remove_listener(self, listener: Callable[[str, str, dict[str, Any]], None]):
        """Stop calling a listener that was added."""
        self._listeners.remove(listener)

    def add(self, url: Any, events: Any = None) -> dict[str, Any]:
        """Register a receiver, by default for all events. The result has the secret."""
        parts = urlsplit(url) if isinstance(url, str) else None
        if parts is None or parts.scheme not in ("http", "https") or not parts.hostname:
            raise ValueError("url must be a full http:// or https:// address")
        events = list(EVENTS) if events is None else events
        if not isinstance(events, list) or not events:
            raise ValueError("events must be a list with at least one event")
        check_known(map(str, events), EVENTS, "event")
        return self._storage.add_webhook(url, events, secrets.token_hex(32))

    def send(self, event: str, text: str, data: dict[str, Any]):
        """Queue an event for everybody who wants it. Never raises."""
        try:
            for listener in tuple(self._listeners):
                listener(event, text, data)
            for hook in self._storage.get_webhooks():
                if event in hook["events"]:
                    self._pool.submit(self._deliver, hook, event, text, data)
        except Exception:
            logger.exception("The webhooks for %s could not be sent", event)

    def ping(self, hook: dict[str, Any]) -> str:
        """Send a test event now and return what happened."""
        return self._deliver(hook, "ping", "AutoPromptix can reach this webhook.", {}, retry=False)

    def _deliver(
        self, hook: dict[str, Any], event: str, text: str, data: dict[str, Any], retry: bool = True
    ) -> str:
        created = datetime.now(timezone.utc).isoformat()
        body = to_json({"event": event, "text": text, "created": created, "data": data}).encode()
        for pause in (*(RETRY_AFTER_SECONDS if retry else ()), None):
            status, final = self._post(hook, event, body)
            if final or pause is None:
                break
            time.sleep(pause)
        try:
            self._storage.set_webhook_status(hook["id"], status)
        except Exception:
            logger.exception("The status of a webhook could not be saved")
        return status

    def _post(self, hook: dict[str, Any], event: str, body: bytes) -> tuple[str, bool]:
        """Returns the outcome and whether another attempt makes no sense."""
        sent = str(int(time.time()))
        signature = hmac.new(hook["secret"].encode(), f"{sent}.".encode() + body, hashlib.sha256)
        headers = {
            "Content-Type": "application/json",
            "User-Agent": "AutoPromptix",
            "X-AutoPromptix-Event": event,
            "X-AutoPromptix-Timestamp": sent,
            "X-AutoPromptix-Signature": f"sha256={signature.hexdigest()}",
        }
        try:
            request = urllib.request.Request(hook["url"], body, headers, method="POST")
            with self._opener.open(request, timeout=TIMEOUT_SECONDS) as response:
                return str(response.status), True
        except urllib.error.HTTPError as error:
            error.close()
            logger.warning("Webhook %s answered %s", hook["id"], error.code)
            return str(error.code), error.code < 500 and error.code != 429
        except Exception as error:
            # Without the address, which can hold a secret.
            logger.warning("Webhook %s cannot be reached: %s", hook["id"], error)
            return f"not reached: {type(error).__name__}", False

    def run_finished(self, report: TestRunReport):
        """Send the events of a test run."""
        data = {
            "run_id": report.run_id,
            "function_id": report.function_id,
            "score": report.initial_score,
            "target_score": report.target_score,
            "best_score": report.best_score,
            "case_count": report.case_count,
            # Why a budget ended the run early, or None.
            "stopped": report.stopped,
        }
        name, score = report.function_id, f"{report.initial_score:.2f}"
        if report.passed:
            self.send("run.passed", f"{name} passed with a score of {score}", data)
        elif report.incomplete:
            self.send("run.failed", f"{name} was not completely tested. {report.stopped}", data)
        else:
            text = f"{name} missed its target: {score} instead of {report.target_score:.2f}"
            self.send("run.failed", text, data)
        if report.improved:
            text = f"A better version of {name} was found: {report.best_score:.2f} after {score}"
            self.send("prompt.improved", text, data)
