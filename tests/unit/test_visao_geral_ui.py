from __future__ import annotations

from datetime import date, datetime, timedelta
from decimal import Decimal
from pathlib import Path
from uuid import uuid4

import pytest
from streamlit.testing.v1 import AppTest

from src.core.clock import TZ_RECIFE, reset_clock_provider, set_clock_provider
from src.domain.enums import (
    NaturezaTitulo,
    OrigemTitulo,
    SituacaoTitulo,
    StatusOrdemServico,
    TipoTitulo,
)

ROOT_DIR = Path(__file__).resolve().parents[2]
PAGE_VISAO_GERAL = ROOT_DIR / "src" / "ui" / "pages" / "01_visao_geral.py"

HOJE_BASE = date(2026, 11, 29)
ONTEM_BASE = HOJE_BASE - timedelta(days=1)
AMANHA_BASE = HOJE_BASE + timedelta(days=1)
FUTURO_BASE = HOJE_BASE + timedelta(days=10)
AGORA_BASE = datetime(2026, 11, 29, 10, 0, 0, tzinfo=TZ_RECIFE)


@pytest.fixture(autouse=True)
def _fixar_relogio():
    set_clock_provider(lambda: AGORA_BASE)
    yield
    reset_clock_provider()


def _usuario_teste(perfil: str = "OPERADOR") -> dict:
    return {
        "id": uuid4(),
        "nome": f"Usuário {perfil}",
        "email": f"{perfil.lower()}@ufape.edu.br",
        "perfil": perfil,
        "ativo": True,
    }


def _mock_servicos_visao_geral(
    monkeypatch,
    *,
    ordens_custom: list[dict] | None = None,
    estoque_custom: list[dict] | None = None,
    titulos_custom: list[dict] | None = None,
):
    import streamlit as st

    import src.services.estoque_service as est_svc
    import src.services.financeiro_service as fin_svc
    import src.services.operacional_service as op_svc

    st.cache_data.clear()

    t0 = datetime(2026, 11, 27, 9, 0, 0, tzinfo=TZ_RECIFE)

    ordens_padrao = [
        {
            "id": uuid4(),
            "venda_id": uuid4(),
            "numero_protocolo_detran": None,
            "status_atual": StatusOrdemServico.AGUARDANDO_DOCUMENTOS.value,
            "motivo_pendencia": None,
            "valor_dua_real": None,
            "data_prazo_sla": ONTEM_BASE,
            "data_conclusao": None,
            "insumos_baixados": False,
            "dua_repassada": False,
            "responsavel_id": uuid4(),
            "observacoes": None,
            "ocorrido_em": t0,
            "registrado_em": t0,
            "codigo_venda": 201,
            "papel_cliente": "PROPRIETARIO",
            "valor_honorarios": Decimal("250.00"),
            "valor_taxas_detran": Decimal("180.00"),
            "valor_desconto": Decimal("0.00"),
            "valor_total": Decimal("430.00"),
            "status_venda": "CONTRATADO",
            "cliente_id": uuid4(),
            "cliente_nome": "Ana SLA Atrasado",
            "cliente_cpf_cnpj": "52998224725",
            "cliente_telefone": "81999990001",
            "veiculo_id": uuid4(),
            "veiculo_marca_modelo": "VW Polo",
            "veiculo_placa": "PEQ1A23",
            "veiculo_chassi": "9BWZZZ377VT004251",
            "veiculo_renavam": "12345678901",
            "servico_id": uuid4(),
            "servico_nome": "Transferência de Propriedade",
            "servico_sla_dias": 5,
            "servico_exige_vistoria": True,
            "agenda_data": HOJE_BASE,
            "agenda_turno": "MANHA",
            "responsavel_nome": "Operador Recife",
            "sla_atrasado": True,
            "ja_passou_por_vistoria": False,
        },
        {
            "id": uuid4(),
            "venda_id": uuid4(),
            "numero_protocolo_detran": None,
            "status_atual": StatusOrdemServico.AGUARDANDO_DUA.value,
            "motivo_pendencia": None,
            "valor_dua_real": None,
            "data_prazo_sla": HOJE_BASE,
            "data_conclusao": None,
            "insumos_baixados": True,
            "dua_repassada": False,
            "responsavel_id": uuid4(),
            "observacoes": None,
            "ocorrido_em": t0,
            "registrado_em": t0,
            "codigo_venda": 202,
            "papel_cliente": "COMPRADOR",
            "valor_honorarios": Decimal("220.00"),
            "valor_taxas_detran": Decimal("200.00"),
            "valor_desconto": Decimal("0.00"),
            "valor_total": Decimal("420.00"),
            "status_venda": "CONTRATADO",
            "cliente_id": uuid4(),
            "cliente_nome": "Bruno SLA Hoje",
            "cliente_cpf_cnpj": "11222333000181",
            "cliente_telefone": "81988880002",
            "veiculo_id": uuid4(),
            "veiculo_marca_modelo": "Fiat Argo 0km",
            "veiculo_placa": None,
            "veiculo_chassi": "9BD358A1NPY000777",
            "veiculo_renavam": None,
            "servico_id": uuid4(),
            "servico_nome": "1º Emplacamento / Registro",
            "servico_sla_dias": 7,
            "servico_exige_vistoria": False,
            "agenda_data": None,
            "agenda_turno": None,
            "responsavel_nome": "Operador Recife",
            "sla_atrasado": False,
            "ja_passou_por_vistoria": False,
        },
        {
            "id": uuid4(),
            "venda_id": uuid4(),
            "numero_protocolo_detran": "DET-999",
            "status_atual": StatusOrdemServico.CONCLUIDO.value,
            "motivo_pendencia": None,
            "valor_dua_real": Decimal("120.00"),
            "data_prazo_sla": ONTEM_BASE,
            "data_conclusao": t0,
            "insumos_baixados": True,
            "dua_repassada": True,
            "responsavel_id": uuid4(),
            "observacoes": None,
            "ocorrido_em": t0,
            "registrado_em": t0,
            "codigo_venda": 200,
            "papel_cliente": "PROPRIETARIO",
            "valor_honorarios": Decimal("80.00"),
            "valor_taxas_detran": Decimal("120.00"),
            "valor_desconto": Decimal("0.00"),
            "valor_total": Decimal("200.00"),
            "status_venda": "CONTRATADO",
            "cliente_id": uuid4(),
            "cliente_nome": "Cliente Concluído",
            "cliente_cpf_cnpj": "52998224725",
            "cliente_telefone": "81977770003",
            "veiculo_id": uuid4(),
            "veiculo_marca_modelo": "Honda Civic",
            "veiculo_placa": "PEB1C23",
            "veiculo_chassi": "93HFC2650JZ000111",
            "veiculo_renavam": "98765432100",
            "servico_id": uuid4(),
            "servico_nome": "Licenciamento Anual",
            "servico_sla_dias": 3,
            "servico_exige_vistoria": False,
            "agenda_data": None,
            "agenda_turno": None,
            "responsavel_nome": "Operador Recife",
            "sla_atrasado": False,
            "ja_passou_por_vistoria": False,
        },
    ]

    estoque_padrao = [
        {
            "id": uuid4(),
            "nome": "Capa de processo",
            "categoria": "Papelaria",
            "unidade_medida": "un",
            "localizacao": "Armário 1 - Prateleira A",
            "saldo_atual": Decimal("12.00"),
            "estoque_minimo": Decimal("20.00"),
            "custo_medio_atual": Decimal("2.5000"),
            "ativo": True,
            "estoque_critico": True,
            "valor_estoque": Decimal("30.00"),
            "atualizado_em": t0,
        },
        {
            "id": uuid4(),
            "nome": "Papel A4 75g",
            "categoria": "Papelaria",
            "unidade_medida": "folha",
            "localizacao": "Armário 1 - Prateleira B",
            "saldo_atual": Decimal("3000.00"),
            "estoque_minimo": Decimal("1500.00"),
            "custo_medio_atual": Decimal("0.0600"),
            "ativo": True,
            "estoque_critico": False,
            "valor_estoque": Decimal("180.00"),
            "atualizado_em": t0,
        },
    ]

    titulos_padrao = [
        {
            "id": uuid4(),
            "tipo": TipoTitulo.RECEITA.value,
            "natureza": NaturezaTitulo.HONORARIO_SERVICO.value,
            "descricao": "Honorários - Venda #201",
            "valor_original": Decimal("250.00"),
            "data_vencimento": ONTEM_BASE,
            "origem_tipo": OrigemTitulo.VENDA.value,
            "origem_id": uuid4(),
            "usuario_id": uuid4(),
            "ocorrido_em": t0,
            "cancelado_em": None,
            "cancelado_por": None,
            "motivo_cancelamento": None,
            "registrado_em": t0,
            "total_pago": Decimal("100.00"),
            "saldo_aberto": Decimal("150.00"),
            "situacao": SituacaoTitulo.ABERTO.value,
            "em_atraso": True,
        },
        {
            "id": uuid4(),
            "tipo": TipoTitulo.RECEITA.value,
            "natureza": NaturezaTitulo.REPASSE_DUA_ENTRADA.value,
            "descricao": "DUA - Venda #202",
            "valor_original": Decimal("200.00"),
            "data_vencimento": HOJE_BASE,
            "origem_tipo": OrigemTitulo.VENDA.value,
            "origem_id": uuid4(),
            "usuario_id": uuid4(),
            "ocorrido_em": t0,
            "cancelado_em": None,
            "cancelado_por": None,
            "motivo_cancelamento": None,
            "registrado_em": t0,
            "total_pago": Decimal("0.00"),
            "saldo_aberto": Decimal("200.00"),
            "situacao": SituacaoTitulo.ABERTO.value,
            "em_atraso": False,
        },
        {
            "id": uuid4(),
            "tipo": TipoTitulo.DESPESA.value,
            "natureza": NaturezaTitulo.COMPRA_INSUMO.value,
            "descricao": "Compra Papelaria Hoje",
            "valor_original": Decimal("320.00"),
            "data_vencimento": HOJE_BASE,
            "origem_tipo": OrigemTitulo.COMPRA.value,
            "origem_id": uuid4(),
            "usuario_id": uuid4(),
            "ocorrido_em": t0,
            "cancelado_em": None,
            "cancelado_por": None,
            "motivo_cancelamento": None,
            "registrado_em": t0,
            "total_pago": Decimal("0.00"),
            "saldo_aberto": Decimal("320.00"),
            "situacao": SituacaoTitulo.ABERTO.value,
            "em_atraso": False,
        },
        {
            "id": uuid4(),
            "tipo": TipoTitulo.DESPESA.value,
            "natureza": NaturezaTitulo.DESPESA_FIXA_OPERACIONAL.value,
            "descricao": "Internet futuro",
            "valor_original": Decimal("120.00"),
            "data_vencimento": FUTURO_BASE,
            "origem_tipo": OrigemTitulo.MANUAL.value,
            "origem_id": None,
            "usuario_id": uuid4(),
            "ocorrido_em": t0,
            "cancelado_em": None,
            "cancelado_por": None,
            "motivo_cancelamento": None,
            "registrado_em": t0,
            "total_pago": Decimal("0.00"),
            "saldo_aberto": Decimal("120.00"),
            "situacao": SituacaoTitulo.ABERTO.value,
            "em_atraso": False,
        },
    ]

    ordens = ordens_custom if ordens_custom is not None else ordens_padrao
    estoque = estoque_custom if estoque_custom is not None else estoque_padrao
    titulos = titulos_custom if titulos_custom is not None else titulos_padrao

    monkeypatch.setattr(op_svc, "listar_ordens_servico", lambda **kwargs: list(ordens))
    monkeypatch.setattr(
        est_svc,
        "listar_posicao_estoque",
        lambda apenas_criticos=False, apenas_ativos=True, **kwargs: (
            [i for i in estoque if i["estoque_critico"]] if apenas_criticos else list(estoque)
        ),
    )
    monkeypatch.setattr(
        fin_svc,
        "listar_titulos",
        lambda situacao=None, **kwargs: (
            [t for t in titulos if t["situacao"] == situacao] if situacao else list(titulos)
        ),
    )


def test_visao_geral_exibe_os_ativas_sla_estoque_critico_e_contas_do_dia(monkeypatch):
    _mock_servicos_visao_geral(monkeypatch)
    usuario = _usuario_teste("OPERADOR")

    at = AppTest.from_file(str(PAGE_VISAO_GERAL))
    at.session_state["usuario_autenticado"] = usuario
    at.run(timeout=30)

    assert not at.exception
    assert "Visão Geral" in at.title[0].value

    metricas = {m.label: m.value for m in at.metric}
    assert metricas["OS Ativas"] == "2"
    assert metricas["SLA Crítico (Atrasado / Hoje)"] == "2"
    assert metricas["Estoque Crítico"] == "1"
    assert metricas["A Receber (Hoje / Atraso)"] == "R$ 350,00"
    assert metricas["A Pagar (Hoje / Atraso)"] == "R$ 320,00"

    dfs_texto = "\n".join(df.value.to_string() for df in at.dataframe)
    # OS ativas e SLA crítico
    assert "Ana SLA Atrasado" in dfs_texto
    assert "Bruno SLA Hoje" in dfs_texto
    assert "ATRASADO" in dfs_texto
    assert "VENCE HOJE" in dfs_texto
    assert "Cliente Concluído" not in dfs_texto

    # Estoque crítico
    assert "Capa de processo" in dfs_texto
    assert "Papel A4 75g" not in dfs_texto

    # Contas do dia e atrasadas (inclui sinal parcial atrasado, omite vencimento distante)
    assert "Honorários - Venda #201" in dfs_texto
    assert "ATRASADO (Parcial)" in dfs_texto
    assert "DUA - Venda #202" in dfs_texto
    assert "Compra Papelaria Hoje" in dfs_texto
    assert "Internet futuro" not in dfs_texto


def test_visao_geral_estado_vazio_sem_alertas(monkeypatch):
    _mock_servicos_visao_geral(
        monkeypatch,
        ordens_custom=[],
        estoque_custom=[],
        titulos_custom=[],
    )
    usuario = _usuario_teste("ADMIN")

    at = AppTest.from_file(str(PAGE_VISAO_GERAL))
    at.session_state["usuario_autenticado"] = usuario
    at.run(timeout=30)

    assert not at.exception
    metricas = {m.label: m.value for m in at.metric}
    assert metricas["OS Ativas"] == "0"
    assert metricas["SLA Crítico (Atrasado / Hoje)"] == "0"
    assert metricas["Estoque Crítico"] == "0"
    assert metricas["A Receber (Hoje / Atraso)"] == "R$ 0,00"
    assert metricas["A Pagar (Hoje / Atraso)"] == "R$ 0,00"
    assert len(at.info) >= 1 or len(at.success) >= 1


def test_visao_geral_destaca_sla_vencendo_em_breve_sem_inflar_sla_critico(monkeypatch):
    t0 = datetime(2026, 11, 27, 9, 0, 0, tzinfo=TZ_RECIFE)
    os_em_breve = {
        "id": uuid4(),
        "venda_id": uuid4(),
        "numero_protocolo_detran": None,
        "status_atual": StatusOrdemServico.EM_VISTORIA.value,
        "motivo_pendencia": None,
        "valor_dua_real": None,
        "data_prazo_sla": HOJE_BASE + timedelta(days=2),
        "data_conclusao": None,
        "insumos_baixados": True,
        "dua_repassada": False,
        "responsavel_id": uuid4(),
        "observacoes": None,
        "ocorrido_em": t0,
        "registrado_em": t0,
        "codigo_venda": 303,
        "papel_cliente": "PROPRIETARIO",
        "valor_honorarios": Decimal("250.00"),
        "valor_taxas_detran": Decimal("180.00"),
        "valor_desconto": Decimal("0.00"),
        "valor_total": Decimal("430.00"),
        "status_venda": "CONTRATADO",
        "cliente_id": uuid4(),
        "cliente_nome": "Carla Vence Em Breve",
        "cliente_cpf_cnpj": "52998224725",
        "cliente_telefone": "81999990009",
        "veiculo_id": uuid4(),
        "veiculo_marca_modelo": "Hyundai HB20",
        "veiculo_placa": "PEH3C45",
        "veiculo_chassi": "9BHBG51CAJP000333",
        "veiculo_renavam": "12345678909",
        "servico_id": uuid4(),
        "servico_nome": "Transferência de Propriedade",
        "servico_sla_dias": 5,
        "servico_exige_vistoria": True,
        "agenda_data": None,
        "agenda_turno": None,
        "responsavel_nome": "Operador Recife",
        "sla_atrasado": False,
        "ja_passou_por_vistoria": True,
    }
    _mock_servicos_visao_geral(
        monkeypatch,
        ordens_custom=[os_em_breve],
        estoque_custom=[],
        titulos_custom=[],
    )
    usuario = _usuario_teste("OPERADOR")

    at = AppTest.from_file(str(PAGE_VISAO_GERAL))
    at.session_state["usuario_autenticado"] = usuario
    at.run(timeout=30)

    assert not at.exception
    metricas = {m.label: m.value for m in at.metric}
    assert metricas["OS Ativas"] == "1"
    assert metricas["SLA Crítico (Atrasado / Hoje)"] == "0"
    dfs_texto = "\n".join(df.value.to_string() for df in at.dataframe)
    assert "Carla Vence Em Breve" in dfs_texto
    assert "VENCE EM BREVE" in dfs_texto


def test_visao_geral_os_sem_taxas_detran_nao_infla_aguardando_repasse_dua(monkeypatch):
    t0 = datetime(2026, 11, 27, 9, 0, 0, tzinfo=TZ_RECIFE)
    os_sem_taxa = {
        "id": uuid4(),
        "venda_id": uuid4(),
        "numero_protocolo_detran": None,
        "status_atual": StatusOrdemServico.EM_VISTORIA.value,
        "motivo_pendencia": None,
        "valor_dua_real": None,
        "data_prazo_sla": FUTURO_BASE,
        "data_conclusao": None,
        "insumos_baixados": True,
        "dua_repassada": False,
        "responsavel_id": uuid4(),
        "observacoes": None,
        "ocorrido_em": t0,
        "registrado_em": t0,
        "codigo_venda": 401,
        "papel_cliente": "PROPRIETARIO",
        "valor_honorarios": Decimal("150.00"),
        "valor_taxas_detran": Decimal("0.00"),
        "valor_desconto": Decimal("0.00"),
        "valor_total": Decimal("150.00"),
        "status_venda": "CONTRATADO",
        "cliente_id": uuid4(),
        "cliente_nome": "Cliente Sem Taxa",
        "cliente_cpf_cnpj": "52998224725",
        "cliente_telefone": "81999990010",
        "veiculo_id": uuid4(),
        "veiculo_marca_modelo": "Fiat Uno",
        "veiculo_placa": "PEA1B23",
        "veiculo_chassi": "9BD15822586000111",
        "veiculo_renavam": "12345678910",
        "servico_id": uuid4(),
        "servico_nome": "Consulta / Laudo",
        "servico_sla_dias": 5,
        "servico_exige_vistoria": True,
        "agenda_data": None,
        "agenda_turno": None,
        "responsavel_nome": "Operador Recife",
        "sla_atrasado": False,
        "ja_passou_por_vistoria": True,
    }
    os_com_taxa = {
        **os_sem_taxa,
        "id": uuid4(),
        "venda_id": uuid4(),
        "codigo_venda": 402,
        "valor_taxas_detran": Decimal("180.00"),
        "valor_total": Decimal("330.00"),
    }
    _mock_servicos_visao_geral(
        monkeypatch,
        ordens_custom=[os_sem_taxa, os_com_taxa],
        estoque_custom=[],
        titulos_custom=[],
    )

    at = AppTest.from_file(str(PAGE_VISAO_GERAL))
    at.session_state["usuario_autenticado"] = _usuario_teste("OPERADOR")
    at.run(timeout=30)

    assert not at.exception
    df_status = at.dataframe[0].value
    linha_vistoria = df_status[df_status["Status"] == "Em Vistoria"].iloc[0]
    assert int(linha_vistoria["OS Ativas"]) == 2
    assert int(linha_vistoria["Aguardando Repasse DUA"]) == 1
