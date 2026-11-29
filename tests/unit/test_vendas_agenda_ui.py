from __future__ import annotations

from datetime import date, datetime
from decimal import Decimal
from pathlib import Path
from unittest.mock import MagicMock
from uuid import uuid4

import pytest
from streamlit.testing.v1 import AppTest

from src.core.clock import TZ_RECIFE, reset_clock_provider, set_clock_provider
from src.core.exceptions import RegraNegocioError, VagaEsgotadaError

ROOT_DIR = Path(__file__).resolve().parents[2]
PAGE_VENDAS_AGENDA = ROOT_DIR / "src" / "ui" / "pages" / "05_vendas_agenda.py"

DATA_BASE = date(2026, 11, 30)
AGORA_BASE = datetime(2026, 11, 30, 10, 0, 0, tzinfo=TZ_RECIFE)


@pytest.fixture(autouse=True)
def _fixar_relogio():
    set_clock_provider(lambda: AGORA_BASE)
    yield
    reset_clock_provider()


def _usuario_teste(perfil: str = "ADMIN") -> dict:
    return {
        "id": uuid4(),
        "nome": f"Usuário {perfil}",
        "email": f"{perfil.lower()}@ufape.edu.br",
        "perfil": perfil,
        "ativo": True,
    }


def _mock_servicos_vendas(
    monkeypatch,
    *,
    capturar: dict | None = None,
    vendas_custom: list[dict] | None = None,
):
    import streamlit as st

    import src.services.cadastros_service as cad_svc
    import src.services.vendas_service as vendas_svc

    st.cache_data.clear()

    uid_cliente = uuid4()
    uid_veiculo = uuid4()
    uid_srv_a = uuid4()
    uid_srv_b = uuid4()
    uid_vaga_manha = uuid4()
    uid_vaga_tarde = uuid4()
    uid_venda_orc = uuid4()
    uid_venda_cont = uuid4()
    uid_os = uuid4()

    clientes = [
        {
            "id": uid_cliente,
            "tipo_pessoa": "PF",
            "cpf_cnpj": "52998224725",
            "nome_razao_social": "Maria Silva",
            "telefone": "81999990000",
            "email": "maria@exemplo.com",
            "cnh": None,
            "ativo": True,
        }
    ]
    veiculos = [
        {
            "id": uid_veiculo,
            "chassi": "9BWZZZ377VT004251",
            "placa": None,
            "renavam": None,
            "marca_modelo": "VW Polo 0km",
            "ano_modelo": 2026,
            "cor": "Branco",
            "ativo": True,
        }
    ]
    servicos = [
        {
            "id": uid_srv_a,
            "nome": "1º Emplacamento / Registro",
            "descricao": "Registro inicial 0 km",
            "valor_honorario_padrao": Decimal("220.00"),
            "valor_taxa_detran_estimada": Decimal("200.00"),
            "sla_dias_corridos": 7,
            "exige_vistoria": False,
            "total_materiais": 1,
            "ativo": True,
        },
        {
            "id": uid_srv_b,
            "nome": "Transferência de Propriedade",
            "descricao": "Transferência com vistoria",
            "valor_honorario_padrao": Decimal("350.00"),
            "valor_taxa_detran_estimada": Decimal("180.00"),
            "sla_dias_corridos": 10,
            "exige_vistoria": True,
            "total_materiais": 2,
            "ativo": True,
        },
    ]
    vagas = [
        {
            "id": uid_vaga_manha,
            "data_atendimento": date(2026, 11, 30),
            "turno": "MANHA",
            "capacidade_maxima": 5,
            "vagas_ocupadas": 2,
            "vagas_livres": 3,
        },
        {
            "id": uid_vaga_tarde,
            "data_atendimento": date(2026, 12, 1),
            "turno": "TARDE",
            "capacidade_maxima": 4,
            "vagas_ocupadas": 4,
            "vagas_livres": 0,
        },
    ]

    venda_orc = {
        "id": uid_venda_orc,
        "codigo_venda": 101,
        "cliente_id": uid_cliente,
        "papel_cliente": "PROPRIETARIO",
        "veiculo_id": uid_veiculo,
        "servico_id": uid_srv_a,
        "agenda_vaga_id": uid_vaga_manha,
        "valor_honorarios": Decimal("220.00"),
        "valor_taxas_detran": Decimal("200.00"),
        "valor_desconto": Decimal("20.00"),
        "valor_total": Decimal("400.00"),
        "valor_honorarios_liquido": Decimal("200.00"),
        "data_vencimento_recebimento": date(2026, 12, 5),
        "status_venda": "ORCAMENTO",
        "motivo_cancelamento": None,
        "usuario_id": uuid4(),
        "usuario_nome": "Usuário ADMIN",
        "ocorrido_em": AGORA_BASE,
        "contratado_em": None,
        "cancelado_em": None,
        "cancelado_por": None,
        "cancelado_por_nome": None,
        "registrado_em": AGORA_BASE,
        "cliente_nome": "Maria Silva",
        "cliente_cpf_cnpj": "52998224725",
        "cliente_telefone": "81999990000",
        "veiculo_marca_modelo": "VW Polo 0km",
        "veiculo_placa": None,
        "veiculo_chassi": "9BWZZZ377VT004251",
        "veiculo_renavam": None,
        "servico_nome": "1º Emplacamento / Registro",
        "servico_sla_dias": 7,
        "servico_exige_vistoria": False,
        "agenda_data": date(2026, 11, 30),
        "agenda_turno": "MANHA",
        "os_id": None,
        "os_status_atual": None,
        "os_data_prazo_sla": None,
        "os_numero_protocolo_detran": None,
        "os_dua_repassada": None,
        "os_valor_dua_real": None,
        "total_receita_pago": Decimal("0.00"),
        "total_baixas_vinculadas": Decimal("0.00"),
        "titulos": [],
    }
    venda_cont = {
        "id": uid_venda_cont,
        "codigo_venda": 102,
        "cliente_id": uid_cliente,
        "papel_cliente": "COMPRADOR",
        "veiculo_id": uid_veiculo,
        "servico_id": uid_srv_b,
        "agenda_vaga_id": uid_vaga_manha,
        "valor_honorarios": Decimal("350.00"),
        "valor_taxas_detran": Decimal("180.00"),
        "valor_desconto": Decimal("0.00"),
        "valor_total": Decimal("530.00"),
        "valor_honorarios_liquido": Decimal("350.00"),
        "data_vencimento_recebimento": date(2026, 12, 10),
        "status_venda": "CONTRATADO",
        "motivo_cancelamento": None,
        "usuario_id": uuid4(),
        "usuario_nome": "Usuário ADMIN",
        "ocorrido_em": AGORA_BASE,
        "contratado_em": AGORA_BASE,
        "cancelado_em": None,
        "cancelado_por": None,
        "cancelado_por_nome": None,
        "registrado_em": AGORA_BASE,
        "cliente_nome": "Maria Silva",
        "cliente_cpf_cnpj": "52998224725",
        "cliente_telefone": "81999990000",
        "veiculo_marca_modelo": "VW Polo 0km",
        "veiculo_placa": "ABC1D23",
        "veiculo_chassi": "9BWZZZ377VT004251",
        "veiculo_renavam": "12345678901",
        "servico_nome": "Transferência de Propriedade",
        "servico_sla_dias": 10,
        "servico_exige_vistoria": True,
        "agenda_data": date(2026, 11, 30),
        "agenda_turno": "MANHA",
        "os_id": uid_os,
        "os_status_atual": "EM_VISTORIA",
        "os_data_prazo_sla": date(2026, 12, 10),
        "os_numero_protocolo_detran": "PE-2026-0099",
        "os_dua_repassada": False,
        "os_valor_dua_real": None,
        "total_receita_pago": Decimal("350.00"),
        "total_baixas_vinculadas": Decimal("350.00"),
        "titulos": [
            {
                "id": uuid4(),
                "tipo": "RECEITA",
                "natureza": "HONORARIO_SERVICO",
                "descricao": "Honorários - Transferência de Propriedade (Venda #102)",
                "valor_original": Decimal("350.00"),
                "data_vencimento": date(2026, 12, 10),
                "total_pago": Decimal("350.00"),
                "saldo_aberto": Decimal("0.00"),
                "situacao": "PAGO",
                "em_atraso": False,
            },
            {
                "id": uuid4(),
                "tipo": "RECEITA",
                "natureza": "REPASSE_DUA_ENTRADA",
                "descricao": "Taxas Detran/DUA - Transferência de Propriedade (Venda #102)",
                "valor_original": Decimal("180.00"),
                "data_vencimento": date(2026, 12, 10),
                "total_pago": Decimal("0.00"),
                "saldo_aberto": Decimal("180.00"),
                "situacao": "ABERTO",
                "em_atraso": False,
            },
        ],
    }

    vendas_lista = vendas_custom if vendas_custom is not None else [venda_orc, venda_cont]
    vendas_por_id = {str(v["id"]): v for v in vendas_lista}

    def _listar_vagas(data_inicio=None, data_fim=None, *, apenas_com_saldo=False):
        resultado = []
        for v in vagas:
            if data_inicio is not None and v["data_atendimento"] < data_inicio:
                continue
            if data_fim is not None and v["data_atendimento"] > data_fim:
                continue
            if apenas_com_saldo and v["vagas_livres"] <= 0:
                continue
            resultado.append(v)
        return resultado

    def _listar_vendas(status_venda=None, busca=None):
        resultado = []
        for v in vendas_lista:
            if status_venda is not None and v["status_venda"] != status_venda:
                continue
            if busca:
                termo = busca.lower()
                campos = (
                    str(v["codigo_venda"]),
                    v["cliente_nome"],
                    v["servico_nome"],
                    v["veiculo_chassi"],
                    v["veiculo_placa"] or "",
                )
                if not any(termo in c.lower() for c in campos):
                    continue
            resultado.append(v)
        return resultado

    def _obter_venda(venda_id):
        return vendas_por_id[str(venda_id)]

    def _criar_ou_atualizar_vaga(**kwargs):
        if capturar is not None:
            capturar["criar_ou_atualizar_vaga"] = kwargs
        return uuid4()

    def _criar_orcamento(**kwargs):
        if capturar is not None:
            capturar["criar_orcamento"] = kwargs
        return uuid4()

    def _contratar_venda(**kwargs):
        if capturar is not None:
            capturar["contratar_venda"] = kwargs
        return uuid4()

    def _cancelar_venda_ou_os(**kwargs):
        if capturar is not None:
            capturar["cancelar_venda_ou_os"] = kwargs

    monkeypatch.setattr(cad_svc, "listar_clientes", MagicMock(return_value=clientes))
    monkeypatch.setattr(cad_svc, "listar_veiculos", MagicMock(return_value=veiculos))
    monkeypatch.setattr(cad_svc, "listar_servicos", MagicMock(return_value=servicos))
    monkeypatch.setattr(vendas_svc, "listar_vagas", _listar_vagas)
    monkeypatch.setattr(vendas_svc, "listar_vendas", _listar_vendas)
    monkeypatch.setattr(vendas_svc, "obter_venda", _obter_venda)
    monkeypatch.setattr(vendas_svc, "criar_ou_atualizar_vaga", _criar_ou_atualizar_vaga)
    monkeypatch.setattr(vendas_svc, "criar_orcamento", _criar_orcamento)
    monkeypatch.setattr(vendas_svc, "contratar_venda", _contratar_venda)
    monkeypatch.setattr(vendas_svc, "cancelar_venda_ou_os", _cancelar_venda_ou_os)

    return {
        "uid_cliente": uid_cliente,
        "uid_veiculo": uid_veiculo,
        "uid_srv_a": uid_srv_a,
        "uid_srv_b": uid_srv_b,
        "uid_vaga_manha": uid_vaga_manha,
        "uid_vaga_tarde": uid_vaga_tarde,
        "uid_venda_orc": uid_venda_orc,
        "uid_venda_cont": uid_venda_cont,
    }


def test_pagina_vendas_agenda_renderiza_2_abas_e_oculta_vagas_para_operador(monkeypatch):
    _mock_servicos_vendas(monkeypatch)
    at = AppTest.from_file(str(PAGE_VENDAS_AGENDA))
    at.session_state["usuario_autenticado"] = _usuario_teste("OPERADOR")
    at.run(timeout=30)

    assert not at.exception
    assert any(t.value == "📅 Vendas e Agenda" for t in at.title)
    assert [tab.label for tab in at.tabs] == ["Agenda", "Orçamentos e Contratos"]

    aba_agenda = at.tabs[0]
    assert "Salvar Capacidade da Vaga" not in [b.label for b in aba_agenda.button]
    assert any("ADMIN" in info.value for info in aba_agenda.info)

    metricas_agenda = {m.label: m.value for m in aba_agenda.metric}
    assert metricas_agenda["Capacidade da Semana"] == "9"
    assert metricas_agenda["Vagas Ocupadas"] == "6"
    assert metricas_agenda["Vagas Livres"] == "3"


def test_pagina_vendas_agenda_admin_cadastra_ou_atualiza_vaga(monkeypatch):
    capturado: dict = {}
    _mock_servicos_vendas(monkeypatch, capturar=capturado)
    usuario = _usuario_teste("ADMIN")

    at = AppTest.from_file(str(PAGE_VENDAS_AGENDA))
    at.session_state["usuario_autenticado"] = usuario
    at.run(timeout=30)
    assert not at.exception

    aba_agenda = at.tabs[0]
    di_data = next(d for d in aba_agenda.date_input if "Data de atendimento" in d.label)
    di_data.set_value(date(2026, 12, 2))
    sel_turno = next(s for s in aba_agenda.selectbox if "Turno" in s.label)
    sel_turno.set_value("Tarde")
    ni_cap = next(n for n in aba_agenda.number_input if "Capacidade máxima" in n.label)
    ni_cap.set_value(8)

    btn_salvar = next(b for b in aba_agenda.button if b.label == "Salvar Capacidade da Vaga")
    btn_salvar.click().run(timeout=30)

    assert not at.exception
    assert capturado["criar_ou_atualizar_vaga"] == {
        "data_atendimento": date(2026, 12, 2),
        "turno": "TARDE",
        "capacidade_maxima": 8,
        "usuario_id": usuario["id"],
    }
    assert any("sucesso" in s.value.lower() for s in at.success)


def test_pagina_vendas_agenda_prefill_catalogo_desconto_editavel_e_criar_orcamento(monkeypatch):
    capturado: dict = {}
    ids = _mock_servicos_vendas(monkeypatch, capturar=capturado)
    usuario = _usuario_teste("OPERADOR")

    at = AppTest.from_file(str(PAGE_VENDAS_AGENDA))
    at.session_state["usuario_autenticado"] = usuario
    at.run(timeout=30)
    assert not at.exception

    aba_vendas = at.tabs[1]
    ni_hon = next(n for n in aba_vendas.number_input if "Honorários" in n.label)
    ni_tax = next(n for n in aba_vendas.number_input if "Taxas Detran" in n.label)
    assert ni_hon.value == 220.0
    assert ni_tax.value == 200.0

    # Seleciona outro serviço -> pré-preenche honorários e taxas via session_state
    sel_srv = next(s for s in aba_vendas.selectbox if s.label == "Serviço *")
    opcao_srv_b = next(opt for opt in sel_srv.options if "Transferência de Propriedade" in opt)
    sel_srv.set_value(opcao_srv_b)
    at.run(timeout=30)
    assert not at.exception

    aba_vendas = at.tabs[1]
    ni_hon = next(n for n in aba_vendas.number_input if "Honorários" in n.label)
    ni_tax = next(n for n in aba_vendas.number_input if "Taxas Detran" in n.label)
    assert ni_hon.value == 350.0
    assert ni_tax.value == 180.0

    # Edita desconto, escolhe papel e seleciona vaga futura disponível
    ni_desc = next(n for n in aba_vendas.number_input if "Desconto" in n.label)
    ni_desc.set_value(50.0)
    sel_papel = next(s for s in aba_vendas.selectbox if s.label == "Papel do cliente *")
    sel_papel.set_value("Comprador")
    sel_vaga = next(s for s in aba_vendas.selectbox if "Vaga na agenda" in s.label)
    assert "Sem agendamento (balcão)" in sel_vaga.options
    opcao_vaga = next(opt for opt in sel_vaga.options if "30/11/2026" in opt)
    sel_vaga.set_value(opcao_vaga)
    at.run(timeout=30)

    aba_vendas = at.tabs[1]
    metricas = {m.label: m.value for m in aba_vendas.metric}
    assert metricas["Valor Líquido do Orçamento"] == "R$ 480,00"

    btn_criar = next(b for b in aba_vendas.button if b.label == "Criar Orçamento")
    btn_criar.click().run(timeout=30)

    assert not at.exception
    payload = capturado["criar_orcamento"]
    assert payload["cliente_id"] == str(ids["uid_cliente"])
    assert payload["papel_cliente"] == "COMPRADOR"
    assert payload["veiculo_id"] == str(ids["uid_veiculo"])
    assert payload["servico_id"] == str(ids["uid_srv_b"])
    assert payload["agenda_vaga_id"] == str(ids["uid_vaga_manha"])
    assert payload["valor_honorarios"] == Decimal("350.00")
    assert payload["valor_taxas_detran"] == Decimal("180.00")
    assert payload["valor_desconto"] == Decimal("50.00")
    assert payload["data_vencimento_recebimento"] == DATA_BASE
    assert payload["usuario_id"] == usuario["id"]
    assert payload["ocorrido_em"].tzinfo is not None


def test_pagina_vendas_agenda_contratar_comprovante_e_erros_dominio(monkeypatch):
    import src.services.vendas_service as vendas_svc

    capturado: dict = {}
    ids = _mock_servicos_vendas(monkeypatch, capturar=capturado)
    usuario = _usuario_teste("OPERADOR")

    at = AppTest.from_file(str(PAGE_VENDAS_AGENDA))
    at.session_state["usuario_autenticado"] = usuario
    at.run(timeout=30)
    assert not at.exception

    aba_vendas = at.tabs[1]
    textos_comprovante = "\n".join(m.value for m in aba_vendas.markdown)
    assert "Resumo / Comprovante do Contrato" in textos_comprovante
    assert "#101" in textos_comprovante
    assert "0 km (sem placa)" in textos_comprovante
    assert "9BWZZZ377VT004251" in textos_comprovante
    assert "7 dia(s)" in textos_comprovante

    # Contrata orçamento selecionado
    btn_contratar = next(b for b in aba_vendas.button if b.label == "Contratar")
    btn_contratar.click().run(timeout=30)

    assert not at.exception
    assert capturado["contratar_venda"]["venda_id"] == str(ids["uid_venda_orc"])
    assert capturado["contratar_venda"]["usuario_id"] == usuario["id"]
    assert capturado["contratar_venda"]["ocorrido_em"].tzinfo is not None

    # Simula VagaEsgotadaError ao contratar -> st.error amigável
    monkeypatch.setattr(
        vendas_svc,
        "contratar_venda",
        MagicMock(side_effect=VagaEsgotadaError("Vaga esgotada para 30/11/2026 (MANHA).")),
    )
    btn_contratar = next(b for b in at.tabs[1].button if b.label == "Contratar")
    btn_contratar.click().run(timeout=30)
    assert not at.exception
    assert any("Vaga esgotada" in e.value for e in at.error)

    # Simula RegraNegocioError ao criar orçamento -> st.error amigável
    monkeypatch.setattr(
        vendas_svc,
        "criar_orcamento",
        MagicMock(
            side_effect=RegraNegocioError(
                "O valor do desconto não pode ser maior que o valor dos honorários."
            )
        ),
    )
    btn_criar = next(b for b in at.tabs[1].button if b.label == "Criar Orçamento")
    btn_criar.click().run(timeout=30)
    assert not at.exception
    assert any("desconto" in e.value.lower() for e in at.error)


def test_pagina_vendas_agenda_cancelar_e_exibir_os_titulos_e_aviso_baixas(monkeypatch):
    capturado: dict = {}
    ids = _mock_servicos_vendas(monkeypatch, capturar=capturado)
    usuario = _usuario_teste("OPERADOR")

    at = AppTest.from_file(str(PAGE_VENDAS_AGENDA))
    at.session_state["usuario_autenticado"] = usuario
    at.run(timeout=30)
    assert not at.exception

    aba_vendas = at.tabs[1]
    sel_motivo = next(s for s in aba_vendas.selectbox if "Motivo do cancelamento" in s.label)
    sel_motivo.set_value("Documentação irregular")
    btn_cancelar = next(b for b in aba_vendas.button if b.label == "Cancelar")
    btn_cancelar.click().run(timeout=30)

    assert not at.exception
    assert capturado["cancelar_venda_ou_os"]["venda_id"] == str(ids["uid_venda_orc"])
    assert capturado["cancelar_venda_ou_os"]["motivo_cancelamento"] == "DOCUMENTACAO_IRREGULAR"
    assert capturado["cancelar_venda_ou_os"]["usuario_id"] == usuario["id"]

    # Filtra para CONTRATADO e verifica comprovante com OS, títulos e aviso de baixas vinculadas
    sel_status = next(s for s in at.tabs[1].selectbox if s.label == "Status")
    assert sel_status.options == ["Todos", "ORCAMENTO", "CONTRATADO", "CANCELADO"]
    sel_status.set_value("CONTRATADO")
    at.run(timeout=30)

    assert not at.exception
    aba_vendas = at.tabs[1]
    textos_comprovante = "\n".join(m.value for m in aba_vendas.markdown)
    assert "#102" in textos_comprovante
    assert "Em Vistoria" in textos_comprovante
    assert "PE-2026-0099" in textos_comprovante
    assert "Títulos Financeiros Vinculados" in textos_comprovante
    assert any("baixas financeiras vinculadas" in w.value.lower() for w in aba_vendas.warning)


def test_pagina_vendas_agenda_filtros_busca_e_venda_cancelada(monkeypatch):
    ids = _mock_servicos_vendas(monkeypatch)
    usuario = _usuario_teste("OPERADOR")

    import src.services.vendas_service as vendas_svc

    detalhe_cancelado = {
        **vendas_svc.obter_venda(ids["uid_venda_orc"]),
        "codigo_venda": 103,
        "status_venda": "CANCELADO",
        "motivo_cancelamento": "ERRO_LANCAMENTO",
        "cancelado_em": AGORA_BASE,
        "cancelado_por_nome": "Usuário ADMIN",
    }
    monkeypatch.setattr(
        vendas_svc,
        "listar_vendas",
        lambda status_venda=None, busca=None: (
            [detalhe_cancelado] if status_venda == "CANCELADO" or busca == "103" else []
        ),
    )
    monkeypatch.setattr(vendas_svc, "obter_venda", lambda venda_id: detalhe_cancelado)

    at = AppTest.from_file(str(PAGE_VENDAS_AGENDA))
    at.session_state["usuario_autenticado"] = usuario
    at.run(timeout=30)
    assert not at.exception

    # Busca textual encontra #103 cancelada e não exibe botões Contratar ou Cancelar
    ti_busca = next(t for t in at.tabs[1].text_input if t.label == "Buscar venda")
    ti_busca.set_value("103")
    at.run(timeout=30)

    assert not at.exception
    aba_vendas = at.tabs[1]
    botoes = [b.label for b in aba_vendas.button]
    assert "Contratar" not in botoes
    assert "Cancelar" not in botoes
    assert any("Erro de lançamento" in c.value for c in aba_vendas.caption)
