"""Healthcheck operacional somente leitura do PostgreSQL (Supabase).

Mantém o banco ativo (evita a pausa por inatividade do plano Free) e confere que o
schema continua íntegro. Executa apenas consultas SELECT; nenhuma escrita é feita.

Uso:
    DATABASE_URL=postgresql://... python scripts/healthcheck_supabase.py

Códigos de saída:
    0 - todas as verificações passaram
    1 - alguma verificação falhou ou houve erro de conexão/consulta
    2 - DATABASE_URL ausente

Segurança dos logs: o script nunca imprime a DSN, credenciais ou dados de clientes.
Em erros inesperados, apenas o nome da classe da exceção (e o SQLSTATE, se houver) é
exibido, pois mensagens do driver podem conter host e usuário da conexão.

Depende somente de `psycopg` e da biblioteca padrão (o workflow não instala o restante
do projeto).
"""

from __future__ import annotations

import os
import sys
from datetime import datetime

import psycopg

FUSO_HORARIO = "America/Recife"
CONNECT_TIMEOUT_SEGUNDOS = 15
TOTAL_TABELAS_ESPERADO = 16
VIEW_TITULOS = "vw_titulos_status"
SITUACOES_VALIDAS_TITULO = frozenset({"ABERTO", "PAGO", "CANCELADO"})

EXIT_OK = 0
EXIT_FALHA = 1
EXIT_CONFIG = 2

SQL_AGORA = f"SELECT NOW() AT TIME ZONE '{FUSO_HORARIO}'"
SQL_TABELAS_RLS = (
    "SELECT tablename, rowsecurity FROM pg_tables WHERE schemaname = 'public' ORDER BY tablename"
)
SQL_VIEW_SITUACOES = f"SELECT DISTINCT situacao FROM public.{VIEW_TITULOS}"
SQL_OS_ATIVAS = (
    "SELECT COUNT(*) FROM public.ordens_servico "
    "WHERE status_atual NOT IN ('CONCLUIDO', 'CANCELADO')"
)
SQL_INSUMOS_CRITICOS = (
    "SELECT COUNT(*) FROM public.insumos WHERE ativo AND saldo_atual <= estoque_minimo"
)
SQL_TITULOS_ABERTOS = f"SELECT COUNT(*) FROM public.{VIEW_TITULOS} WHERE situacao = 'ABERTO'"


class HealthcheckError(Exception):
    """Falha de verificação. A mensagem é segura para exibir nos logs."""


def _consultar_um(conn: psycopg.Connection, sql: str):
    """Executa um SELECT que retorna uma única linha e devolve a primeira coluna."""
    linha = conn.execute(sql).fetchone()
    if linha is None:
        raise HealthcheckError("Consulta de verificação não retornou resultado.")
    return linha[0]


def _verificar_tabelas(conn: psycopg.Connection) -> int:
    tabelas = conn.execute(SQL_TABELAS_RLS).fetchall()
    total = len(tabelas)
    if total != TOTAL_TABELAS_ESPERADO:
        raise HealthcheckError(
            f"Schema public tem {total} tabela(s); esperado: {TOTAL_TABELAS_ESPERADO}."
        )
    sem_rls = [nome for nome, rowsecurity in tabelas if rowsecurity is not True]
    if sem_rls:
        raise HealthcheckError(f"RLS desligado em {len(sem_rls)} tabela(s): {', '.join(sem_rls)}.")
    return total


def _verificar_view_titulos(conn: psycopg.Connection) -> None:
    situacoes = {linha[0] for linha in conn.execute(SQL_VIEW_SITUACOES).fetchall()}
    invalidas = situacoes - SITUACOES_VALIDAS_TITULO
    if invalidas:
        raise HealthcheckError(
            f"View {VIEW_TITULOS} retornou situação inesperada ({len(invalidas)} valor(es) "
            "fora de ABERTO/PAGO/CANCELADO)."
        )


def _contar(conn: psycopg.Connection, sql: str) -> int:
    valor = _consultar_um(conn, sql)
    if not isinstance(valor, int) or isinstance(valor, bool) or valor < 0:
        raise HealthcheckError("Contador agregado retornou valor inválido.")
    return valor


def executar_healthcheck(url: str) -> list[str]:
    """Roda as verificações e devolve as linhas do relatório (apenas SELECTs)."""
    with psycopg.connect(url, connect_timeout=CONNECT_TIMEOUT_SEGUNDOS) as conn:
        # Defesa em profundidade: o próprio Postgres recusa qualquer escrita nesta sessão.
        conn.read_only = True
        conn.execute(f"SET TIME ZONE '{FUSO_HORARIO}'")

        agora = _consultar_um(conn, SQL_AGORA)
        total_tabelas = _verificar_tabelas(conn)
        _verificar_view_titulos(conn)
        os_ativas = _contar(conn, SQL_OS_ATIVAS)
        insumos_criticos = _contar(conn, SQL_INSUMOS_CRITICOS)
        titulos_abertos = _contar(conn, SQL_TITULOS_ABERTOS)

    agora_txt = agora.strftime("%Y-%m-%d %H:%M:%S") if isinstance(agora, datetime) else str(agora)
    return [
        f"Data/hora ({FUSO_HORARIO}): {agora_txt}",
        f"Tabelas no schema public: {total_tabelas}/{TOTAL_TABELAS_ESPERADO}, RLS ativo em todas",
        f"View {VIEW_TITULOS}: OK",
        f"OS ativas: {os_ativas}",
        f"Insumos ativos em estoque crítico: {insumos_criticos}",
        f"Títulos em aberto: {titulos_abertos}",
    ]


def _descrever_erro_inesperado(exc: Exception) -> str:
    """Descreve a falha sem expor `str(exc)` (pode conter host/usuário da DSN)."""
    detalhe = type(exc).__name__
    sqlstate = getattr(exc, "sqlstate", None)
    if sqlstate:
        detalhe += f", SQLSTATE {sqlstate}"
    return f"Falha ao consultar o banco ({detalhe})."


def _emitir_relatorio(linhas: list[str], *, ok: bool) -> None:
    """Imprime o relatório (stdout/stderr) e o replica no GITHUB_STEP_SUMMARY, se existir."""
    titulo = "Supabase Healthcheck: OK" if ok else "Supabase Healthcheck: FALHA"
    saida = sys.stdout if ok else sys.stderr
    print(titulo, file=saida)
    for linha in linhas:
        print(f"- {linha}", file=saida)

    caminho_resumo = os.environ.get("GITHUB_STEP_SUMMARY")
    if caminho_resumo:
        with open(caminho_resumo, "a", encoding="utf-8") as arquivo:
            arquivo.write(f"### {titulo}\n\n")
            arquivo.writelines(f"- {linha}\n" for linha in linhas)
            arquivo.write("\n")


def main() -> int:
    url = os.environ.get("DATABASE_URL", "").strip()
    if not url:
        _emitir_relatorio(
            ["Variável de ambiente DATABASE_URL ausente ou vazia. Configure o secret no GitHub."],
            ok=False,
        )
        return EXIT_CONFIG

    try:
        linhas = executar_healthcheck(url)
    except HealthcheckError as exc:
        _emitir_relatorio([str(exc)], ok=False)
        return EXIT_FALHA
    except Exception as exc:  # qualquer falha vira exit != 0, sem vazar a DSN em traceback
        _emitir_relatorio([_descrever_erro_inesperado(exc)], ok=False)
        return EXIT_FALHA

    _emitir_relatorio(linhas, ok=True)
    return EXIT_OK


if __name__ == "__main__":
    sys.exit(main())
