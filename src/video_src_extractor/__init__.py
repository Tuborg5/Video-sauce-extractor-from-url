"""Public API for video-src-extractor."""

from ._version import __version__
from .extractor import ExtractionConfig, extract_media, extract_media_async
from .formatter import format_json_report, format_markdown_report
from .models import ExtractionResult, ExtractionStatus, MediaFormat, MediaSource

__all__ = [
    "__version__",
    "ExtractionConfig",
    "ExtractionResult",
    "ExtractionStatus",
    "MediaFormat",
    "MediaSource",
    "extract_media",
    "extract_media_async",
    "format_json_report",
    "format_markdown_report",
]
