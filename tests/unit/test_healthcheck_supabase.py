from __future__ import annotations

from datetime import datetime

import psycopg
import pytest

from scripts import healthcheck_supabase as hc

# DSN fictícia, com marcadores fáceis de procurar nos logs (host, usuário e senha).
DSN_FICTICIA = "postgresql://usuario.fake:senha-super-secreta@host-fake.exemplo.com:5432/postgres"
MARCADORES_SENSIVEIS = ("senha-super-secreta", "usuario.fake", "host-fake.exemplo.com")

TABELAS_16 = [f"tabela_{i:02d}" for i in range(1, 17)]


class CursorFake:
    def __init__(self, linhas: list[tuple]):
        self._linhas = linhas

    def fetchone(self):
        return self._linhas[0] if self._linhas else None

    def fetchall(self):
        return list(self._linhas)


class ConexaoFake:
    """Conexão em memória: responde por trecho de SQL e registra tudo que foi executado."""

    def __init__(
        self,
        *,
        tabelas: list[tuple[str, bool]] | None = None,
        situacoes_view: tuple[str, ...] = ("ABERTO", "PAGO"),
        os_ativas: int = 7,
        insumos_criticos: int = 2,
        titulos_abertos: int = 5,
    ):
        self.tabelas = tabelas if tabelas is not None else [(nome, True) for nome in TABELAS_16]
        self.situacoes_view = situacoes_view
        self.os_ativas = os_ativas
        self.insumos_criticos = insumos_criticos
        self.titulos_abertos = titulos_abertos
        self.executados: list[str] = []
        self.read_only = False

    def __enter__(self):
        return self

    def __exit__(self, *_exc):
        return False

    def execute(self, sql: str, *_args, **_kwargs) -> CursorFake:
        sql = " ".join(sql.split())
        self.executados.append(sql)
        if sql.startswith("SET TIME ZONE"):
            return CursorFake([])
        if sql.startswith("SELECT NOW()"):
            return CursorFake([(datetime(2026, 12, 8, 8, 17, 3),)])
        if "FROM pg_tables" in sql:
            return CursorFake(list(self.tabelas))
        if sql.startswith("SELECT DISTINCT situacao"):
            return CursorFake([(s,) for s in self.situacoes_view])
        if "FROM public.ordens_servico" in sql:
            return CursorFake([(self.os_ativas,)])
        if "FROM public.insumos" in sql:
            return CursorFake([(self.insumos_criticos,)])
        if "situacao = 'ABERTO'" in sql:
            return CursorFake([(self.titulos_abertos,)])
        raise AssertionError(f"Consulta inesperada no healthcheck: {sql}")


@pytest.fixture
def resumo(tmp_path, monkeypatch):
    """Aponta GITHUB_STEP_SUMMARY para um arquivo temporário e devolve o caminho."""
    caminho = tmp_path / "step_summary.md"
    monkeypatch.setenv("GITHUB_STEP_SUMMARY", str(caminho))
    return caminho


@pytest.fixture
def conectar(monkeypatch):
    """Substitui psycopg.connect pela conexão fake; devolve as chamadas feitas."""

    def _instalar(conexao: ConexaoFake) -> list[tuple[tuple, dict]]:
        chamadas: list[tuple[tuple, dict]] = []

        def _connect(*args, **kwargs):
            chamadas.append((args, kwargs))
            return conexao

        monkeypatch.setattr(hc.psycopg, "connect", _connect)
        return chamadas

    return _instalar


def _sem_vazamento(*textos: str) -> None:
    for texto in textos:
        for marcador in MARCADORES_SENSIVEIS:
            assert marcador not in texto


def test_sem_database_url_falha_com_mensagem_clara(monkeypatch, capsys, resumo):
    monkeypatch.delenv("DATABASE_URL", raising=False)

    def _nao_deve_conectar(*_a, **_k):
        raise AssertionError("Não deve tentar conectar sem DATABASE_URL")

    monkeypatch.setattr(hc.psycopg, "connect", _nao_deve_conectar)

    codigo = hc.main()

    saida = capsys.readouterr()
    assert codigo == hc.EXIT_CONFIG
    assert codigo != 0
    assert "DATABASE_URL" in saida.err
    assert "ausente" in saida.err


def test_database_url_vazia_tambem_falha(monkeypatch, capsys):
    monkeypatch.setenv("DATABASE_URL", "   ")
    monkeypatch.delenv("GITHUB_STEP_SUMMARY", raising=False)

    assert hc.main() == hc.EXIT_CONFIG
    assert "DATABASE_URL" in capsys.readouterr().err


def test_cenario_saudavel_sai_com_zero_e_escreve_resumo(monkeypatch, capsys, resumo, conectar):
    monkeypatch.setenv("DATABASE_URL", DSN_FICTICIA)
    conexao = ConexaoFake(os_ativas=7, insumos_criticos=2, titulos_abertos=5)
    chamadas = conectar(conexao)

    codigo = hc.main()

    saida = capsys.readouterr()
    assert codigo == 0

    # Conexão exatamente como especificado.
    assert chamadas == [((DSN_FICTICIA,), {"connect_timeout": 15})]

    # Fuso configurado antes das consultas e sessão somente leitura.
    assert conexao.executados[0] == "SET TIME ZONE 'America/Recife'"
    assert conexao.read_only is True

    # Somente leitura: nada além de SELECT (e o SET TIME ZONE de sessão).
    for sql in conexao.executados[1:]:
        assert sql.startswith("SELECT"), sql
    for proibido in ("INSERT", "UPDATE", "DELETE", "TRUNCATE", "ALTER", "DROP", "CREATE"):
        assert not any(proibido in sql.upper() for sql in conexao.executados)

    # Relatório em stdout.
    assert "2026-12-08 08:17:03" in saida.out
    assert "Tabelas no schema public: 16/16" in saida.out
    assert "vw_titulos_status: OK" in saida.out
    assert "OS ativas: 7" in saida.out
    assert "Insumos ativos em estoque crítico: 2" in saida.out
    assert "Títulos em aberto: 5" in saida.out
    assert saida.err == ""

    # O mesmo resumo vai para o GITHUB_STEP_SUMMARY.
    texto_resumo = resumo.read_text(encoding="utf-8")
    assert "Supabase Healthcheck: OK" in texto_resumo
    assert "OS ativas: 7" in texto_resumo
    assert "Insumos ativos em estoque crítico: 2" in texto_resumo
    assert "Títulos em aberto: 5" in texto_resumo
    _sem_vazamento(saida.out, saida.err, texto_resumo)


def test_cenario_saudavel_funciona_sem_github_step_summary(monkeypatch, capsys, conectar):
    monkeypatch.setenv("DATABASE_URL", DSN_FICTICIA)
    monkeypatch.delenv("GITHUB_STEP_SUMMARY", raising=False)
    conectar(ConexaoFake())

    assert hc.main() == 0
    assert "OS ativas" in capsys.readouterr().out


def test_tabela_com_rls_desligado_falha(monkeypatch, capsys, resumo, conectar):
    monkeypatch.setenv("DATABASE_URL", DSN_FICTICIA)
    tabelas = [(nome, True) for nome in TABELAS_16]
    tabelas[3] = (TABELAS_16[3], False)
    conectar(ConexaoFake(tabelas=tabelas))

    codigo = hc.main()

    saida = capsys.readouterr()
    assert codigo != 0
    assert "RLS desligado" in saida.err
    assert TABELAS_16[3] in saida.err
    assert saida.out == ""
    texto_resumo = resumo.read_text(encoding="utf-8")
    assert "FALHA" in texto_resumo
    assert "OS ativas" not in texto_resumo
    _sem_vazamento(saida.out, saida.err, texto_resumo)


@pytest.mark.parametrize("quantidade", [15, 17])
def test_quantidade_de_tabelas_diferente_de_16_falha(monkeypatch, capsys, conectar, quantidade):
    monkeypatch.setenv("DATABASE_URL", DSN_FICTICIA)
    monkeypatch.delenv("GITHUB_STEP_SUMMARY", raising=False)
    conectar(ConexaoFake(tabelas=[(f"t{i}", True) for i in range(quantidade)]))

    assert hc.main() != 0
    assert f"{quantidade} tabela(s)" in capsys.readouterr().err


def test_view_com_situacao_invalida_falha(monkeypatch, capsys, conectar):
    monkeypatch.setenv("DATABASE_URL", DSN_FICTICIA)
    monkeypatch.delenv("GITHUB_STEP_SUMMARY", raising=False)
    conectar(ConexaoFake(situacoes_view=("ABERTO", "QUEBRADA")))

    assert hc.main() != 0
    assert "vw_titulos_status" in capsys.readouterr().err


def test_erro_de_conexao_falha_sem_vazar_dsn(monkeypatch, capsys, resumo):
    monkeypatch.setenv("DATABASE_URL", DSN_FICTICIA)

    def _connect_falha(*_a, **_k):
        # Mensagens reais do libpq costumam incluir host e usuário da conexão.
        raise psycopg.OperationalError(
            f'connection to server at "host-fake.exemplo.com" failed: FATAL: password '
            f'authentication failed for user "usuario.fake" ({DSN_FICTICIA})'
        )

    monkeypatch.setattr(hc.psycopg, "connect", _connect_falha)

    codigo = hc.main()

    saida = capsys.readouterr()
    assert codigo != 0
    assert "OperationalError" in saida.err
    _sem_vazamento(saida.out, saida.err, resumo.read_text(encoding="utf-8"))
