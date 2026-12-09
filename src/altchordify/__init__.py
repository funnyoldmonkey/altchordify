"""AltChordify package metadata."""

from .version import get_version

APP_NAME = "AltChordify"
__version__ = get_version()

__all__ = ["APP_NAME", "__version__", "get_version"]
