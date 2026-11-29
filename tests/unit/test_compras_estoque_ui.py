from __future__ import annotations

from datetime import date, datetime
from decimal import Decimal
from pathlib import Path
from unittest.mock import MagicMock
from uuid import uuid4

from streamlit.testing.v1 import AppTest

from src.core.clock import TZ_RECIFE
from src.core.exceptions import EstoqueInsuficienteError

ROOT_DIR = Path(__file__).resolve().parents[2]
PAGE_COMPRAS = ROOT_DIR / "src" / "ui" / "pages" / "03_compras.py"
PAGE_ESTOQUE = ROOT_DIR / "src" / "ui" / "pages" / "04_estoque.py"


def _usuario_teste(perfil: str = "ADMIN") -> dict:
    return {
        "id": uuid4(),
        "nome": f"Usuário {perfil}",
        "email": f"{perfil.lower()}@ufape.edu.br",
        "perfil": perfil,
        "ativo": True,
    }


def _mock_servicos_compras(monkeypatch, *, capturar: dict | None = None):
    import streamlit as st

    import src.services.cadastros_service as cad_svc
    import src.services.compras_service as comp_svc

    st.cache_data.clear()

    uid_forn = uuid4()
    uid_insumo = uuid4()
    uid_compra = uuid4()
    agora_dt = datetime(2026, 11, 29, 15, 0, 0, tzinfo=TZ_RECIFE)

    fornecedores = [
        {
            "id": uid_forn,
            "nome_fantasia": "Papelaria Recife",
            "cnpj_cpf": None,
            "telefone": "8133330000",
            "categoria": "Papelaria",
            "ativo": True,
        }
    ]
    insumos = [
        {
            "id": uid_insumo,
            "nome": "Capa de processo",
            "categoria": "Papelaria",
            "unidade_medida": "un",
            "localizacao": "Armário 1 - Prateleira A",
            "saldo_atual": Decimal("10.00"),
            "estoque_minimo": Decimal("20.00"),
            "custo_medio_atual": Decimal("2.0000"),
            "ativo": True,
        }
    ]
    compras = [
        {
            "id": uid_compra,
            "fornecedor_id": None,
            "fornecedor_nome": None,
            "compra_avulsa": True,
            "local_compra_avulsa": "Kalunga Recife",
            "numero_documento": "NF-10",
            "pago_a_vista": False,
            "forma_pagamento": None,
            "data_vencimento": date(2026, 12, 10),
            "valor_total": Decimal("20.00"),
            "status": "CONFIRMADA",
            "observacao": None,
            "usuario_id": uuid4(),
            "usuario_nome": "Usuário ADMIN",
            "ocorrido_em": agora_dt,
            "confirmado_em": agora_dt,
            "cancelado_em": None,
            "cancelado_por": None,
            "cancelado_por_nome": None,
            "registrado_em": agora_dt,
            "titulo_id": uuid4(),
            "titulo_situacao": "ABERTO",
            "total_pago": Decimal("0.00"),
            "saldo_aberto": Decimal("20.00"),
        }
    ]
    detalhe = {
        **compras[0],
        "itens": [
            {
                "id": uuid4(),
                "compra_id": uid_compra,
                "insumo_id": uid_insumo,
                "insumo_nome": "Capa de processo",
                "unidade_medida": "un",
                "localizacao": "Armário 1 - Prateleira A",
                "quantidade": Decimal("10.00"),
                "custo_unitario": Decimal("2.0000"),
                "subtotal": Decimal("20.00"),
            }
        ],
    }

    monkeypatch.setattr(cad_svc, "listar_fornecedores", MagicMock(return_value=fornecedores))
    monkeypatch.setattr(cad_svc, "listar_insumos", MagicMock(return_value=insumos))
    monkeypatch.setattr(comp_svc, "listar_compras", MagicMock(return_value=compras))
    monkeypatch.setattr(comp_svc, "obter_compra", MagicMock(return_value=detalhe))

    def _registrar_confirmar(**kwargs):
        if capturar is not None:
            capturar["registrar_e_confirmar_compra"] = kwargs
        return uuid4()

    monkeypatch.setattr(comp_svc, "registrar_e_confirmar_compra", _registrar_confirmar)
    monkeypatch.setattr(comp_svc, "criar_compra_aberta", MagicMock(return_value=uuid4()))
    monkeypatch.setattr(comp_svc, "confirmar_compra", MagicMock(return_value=None))
    monkeypatch.setattr(comp_svc, "cancelar_compra", MagicMock(return_value=None))
    return {"uid_insumo": uid_insumo, "uid_forn": uid_forn, "uid_compra": uid_compra}


def _mock_servicos_estoque(monkeypatch, *, capturar: dict | None = None):
    import streamlit as st

    import src.services.estoque_service as est_svc

    st.cache_data.clear()

    uid_insumo = uuid4()
    uid_insumo_inativo = uuid4()
    agora_dt = datetime(2026, 11, 29, 15, 0, 0, tzinfo=TZ_RECIFE)
    posicao_ativos = [
        {
            "id": uid_insumo,
            "nome": "Toner impressora",
            "categoria": "Informática",
            "unidade_medida": "un",
            "localizacao": "Armário 2 - Prateleira B",
            "saldo_atual": Decimal("1.00"),
            "estoque_minimo": Decimal("1.00"),
            "custo_medio_atual": Decimal("120.0000"),
            "ativo": True,
            "estoque_critico": True,
            "valor_estoque": Decimal("120.00"),
            "atualizado_em": agora_dt,
        }
    ]
    posicao_todos = [
        *posicao_ativos,
        {
            "id": uid_insumo_inativo,
            "nome": "Carimbo antigo",
            "categoria": "Papelaria",
            "unidade_medida": "un",
            "localizacao": "Gaveta 3",
            "saldo_atual": Decimal("0.00"),
            "estoque_minimo": Decimal("0.00"),
            "custo_medio_atual": Decimal("15.0000"),
            "ativo": False,
            "estoque_critico": False,
            "valor_estoque": Decimal("0.00"),
            "atualizado_em": agora_dt,
        },
    ]
    extrato = [
        {
            "id": uuid4(),
            "seq": 1,
            "insumo_id": uid_insumo,
            "insumo_nome": "Toner impressora",
            "unidade_medida": "un",
            "localizacao": "Armário 2 - Prateleira B",
            "tipo": "ENTRADA_COMPRA",
            "quantidade": Decimal("1.00"),
            "custo_unitario_momento": Decimal("120.0000"),
            "saldo_anterior": Decimal("0.00"),
            "saldo_posterior": Decimal("1.00"),
            "origem_tipo": "COMPRA",
            "origem_id": uuid4(),
            "motivo": None,
            "usuario_id": uuid4(),
            "usuario_nome": "Usuário ADMIN",
            "ocorrido_em": agora_dt,
            "registrado_em": agora_dt,
        }
    ]

    def _listar_posicao(*, apenas_criticos=False, apenas_ativos=True):
        base = posicao_ativos if apenas_ativos else posicao_todos
        return [i for i in base if not apenas_criticos or i["estoque_critico"]]

    monkeypatch.setattr(est_svc, "listar_posicao_estoque", _listar_posicao)
    monkeypatch.setattr(est_svc, "listar_extrato_estoque", MagicMock(return_value=extrato))

    def _consumo(**kwargs):
        if capturar is not None:
            capturar["registrar_consumo_interno"] = kwargs
        return uuid4()

    def _ajuste(**kwargs):
        if capturar is not None:
            capturar["registrar_ajuste_inventario"] = kwargs
        return uuid4()

    monkeypatch.setattr(est_svc, "registrar_consumo_interno", _consumo)
    monkeypatch.setattr(est_svc, "registrar_ajuste_inventario", _ajuste)
    return {"uid_insumo": uid_insumo, "uid_insumo_inativo": uid_insumo_inativo}


def test_pagina_compras_avulsa_adiciona_item_e_registra_compra(monkeypatch):
    capturado: dict = {}
    ids = _mock_servicos_compras(monkeypatch, capturar=capturado)

    at = AppTest.from_file(str(PAGE_COMPRAS))
    at.session_state["usuario_autenticado"] = _usuario_teste("ADMIN")
    at.run(timeout=30)

    assert not at.exception
    assert [tab.label for tab in at.tabs] == ["Nova Compra", "Histórico e Cancelamento"]

    # Alterna para Compra Avulsa (Comércio Local)
    radio_origem = next(r for r in at.radio if r.label == "Origem da compra")
    radio_origem.set_value("Compra Avulsa (Comércio Local)")
    at.run(timeout=30)

    texto_local = next(t for t in at.text_input if "Local da compra avulsa" in t.label)
    texto_local.set_value("Papelaria Boa Viagem")

    # Adiciona um item pelo formulário
    btn_add = next(b for b in at.button if b.label == "Adicionar Item")
    btn_add.click()
    at.run(timeout=30)
    assert not at.exception

    # Clica em Registrar e Confirmar Compra
    btn_confirm = next(b for b in at.button if b.label == "Registrar e Confirmar Compra")
    btn_confirm.click()
    at.run(timeout=30)

    assert not at.exception
    assert "registrar_e_confirmar_compra" in capturado
    payload = capturado["registrar_e_confirmar_compra"]
    assert payload["compra_avulsa"] is True
    assert payload["local_compra_avulsa"] == "Papelaria Boa Viagem"
    assert len(payload["itens"]) == 1
    assert payload["itens"][0]["insumo_id"] == str(ids["uid_insumo"])


def test_pagina_compras_operador_nao_ve_cancelamento_de_confirmada(monkeypatch):
    _mock_servicos_compras(monkeypatch)
    at = AppTest.from_file(str(PAGE_COMPRAS))
    at.session_state["usuario_autenticado"] = _usuario_teste("OPERADOR")
    at.run(timeout=30)

    assert not at.exception
    labels_botoes = [b.label for b in at.button]
    assert "Cancelar Compra Confirmada" not in labels_botoes
    assert any("ADMIN" in info.value for info in at.info)


def test_pagina_estoque_exibe_alerta_critico_e_bloqueia_ajuste_para_operador(monkeypatch):
    _mock_servicos_estoque(monkeypatch)
    at = AppTest.from_file(str(PAGE_ESTOQUE))
    at.session_state["usuario_autenticado"] = _usuario_teste("OPERADOR")
    at.run(timeout=30)

    assert not at.exception
    assert any("Estoque Crítico" in w.value for w in at.warning)
    assert any("ADMIN" in i.value for i in at.info)
    labels_botoes = [b.label for b in at.button]
    assert "Registrar Ajuste de Inventário" not in labels_botoes


def test_pagina_estoque_admin_registra_consumo_ajuste_e_trata_erro_dominio(monkeypatch):
    capturado: dict = {}
    ids = _mock_servicos_estoque(monkeypatch, capturar=capturado)

    at = AppTest.from_file(str(PAGE_ESTOQUE))
    at.session_state["usuario_autenticado"] = _usuario_teste("ADMIN")
    at.run(timeout=30)
    assert not at.exception

    # Submete Ajuste de Inventário
    motivo_aj = next(t for t in at.text_input if "Motivo do ajuste" in t.label)
    motivo_aj.set_value("Contagem mensal")
    btn_aj = next(b for b in at.button if b.label == "Registrar Ajuste de Inventário")
    btn_aj.click()
    at.run(timeout=30)

    assert not at.exception
    assert "registrar_ajuste_inventario" in capturado
    assert capturado["registrar_ajuste_inventario"]["insumo_id"] == str(ids["uid_insumo"])
    assert capturado["registrar_ajuste_inventario"]["motivo"] == "Contagem mensal"

    # Simula erro de estoque insuficiente no consumo interno -> exibe st.error amigável
    import src.services.estoque_service as est_svc

    monkeypatch.setattr(
        est_svc,
        "registrar_consumo_interno",
        MagicMock(side_effect=EstoqueInsuficienteError("Saldo insuficiente para consumo.")),
    )
    btn_cons = next(b for b in at.button if b.label == "Registrar Consumo Interno")
    btn_cons.click()
    at.run(timeout=30)

    assert not at.exception
    assert any("Saldo insuficiente" in e.value for e in at.error)

    # Filtro do extrato deve incluir insumo inativo com histórico
    sel_extrato = next(s for s in at.selectbox if s.label == "Filtrar extrato por insumo")
    assert "Carimbo antigo [Inativo]" in sel_extrato.options
