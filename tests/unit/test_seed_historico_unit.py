from __future__ import annotations

from datetime import datetime, timedelta
from pathlib import Path

import pytest

from src.core.clock import TZ_RECIFE, agora, reset_clock_provider
from src.domain.validators import (
    normalizar_e_validar_chassi,
    normalizar_e_validar_cpf_cnpj,
    normalizar_e_validar_placa,
    normalizar_e_validar_renavam,
)

ROOT_DIR = Path(__file__).resolve().parent.parent.parent
SANITY_SQL_PATH = ROOT_DIR / "tests" / "sql" / "sanity_kpis_2va.sql"


@pytest.fixture(autouse=True)
def _limpar_relogio():
    yield
    reset_clock_provider()


def test_geradores_cpf_e_cnpj_ficticios_sao_matematicamente_validos_e_unicos():
    from scripts.seed_historico import gerar_cnpj_valido, gerar_cpf_valido

    cpfs = [gerar_cpf_valido(i) for i in range(1, 101)]
    assert len(set(cpfs)) == 100
    for cpf in cpfs:
        assert len(cpf) == 11
        assert normalizar_e_validar_cpf_cnpj("PF", cpf) == cpf

    cnpjs = [gerar_cnpj_valido(i) for i in range(1, 51)]
    assert len(set(cnpjs)) == 50
    for cnpj in cnpjs:
        assert len(cnpj) == 14
        assert normalizar_e_validar_cpf_cnpj("PJ", cnpj) == cnpj


def test_geradores_veiculares_respeitam_validadores_de_dominio():
    from scripts.seed_historico import (
        gerar_chassi_ficticio,
        gerar_placa_ficticia,
        gerar_renavam_ficticio,
    )

    placas = [gerar_placa_ficticia(i, mercosul=(i % 2 == 0)) for i in range(1, 41)]
    assert len(set(placas)) == 40
    for placa in placas:
        assert normalizar_e_validar_placa(placa) == placa

    chassis = [gerar_chassi_ficticio(i) for i in range(1, 41)]
    assert len(set(chassis)) == 40
    for chassi in chassis:
        assert len(chassi) == 17
        assert normalizar_e_validar_chassi(chassi) == chassi

    renavams = [gerar_renavam_ficticio(i) for i in range(1, 41)]
    assert len(set(renavams)) == 40
    for renavam in renavams:
        assert len(renavam) == 11
        assert normalizar_e_validar_renavam(renavam) == renavam


def test_agendador_cronologico_executa_em_ordem_monotonica_e_injeta_relogio():
    from scripts.seed_historico import AgendadorCronologico

    t_base = datetime(2026, 10, 5, 9, 0, 0, tzinfo=TZ_RECIFE)
    agendador = AgendadorCronologico()
    executados: list[tuple[str, datetime, datetime]] = []

    agendador.agendar(
        t_base + timedelta(hours=5),
        "terceiro",
        lambda: executados.append(("terceiro", t_base + timedelta(hours=5), agora())),
    )
    agendador.agendar(
        t_base,
        "primeiro",
        lambda: executados.append(("primeiro", t_base, agora())),
    )
    agendador.agendar(
        t_base + timedelta(hours=2),
        "segundo",
        lambda: (
            executados.append(("segundo", t_base + timedelta(hours=2), agora())),
            agendador.agendar(
                t_base + timedelta(hours=3),
                "dinamico_filho",
                lambda: executados.append(("dinamico_filho", t_base + timedelta(hours=3), agora())),
            ),
        ),
    )

    total = agendador.executar_todos()
    assert total == 4
    assert [nome for nome, _, _ in executados] == [
        "primeiro",
        "segundo",
        "dinamico_filho",
        "terceiro",
    ]
    for _, esperado, relogio_no_momento in executados:
        assert relogio_no_momento == esperado


def test_agendador_cronologico_bloqueia_evento_retroativo_na_fila_e_restaura_relogio():
    from scripts.seed_historico import AgendadorCronologico

    t_base = datetime(2026, 10, 10, 14, 0, 0, tzinfo=TZ_RECIFE)
    agendador = AgendadorCronologico()

    agendador.agendar(
        t_base,
        "evento_atual",
        lambda: agendador.agendar(
            t_base - timedelta(minutes=1),
            "evento_no_passado_invalido",
            lambda: None,
        ),
    )

    with pytest.raises(ValueError, match="monot"):
        agendador.executar_todos()

    # Após falha, o provedor de relógio deve ter sido restaurado
    diferenca = abs((agora() - datetime.now(TZ_RECIFE)).total_seconds())
    assert diferenca < 5.0


def test_protecao_alvo_banco_bloqueia_remoto_sem_flag_producao():
    from scripts.seed_historico import validar_destino_conexao

    # Local deve passar sem flag de produção
    validar_destino_conexao(
        "postgresql://postgres:postgres@localhost:5433/erp_test",
        permitir_producao=False,
    )
    validar_destino_conexao(
        "postgresql://postgres:postgres@127.0.0.1:5433/erp_test",
        permitir_producao=False,
    )

    # Remoto / Supabase deve ser recusado por padrão
    with pytest.raises(RuntimeError, match="produ"):
        validar_destino_conexao(
            "postgresql://postgres.ref:segredo@aws-0-sa-east-1.pooler.supabase.com:5432/postgres",
            permitir_producao=False,
        )

    # Com confirmação explícita de produção, permite host remoto
    validar_destino_conexao(
        "postgresql://postgres.ref:segredo@aws-0-sa-east-1.pooler.supabase.com:5432/postgres",
        permitir_producao=True,
    )


def test_arquivo_sanity_kpis_2va_contem_exatamente_10_consultas_validas():
    from scripts.seed_historico import carregar_consultas_sanidade_kpis

    assert SANITY_SQL_PATH.exists(), f"Arquivo SQL não encontrado: {SANITY_SQL_PATH}"
    conteudo = SANITY_SQL_PATH.read_text(encoding="utf-8")

    # Validações estáticas de compatibilidade PostgreSQL 15 e regras obrigatórias de domínio
    assert "America/Recife" in conteudo
    assert "LEAD(" in conteudo
    assert "PARTITION BY" in conteudo
    assert "data_prazo_sla" in conteudo
    assert "data_conclusao" in conteudo
    assert "contratado_em" in conteudo
    assert "vw_titulos_status" in conteudo

    consultas = carregar_consultas_sanidade_kpis(SANITY_SQL_PATH)
    assert len(consultas) == 10, f"Esperadas 10 consultas de KPI, encontradas {len(consultas)}"

    comandos_proibidos = ("INSERT ", "UPDATE ", "DELETE ", "DROP ", "TRUNCATE ", "ALTER ")
    for idx, (titulo, sql) in enumerate(consultas, start=1):
        assert titulo, f"KPI {idx} sem identificação"
        sql_upper = sql.upper().lstrip()
        assert sql_upper.startswith(("SELECT", "WITH")), (
            f"KPI {idx} ({titulo}) deve iniciar com SELECT ou WITH"
        )
        for proibido in comandos_proibidos:
            assert proibido not in sql_upper, (
                f"KPI {idx} ({titulo}) contém comando mutável proibido: {proibido}"
            )
