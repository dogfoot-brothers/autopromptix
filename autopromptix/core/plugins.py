"""Plugins: scorers, LLM providers, storage backends and report formats by name.

A plugin is a function that takes the :class:`Plugins` registry and adds to it::

    def setup(plugins):
        plugins.add_scorer("exact", lambda output, expected: float(output == expected))

It is found through the entry point group ``autopromptix.plugins`` of an
installed package, or through ``AUTOPROMPTIX_PLUGINS=my_module:setup``.
"""

import importlib
import logging
import threading
from importlib.metadata import entry_points
from typing import Any, Callable

from .. import config

logger = logging.getLogger(__name__)

ENTRY_POINT_GROUP = "autopromptix.plugins"


class Plugins:
    """Everything that plugins added. They are loaded on the first lookup."""

    KINDS = ("scorer", "provider", "storage", "report")

    def __init__(self):
        self._items: dict[str, dict[str, Callable]] = {kind: {} for kind in self.KINDS}
        self._loaded = False
        self._lock = threading.RLock()

    # For plugins -----------------------------------------------------------

    def add_scorer(self, name: str, scorer: Callable[[Any, Any], float]):
        """``scorer(output, expected) -> 0..1``, used with ``scorer="name"``."""
        self._items["scorer"][name] = scorer

    def add_provider(self, name: str, factory: Callable[[], Any]):
        """``factory()`` returns an LLMProvider, used with ``client="name"``."""
        self._items["provider"][name] = factory

    def add_storage(self, scheme: str, factory: Callable[[str], Any]):
        """``factory(url)`` returns a storage Backend for URLs like ``scheme://...``."""
        self._items["storage"][scheme] = factory

    def add_report(self, name: str, render: Callable[[list[dict[str, Any]]], str]):
        """``render(reports) -> text``, used for files that end in ``.name``."""
        self._items["report"][name] = render

    # For AutoPromptix ------------------------------------------------------

    def get(self, kind: str, name: str) -> Any:
        """What a plugin added as ``kind`` under this name, or None."""
        self.load()
        return self._items[kind].get(name)

    def names(self, kind: str) -> list[str]:
        """What there is of a kind: ``scorer``, ``provider``, ``storage`` or ``report``."""
        self.load()
        return sorted(self._items[kind])

    def load(self):
        """Run every plugin once. A broken one is logged and skipped."""
        with self._lock:
            if self._loaded:
                return
            self._loaded = True
            sources = [(e.value, e.load) for e in entry_points(group=ENTRY_POINT_GROUP)]
            sources += [(path, lambda path=path: _import(path)) for path in config.plugins()]
            for label, load in sources:
                try:
                    load()(self)
                except Exception:
                    logger.exception("The plugin %s could not be loaded", label)

    def reset(self):
        """Forget all plugins. The next lookup loads them again."""
        with self._lock:
            for items in self._items.values():
                items.clear()
            self._loaded = False


def _import(path: str) -> Callable:
    module, _, name = path.partition(":")
    return getattr(importlib.import_module(module), name or "setup")


plugins = Plugins()
