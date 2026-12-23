"""Check a factual claim against primary sources, one part at a time."""

from .checker import Claim, check
from .model import Answer
from .verdict import Part, PartReading, PartResult, Result, SourceReading, combine

__all__ = ["Answer", "Claim", "Part", "PartReading", "PartResult", "Result", "SourceReading", "check", "combine"]
__version__ = "0.1.0"
