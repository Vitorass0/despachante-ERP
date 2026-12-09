from __future__ import annotations

from datetime import date, datetime
from decimal import Decimal
from pathlib import Path
from unittest.mock import MagicMock
from uuid import uuid4

from streamlit.testing.v1 import AppTest

from src.core.clock import TZ_RECIFE
from src.core.exceptions import EstoqueInsuficienteError, RegraNegocioError
from src.domain.enums import FormaPagamento, MotivoPendenciaOS, StatusOrdemServico

ROOT_DIR = Path(__file__).resolve().parents[2]
PAGE_OPERACIONAL = ROOT_DIR / "src" / "ui" / "pages" / "06_operacional_detran.py"


def _usuario_teste(perfil: str = "OPERADOR") -> dict:
    return {
        "id": uuid4(),
        "nome": f"Usuário {perfil}",
        "email": f"{perfil.lower()}@ufape.edu.br",
        "perfil": perfil,
        "ativo": True,
    }


def _criar_cenario_operacional():
    os_id_1 = uuid4()
    os_id_2 = uuid4()
    venda_id_1 = uuid4()
    venda_id_2 = uuid4()
    cliente_id_1 = uuid4()
    cliente_id_2 = uuid4()
    veiculo_id_1 = uuid4()
    veiculo_id_2 = uuid4()
    servico_id_1 = uuid4()
    servico_id_2 = uuid4()
    insumo_id_1 = uuid4()
    resp_id = uuid4()

    t0 = datetime(2026, 11, 25, 9, 30, 0, tzinfo=TZ_RECIFE)
    t1 = datetime(2026, 11, 27, 14, 15, 0, tzinfo=TZ_RECIFE)
    t2 = datetime(2026, 11, 28, 16, 45, 0, tzinfo=TZ_RECIFE)

    os_1 = {
        "id": os_id_1,
        "venda_id": venda_id_1,
        "numero_protocolo_detran": None,
        "status_atual": StatusOrdemServico.AGUARDANDO_DUA.value,
        "motivo_pendencia": None,
        "valor_dua_real": None,
        "data_prazo_sla": date(2026, 11, 26),
        "data_conclusao": None,
        "insumos_baixados": True,
        "dua_repassada": False,
        "responsavel_id": resp_id,
        "observacoes": "Cliente pediu prioridade.",
        "ocorrido_em": t0,
        "registrado_em": t0,
        "codigo_venda": 101,
        "papel_cliente": "PROPRIETARIO",
        "valor_honorarios": Decimal("300.00"),
        "valor_taxas_detran": Decimal("185.40"),
        "valor_desconto": Decimal("0.00"),
        "valor_total": Decimal("485.40"),
        "status_venda": "CONTRATADO",
        "cliente_id": cliente_id_1,
        "cliente_nome": "Maria Silva",
        "cliente_cpf_cnpj": "52998224725",
        "cliente_telefone": "81999990001",
        "veiculo_id": veiculo_id_1,
        "veiculo_marca_modelo": "VW Polo 1.0",
        "veiculo_placa": "PEQ1A23",
        "veiculo_chassi": "9BWZZZ377VT004251",
        "veiculo_renavam": "12345678901",
        "servico_id": servico_id_1,
        "servico_nome": "Transferência de Propriedade",
        "servico_sla_dias": 7,
        "servico_exige_vistoria": True,
        "agenda_data": date(2026, 11, 26),
        "agenda_turno": "MANHA",
        "responsavel_nome": "Operador Recife",
        "sla_atrasado": True,
        "ja_passou_por_vistoria": True,
    }

    os_2 = {
        "id": os_id_2,
        "venda_id": venda_id_2,
        "numero_protocolo_detran": "DET-2026-9988",
        "status_atual": StatusOrdemServico.PENDENCIA_DETRAN.value,
        "motivo_pendencia": MotivoPendenciaOS.EXIGENCIA_DETRAN.value,
        "valor_dua_real": Decimal("210.00"),
        "data_prazo_sla": date(2026, 12, 5),
        "data_conclusao": None,
        "insumos_baixados": True,
        "dua_repassada": True,
        "responsavel_id": resp_id,
        "observacoes": None,
        "ocorrido_em": t0,
        "registrado_em": t0,
        "codigo_venda": 102,
        "papel_cliente": "COMPRADOR",
        "valor_honorarios": Decimal("250.00"),
        "valor_taxas_detran": Decimal("200.00"),
        "valor_desconto": Decimal("20.00"),
        "valor_total": Decimal("430.00"),
        "status_venda": "CONTRATADO",
        "cliente_id": cliente_id_2,
        "cliente_nome": "João Santos",
        "cliente_cpf_cnpj": "11222333000181",
        "cliente_telefone": "81988880002",
        "veiculo_id": veiculo_id_2,
        "veiculo_marca_modelo": "Fiat Argo",
        "veiculo_placa": None,
        "veiculo_chassi": "9BD358A1NPY000777",
        "veiculo_renavam": None,
        "servico_id": servico_id_2,
        "servico_nome": "1º Emplacamento 0km",
        "servico_sla_dias": 5,
        "servico_exige_vistoria": False,
        "agenda_data": None,
        "agenda_turno": None,
        "responsavel_nome": "Operador Recife",
        "sla_atrasado": False,
        "ja_passou_por_vistoria": False,
    }

    detalhes = {
        str(os_id_1): {
            **os_1,
            "historico": [
                {
                    "id": uuid4(),
                    "seq": 1,
                    "ordem_servico_id": os_id_1,
                    "status_anterior": None,
                    "status_novo": StatusOrdemServico.AGUARDANDO_DOCUMENTOS.value,
                    "motivo_pendencia": None,
                    "observacao": "OS aberta automaticamente na contratação.",
                    "usuario_id": resp_id,
                    "usuario_nome": "Operador Recife",
                    "ocorrido_em": t0,
                    "registrado_em": t0,
                },
                {
                    "id": uuid4(),
                    "seq": 2,
                    "ordem_servico_id": os_id_1,
                    "status_anterior": StatusOrdemServico.AGUARDANDO_DOCUMENTOS.value,
                    "status_novo": StatusOrdemServico.EM_VISTORIA.value,
                    "motivo_pendencia": None,
                    "observacao": "Vistoria realizada no pátio.",
                    "usuario_id": resp_id,
                    "usuario_nome": "Operador Recife",
                    "ocorrido_em": t1,
                    "registrado_em": t1,
                },
                {
                    "id": uuid4(),
                    "seq": 3,
                    "ordem_servico_id": os_id_1,
                    "status_anterior": StatusOrdemServico.EM_VISTORIA.value,
                    "status_novo": StatusOrdemServico.AGUARDANDO_DUA.value,
                    "motivo_pendencia": None,
                    "observacao": "Aguardando pagamento da guia DUA.",
                    "usuario_id": resp_id,
                    "usuario_nome": "Operador Recife",
                    "ocorrido_em": t2,
                    "registrado_em": t2,
                },
            ],
            "materiais_kit": [
                {
                    "id": uuid4(),
                    "servico_id": servico_id_1,
                    "insumo_id": insumo_id_1,
                    "insumo_nome": "Capa de processo",
                    "unidade_medida": "un",
                    "insumo_ativo": True,
                    "quantidade_padrao": Decimal("2.00"),
                }
            ],
        },
        str(os_id_2): {
            **os_2,
            "historico": [
                {
                    "id": uuid4(),
                    "seq": 1,
                    "ordem_servico_id": os_id_2,
                    "status_anterior": None,
                    "status_novo": StatusOrdemServico.AGUARDANDO_DOCUMENTOS.value,
                    "motivo_pendencia": None,
                    "observacao": "Abertura inicial.",
                    "usuario_id": resp_id,
                    "usuario_nome": "Operador Recife",
                    "ocorrido_em": t0,
                    "registrado_em": t0,
                },
                {
                    "id": uuid4(),
                    "seq": 2,
                    "ordem_servico_id": os_id_2,
                    "status_anterior": StatusOrdemServico.AGUARDANDO_DOCUMENTOS.value,
                    "status_novo": StatusOrdemServico.PENDENCIA_DETRAN.value,
                    "motivo_pendencia": MotivoPendenciaOS.EXIGENCIA_DETRAN.value,
                    "observacao": "Nota fiscal precisa de correção.",
                    "usuario_id": resp_id,
                    "usuario_nome": "Operador Recife",
                    "ocorrido_em": t1,
                    "registrado_em": t1,
                },
            ],
            "materiais_kit": [],
        },
    }

    return {"os_1": os_1, "os_2": os_2, "detalhes": detalhes}


def _mock_servicos_operacional(
    monkeypatch,
    *,
    ordens_custom: list[dict] | None = None,
    detalhes_custom: dict[str, dict] | None = None,
    capturar: dict | None = None,
):
    import streamlit as st

    import src.services.operacional_service as op_svc

    st.cache_data.clear()

    cenario = _criar_cenario_operacional()
    ordens_base = ordens_custom if ordens_custom is not None else [cenario["os_1"], cenario["os_2"]]
    detalhes = detalhes_custom if detalhes_custom is not None else cenario["detalhes"]

    def _listar(
        status_atual=None,
        placa_busca=None,
        cliente_busca=None,
        apenas_sla_atrasado=False,
    ):
        if capturar is not None:
            capturar.setdefault("listar_chamadas", []).append(
                {
                    "status_atual": status_atual,
                    "placa_busca": placa_busca,
                    "cliente_busca": cliente_busca,
                    "apenas_sla_atrasado": apenas_sla_atrasado,
                }
            )
        resultado = list(ordens_base)
        if status_atual is not None:
            resultado = [o for o in resultado if o["status_atual"] == status_atual]
        if placa_busca:
            termo = placa_busca.lower()
            resultado = [
                o
                for o in resultado
                if termo in (o.get("veiculo_placa") or "").lower()
                or termo in o["veiculo_chassi"].lower()
                or termo in (o.get("numero_protocolo_detran") or "").lower()
            ]
        if cliente_busca:
            termo = cliente_busca.lower()
            resultado = [
                o
                for o in resultado
                if termo in o["cliente_nome"].lower() or termo in o["cliente_cpf_cnpj"].lower()
            ]
        if apenas_sla_atrasado:
            resultado = [o for o in resultado if o.get("sla_atrasado")]
        return resultado

    def _obter(os_id):
        return detalhes[str(os_id)]

    def _repasse(**kwargs):
        if capturar is not None:
            capturar["registrar_repasse_dua"] = kwargs
        return uuid4()

    def _avancar(**kwargs):
        if capturar is not None:
            capturar["avancar_status_os"] = kwargs

    monkeypatch.setattr(op_svc, "listar_ordens_servico", _listar)
    monkeypatch.setattr(op_svc, "obter_ordem_servico", _obter)
    monkeypatch.setattr(op_svc, "registrar_repasse_dua", _repasse)
    monkeypatch.setattr(op_svc, "avancar_status_os", _avancar)
    return cenario


def test_pagina_operacional_filtros_repassados_e_detalhes_kit_linha_tempo(monkeypatch):
    capturado: dict = {}
    cenario = _mock_servicos_operacional(monkeypatch, capturar=capturado)

    at = AppTest.from_file(str(PAGE_OPERACIONAL))
    at.session_state["usuario_autenticado"] = _usuario_teste("OPERADOR")
    at.run(timeout=30)

    assert not at.exception
    assert any("Operacional Detran-PE" in t.value for t in at.title)
    assert len(at.metric) == 4
    assert capturado["listar_chamadas"][-1] == {
        "status_atual": None,
        "placa_busca": None,
        "cliente_busca": None,
        "apenas_sla_atrasado": False,
    }

    # Painel de detalhes exibe resumo da OS selecionada, kit de materiais e linha do tempo
    texto_markdown = "\n".join(m.value for m in at.markdown)
    assert "Maria Silva" in texto_markdown
    assert "PEQ1A23" in texto_markdown
    assert "Transferência de Propriedade" in texto_markdown
    assert "Abertura" in texto_markdown
    assert "Aguardando Documentos -> Em Vistoria" in texto_markdown
    assert "Vistoria realizada no pátio." in texto_markdown
    assert "Operador Recife" in texto_markdown

    # Kit de materiais e tabela de OS com SLA atrasado aparecem na interface
    textos_dfs = " ".join(df.value.to_string() for df in at.dataframe)
    assert "ATRASADO" in textos_dfs
    assert "Capa de processo" in textos_dfs or "Capa de processo" in texto_markdown

    # Aplica filtros operacionais e confirma repasse exato ao service
    sel_status = next(s for s in at.selectbox if "Status" in s.label)
    sel_status.select("Pendência no Detran-PE")

    inp_placa = next(t for t in at.text_input if "Placa" in t.label)
    inp_placa.set_value("DET-2026")

    inp_cliente = next(t for t in at.text_input if "Cliente" in t.label)
    inp_cliente.set_value("João")

    chk_sla = next(c for c in at.checkbox if c.label == "Apenas com SLA atrasado")
    chk_sla.check()
    at.run(timeout=30)

    assert not at.exception
    assert capturado["listar_chamadas"][-1] == {
        "status_atual": StatusOrdemServico.PENDENCIA_DETRAN.value,
        "placa_busca": "DET-2026",
        "cliente_busca": "João",
        "apenas_sla_atrasado": True,
    }
    assert any("Nenhuma Ordem de Serviço encontrada" in i.value for i in at.info)

    # Desmarca apenas SLA atrasado para exibir OS 2 (que já tem DUA repassada)
    chk_sla = next(c for c in at.checkbox if c.label == "Apenas com SLA atrasado")
    chk_sla.uncheck()
    at.run(timeout=30)

    assert not at.exception
    assert any("210,00" in s.value for s in at.success), (
        "OS com dua_repassada=True deve exibir confirmação com o valor real pago"
    )
    assert str(cenario["os_2"]["id"]) == at.session_state["op_os_selecionada"]


def test_pagina_operacional_registrar_repasse_dua(monkeypatch):
    capturado: dict = {}
    cenario = _mock_servicos_operacional(monkeypatch, capturar=capturado)
    uid_ator = uuid4()

    at = AppTest.from_file(str(PAGE_OPERACIONAL))
    at.session_state["usuario_autenticado"] = {
        "id": uid_ator,
        "nome": "Operador DUA",
        "email": "dua@ufape.edu.br",
        "perfil": "OPERADOR",
        "ativo": True,
    }
    at.run(timeout=30)
    assert not at.exception

    # Valor real da guia DUA vem pré-preenchido com valor_taxas_detran (185.40)
    inp_valor = next(n for n in at.number_input if "Valor real da guia DUA" in n.label)
    assert round(float(inp_valor.value), 2) == 185.40
    inp_valor.set_value(192.75)

    sel_forma = next(s for s in at.selectbox if "Forma de pagamento" in s.label)
    sel_forma.select("Transferência")

    # Sem a confirmação obrigatória: aviso exibido e o service não é chamado
    btn_dua = next(b for b in at.button if b.label == "Registrar Repasse DUA")
    btn_dua.click()
    at.run(timeout=30)

    assert not at.exception
    assert "registrar_repasse_dua" not in capturado
    assert any("confirmação" in w.value.lower() for w in at.warning)

    chk_confirma = next(c for c in at.checkbox if "Confirmo os dados" in c.label)
    assert chk_confirma.value is False
    chk_confirma.check()
    btn_dua = next(b for b in at.button if b.label == "Registrar Repasse DUA")
    btn_dua.click()
    at.run(timeout=30)

    assert not at.exception
    assert "registrar_repasse_dua" in capturado
    payload = capturado["registrar_repasse_dua"]
    assert payload["os_id"] == str(cenario["os_1"]["id"])
    assert payload["valor_dua_real"] == Decimal("192.75")
    assert payload["forma_pagamento"] == FormaPagamento.TRANSFERENCIA.value
    assert payload["usuario_id"] == uid_ator
    assert payload["ocorrido_em"].tzinfo is not None


def test_pagina_operacional_avancar_etapa_protocolo_e_pendencia_dinamicos(monkeypatch):
    capturado: dict = {}
    cenario = _mock_servicos_operacional(monkeypatch, capturar=capturado)
    uid_ator = uuid4()

    at = AppTest.from_file(str(PAGE_OPERACIONAL))
    at.session_state["usuario_autenticado"] = {
        "id": uid_ator,
        "nome": "Operador Esteira",
        "email": "esteira@ufape.edu.br",
        "perfil": "OPERADOR",
        "ativo": True,
    }
    at.run(timeout=30)
    assert not at.exception

    # 1) Seleciona PROTOCOLADO_DETRAN fora do st.form -> campo de protocolo aparece dinamicamente
    sel_etapa = next(s for s in at.selectbox if "Próxima etapa" in s.label)
    sel_etapa.select("Protocolado no Detran-PE")
    at.run(timeout=30)

    assert not at.exception
    labels_texto = [t.label for t in at.text_input]
    assert "Número do protocolo Detran-PE *" in labels_texto
    assert not any("Motivo da pendência" in s.label for s in at.selectbox)

    inp_proto = next(t for t in at.text_input if t.label == "Número do protocolo Detran-PE *")
    inp_proto.set_value("PE-2026-5544")
    inp_obs = next(t for t in at.text_input if "Observação" in t.label)
    inp_obs.set_value("Protocolado no posto Detran.")

    btn_avancar = next(b for b in at.button if b.label == "Avançar Etapa")
    btn_avancar.click()
    at.run(timeout=30)

    assert not at.exception
    assert "avancar_status_os" in capturado
    avanco_prot = capturado["avancar_status_os"]
    assert avanco_prot["os_id"] == str(cenario["os_1"]["id"])
    assert avanco_prot["novo_status"] == StatusOrdemServico.PROTOCOLADO_DETRAN.value
    assert avanco_prot["numero_protocolo_detran"] == "PE-2026-5544"
    assert avanco_prot["motivo_pendencia"] is None
    assert avanco_prot["observacao"] == "Protocolado no posto Detran."
    assert avanco_prot["usuario_id"] == uid_ator
    assert avanco_prot["ocorrido_em"].tzinfo is not None

    # 2) Seleciona PENDENCIA_DETRAN -> campo de motivo da pendência aparece e protocolo some
    sel_etapa = next(s for s in at.selectbox if "Próxima etapa" in s.label)
    sel_etapa.select("Pendência no Detran-PE")
    at.run(timeout=30)

    assert not at.exception
    assert not any(t.label == "Número do protocolo Detran-PE *" for t in at.text_input)
    sel_motivo = next(s for s in at.selectbox if "Motivo da pendência" in s.label)
    sel_motivo.select("Multa ou débito em aberto")

    inp_obs = next(t for t in at.text_input if "Observação" in t.label)
    inp_obs.set_value("IPVA em aberto.")
    btn_avancar = next(b for b in at.button if b.label == "Avançar Etapa")
    btn_avancar.click()
    at.run(timeout=30)

    assert not at.exception
    avanco_pend = capturado["avancar_status_os"]
    assert avanco_pend["novo_status"] == StatusOrdemServico.PENDENCIA_DETRAN.value
    assert avanco_pend["motivo_pendencia"] == MotivoPendenciaOS.MULTA_OU_DEBITO_ABERTO.value
    assert avanco_pend["numero_protocolo_detran"] is None


def test_pagina_operacional_respeita_vistoria_obrigatoria_e_trata_erros_dominio(monkeypatch):
    cenario = _criar_cenario_operacional()
    os_sem_vistoria = {
        **cenario["os_1"],
        "status_atual": StatusOrdemServico.AGUARDANDO_DOCUMENTOS.value,
        "servico_exige_vistoria": True,
        "ja_passou_por_vistoria": False,
        "insumos_baixados": False,
    }
    detalhe_sem_vistoria = {
        **cenario["detalhes"][str(cenario["os_1"]["id"])],
        **os_sem_vistoria,
    }

    _mock_servicos_operacional(
        monkeypatch,
        ordens_custom=[os_sem_vistoria],
        detalhes_custom={str(os_sem_vistoria["id"]): detalhe_sem_vistoria},
    )

    import src.services.operacional_service as op_svc

    monkeypatch.setattr(
        op_svc,
        "avancar_status_os",
        MagicMock(
            side_effect=EstoqueInsuficienteError("Saldo insuficiente para baixar Capa de processo.")
        ),
    )

    at = AppTest.from_file(str(PAGE_OPERACIONAL))
    at.session_state["usuario_autenticado"] = _usuario_teste("OPERADOR")
    at.run(timeout=30)

    assert not at.exception
    # Máquina de estados: exige vistoria e não passou -> bloqueia Protocolado no Detran-PE
    sel_etapa = next(s for s in at.selectbox if "Próxima etapa" in s.label)
    assert "Protocolado no Detran-PE" not in sel_etapa.options
    assert "Em Vistoria" in sel_etapa.options

    # Erro de estoque insuficiente exibido amigavelmente via st.error
    btn_avancar = next(b for b in at.button if b.label == "Avançar Etapa")
    btn_avancar.click()
    at.run(timeout=30)

    assert not at.exception
    assert any("Saldo insuficiente" in e.value for e in at.error)

    # Erro de regra de negócio no repasse DUA também exibido via st.error
    monkeypatch.setattr(
        op_svc,
        "registrar_repasse_dua",
        MagicMock(side_effect=RegraNegocioError("Valor da guia DUA incompatível com a regra.")),
    )
    chk_confirma = next(c for c in at.checkbox if "Confirmo os dados" in c.label)
    chk_confirma.check()
    btn_dua = next(b for b in at.button if b.label == "Registrar Repasse DUA")
    btn_dua.click()
    at.run(timeout=30)

    assert not at.exception
    assert any("Valor da guia DUA incompatível" in e.value for e in at.error)


def test_pagina_operacional_os_terminal_oculta_formularios_acao(monkeypatch):
    cenario = _criar_cenario_operacional()
    os_concluida = {
        **cenario["os_2"],
        "status_atual": StatusOrdemServico.CONCLUIDO.value,
        "motivo_pendencia": None,
        "data_conclusao": datetime(2026, 11, 29, 10, 0, 0, tzinfo=TZ_RECIFE),
        "sla_atrasado": False,
    }
    detalhe_concluida = {
        **cenario["detalhes"][str(cenario["os_2"]["id"])],
        **os_concluida,
    }
    _mock_servicos_operacional(
        monkeypatch,
        ordens_custom=[os_concluida],
        detalhes_custom={str(os_concluida["id"]): detalhe_concluida},
    )

    at = AppTest.from_file(str(PAGE_OPERACIONAL))
    at.session_state["usuario_autenticado"] = _usuario_teste("OPERADOR")
    at.run(timeout=30)

    assert not at.exception
    labels_botoes = [b.label for b in at.button]
    assert "Registrar Repasse DUA" not in labels_botoes
    assert "Avançar Etapa" not in labels_botoes
    assert any("encerrada" in i.value.lower() for i in at.info)


def test_pagina_operacional_os_sem_taxa_detran_exibe_isento_sem_formulario_dua(monkeypatch):
    cenario = _criar_cenario_operacional()
    os_sem_taxa = {
        **cenario["os_1"],
        "id": uuid4(),
        "venda_id": uuid4(),
        "codigo_venda": 104,
        "servico_nome": "1º Emplacamento",
        "valor_taxas_detran": Decimal("0.00"),
        "valor_total": Decimal("300.00"),
        "dua_repassada": False,
        "valor_dua_real": None,
    }
    detalhe_sem_taxa = {
        **cenario["detalhes"][str(cenario["os_1"]["id"])],
        **os_sem_taxa,
    }
    _mock_servicos_operacional(
        monkeypatch,
        ordens_custom=[os_sem_taxa],
        detalhes_custom={str(os_sem_taxa["id"]): detalhe_sem_taxa},
    )

    at = AppTest.from_file(str(PAGE_OPERACIONAL))
    at.session_state["usuario_autenticado"] = _usuario_teste("OPERADOR")
    at.run(timeout=30)

    assert not at.exception
    texto_markdown = "\n".join(m.value for m in at.markdown)
    assert "Isento" in texto_markdown
    assert "DUA: Isento" in texto_markdown
    assert "DUA: Pendente" not in texto_markdown
    assert any("não possui taxa Detran/DUA" in i.value for i in at.info)
    # Nada de formulário pré-preenchido com R$ 1,00 nem botão de repasse
    assert not any("Valor real da guia DUA" in n.label for n in at.number_input)
    assert "Registrar Repasse DUA" not in [b.label for b in at.button]
    assert not any("Confirmo os dados" in c.label for c in at.checkbox)


def test_pagina_operacional_os_com_taxa_detran_pendente_mantem_formulario_dua(monkeypatch):
    cenario = _mock_servicos_operacional(monkeypatch)

    at = AppTest.from_file(str(PAGE_OPERACIONAL))
    at.session_state["usuario_autenticado"] = _usuario_teste("OPERADOR")
    at.run(timeout=30)

    assert not at.exception
    assert at.session_state["op_os_selecionada"] == str(cenario["os_1"]["id"])
    texto_markdown = "\n".join(m.value for m in at.markdown)
    assert "Pendente" in texto_markdown
    assert "DUA: Pendente" in texto_markdown
    assert "DUA: Isento" not in texto_markdown
    assert "Registrar Repasse DUA" in [b.label for b in at.button]


def test_pagina_operacional_os_sem_taxas_detran_nao_infla_aguardando_repasse_dua(monkeypatch):
    cenario = _criar_cenario_operacional()
    os_sem_taxa = {
        **cenario["os_1"],
        "id": uuid4(),
        "venda_id": uuid4(),
        "codigo_venda": 103,
        "valor_taxas_detran": Decimal("0.00"),
        "valor_total": Decimal("300.00"),
        "dua_repassada": False,
    }
    detalhes = {
        **cenario["detalhes"],
        str(os_sem_taxa["id"]): {
            **cenario["detalhes"][str(cenario["os_1"]["id"])],
            **os_sem_taxa,
        },
    }
    _mock_servicos_operacional(
        monkeypatch,
        ordens_custom=[cenario["os_1"], os_sem_taxa],
        detalhes_custom=detalhes,
    )

    at = AppTest.from_file(str(PAGE_OPERACIONAL))
    at.session_state["usuario_autenticado"] = _usuario_teste("OPERADOR")
    at.run(timeout=30)

    assert not at.exception
    metricas = {m.label: m.value for m in at.metric}
    assert metricas["OS Exibidas"] == "2"
    assert metricas["Aguardando Repasse DUA"] == "1"
