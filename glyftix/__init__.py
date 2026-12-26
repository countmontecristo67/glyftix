"""Local text inspection for glyftix."""

from .core import Finding, redact, scan
from .risk import assess

__all__ = ["Finding", "assess", "redact", "scan"]
__version__ = "0.24.0"
