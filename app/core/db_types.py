"""Database types for the existing UTC timestamp columns."""

from datetime import timezone

from sqlalchemy import DateTime
from sqlalchemy.types import TypeDecorator


class UTCNaiveTimestamp(TypeDecorator):
    """Bind UTC wall time to legacy TIMESTAMP WITHOUT TIME ZONE columns."""

    impl = DateTime
    cache_ok = True

    def process_bind_param(self, value, dialect):
        if value is not None and value.tzinfo is not None:
            return value.astimezone(timezone.utc).replace(tzinfo=None)
        return value
