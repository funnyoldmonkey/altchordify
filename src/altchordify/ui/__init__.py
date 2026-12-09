"""PySide6 UI package for AltChordify."""

from .main_window import MainWindow
from .splash import SplashScreen
from .theme import GREEN_THEME_QSS
from .update_dialog import UpdateDialog

__all__ = ["GREEN_THEME_QSS", "MainWindow", "SplashScreen", "UpdateDialog"]
