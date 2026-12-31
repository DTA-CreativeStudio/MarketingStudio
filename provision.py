"""Set credentials only in the isolated local development cluster."""

import psycopg
from psycopg import sql
from settings import env

with psycopg.connect(
    host="127.0.0.1",
    port=int(env.get("STUDIO_DB_PORT", "55438")),
    user="postgres",
    password=env["DB_PASSWORD"],
    dbname="postgres",
) as conn:
    for role, key in [
        ("studio_gateway", "APP_PASSWORD"),
        ("studio_dispatch", "DISPATCH_PASSWORD"),
    ]:
        conn.execute(
            sql.SQL("ALTER ROLE {} LOGIN PASSWORD {}").format(
                sql.Identifier(role), sql.Literal(env[key])
            )
        )
