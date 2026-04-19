"""Core package.

Keep package init lightweight to avoid importing SQLAlchemy-only modules
during Mongo-only startup paths.
"""

__all__ = []
