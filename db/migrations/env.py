"""Migration runner: explicit private writer URL, no GPU or Modal imports."""
from __future__ import annotations

import os

from alembic import context
from sqlalchemy import engine_from_config, pool

from multi_model_llm_text_ai_inference.database import Base

config = context.config
writer_url = os.environ.get("LLM_TEXT_MIGRATION_DATABASE_URL", "")
if not writer_url.startswith("postgresql+psycopg://"):
    raise RuntimeError("Set LLM_TEXT_MIGRATION_DATABASE_URL to a private PostgreSQL writer URL")
config.set_main_option("sqlalchemy.url", writer_url.replace("%", "%%"))


def run_migrations_offline() -> None:
    context.configure(url=writer_url, target_metadata=Base.metadata, literal_binds=True,
                      dialect_opts={"paramstyle": "named"})
    with context.begin_transaction():
        context.run_migrations()


def run_migrations_online() -> None:
    engine = engine_from_config(config.get_section(config.config_ini_section, {}),
                                prefix="sqlalchemy.", poolclass=pool.NullPool)
    with engine.connect() as connection:
        context.configure(connection=connection, target_metadata=Base.metadata,
                          compare_type=True)
        with context.begin_transaction():
            context.run_migrations()
    engine.dispose()


if context.is_offline_mode():
    run_migrations_offline()
else:
    run_migrations_online()
