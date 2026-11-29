from __future__ import annotations

import ast
import re
from datetime import datetime
from decimal import Decimal
from pathlib import Path
from unittest.mock import MagicMock
from uuid import uuid4

from streamlit.testing.v1 import AppTest

from src.core.clock import TZ_RECIFE
from src.core.exceptions import RegraNegocioError

ROOT_DIR = Path(__file__).resolve().parents[2]
UI_DIR = ROOT_DIR / "src" / "ui"
PAGE_CADASTROS = UI_DIR / "pages" / "02_cadastros.py"


def test_camada_ui_nao_contem_sql_nem_importa_psycopg():
    padrao_sql = re.compile(r"\b(SELECT|INSERT|UPDATE|DELETE|CREATE|DROP|ALTER|TRUNCATE)\b", re.I)

    for arquivo in UI_DIR.rglob("*.py"):
        conteudo = arquivo.read_text(encoding="utf-8")
        arvore = ast.parse(conteudo, filename=str(arquivo))

        for node in ast.walk(arvore):
            if isinstance(node, ast.Import):
                for alias in node.names:
                    assert not alias.name.startswith("psycopg"), f"psycopg importado em {arquivo}"
            elif isinstance(node, ast.ImportFrom) and node.module:
                assert not node.module.startswith("psycopg"), f"psycopg importado em {arquivo}"
                assert not node.module.startswith("src.db"), f"src.db importado em {arquivo}"
            elif isinstance(node, ast.Constant) and isinstance(node.value, str):
                texto = node.value.strip()
                if padrao_sql.search(texto) and any(
                    kw in texto.upper()
                    for kw in (" FROM ", " INTO ", " SET ", " WHERE ", " TABLE ")
                ):
                    raise AssertionError(f"Possível SQL literal encontrado em {arquivo}: {texto!r}")


def _mock_servicos_cadastros(monkeypatch, *, capturar_escritas: dict | None = None):
    import streamlit as st

    import src.services.cadastros_service as svc

    st.cache_data.clear()

    uid_cliente = uuid4()
    uid_veiculo = uuid4()
    uid_insumo = uuid4()
    uid_fornecedor = uuid4()
    uid_servico = uuid4()
    agora_dt = datetime(2026, 11, 29, 15, 0, 0, tzinfo=TZ_RECIFE)

    clientes = [
        {
            "id": uid_cliente,
            "tipo_pessoa": "PF",
            "cpf_cnpj": "52998224725",
            "nome_razao_social": "Maria Teste",
            "telefone": "81999990000",
            "email": "maria@teste.com",
            "cnh": None,
            "ativo": True,
            "criado_por": uuid4(),
            "registrado_em": agora_dt,
            "atualizado_por": None,
            "atualizado_em": None,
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
            "criado_por": uuid4(),
            "registrado_em": agora_dt,
            "atualizado_por": None,
            "atualizado_em": None,
        }
    ]
    insumos = [
        {
            "id": uid_insumo,
            "nome": "Capa de processo",
            "categoria": "Papelaria",
            "unidade_medida": "un",
            "localizacao": "Armário 1",
            "saldo_atual": Decimal("10.00"),
            "estoque_minimo": Decimal("5.00"),
            "custo_medio_atual": Decimal("2.5000"),
            "ativo": True,
            "criado_por": uuid4(),
            "registrado_em": agora_dt,
            "atualizado_por": None,
            "atualizado_em": None,
        }
    ]
    fornecedores = [
        {
            "id": uid_fornecedor,
            "nome_fantasia": "Papelaria Central",
            "cnpj_cpf": "11222333000181",
            "telefone": "8133330000",
            "categoria": "Papelaria",
            "ativo": True,
            "criado_por": uuid4(),
            "registrado_em": agora_dt,
            "atualizado_por": None,
            "atualizado_em": None,
        }
    ]
    servicos = [
        {
            "id": uid_servico,
            "nome": "1º Emplacamento / Registro",
            "descricao": "Registro inicial",
            "valor_honorario_padrao": Decimal("220.00"),
            "valor_taxa_detran_estimada": Decimal("200.00"),
            "sla_dias_corridos": 7,
            "exige_vistoria": False,
            "total_materiais": 1,
            "ativo": True,
            "criado_por": uuid4(),
            "registrado_em": agora_dt,
            "atualizado_por": None,
            "atualizado_em": None,
        }
    ]
    materiais = [
        {
            "id": uuid4(),
            "servico_id": uid_servico,
            "insumo_id": uid_insumo,
            "insumo_nome": "Capa de processo",
            "unidade_medida": "un",
            "insumo_ativo": True,
            "quantidade_padrao": Decimal("1.00"),
        }
    ]

    monkeypatch.setattr(svc, "listar_clientes", lambda apenas_ativos=True, busca=None: clientes)
    monkeypatch.setattr(svc, "listar_veiculos", lambda apenas_ativos=True, busca=None: veiculos)
    monkeypatch.setattr(svc, "listar_insumos", lambda apenas_ativos=True, busca=None: insumos)
    monkeypatch.setattr(
        svc, "listar_fornecedores", lambda apenas_ativos=True, busca=None: fornecedores
    )
    monkeypatch.setattr(svc, "listar_servicos", lambda apenas_ativos=True, busca=None: servicos)
    monkeypatch.setattr(svc, "listar_materiais_servico", lambda servico_id: materiais)

    def _criar_cliente(**kwargs):
        if capturar_escritas is not None:
            capturar_escritas["criar_cliente"] = kwargs
        return uuid4()

    def _criar_veiculo(**kwargs):
        if capturar_escritas is not None:
            capturar_escritas["criar_veiculo"] = kwargs
        return uuid4()

    monkeypatch.setattr(svc, "criar_cliente", _criar_cliente)
    monkeypatch.setattr(svc, "criar_veiculo", _criar_veiculo)
    monkeypatch.setattr(svc, "atualizar_cliente", MagicMock(return_value=clientes[0]))
    monkeypatch.setattr(svc, "alterar_status_cliente", MagicMock(return_value=clientes[0]))
    monkeypatch.setattr(svc, "atualizar_veiculo", MagicMock(return_value=veiculos[0]))
    monkeypatch.setattr(svc, "alterar_status_veiculo", MagicMock(return_value=veiculos[0]))
    monkeypatch.setattr(svc, "criar_insumo", MagicMock(return_value=uuid4()))
    monkeypatch.setattr(svc, "atualizar_insumo", MagicMock(return_value=insumos[0]))
    monkeypatch.setattr(svc, "alterar_status_insumo", MagicMock(return_value=insumos[0]))
    monkeypatch.setattr(svc, "criar_fornecedor", MagicMock(return_value=uuid4()))
    monkeypatch.setattr(svc, "atualizar_fornecedor", MagicMock(return_value=fornecedores[0]))
    monkeypatch.setattr(svc, "alterar_status_fornecedor", MagicMock(return_value=fornecedores[0]))
    monkeypatch.setattr(svc, "criar_servico", MagicMock(return_value=uuid4()))
    monkeypatch.setattr(svc, "atualizar_servico", MagicMock(return_value=servicos[0]))
    monkeypatch.setattr(svc, "alterar_status_servico", MagicMock(return_value=servicos[0]))
    monkeypatch.setattr(svc, "definir_materiais_servico", MagicMock(return_value=materiais))
    return {
        "uid_cliente": uid_cliente,
        "uid_veiculo": uid_veiculo,
        "uid_insumo": uid_insumo,
        "uid_fornecedor": uid_fornecedor,
        "uid_servico": uid_servico,
    }


def test_pagina_cadastros_renderiza_5_abas_e_oculta_edicao_catalogo_para_operador(monkeypatch):
    _mock_servicos_cadastros(monkeypatch)
    at = AppTest.from_file(str(PAGE_CADASTROS))
    at.session_state["usuario_autenticado"] = {
        "id": uuid4(),
        "nome": "Operador Detran",
        "email": "operador@ufape.edu.br",
        "perfil": "OPERADOR",
        "ativo": True,
    }
    at.run(timeout=30)

    assert not at.exception
    assert [tab.label for tab in at.tabs] == [
        "Clientes",
        "Veículos",
        "Insumos",
        "Fornecedores",
        "Catálogo de Serviços",
    ]
    assert any("ADMIN" in info.value for info in at.info)
    # Operador não deve ver botão de salvar novo serviço na aba Catálogo
    labels_botoes = [btn.label for btn in at.button]
    assert "Cadastrar Serviço" not in labels_botoes
    assert "Salvar Alterações do Serviço" not in labels_botoes


def test_pagina_cadastros_admin_ve_edicao_catalogo_e_exibe_erro_amigavel(monkeypatch):
    capturado: dict = {}
    _mock_servicos_cadastros(monkeypatch, capturar_escritas=capturado)

    import src.services.cadastros_service as svc

    monkeypatch.setattr(
        svc,
        "criar_cliente",
        MagicMock(side_effect=RegraNegocioError("CPF inválido.")),
    )

    at = AppTest.from_file(str(PAGE_CADASTROS))
    at.session_state["usuario_autenticado"] = {
        "id": uuid4(),
        "nome": "Admin Detran",
        "email": "admin@ufape.edu.br",
        "perfil": "ADMIN",
        "ativo": True,
    }
    at.run(timeout=30)

    assert not at.exception
    labels_botoes = [btn.label for btn in at.button]
    assert "Cadastrar Serviço" in labels_botoes

    # Submete formulário de novo cliente e verifica tratamento amigável de RegraNegocioError
    btn_novo_cliente = next(b for b in at.button if b.label == "Cadastrar Cliente")
    btn_novo_cliente.click().run(timeout=30)
    assert not at.exception
    assert any("CPF inválido." in err.value for err in at.error)


def test_pagina_cadastros_passo_2_cadastra_cliente_e_veiculo_zero_km_sem_placa(monkeypatch):
    capturado: dict = {}
    _mock_servicos_cadastros(monkeypatch, capturar_escritas=capturado)
    uid_ator = uuid4()

    at = AppTest.from_file(str(PAGE_CADASTROS))
    at.session_state["usuario_autenticado"] = {
        "id": uid_ator,
        "nome": "Operador Passo 2",
        "email": "op@ufape.edu.br",
        "perfil": "OPERADOR",
        "ativo": True,
    }
    at.run(timeout=30)
    assert not at.exception

    tab_clientes = at.tabs[0]
    expander_novo_cliente = tab_clientes.expander[0]
    inputs_cliente = {ti.label: ti for ti in expander_novo_cliente.text_input}
    inputs_cliente["CPF ou CNPJ *"].input("529.982.247-25")
    inputs_cliente["Nome / Razão Social *"].input("João Zero Km")
    inputs_cliente["Telefone *"].input("81999991234")
    inputs_cliente["E-mail"].input("Joao@Exemplo.COM")
    btn_cliente = next(b for b in expander_novo_cliente.button if b.label == "Cadastrar Cliente")
    btn_cliente.click().run(timeout=30)

    assert not at.exception
    assert capturado["criar_cliente"] == {
        "tipo_pessoa": "PF",
        "cpf_cnpj": "529.982.247-25",
        "nome_razao_social": "João Zero Km",
        "telefone": "81999991234",
        "email": "Joao@Exemplo.COM",
        "cnh": None,
        "usuario_id": uid_ator,
    }

    tab_veiculos = at.tabs[1]
    expander_novo_veiculo = tab_veiculos.expander[0]
    inputs_veiculo = {ti.label: ti for ti in expander_novo_veiculo.text_input}
    inputs_veiculo["Chassi *"].input("9BWZZZ377VT009999")
    inputs_veiculo["Marca / Modelo *"].input("Fiat Pulse 0km")
    btn_veiculo = next(b for b in expander_novo_veiculo.button if b.label == "Cadastrar Veículo")
    btn_veiculo.click().run(timeout=30)

    assert not at.exception
    assert capturado["criar_veiculo"] == {
        "chassi": "9BWZZZ377VT009999",
        "marca_modelo": "Fiat Pulse 0km",
        "placa": None,
        "renavam": None,
        "ano_modelo": None,
        "cor": None,
        "usuario_id": uid_ator,
    }


def test_pagina_cadastros_kit_quantidade_vazia_nao_crasha_e_rotaciona_chave(monkeypatch):
    import streamlit as st

    import src.services.cadastros_service as svc

    ids = _mock_servicos_cadastros(monkeypatch)
    # Simula a normalização real de quantidade para verificar tratamento na UI
    from src.domain.validators import normalizar_decimal

    def _definir_com_validacao(servico_id, materiais, *, usuario_id):
        return [
            {
                "insumo_id": m["insumo_id"],
                "quantidade_padrao": normalizar_decimal(
                    m["quantidade_padrao"],
                    nome_campo="Quantidade padrão",
                    casas=2,
                    permitir_zero=False,
                ),
            }
            for m in materiais
        ]

    spy_definir = MagicMock(side_effect=_definir_com_validacao)
    monkeypatch.setattr(svc, "definir_materiais_servico", spy_definir)

    # 1) Simula célula Quantidade limpa (None) com Usar=True no data_editor
    monkeypatch.setattr(
        st,
        "data_editor",
        lambda *args, **kwargs: [
            {
                "insumo_id": str(ids["uid_insumo"]),
                "Usar": True,
                "Insumo": "Capa de processo",
                "Unidade": "un",
                "Quantidade": None,
            }
        ],
    )

    at = AppTest.from_file(str(PAGE_CADASTROS))
    at.session_state["usuario_autenticado"] = {
        "id": uuid4(),
        "nome": "Admin Kit",
        "email": "admin@ufape.edu.br",
        "perfil": "ADMIN",
        "ativo": True,
    }
    at.run(timeout=30)

    btn_kit = next(b for b in at.tabs[4].button if b.label == "Salvar Kit de Materiais")
    btn_kit.click().run(timeout=30)
    assert not at.exception
    assert any("Quantidade padrão" in err.value for err in at.error)

    # 2) Agora simula quantidade válida e verifica rotação de versão da chave do editor
    monkeypatch.setattr(
        st,
        "data_editor",
        lambda *args, **kwargs: [
            {
                "insumo_id": str(ids["uid_insumo"]),
                "Usar": True,
                "Insumo": "Capa de processo",
                "Unidade": "un",
                "Quantidade": 3.5,
            }
        ],
    )
    btn_kit = next(b for b in at.tabs[4].button if b.label == "Salvar Kit de Materiais")
    btn_kit.click().run(timeout=30)
    assert not at.exception
    assert at.session_state[f"_kit_ver_{ids['uid_servico']}"] == 1


def test_pagina_cadastros_editar_veiculo_limpar_ano_e_inativar_cliente(monkeypatch):
    import src.services.cadastros_service as svc

    ids = _mock_servicos_cadastros(monkeypatch)
    spy_veiculo = MagicMock(return_value={})
    spy_status = MagicMock(return_value={})
    monkeypatch.setattr(svc, "atualizar_veiculo", spy_veiculo)
    monkeypatch.setattr(svc, "alterar_status_cliente", spy_status)

    uid_ator = uuid4()
    at = AppTest.from_file(str(PAGE_CADASTROS))
    at.session_state["usuario_autenticado"] = {
        "id": uid_ator,
        "nome": "Operador Edição",
        "email": "op@ufape.edu.br",
        "perfil": "OPERADOR",
        "ativo": True,
    }
    at.run(timeout=30)

    # Marca "Limpar ano/modelo" no expander de edição de veículo e salva
    exp_edit_veic = at.tabs[1].expander[1]
    chk_limpar = next(c for c in exp_edit_veic.checkbox if c.label == "Limpar ano/modelo")
    chk_limpar.check()
    btn_salvar_veic = next(
        b for b in exp_edit_veic.button if b.label == "Salvar Alterações do Veículo"
    )
    btn_salvar_veic.click().run(timeout=30)

    assert not at.exception
    assert spy_veiculo.call_args.kwargs["ano_modelo"] is None
    assert spy_veiculo.call_args.args[0] == ids["uid_veiculo"]

    # Clica em "Inativar Cliente"
    btn_inativar = next(b for b in at.tabs[0].button if b.label == "Inativar Cliente")
    btn_inativar.click().run(timeout=30)
    assert not at.exception
    spy_status.assert_called_once_with(
        ids["uid_cliente"], ativo=False, usuario_id=uid_ator
    )
