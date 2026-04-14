# Migration Note

This MVP creates tables with SQLAlchemy metadata on startup (`init_db`).
For production schema evolution, add Alembic and versioned migrations.
