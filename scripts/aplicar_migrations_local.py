from __future__ import annotations

import argparse
import os
from pathlib import Path
from urllib.parse import urlparse

import psycopg

DEFAULT_TEST_DATABASE_URL = "postgresql://postgres:postgres@localhost:5433/erp_test"
ROOT_DIR = Path(__file__).resolve().parent.parent
MIGRATIONS_DIR = ROOT_DIR / "migrations"
SMOKE_FILE = ROOT_DIR / "tests" / "sql" / "smoke_constraints.sql"


def _garantir_banco_local(dsn: str) -> None:
    parsed = urlparse(dsn)
    host = (parsed.hostname or "").lower()
    if host not in {"localhost", "127.0.0.1", "::1"}:
        raise RuntimeError(
            f"Script exclusivo para banco local (host recebido: {host!r}). "
            "Não aponte para bancos remotos/produção."
        )


def aplicar_e_validar(dsn: str | None = None, reset: bool = False) -> None:
    url = (
        dsn
        or os.getenv("TEST_DATABASE_URL")
        or os.getenv("DATABASE_URL")
        or DEFAULT_TEST_DATABASE_URL
    ).strip()
    _garantir_banco_local(url)

    migrations_001_005 = sorted(MIGRATIONS_DIR.glob("00[1-5]_*.sql"))
    migration_006 = sorted(MIGRATIONS_DIR.glob("006_*.sql"))
    # Migrations de dados/ajustes a partir da 007: devem ser idempotentes (reaplicáveis).
    migrations_ajustes = sorted(
        p for p in MIGRATIONS_DIR.glob("[0-9][0-9][0-9]_*.sql") if int(p.name[:3]) >= 7
    )

    if len(migrations_001_005) != 5 or len(migration_006) != 1:
        raise FileNotFoundError("Migrations 001–006 não encontradas conforme esperado.")

    notices: list[str] = []

    def _on_notice(diag: psycopg.errors.Diagnostic) -> None:
        if diag.message_primary:
            notices.append(diag.message_primary)

    with psycopg.connect(url, autocommit=True) as conn:
        conn.add_notice_handler(_on_notice)

        if reset:
            print("Recriando schema public do banco local de teste...")
            conn.execute("DROP SCHEMA public CASCADE; CREATE SCHEMA public;")

        schema_existe = conn.execute(
            "SELECT to_regclass('public.usuarios') IS NOT NULL"
        ).fetchone()[0]

        if not schema_existe:
            for sql_path in migrations_001_005:
                print(f"Aplicando {sql_path.name}...")
                conn.execute(sql_path.read_text(encoding="utf-8"))
        else:
            print("Schema 001–005 já aplicado.")

        print(f"Executando {SMOKE_FILE.name}...")
        notices.clear()
        conn.execute(SMOKE_FILE.read_text(encoding="utf-8"))
        for msg in notices:
            print(f"  NOTICE: {msg}")
        if "SMOKE OK" not in notices:
            raise RuntimeError("smoke_constraints.sql não retornou 'SMOKE OK'.")

        seed_existe = conn.execute(
            "SELECT EXISTS (SELECT 1 FROM usuarios WHERE email = 'vitor.assantos@ufape.edu.br')"
        ).fetchone()[0]
        if not seed_existe:
            for sql_path in migration_006:
                print(f"Aplicando {sql_path.name}...")
                conn.execute(sql_path.read_text(encoding="utf-8"))
        else:
            print("Seed 006 já aplicado.")

        for sql_path in migrations_ajustes:
            print(f"Aplicando {sql_path.name}...")
            conn.execute(sql_path.read_text(encoding="utf-8"))

    print("Migrations e smoke_constraints.sql validados com sucesso.")


def main() -> None:
    parser = argparse.ArgumentParser(
        description="Aplica migrations locais e valida smoke_constraints.sql"
    )
    parser.add_argument(
        "--reset",
        action="store_true",
        help="Recria o schema public antes de aplicar",
    )
    args = parser.parse_args()
    aplicar_e_validar(reset=args.reset)


if __name__ == "__main__":
    main()
