"""SQLite persistence package (Phase 3).

Layout:
    database.py    connection management (WAL, transactions, error mapping)
    migrations.py  versioned, transactional schema migrations
    repositories/  parameterised SQL repositories (one per aggregate)
    services/      business rules + cross-aggregate transactions
    seed.py        optional demo seed data (explicitly provenance=simulation)
"""

from .database import Database, DatabaseError, DatabaseLockedError, MigrationError

__all__ = ["Database", "DatabaseError", "DatabaseLockedError", "MigrationError"]
