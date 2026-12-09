from __future__ import annotations

from datetime import UTC, date, datetime, timedelta
from decimal import Decimal
from pathlib import Path
from unittest.mock import MagicMock
from uuid import uuid4

import pytest
from streamlit.testing.v1 import AppTest

from src.core.clock import TZ_RECIFE, reset_clock_provider, set_clock_provider
from src.core.exceptions import RegraNegocioError
from src.domain.enums import (
    FormaPagamento,
    NaturezaTitulo,
    OrigemTitulo,
    SituacaoTitulo,
    TipoTitulo,
)

ROOT_DIR = Path(__file__).resolve().parents[2]
PAGE_FINANCEIRO = ROOT_DIR / "src" / "ui" / "pages" / "07_financeiro.py"

HOJE_BASE = date(2026, 11, 29)
ONTEM_BASE = HOJE_BASE - timedelta(days=1)
AMANHA_BASE = HOJE_BASE + timedelta(days=1)
AGORA_BASE = datetime(2026, 11, 29, 14, 30, 0, tzinfo=TZ_RECIFE)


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


def _criar_cenario_financeiro():
    t_rec_atrasado_id = uuid4()
    t_rec_pago_id = uuid4()
    t_rec_cancelado_id = uuid4()
    t_pag_aberto_id = uuid4()
    t_pag_dua_id = uuid4()
    t_pag_fixa_id = uuid4()

    t_ontem = datetime(2026, 11, 28, 10, 0, 0, tzinfo=TZ_RECIFE)
    t_hoje = datetime(2026, 11, 29, 9, 15, 0, tzinfo=TZ_RECIFE)

    titulos = [
        # Receber: aberto, atrasado, já com pagamento parcial (invariante crítica!)
        {
            "id": t_rec_atrasado_id,
            "tipo": TipoTitulo.RECEITA.value,
            "natureza": NaturezaTitulo.HONORARIO_SERVICO.value,
            "descricao": "Honorários - Transferência (Venda #101)",
            "valor_original": Decimal("250.00"),
            "data_vencimento": ONTEM_BASE,
            "origem_tipo": OrigemTitulo.VENDA.value,
            "origem_id": uuid4(),
            "usuario_id": uuid4(),
            "ocorrido_em": t_ontem,
            "cancelado_em": None,
            "cancelado_por": None,
            "motivo_cancelamento": None,
            "registrado_em": t_ontem,
            "total_pago": Decimal("100.00"),
            "saldo_aberto": Decimal("150.00"),
            "situacao": SituacaoTitulo.ABERTO.value,
            "em_atraso": True,
        },
        # Receber: pago (DUA entrada)
        {
            "id": t_rec_pago_id,
            "tipo": TipoTitulo.RECEITA.value,
            "natureza": NaturezaTitulo.REPASSE_DUA_ENTRADA.value,
            "descricao": "Taxas Detran/DUA (Venda #101)",
            "valor_original": Decimal("180.00"),
            "data_vencimento": ONTEM_BASE,
            "origem_tipo": OrigemTitulo.VENDA.value,
            "origem_id": uuid4(),
            "usuario_id": uuid4(),
            "ocorrido_em": t_ontem,
            "cancelado_em": None,
            "cancelado_por": None,
            "motivo_cancelamento": None,
            "registrado_em": t_ontem,
            "total_pago": Decimal("180.00"),
            "saldo_aberto": Decimal("0.00"),
            "situacao": SituacaoTitulo.PAGO.value,
            "em_atraso": False,
        },
        # Receber: cancelado
        {
            "id": t_rec_cancelado_id,
            "tipo": TipoTitulo.RECEITA.value,
            "natureza": NaturezaTitulo.HONORARIO_SERVICO.value,
            "descricao": "Honorários Cancelados (Venda #99)",
            "valor_original": Decimal("120.00"),
            "data_vencimento": AMANHA_BASE,
            "origem_tipo": OrigemTitulo.VENDA.value,
            "origem_id": uuid4(),
            "usuario_id": uuid4(),
            "ocorrido_em": t_ontem,
            "cancelado_em": t_hoje,
            "cancelado_por": uuid4(),
            "motivo_cancelamento": "Desistência do cliente",
            "registrado_em": t_ontem,
            "total_pago": Decimal("0.00"),
            "saldo_aberto": Decimal("0.00"),
            "situacao": SituacaoTitulo.CANCELADO.value,
            "em_atraso": False,
        },
        # Pagar: compra de insumo em aberto
        {
            "id": t_pag_aberto_id,
            "tipo": TipoTitulo.DESPESA.value,
            "natureza": NaturezaTitulo.COMPRA_INSUMO.value,
            "descricao": "Compra - Papelaria Central (Doc: NF-12)",
            "valor_original": Decimal("400.00"),
            "data_vencimento": AMANHA_BASE,
            "origem_tipo": OrigemTitulo.COMPRA.value,
            "origem_id": uuid4(),
            "usuario_id": uuid4(),
            "ocorrido_em": t_ontem,
            "cancelado_em": None,
            "cancelado_por": None,
            "motivo_cancelamento": None,
            "registrado_em": t_ontem,
            "total_pago": Decimal("150.00"),
            "saldo_aberto": Decimal("250.00"),
            "situacao": SituacaoTitulo.ABERTO.value,
            "em_atraso": False,
        },
        # Pagar: DUA saída já liquidada
        {
            "id": t_pag_dua_id,
            "tipo": TipoTitulo.DESPESA.value,
            "natureza": NaturezaTitulo.REPASSE_DUA_SAIDA.value,
            "descricao": "Repasse DUA Detran-PE (Venda #101)",
            "valor_original": Decimal("195.00"),
            "data_vencimento": HOJE_BASE,
            "origem_tipo": OrigemTitulo.ORDEM_SERVICO.value,
            "origem_id": uuid4(),
            "usuario_id": uuid4(),
            "ocorrido_em": t_hoje,
            "cancelado_em": None,
            "cancelado_por": None,
            "motivo_cancelamento": None,
            "registrado_em": t_hoje,
            "total_pago": Decimal("195.00"),
            "saldo_aberto": Decimal("0.00"),
            "situacao": SituacaoTitulo.PAGO.value,
            "em_atraso": False,
        },
        # Pagar: despesa fixa atrasada
        {
            "id": t_pag_fixa_id,
            "tipo": TipoTitulo.DESPESA.value,
            "natureza": NaturezaTitulo.DESPESA_FIXA_OPERACIONAL.value,
            "descricao": "Energia escritório novembro",
            "valor_original": Decimal("200.00"),
            "data_vencimento": ONTEM_BASE,
            "origem_tipo": OrigemTitulo.MANUAL.value,
            "origem_id": None,
            "usuario_id": uuid4(),
            "ocorrido_em": t_ontem,
            "cancelado_em": None,
            "cancelado_por": None,
            "motivo_cancelamento": None,
            "registrado_em": t_ontem,
            "total_pago": Decimal("0.00"),
            "saldo_aberto": Decimal("200.00"),
            "situacao": SituacaoTitulo.ABERTO.value,
            "em_atraso": True,
        },
    ]

    baixas_por_titulo = {
        str(t_rec_atrasado_id): [
            {
                "id": uuid4(),
                "seq": 1,
                "titulo_id": t_rec_atrasado_id,
                "valor_pago": Decimal("100.00"),
                "forma_pagamento": FormaPagamento.PIX.value,
                "observacao": "Sinal inicial",
                "usuario_id": uuid4(),
                "usuario_nome": "Operador Recife",
                "ocorrido_em": t_ontem,
                "registrado_em": t_ontem,
            }
        ],
        str(t_rec_pago_id): [
            {
                "id": uuid4(),
                "seq": 2,
                "titulo_id": t_rec_pago_id,
                "valor_pago": Decimal("180.00"),
                "forma_pagamento": FormaPagamento.PIX.value,
                "observacao": None,
                "usuario_id": uuid4(),
                "usuario_nome": "Operador Recife",
                "ocorrido_em": t_ontem,
                "registrado_em": t_ontem,
            }
        ],
        str(t_rec_cancelado_id): [],
        str(t_pag_aberto_id): [
            {
                "id": uuid4(),
                "seq": 3,
                "titulo_id": t_pag_aberto_id,
                "valor_pago": Decimal("150.00"),
                "forma_pagamento": FormaPagamento.TRANSFERENCIA.value,
                "observacao": "Entrada compra",
                "usuario_id": uuid4(),
                "usuario_nome": "Usuário ADMIN",
                "ocorrido_em": t_ontem,
                "registrado_em": t_ontem,
            }
        ],
        str(t_pag_dua_id): [
            {
                "id": uuid4(),
                "seq": 4,
                "titulo_id": t_pag_dua_id,
                "valor_pago": Decimal("195.00"),
                "forma_pagamento": FormaPagamento.BOLETO.value,
                "observacao": "Baixa integral DUA",
                "usuario_id": uuid4(),
                "usuario_nome": "Operador Recife",
                "ocorrido_em": t_hoje,
                "registrado_em": t_hoje,
            }
        ],
        str(t_pag_fixa_id): [],
    }

    extrato_geral = [
        {
            "id": baixas_por_titulo[str(t_rec_atrasado_id)][0]["id"],
            "seq": 1,
            "titulo_id": t_rec_atrasado_id,
            "tipo": TipoTitulo.RECEITA.value,
            "natureza": NaturezaTitulo.HONORARIO_SERVICO.value,
            "titulo_descricao": "Honorários - Transferência (Venda #101)",
            "origem_tipo": OrigemTitulo.VENDA.value,
            "origem_id": titulos[0]["origem_id"],
            "valor_pago": Decimal("100.00"),
            "forma_pagamento": FormaPagamento.PIX.value,
            "observacao": "Sinal inicial",
            "usuario_id": uuid4(),
            "usuario_nome": "Operador Recife",
            "ocorrido_em": t_ontem,
            "registrado_em": t_ontem,
        },
        {
            "id": baixas_por_titulo[str(t_rec_pago_id)][0]["id"],
            "seq": 2,
            "titulo_id": t_rec_pago_id,
            "tipo": TipoTitulo.RECEITA.value,
            "natureza": NaturezaTitulo.REPASSE_DUA_ENTRADA.value,
            "titulo_descricao": "Taxas Detran/DUA (Venda #101)",
            "origem_tipo": OrigemTitulo.VENDA.value,
            "origem_id": titulos[1]["origem_id"],
            "valor_pago": Decimal("180.00"),
            "forma_pagamento": FormaPagamento.PIX.value,
            "observacao": None,
            "usuario_id": uuid4(),
            "usuario_nome": "Operador Recife",
            "ocorrido_em": t_ontem,
            "registrado_em": t_ontem,
        },
        {
            "id": baixas_por_titulo[str(t_pag_aberto_id)][0]["id"],
            "seq": 3,
            "titulo_id": t_pag_aberto_id,
            "tipo": TipoTitulo.DESPESA.value,
            "natureza": NaturezaTitulo.COMPRA_INSUMO.value,
            "titulo_descricao": "Compra - Papelaria Central (Doc: NF-12)",
            "origem_tipo": OrigemTitulo.COMPRA.value,
            "origem_id": titulos[3]["origem_id"],
            "valor_pago": Decimal("150.00"),
            "forma_pagamento": FormaPagamento.TRANSFERENCIA.value,
            "observacao": "Entrada compra",
            "usuario_id": uuid4(),
            "usuario_nome": "Usuário ADMIN",
            "ocorrido_em": t_ontem,
            "registrado_em": t_ontem,
        },
        {
            "id": baixas_por_titulo[str(t_pag_dua_id)][0]["id"],
            "seq": 4,
            "titulo_id": t_pag_dua_id,
            "tipo": TipoTitulo.DESPESA.value,
            "natureza": NaturezaTitulo.REPASSE_DUA_SAIDA.value,
            "titulo_descricao": "Repasse DUA Detran-PE (Venda #101)",
            "origem_tipo": OrigemTitulo.ORDEM_SERVICO.value,
            "origem_id": titulos[4]["origem_id"],
            "valor_pago": Decimal("195.00"),
            "forma_pagamento": FormaPagamento.BOLETO.value,
            "observacao": "Baixa integral DUA",
            "usuario_id": uuid4(),
            "usuario_nome": "Operador Recife",
            "ocorrido_em": t_hoje,
            "registrado_em": t_hoje,
        },
    ]

    return {
        "titulos": titulos,
        "titulos_por_id": {str(t["id"]): t for t in titulos},
        "baixas_por_titulo": baixas_por_titulo,
        "extrato_geral": extrato_geral,
        "ids": {
            "rec_atrasado": t_rec_atrasado_id,
            "rec_pago": t_rec_pago_id,
            "rec_cancelado": t_rec_cancelado_id,
            "pag_aberto": t_pag_aberto_id,
            "pag_dua": t_pag_dua_id,
            "pag_fixa": t_pag_fixa_id,
        },
    }


def _mock_servicos_financeiro(
    monkeypatch,
    *,
    capturar: dict | None = None,
    cenario_custom: dict | None = None,
):
    import streamlit as st

    import src.services.financeiro_service as fin_svc

    st.cache_data.clear()
    cenario = cenario_custom or _criar_cenario_financeiro()

    def _listar_titulos(
        tipo=None,
        situacao=None,
        apenas_atrasados=False,
        natureza=None,
        **kwargs,
    ):
        if capturar is not None:
            capturar.setdefault("listar_titulos", []).append(
                {
                    "tipo": tipo,
                    "situacao": situacao,
                    "apenas_atrasados": apenas_atrasados,
                    "natureza": natureza,
                }
            )
        resultado = list(cenario["titulos"])
        if tipo is not None:
            resultado = [t for t in resultado if t["tipo"] == tipo]
        if situacao is not None:
            resultado = [t for t in resultado if t["situacao"] == situacao]
        if apenas_atrasados:
            resultado = [t for t in resultado if t["em_atraso"]]
        if natureza is not None:
            resultado = [t for t in resultado if t["natureza"] == natureza]
        return resultado

    def _obter_titulo(titulo_id):
        return cenario["titulos_por_id"][str(titulo_id)]

    def _listar_baixas_titulo(titulo_id):
        return list(cenario["baixas_por_titulo"].get(str(titulo_id), []))

    def _listar_extrato_baixas(data_inicio=None, data_fim=None, tipo=None):
        if data_inicio is not None and data_fim is not None and data_inicio > data_fim:
            raise RegraNegocioError("A data inicial não pode ser posterior à data final.")
        if capturar is not None:
            capturar.setdefault("listar_extrato", []).append(
                {"data_inicio": data_inicio, "data_fim": data_fim, "tipo": tipo}
            )
        resultado = list(cenario["extrato_geral"])
        if tipo is not None:
            resultado = [b for b in resultado if b["tipo"] == tipo]
        return resultado

    def _obter_resumo_fluxo_caixa(data_inicio: date, data_fim: date):
        if data_inicio > data_fim:
            raise RegraNegocioError("A data inicial não pode ser posterior à data final.")
        if capturar is not None:
            capturar.setdefault("fluxo_caixa", []).append(
                {"data_inicio": data_inicio, "data_fim": data_fim}
            )
        return {
            "data_inicio": data_inicio,
            "data_fim": data_fim,
            "honorarios_recebidos": Decimal("100.00"),
            "repasse_dua_entradas": Decimal("180.00"),
            "repasse_dua_saidas": Decimal("195.00"),
            "variacao_dua_realizada": Decimal("-15.00"),
            "compras_insumos_pagas": Decimal("150.00"),
            "despesas_fixas_pagas": Decimal("0.00"),
            "estornos_reembolsos_pagos": Decimal("0.00"),
            "total_receitas_realizadas": Decimal("280.00"),
            "total_despesas_realizadas": Decimal("345.00"),
            "honorarios_a_receber": Decimal("150.00"),
            "repasse_dua_a_receber": Decimal("0.00"),
            "repasse_dua_a_pagar": Decimal("0.00"),
            "compras_insumos_a_pagar": Decimal("250.00"),
            "despesas_fixas_a_pagar": Decimal("200.00"),
            "estornos_reembolsos_a_pagar": Decimal("0.00"),
            "total_a_receber": Decimal("150.00"),
            "total_a_pagar": Decimal("450.00"),
            "a_receber_vencimento_periodo": Decimal("150.00"),
            "a_pagar_vencimento_periodo": Decimal("200.00"),
            "a_receber_em_atraso": Decimal("150.00"),
            "a_pagar_em_atraso": Decimal("200.00"),
            "saldo_realizado": Decimal("-65.00"),
            "saldo_projetado": Decimal("-365.00"),
            "saldo_projetado_periodo": Decimal("-115.00"),
            "qtd_titulos_abertos_receber": 1,
            "qtd_titulos_abertos_pagar": 2,
            "qtd_titulos_atrasados_receber": 1,
            "qtd_titulos_atrasados_pagar": 1,
        }

    def _registrar_baixa(**kwargs):
        if capturar is not None:
            capturar.setdefault("registrar_baixa", []).append(kwargs)
        alvo = cenario["titulos_por_id"].get(str(kwargs["titulo_id"]))
        if alvo is not None and capturar is not None and capturar.get("atualizar_estado"):
            valor = Decimal(str(kwargs["valor_pago"]))
            alvo["total_pago"] += valor
            alvo["saldo_aberto"] -= valor
            if alvo["saldo_aberto"] <= Decimal("0.00"):
                alvo["saldo_aberto"] = Decimal("0.00")
                alvo["situacao"] = SituacaoTitulo.PAGO.value
                alvo["em_atraso"] = False
            cenario["baixas_por_titulo"][str(alvo["id"])].append(
                {
                    "id": uuid4(),
                    "seq": len(cenario["baixas_por_titulo"][str(alvo["id"])]) + 1,
                    "titulo_id": alvo["id"],
                    "valor_pago": valor,
                    "forma_pagamento": kwargs["forma_pagamento"],
                    "observacao": kwargs.get("observacao"),
                    "usuario_id": kwargs["usuario_id"],
                    "usuario_nome": "Operador Recife",
                    "ocorrido_em": kwargs["ocorrido_em"],
                    "registrado_em": kwargs["ocorrido_em"],
                }
            )
        return uuid4()

    monkeypatch.setattr(fin_svc, "listar_titulos", _listar_titulos)
    monkeypatch.setattr(fin_svc, "obter_titulo", _obter_titulo)
    monkeypatch.setattr(fin_svc, "listar_baixas_titulo", _listar_baixas_titulo)
    monkeypatch.setattr(fin_svc, "listar_extrato_baixas", _listar_extrato_baixas)
    monkeypatch.setattr(fin_svc, "obter_resumo_fluxo_caixa", _obter_resumo_fluxo_caixa)
    monkeypatch.setattr(fin_svc, "registrar_baixa", _registrar_baixa)

    return fin_svc, cenario


def test_components_formatadores_e_badges_status():
    from src.ui.components import (
        estilo_celula_status,
        formatar_badge_status_titulo,
        formatar_brl,
        formatar_data_hora_recife,
    )

    assert formatar_brl(Decimal("1234.56")) == "R$ 1.234,56"
    assert formatar_brl(Decimal("-15.00")) == "-R$ 15,00"
    assert formatar_brl(Decimal("0.00")) == "R$ 0,00"
    assert formatar_brl(None) == "—"

    utc_dt = datetime(2026, 11, 29, 5, 15, 0, tzinfo=UTC)
    assert formatar_data_hora_recife(datetime(2026, 11, 29, 2, 15, 0, tzinfo=TZ_RECIFE)) == (
        "29/11/2026 02:15"
    )
    assert formatar_data_hora_recife(utc_dt) == "29/11/2026 02:15"

    # Atraso deve prevalecer visualmente mesmo quando há pagamento parcial
    badge_atrasado_parcial = formatar_badge_status_titulo(
        SituacaoTitulo.ABERTO, em_atraso=True, total_pago=Decimal("100.00")
    )
    assert badge_atrasado_parcial == "ATRASADO (Parcial)"

    assert formatar_badge_status_titulo(SituacaoTitulo.ABERTO, em_atraso=True) == "ATRASADO"
    assert formatar_badge_status_titulo(SituacaoTitulo.ABERTO, em_atraso=False) == "ABERTO"
    assert formatar_badge_status_titulo(SituacaoTitulo.PAGO, em_atraso=False) == "PAGO"
    assert formatar_badge_status_titulo(SituacaoTitulo.CANCELADO, em_atraso=False) == "CANCELADO"

    assert "#FEE2E2" in estilo_celula_status("ATRASADO (Parcial)")
    assert "#FEE2E2" in estilo_celula_status("CRÍTICO")
    assert "#FEF3C7" in estilo_celula_status("ABERTO")
    assert "#DCFCE7" in estilo_celula_status("PAGO")
    assert "#DCFCE7" in estilo_celula_status("Normal")
    assert "#F1F5F9" in estilo_celula_status("CANCELADO")


def test_financeiro_ui_contas_a_receber_atraso_parcial_filtros_e_baixa(monkeypatch):
    capturar: dict = {"atualizar_estado": True}
    _mock_servicos_financeiro(monkeypatch, capturar=capturar)
    usuario = _usuario_teste("OPERADOR")

    at = AppTest.from_file(str(PAGE_FINANCEIRO))
    at.session_state["usuario_autenticado"] = usuario
    at.run(timeout=30)

    assert not at.exception
    assert "Financeiro" in at.title[0].value
    assert [t.label for t in at.tabs] == [
        "Contas a Receber",
        "Contas a Pagar",
        "Fluxo de Caixa (Realizado x Projetado)",
    ]

    aba_receber = at.tabs[0]
    dfs_texto = "\n".join(df.value.to_string() for df in aba_receber.dataframe)
    assert "ATRASADO" in dfs_texto
    assert "R$ 250,00" in dfs_texto
    assert "R$ 100,00" in dfs_texto
    assert "R$ 150,00" in dfs_texto
    assert "Sinal inicial" in dfs_texto

    # Título de VENDA não tem campo editável para valor_original e exibe aviso de conciliação
    avisos_texto = " ".join(
        [w.value for w in aba_receber.warning]
        + [c.value for c in aba_receber.caption]
        + [m.value for m in aba_receber.markdown]
    )
    assert "ATRASADO" in avisos_texto
    assert "não é editável" in avisos_texto.lower() or "bloqueado" in avisos_texto.lower()

    # Filtra apenas atrasados na aba Contas a Receber
    chk_atraso = next(c for c in aba_receber.checkbox if c.label == "Somente em atraso")
    chk_atraso.check()
    at.run(timeout=30)
    assert any(
        c["tipo"] == TipoTitulo.RECEITA.value and c["apenas_atrasados"] is True
        for c in capturar["listar_titulos"]
    )

    # Registra baixa parcial na aba Contas a Receber
    aba_receber = at.tabs[0]
    num_valor = next(n for n in aba_receber.number_input if "Valor" in n.label)
    num_valor.set_value(50.00)
    sel_forma = next(s for s in aba_receber.selectbox if "Forma de pagamento" in s.label)
    sel_forma.set_value("PIX")
    txt_obs = next(t for t in aba_receber.text_input if "Observação" in t.label)
    txt_obs.set_value("Segunda parcela")
    btn_baixa = next(b for b in aba_receber.button if "Registrar Baixa" in b.label)
    btn_baixa.click()
    at.run(timeout=30)

    # Sem marcar a confirmação obrigatória: aviso exibido e o service não é chamado
    assert not at.exception
    assert not capturar.get("registrar_baixa")
    assert any("confirmação" in w.value.lower() for w in at.tabs[0].warning)

    aba_receber = at.tabs[0]
    chk_confirma = next(c for c in aba_receber.checkbox if "Confirmo os dados" in c.label)
    assert chk_confirma.value is False
    chk_confirma.check()
    btn_baixa = next(b for b in aba_receber.button if "Registrar Baixa" in b.label)
    btn_baixa.click()
    at.run(timeout=30)

    assert not at.exception
    assert len(capturar["registrar_baixa"]) == 1
    chamada = capturar["registrar_baixa"][0]
    assert chamada["valor_pago"] == Decimal("50.00")
    assert chamada["forma_pagamento"] == FormaPagamento.PIX.value
    assert chamada["observacao"] == "Segunda parcela"
    assert chamada["usuario_id"] == usuario["id"]
    assert chamada["ocorrido_em"].tzinfo is not None
    assert any("sucesso" in s.value.lower() for s in at.tabs[0].success)

    # Após baixa parcial de R$ 50,00, saldo restante passa para R$ 100,00 no formulário
    aba_receber_pos = at.tabs[0]
    num_valor_pos = next(n for n in aba_receber_pos.number_input if "Valor" in n.label)
    assert num_valor_pos.value == pytest.approx(100.00)
    dfs_pos = "\n".join(df.value.to_string() for df in aba_receber_pos.dataframe)
    assert "Segunda parcela" in dfs_pos
    assert "ATRASADO (Parcial)" in dfs_pos


def test_financeiro_ui_contas_a_pagar_baixa_e_erro_regra_negocio(monkeypatch):
    capturar: dict = {}
    fin_svc, _ = _mock_servicos_financeiro(monkeypatch, capturar=capturar)
    usuario = _usuario_teste("ADMIN")

    at = AppTest.from_file(str(PAGE_FINANCEIRO))
    at.session_state["usuario_autenticado"] = usuario
    at.run(timeout=30)

    aba_pagar = at.tabs[1]
    dfs_pagar = "\n".join(df.value.to_string() for df in aba_pagar.dataframe)
    assert "Papelaria Central" in dfs_pagar
    assert "Repasse DUA Detran-PE" in dfs_pagar
    assert "Energia escritório novembro" in dfs_pagar

    # Simula erro de domínio ao tentar baixar na aba Contas a Pagar
    monkeypatch.setattr(
        fin_svc,
        "registrar_baixa",
        MagicMock(side_effect=RegraNegocioError("Valor pago excede o saldo em aberto.")),
    )

    num_valor = next(n for n in aba_pagar.number_input if "Valor" in n.label)
    num_valor.set_value(999.00)
    chk_confirma = next(c for c in aba_pagar.checkbox if "Confirmo os dados" in c.label)
    chk_confirma.check()
    btn_baixa = next(b for b in aba_pagar.button if "Registrar Baixa" in b.label)
    btn_baixa.click()
    at.run(timeout=30)

    assert not at.exception
    assert any("excede o saldo" in e.value.lower() for e in at.tabs[1].error)

    # Filtra apenas CANCELADO na aba Contas a Receber: formulário de baixa deve ficar oculto
    aba_receber = at.tabs[0]
    sel_sit = next(s for s in aba_receber.selectbox if s.label == "Situação")
    sel_sit.set_value("Cancelado")
    at.run(timeout=30)

    aba_receber = at.tabs[0]
    assert not at.exception
    assert not any("Registrar Baixa" in b.label for b in aba_receber.button)
    assert any("Desistência do cliente" in i.value for i in aba_receber.info)

    # Filtra apenas PAGO e Natureza Repasse DUA (Entrada): título quitado sem formulário de baixa
    sel_sit = next(s for s in aba_receber.selectbox if s.label == "Situação")
    sel_sit.set_value("Pago")
    sel_nat = next(s for s in aba_receber.selectbox if s.label == "Natureza")
    sel_nat.set_value("Repasse DUA (Entrada)")
    at.run(timeout=30)

    aba_receber = at.tabs[0]
    assert not at.exception
    assert not any("Registrar Baixa" in b.label for b in aba_receber.button)
    assert any("quitado" in s.value.lower() for s in aba_receber.success)


def test_financeiro_ui_baixa_com_data_de_ontem_usa_ultimo_evento_como_minimo(monkeypatch):
    """Título lançado e baixado ontem à tarde: baixa 'de ontem' não pode cair às 12:00."""
    capturar: dict = {"atualizar_estado": True}
    cenario = _criar_cenario_financeiro()
    id_titulo = str(cenario["ids"]["rec_atrasado"])
    ultima_baixa_em = datetime(2026, 11, 28, 16, 0, 0, tzinfo=TZ_RECIFE)
    cenario["baixas_por_titulo"][id_titulo][0]["ocorrido_em"] = ultima_baixa_em
    assert cenario["titulos_por_id"][id_titulo]["ocorrido_em"] < ultima_baixa_em
    _mock_servicos_financeiro(monkeypatch, capturar=capturar, cenario_custom=cenario)

    at = AppTest.from_file(str(PAGE_FINANCEIRO))
    at.session_state["usuario_autenticado"] = _usuario_teste("OPERADOR")
    at.run(timeout=30)
    assert not at.exception

    aba_receber = at.tabs[0]
    num_valor = next(n for n in aba_receber.number_input if "Valor" in n.label)
    num_valor.set_value(50.00)
    dt_baixa = next(d for d in aba_receber.date_input if d.label == "Data da baixa")
    dt_baixa.set_value(ONTEM_BASE)
    next(c for c in aba_receber.checkbox if "Confirmo os dados" in c.label).check()
    next(b for b in aba_receber.button if "Registrar Baixa" in b.label).click()
    at.run(timeout=30)

    assert not at.exception
    assert len(capturar["registrar_baixa"]) == 1
    assert capturar["registrar_baixa"][0]["ocorrido_em"] == ultima_baixa_em


def test_financeiro_ui_fluxo_de_caixa_kpis_separados_extrato_e_periodo_invalido(monkeypatch):
    capturar: dict = {}
    _mock_servicos_financeiro(monkeypatch, capturar=capturar)
    usuario = _usuario_teste("ADMIN")

    at = AppTest.from_file(str(PAGE_FINANCEIRO))
    at.session_state["usuario_autenticado"] = usuario
    at.run(timeout=30)

    aba_fluxo = at.tabs[2]
    metricas = {m.label: m.value for m in aba_fluxo.metric}

    assert metricas["Saldo Realizado (Caixa)"] == "-R$ 65,00"
    assert metricas["Total a Receber (Aberto)"] == "R$ 150,00"
    assert metricas["Total a Pagar (Aberto)"] == "R$ 450,00"
    assert metricas["Saldo Projetado"] == "-R$ 365,00"
    assert metricas["Honorários Recebidos"] == "R$ 100,00"
    assert metricas["Honorários a Receber"] == "R$ 150,00"
    assert metricas["DUA Entradas (Recebidas)"] == "R$ 180,00"
    assert metricas["DUA Saídas (Pagas)"] == "R$ 195,00"
    assert metricas["Variação DUA Realizada"] == "-R$ 15,00"
    assert metricas["Compras de Insumos Pagas"] == "R$ 150,00"
    assert metricas["Compras de Insumos a Pagar"] == "R$ 250,00"

    extrato_txt = "\n".join(df.value.to_string() for df in aba_fluxo.dataframe)
    assert "Honorários - Transferência (Venda #101)" in extrato_txt
    assert "Repasse DUA Detran-PE (Venda #101)" in extrato_txt

    # Filtro de período invertido deve exibir erro amigável sem quebrar a página
    dt_ini = next(d for d in aba_fluxo.date_input if "Data inicial" in d.label)
    dt_fim = next(d for d in aba_fluxo.date_input if "Data final" in d.label)
    dt_ini.set_value(HOJE_BASE)
    dt_fim.set_value(ONTEM_BASE)
    at.run(timeout=30)

    assert not at.exception
    assert any("data inicial" in e.value.lower() for e in at.tabs[2].error)
