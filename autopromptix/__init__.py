"""AutoPromptix: automated testing and improvement of AI prompts."""

from .core import *  # noqa: F401,F403
from .core import __all__ as _core_all
from .version import __version__

__all__ = [*_core_all, "__version__"]
