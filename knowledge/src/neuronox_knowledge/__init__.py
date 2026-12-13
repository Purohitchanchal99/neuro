"""Neuronox Medical Knowledge Library (Phase 1).

Exclusively a knowledge registry + ingestion + read-only retrieval layer.
It contains no chatbot, no decision engine, no authentication and no patient memory.
"""
__version__ = "0.1.0"

from .library import KnowledgeLibrary  # noqa: E402,F401
