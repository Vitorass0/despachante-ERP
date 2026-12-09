from __future__ import annotations

from datetime import date, timedelta
from decimal import ROUND_HALF_UP, Decimal
from typing import Any

import streamlit as st

from src.core.clock import agora, combinar_data_ui
from src.domain.enums import (
    MotivoCancelamentoVenda,
    PapelCliente,
    PerfilUsuario,
    StatusVenda,
    TurnoAgenda,
)
from src.services import cadastros_service, vendas_service
from src.ui.components import (
    ROTULOS_MOTIVO_CANCELAMENTO,
    ROTULOS_PAPEL_CLIENTE,
    ROTULOS_STATUS_OS,
    ROTULOS_STATUS_VENDA,
    ROTULOS_TURNO,
    esc,
    estilizar_tabela_status,
    executar_escrita_ui,
    exibir_flash_sucesso,
    formatar_brl,
    formatar_cpf_cnpj,
    formatar_data_br,
    formatar_data_hora_recife,
    formatar_placa,
    obter_usuario_sessao,
    render_cabecalho_pagina,
    render_cabecalho_secao,
    render_kv_card,
    render_pill_html,
    render_selo_selecao,
)

_DIAS_SEMANA = ("Seg", "Ter", "Qua", "Qui", "Sex", "Sáb", "Dom")
_CHAVE_SERVICO_ANTERIOR = "_orc_ultimo_servico_id"
_CHAVE_RESET_ORC = "_orc_reset_pendente"
_CHAVE_HONORARIOS = "orc_valor_honorarios"
_CHAVE_TAXAS = "orc_valor_taxas_detran"
_CHAVE_DESCONTO = "orc_valor_desconto"


@st.cache_data(ttl=30)
def _carregar_vagas(
    data_inicio: date | None,
    data_fim: date | None,
    apenas_com_saldo: bool,
) -> list[dict[str, Any]]:
    return vendas_service.listar_vagas(
        data_inicio=data_inicio,
        data_fim=data_fim,
        apenas_com_saldo=apenas_com_saldo,
    )


@st.cache_data(ttl=30)
def _carregar_clientes_ativos() -> list[dict[str, Any]]:
    return cadastros_service.listar_clientes(apenas_ativos=True)


@st.cache_data(ttl=30)
def _carregar_veiculos_ativos() -> list[dict[str, Any]]:
    return cadastros_service.listar_veiculos(apenas_ativos=True)


@st.cache_data(ttl=30)
def _carregar_servicos_ativos() -> list[dict[str, Any]]:
    return cadastros_service.listar_servicos(apenas_ativos=True)


@st.cache_data(ttl=30)
def _carregar_vendas(status_venda: str | None, busca: str | None) -> list[dict[str, Any]]:
    return vendas_service.listar_vendas(status_venda=status_venda, busca=busca)


@st.cache_data(ttl=30)
def _carregar_venda_detalhe(venda_id: str) -> dict[str, Any]:
    return vendas_service.obter_venda(venda_id)


def _quantizar_moeda(valor: float | Decimal) -> Decimal:
    return Decimal(str(valor)).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)


def _vagas_livres(vaga: dict[str, Any]) -> int:
    if vaga.get("vagas_livres") is not None:
        return int(vaga["vagas_livres"])
    return int(vaga["capacidade_maxima"]) - int(vaga["vagas_ocupadas"])


def _formatar_agendamento(data_atendimento: date | None, turno: str | None) -> str:
    if data_atendimento is None or not turno:
        return "Sem agendamento (balcão)"
    return f"{formatar_data_br(data_atendimento)} — {ROTULOS_TURNO.get(turno, turno)}"


def _resetar_rascunho_orcamento() -> None:
    st.session_state[_CHAVE_RESET_ORC] = True


def _sincronizar_selecao(chave: str, opcoes: list[str]) -> None:
    """Garante que a chave em session_state aponte para uma opção válida atual."""
    if opcoes and st.session_state.get(chave) not in opcoes:
        st.session_state[chave] = opcoes[0]


def _formatar_opcao_venda(venda: dict[str, Any]) -> str:
    status_rot = ROTULOS_STATUS_VENDA.get(venda["status_venda"], venda["status_venda"])
    return (
        f"#{venda['codigo_venda']} — {venda['cliente_nome']} — "
        f"{venda['servico_nome']} — {formatar_brl(venda['valor_total'])} [{status_rot}]"
    )


def _render_grade_semanal_agenda(inicio_semana: date, vagas_semana: list[dict[str, Any]]) -> None:
    """Renderiza a grade semanal (segunda a domingo) com vagas livres e ocupadas por turno."""
    hoje_recife = agora().date()
    mapa_semana = {(v["data_atendimento"], v["turno"]): v for v in vagas_semana}
    colunas = st.columns(7)

    for idx, col in enumerate(colunas):
        dia = inicio_semana + timedelta(days=idx)
        eh_hoje = dia == hoje_recife
        with col, st.container(border=True):
            selo_hoje = render_pill_html("HOJE", "brand") if eh_hoje else ""
            turnos_html: list[str] = []
            for turno in (TurnoAgenda.MANHA.value, TurnoAgenda.TARDE.value):
                rotulo_turno = ROTULOS_TURNO.get(turno, turno)
                vaga = mapa_semana.get((dia, turno))
                if vaga is None:
                    turnos_html.append(
                        f'<div class="erp-shift-box">'
                        f"<strong>{esc(rotulo_turno)}</strong><br>"
                        f'<span style="color:#64748B;">Sem vaga</span>'
                        f"</div>"
                    )
                    continue
                livres = _vagas_livres(vaga)
                ocupadas = int(vaga["vagas_ocupadas"])
                capacidade = int(vaga["capacidade_maxima"])
                classe_turno = (
                    "erp-shift-full"
                    if livres <= 0
                    else ("erp-shift-warn" if livres == 1 else "erp-shift-ok")
                )
                turnos_html.append(
                    f'<div class="erp-shift-box {classe_turno}">'
                    f"<strong>{esc(rotulo_turno)}</strong>: {livres} livre(s)<br>"
                    f'<span style="color:#475569;">Ocupação: {ocupadas}/{capacidade}</span>'
                    f"</div>"
                )
            st.markdown(
                f'<div class="erp-day-title">'
                f"<span>{_DIAS_SEMANA[idx]} {dia.strftime('%d/%m')}</span>"
                f"{selo_hoje}"
                f"</div>"
                f'{"".join(turnos_html)}',
                unsafe_allow_html=True,
            )


def _render_aba_agenda(usuario: dict[str, Any]) -> None:
    """Renderiza visualização semanal da agenda, tabela de vagas e ajuste por ADMIN."""
    exibir_flash_sucesso("vendas_agenda")
    hoje_recife = agora().date()

    c_dt_ref, c_sem_info = st.columns([1.2, 2.8])
    data_ref = c_dt_ref.date_input(
        "Data de referência da semana",
        value=hoje_recife,
        key="agenda_data_referencia",
    )
    inicio_semana = data_ref - timedelta(days=data_ref.weekday())
    fim_semana = inicio_semana + timedelta(days=6)
    with c_sem_info:
        render_cabecalho_secao(
            "Mapa Semanal de Capacidade por Turno",
            f"Semana de {formatar_data_br(inicio_semana)} a {formatar_data_br(fim_semana)} "
            "(Segunda a Domingo)",
        )

    vagas_periodo = _carregar_vagas(inicio_semana, fim_semana, False)
    vagas_semana = [
        v for v in vagas_periodo if inicio_semana <= v["data_atendimento"] <= fim_semana
    ]

    cap_total = sum(int(v["capacidade_maxima"]) for v in vagas_semana)
    ocup_total = sum(int(v["vagas_ocupadas"]) for v in vagas_semana)
    livres_total = sum(_vagas_livres(v) for v in vagas_semana)

    m1, m2, m3 = st.columns(3)
    m1.metric("Capacidade da Semana", cap_total)
    m2.metric("Vagas Ocupadas", ocup_total)
    m3.metric(
        "Vagas Livres",
        livres_total,
        delta="Disponível" if livres_total > 0 else "Lotada",
        delta_color="normal" if livres_total > 0 else "inverse",
        delta_arrow="off",
    )

    _render_grade_semanal_agenda(inicio_semana, vagas_semana)

    with st.container(border=True):
        render_cabecalho_secao(
            "Grade Completa de Vagas Cadastradas",
            "Visão tabular de ocupação e saldo disponível para agendamento.",
        )
        apenas_semana = st.checkbox(
            "Filtrar tabela pela semana selecionada",
            value=False,
            key="agenda_tabela_apenas_semana",
        )
        vagas_tabela = vagas_semana if apenas_semana else _carregar_vagas(None, None, False)

        if vagas_tabela:
            st.dataframe(
                estilizar_tabela_status(
                    [
                        {
                            "Data": formatar_data_br(v["data_atendimento"]),
                            "Dia": _DIAS_SEMANA[v["data_atendimento"].weekday()],
                            "Turno": ROTULOS_TURNO.get(v["turno"], v["turno"]),
                            "Capacidade": int(v["capacidade_maxima"]),
                            "Ocupadas": int(v["vagas_ocupadas"]),
                            "Livres": _vagas_livres(v),
                            "Situação": "Disponível" if _vagas_livres(v) > 0 else "Esgotada",
                        }
                        for v in vagas_tabela
                    ],
                    ("Situação",),
                ),
                width="stretch",
                hide_index=True,
            )
        else:
            st.info(
                "Nenhuma vaga cadastrada na agenda para o período selecionado.",
                icon=":material/event_busy:",
            )

    with st.container(border=True):
        render_cabecalho_secao(
            "Cadastro e Ajuste de Capacidade",
            "Planejamento operacional de vagas de atendimento por data e turno.",
            pill=("Exclusivo ADMIN", "brand"),
        )
        if usuario["perfil"] != PerfilUsuario.ADMIN:
            st.info(
                "O cadastro e o ajuste de capacidade de vagas na agenda exigem perfil ADMIN.",
                icon=":material/lock:",
            )
            return

        with st.form("form_vaga_agenda"):
            c1, c2, c3 = st.columns(3)
            data_atendimento = c1.date_input(
                "Data de atendimento *",
                value=hoje_recife,
                key="vaga_data_atendimento",
            )
            turno = c2.selectbox(
                "Turno *",
                options=[TurnoAgenda.MANHA.value, TurnoAgenda.TARDE.value],
                format_func=lambda t: ROTULOS_TURNO.get(t, t),
                key="vaga_turno",
            )
            capacidade_maxima = c3.number_input(
                "Capacidade máxima *",
                min_value=1,
                value=5,
                step=1,
                key="vaga_capacidade_maxima",
            )

            if st.form_submit_button(
                "Salvar Capacidade da Vaga", type="primary", icon=":material/save:"
            ):
                executar_escrita_ui(
                    "vendas_agenda",
                    "Capacidade da vaga salva com sucesso.",
                    lambda: vendas_service.criar_ou_atualizar_vaga(
                        data_atendimento=data_atendimento,
                        turno=turno,
                        capacidade_maxima=int(capacidade_maxima),
                        usuario_id=usuario["id"],
                    ),
                )


def _render_novo_orcamento(usuario: dict[str, Any], hoje_recife: date) -> None:
    """Renderiza o formulário reativo de criação de orçamento."""
    if st.session_state.pop(_CHAVE_RESET_ORC, False):
        st.session_state.pop(_CHAVE_SERVICO_ANTERIOR, None)
        st.session_state[_CHAVE_DESCONTO] = 0.0
        st.session_state["orc_vaga_id"] = ""

    clientes = _carregar_clientes_ativos()
    veiculos = _carregar_veiculos_ativos()
    servicos = _carregar_servicos_ativos()

    with st.expander("Novo Orçamento (Simulador de Balcão)", expanded=True, icon=":material/add:"):
        if not clientes or not veiculos or not servicos:
            st.warning(
                "Para criar orçamentos, cadastre ao menos um cliente, um veículo e um serviço "
                "ativos no módulo Cadastros.",
                icon=":material/warning:",
            )
            return

        clientes_map = {str(c["id"]): c for c in clientes}
        veiculos_map = {str(v["id"]): v for v in veiculos}
        servicos_map = {str(s["id"]): s for s in servicos}
        _sincronizar_selecao("orc_cliente_id", list(clientes_map.keys()))
        _sincronizar_selecao("orc_veiculo_id", list(veiculos_map.keys()))
        _sincronizar_selecao("orc_servico_id", list(servicos_map.keys()))

        vagas_raw = _carregar_vagas(hoje_recife, None, True)
        vagas_futuras = [
            v for v in vagas_raw if v["data_atendimento"] >= hoje_recife and _vagas_livres(v) > 0
        ]
        vagas_map = {str(v["id"]): v for v in vagas_futuras}

        c_cli, c_pap, c_vei = st.columns([2, 1, 2])
        sel_cliente_id = c_cli.selectbox(
            "Cliente *",
            options=list(clientes_map.keys()),
            format_func=lambda cid: (
                f"{clientes_map[cid]['nome_razao_social']} "
                f"({formatar_cpf_cnpj(clientes_map[cid]['cpf_cnpj'])})"
            ),
            key="orc_cliente_id",
        )
        sel_papel = c_pap.selectbox(
            "Papel do cliente *",
            options=[p.value for p in PapelCliente],
            format_func=lambda p: ROTULOS_PAPEL_CLIENTE.get(p, p),
            key="orc_papel_cliente",
        )
        sel_veiculo_id = c_vei.selectbox(
            "Veículo *",
            options=list(veiculos_map.keys()),
            format_func=lambda vid: (
                f"{veiculos_map[vid]['marca_modelo']} — "
                f"{formatar_placa(veiculos_map[vid]['placa'])} "
                f"({veiculos_map[vid]['chassi']})"
            ),
            key="orc_veiculo_id",
        )

        c_srv, c_vaga = st.columns(2)
        sel_servico_id = c_srv.selectbox(
            "Serviço *",
            options=list(servicos_map.keys()),
            format_func=lambda sid: (
                f"{servicos_map[sid]['nome']} "
                f"(Hon.: {formatar_brl(servicos_map[sid]['valor_honorario_padrao'])} | "
                f"Taxa est.: {formatar_brl(servicos_map[sid]['valor_taxa_detran_estimada'])})"
            ),
            key="orc_servico_id",
        )

        if st.session_state.get(_CHAVE_SERVICO_ANTERIOR) != sel_servico_id:
            srv_sel = servicos_map[sel_servico_id]
            st.session_state[_CHAVE_SERVICO_ANTERIOR] = sel_servico_id
            st.session_state[_CHAVE_HONORARIOS] = float(srv_sel["valor_honorario_padrao"])
            st.session_state[_CHAVE_TAXAS] = float(srv_sel["valor_taxa_detran_estimada"])
        if _CHAVE_DESCONTO not in st.session_state:
            st.session_state[_CHAVE_DESCONTO] = 0.0

        opcoes_vaga = [""] + list(vagas_map.keys())
        _sincronizar_selecao("orc_vaga_id", opcoes_vaga)

        sel_vaga_id = c_vaga.selectbox(
            "Vaga na agenda (opcional)",
            options=opcoes_vaga,
            format_func=lambda vid: (
                "Sem agendamento (balcão)"
                if vid == ""
                else (
                    f"{formatar_data_br(vagas_map[vid]['data_atendimento'])} — "
                    f"{ROTULOS_TURNO.get(vagas_map[vid]['turno'], vagas_map[vid]['turno'])} "
                    f"({_vagas_livres(vagas_map[vid])} livre(s))"
                )
            ),
            key="orc_vaga_id",
        )

        srv_atual = servicos_map[sel_servico_id]
        pills_srv = [
            render_pill_html(f"SLA catálogo: {srv_atual['sla_dias_corridos']} dia(s)", "brand"),
            render_pill_html(
                "Exige vistoria" if srv_atual["exige_vistoria"] else "Sem vistoria",
                "warn" if srv_atual["exige_vistoria"] else "neutral",
            ),
        ]
        st.markdown(
            f'<div class="erp-pills-inline" style="margin:0.1rem 0 0.5rem 0;">'
            f'{"".join(pills_srv)}</div>',
            unsafe_allow_html=True,
        )

        c_hon, c_tax, c_desc, c_dt_orc, c_dt_venc = st.columns(5)
        valor_honorarios = c_hon.number_input(
            "Honorários (R$) *",
            min_value=0.00,
            step=10.00,
            format="%.2f",
            key=_CHAVE_HONORARIOS,
        )
        valor_taxas_detran = c_tax.number_input(
            "Taxas Detran (R$) *",
            min_value=0.00,
            step=10.00,
            format="%.2f",
            key=_CHAVE_TAXAS,
        )
        valor_desconto = c_desc.number_input(
            "Desconto (R$)",
            min_value=0.00,
            step=10.00,
            format="%.2f",
            key=_CHAVE_DESCONTO,
        )
        data_orcamento = c_dt_orc.date_input(
            "Data do orçamento *",
            value=hoje_recife,
            key="orc_data_orcamento",
        )
        data_vencimento = c_dt_venc.date_input(
            "Vencimento do recebimento *",
            value=hoje_recife,
            key="orc_data_vencimento",
        )

        hon_dec = _quantizar_moeda(valor_honorarios)
        taxas_dec = _quantizar_moeda(valor_taxas_detran)
        desc_dec = _quantizar_moeda(valor_desconto)
        hon_liq_dec = hon_dec - desc_dec
        valor_liquido = hon_dec + taxas_dec - desc_dec

        m1, m2, m3 = st.columns(3)
        m1.metric("Honorário Líquido", formatar_brl(hon_liq_dec))
        m2.metric("Taxas Detran", formatar_brl(taxas_dec))
        m3.metric("Valor Líquido do Orçamento", formatar_brl(valor_liquido))

        if desc_dec > hon_dec:
            st.warning(
                "O desconto não pode ultrapassar o valor dos honorários.",
                icon=":material/warning:",
            )

        if st.button(
            "Criar Orçamento",
            type="primary",
            icon=":material/request_quote:",
            key="btn_criar_orcamento",
        ):
            executar_escrita_ui(
                "vendas_orcamentos",
                "Orçamento criado com sucesso.",
                lambda: vendas_service.criar_orcamento(
                    cliente_id=sel_cliente_id,
                    papel_cliente=sel_papel,
                    veiculo_id=sel_veiculo_id,
                    servico_id=sel_servico_id,
                    agenda_vaga_id=None if sel_vaga_id == "" else sel_vaga_id,
                    valor_honorarios=hon_dec,
                    valor_taxas_detran=taxas_dec,
                    valor_desconto=desc_dec,
                    data_vencimento_recebimento=data_vencimento,
                    usuario_id=usuario["id"],
                    ocorrido_em=combinar_data_ui(data_orcamento),
                ),
                ao_sucesso=_resetar_rascunho_orcamento,
            )


def _render_comprovante_venda(detalhe: dict[str, Any]) -> None:
    """Exibe o Resumo / Comprovante do Contrato para a venda ou orçamento selecionado."""
    status_venda = detalhe["status_venda"]
    status_rotulo = ROTULOS_STATUS_VENDA.get(status_venda, status_venda)
    var_status = (
        "ok"
        if status_venda == StatusVenda.CONTRATADO
        else ("warn" if status_venda == StatusVenda.ORCAMENTO else "neutral")
    )

    with st.container(border=True):
        render_cabecalho_secao(
            f"Resumo / Comprovante do Contrato — #{detalhe['codigo_venda']}",
            f"Emitido em {formatar_data_hora_recife(detalhe['ocorrido_em'])}",
            pill=(status_rotulo, var_status),
        )
        if detalhe.get("contratado_em"):
            st.caption(
                f"Contratado em: {formatar_data_hora_recife(detalhe['contratado_em'])} | "
                f"Responsável: {detalhe.get('usuario_nome') or '—'}"
            )
        if detalhe.get("cancelado_em"):
            motivo_raw = detalhe.get("motivo_cancelamento") or ""
            motivo_rot = ROTULOS_MOTIVO_CANCELAMENTO.get(motivo_raw, motivo_raw or "—")
            st.caption(
                f"Cancelado em: {formatar_data_hora_recife(detalhe['cancelado_em'])} | "
                f"Motivo: {motivo_rot} | Por: {detalhe.get('cancelado_por_nome') or '—'}"
            )

        c_cli, c_vei, c_srv = st.columns(3)
        with c_cli:
            papel_rot = ROTULOS_PAPEL_CLIENTE.get(
                detalhe["papel_cliente"], detalhe["papel_cliente"]
            )
            render_kv_card(
                "Cliente",
                [
                    ("Nome / Razão", detalhe["cliente_nome"], False),
                    ("CPF/CNPJ", formatar_cpf_cnpj(detalhe.get("cliente_cpf_cnpj")), True),
                    ("Telefone", detalhe.get("cliente_telefone") or "—", False),
                    ("Papel", papel_rot, False),
                ],
            )
        with c_vei:
            render_kv_card(
                "Veículo",
                [
                    ("Modelo", detalhe["veiculo_marca_modelo"], False),
                    ("Placa", formatar_placa(detalhe.get("veiculo_placa")), True),
                    ("Chassi", detalhe["veiculo_chassi"], True),
                    ("Renavam", detalhe.get("veiculo_renavam") or "—", True),
                ],
            )
        with c_srv:
            vistoria_txt = "Sim" if detalhe.get("servico_exige_vistoria") else "Não"
            agend_txt = _formatar_agendamento(
                detalhe.get("agenda_data"), detalhe.get("agenda_turno")
            )
            sla_vist = (
                f"{detalhe['servico_sla_dias']} dia(s) corrido(s) · Vistoria: {vistoria_txt}"
            )
            render_kv_card(
                "Serviço e Agendamento",
                [
                    ("Serviço", detalhe["servico_nome"], False),
                    ("SLA / Vistoria", sla_vist, False),
                    ("Agendamento", agend_txt, False),
                    ("Vencimento", formatar_data_br(detalhe["data_vencimento_recebimento"]), False),
                ],
            )

        hon = _quantizar_moeda(detalhe["valor_honorarios"])
        desc = _quantizar_moeda(detalhe["valor_desconto"])
        hon_liq = (
            _quantizar_moeda(detalhe["valor_honorarios_liquido"])
            if detalhe.get("valor_honorarios_liquido") is not None
            else (hon - desc)
        )
        taxas = _quantizar_moeda(detalhe["valor_taxas_detran"])
        total = _quantizar_moeda(detalhe["valor_total"])

        v1, v2, v3, v4, v5 = st.columns(5)
        v1.metric("Honorários", formatar_brl(hon))
        v2.metric("Desconto", formatar_brl(desc))
        v3.metric("Honorário Líquido", formatar_brl(hon_liq))
        v4.metric("Taxas Detran", formatar_brl(taxas))
        v5.metric("Total", formatar_brl(total))

        if detalhe.get("os_id") is not None:
            os_status_raw = detalhe.get("os_status_atual") or ""
            os_status_rot = ROTULOS_STATUS_OS.get(os_status_raw, os_status_raw or "—")
            dua_txt = "Sim" if detalhe.get("os_dua_repassada") else "Não"
            if detalhe.get("os_valor_dua_real") is not None:
                dua_txt = f"Sim ({formatar_brl(detalhe['os_valor_dua_real'])})"
            st.markdown(
                f"**Ordem de Serviço:** Status: **{os_status_rot}** | "
                f"Prazo SLA: {formatar_data_br(detalhe.get('os_data_prazo_sla'))} | "
                f"Protocolo Detran-PE: {detalhe.get('os_numero_protocolo_detran') or '—'} | "
                f"DUA repassada: {dua_txt}"
            )

        titulos = detalhe.get("titulos") or []
        if titulos:
            st.markdown("**Títulos Financeiros Vinculados**")
            st.dataframe(
                estilizar_tabela_status(
                    [
                        {
                            "Descrição": t["descricao"],
                            "Tipo": t["tipo"],
                            "Vencimento": formatar_data_br(t["data_vencimento"]),
                            "Valor": formatar_brl(t["valor_original"]),
                            "Pago": formatar_brl(t["total_pago"]),
                            "Saldo": formatar_brl(t["saldo_aberto"]),
                            "Situação": (
                                f"{t['situacao']} (Em atraso)"
                                if t.get("em_atraso")
                                else t["situacao"]
                            ),
                        }
                        for t in titulos
                    ],
                    ("Situação",),
                ),
                width="stretch",
                hide_index=True,
            )
        else:
            st.caption("Nenhum título financeiro vinculado até o momento.")


def _render_acoes_venda(
    detalhe: dict[str, Any],
    sel_venda_id: str,
    usuario: dict[str, Any],
    hoje_recife: date,
) -> None:
    """Renderiza ações de contratação e cancelamento conforme o status da venda."""
    status_venda = detalhe["status_venda"]

    if status_venda == StatusVenda.ORCAMENTO:
        col_cont, col_canc = st.columns(2)
        with col_cont, st.container(border=True):
            render_cabecalho_secao(
                "Contratar Orçamento",
                "Efetiva o contrato, abre Ordem de Serviço e gera títulos financeiros.",
                pill=("Conversão", "ok"),
            )
            data_contratacao = st.date_input(
                "Data da contratação",
                value=hoje_recife,
                key=f"data_contratacao_{sel_venda_id}",
            )
            if st.button(
                "Contratar",
                type="primary",
                icon=":material/verified:",
                width="stretch",
                key=f"btn_contratar_{sel_venda_id}",
            ):
                executar_escrita_ui(
                    "vendas_gestao",
                    "Venda contratada com sucesso! OS aberta e títulos financeiros gerados.",
                    lambda: vendas_service.contratar_venda(
                        venda_id=sel_venda_id,
                        usuario_id=usuario["id"],
                        ocorrido_em=combinar_data_ui(
                            data_contratacao, minimo=detalhe["ocorrido_em"]
                        ),
                    ),
                )
        with col_canc, st.container(border=True):
            render_cabecalho_secao(
                "Cancelar Orçamento",
                "Encerra a cotação registrando o motivo comercial do cancelamento.",
                pill=("Encerramento", "neutral"),
            )
            with st.form(f"form_cancelar_venda_{sel_venda_id}"):
                c_mot, c_dt_canc = st.columns([2, 1])
                motivo_canc = c_mot.selectbox(
                    "Motivo do cancelamento *",
                    options=[m.value for m in MotivoCancelamentoVenda],
                    format_func=lambda m: ROTULOS_MOTIVO_CANCELAMENTO.get(m, m),
                    key=f"motivo_canc_{sel_venda_id}",
                )
                data_canc = c_dt_canc.date_input(
                    "Data do cancelamento",
                    value=hoje_recife,
                    key=f"data_canc_{sel_venda_id}",
                )
                if st.form_submit_button("Cancelar", icon=":material/cancel:"):
                    executar_escrita_ui(
                        "vendas_gestao",
                        "Venda/orçamento cancelada com sucesso.",
                        lambda: vendas_service.cancelar_venda_ou_os(
                            venda_id=sel_venda_id,
                            motivo_cancelamento=motivo_canc,
                            usuario_id=usuario["id"],
                            ocorrido_em=combinar_data_ui(
                                data_canc, minimo=detalhe["ocorrido_em"]
                            ),
                        ),
                    )
        return

    if status_venda == StatusVenda.CONTRATADO:
        total_baixas = Decimal(str(detalhe.get("total_baixas_vinculadas") or "0.00"))
        if total_baixas > Decimal("0.00"):
            st.warning(
                f"Atenção: esta venda contratada já possui baixas financeiras vinculadas "
                f"({formatar_brl(total_baixas)}) e não pode ser cancelada enquanto houver "
                "recebimento ou repasse pago.",
                icon=":material/warning:",
            )

        with st.container(border=True):
            render_cabecalho_secao(
                "Cancelar Contrato / Ordem de Serviço",
                "Cancela o contrato, libera eventual vaga futura e estorna títulos em aberto.",
                pill=("Operação crítica", "err"),
            )
            with st.form(f"form_cancelar_venda_{sel_venda_id}"):
                c_mot, c_dt_canc = st.columns([2, 1])
                motivo_canc = c_mot.selectbox(
                    "Motivo do cancelamento *",
                    options=[m.value for m in MotivoCancelamentoVenda],
                    format_func=lambda m: ROTULOS_MOTIVO_CANCELAMENTO.get(m, m),
                    key=f"motivo_canc_{sel_venda_id}",
                )
                data_canc = c_dt_canc.date_input(
                    "Data do cancelamento",
                    value=hoje_recife,
                    key=f"data_canc_{sel_venda_id}",
                )
                if st.form_submit_button("Cancelar", icon=":material/cancel:"):
                    executar_escrita_ui(
                        "vendas_gestao",
                        "Venda/orçamento cancelada com sucesso.",
                        lambda: vendas_service.cancelar_venda_ou_os(
                            venda_id=sel_venda_id,
                            motivo_cancelamento=motivo_canc,
                            usuario_id=usuario["id"],
                            ocorrido_em=combinar_data_ui(
                                data_canc, minimo=detalhe["contratado_em"]
                            ),
                        ),
                    )


def _render_aba_orcamentos_contratos(usuario: dict[str, Any]) -> None:
    """Renderiza criação de orçamento, listagem com filtros, comprovante e ações."""
    exibir_flash_sucesso("vendas_orcamentos")
    hoje_recife = agora().date()

    _render_novo_orcamento(usuario, hoje_recife)

    exibir_flash_sucesso("vendas_gestao")
    render_cabecalho_secao(
        "Carteira de Orçamentos e Contratos",
        "Pesquise cotações e contratos emitidos para inspeção de dossiê, contratação ou estorno.",
    )

    cf1, cf2 = st.columns([1, 2])
    filtro_status = cf1.selectbox(
        "Status",
        options=[
            "Todos",
            StatusVenda.ORCAMENTO.value,
            StatusVenda.CONTRATADO.value,
            StatusVenda.CANCELADO.value,
        ],
        key="vendas_filtro_status",
    )
    busca_texto = cf2.text_input(
        "Buscar venda",
        placeholder="Código, cliente, CPF/CNPJ, placa, chassi ou serviço...",
        key="vendas_busca_texto",
    )

    status_arg = None if filtro_status == "Todos" else filtro_status
    busca_arg = busca_texto.strip() or None
    vendas = _carregar_vendas(status_arg, busca_arg)

    if not vendas:
        st.info(
            "Nenhum orçamento ou contrato encontrado para os filtros informados.",
            icon=":material/search_off:",
        )
        return

    st.dataframe(
        estilizar_tabela_status(
            [
                {
                    "Código": f"#{v['codigo_venda']}",
                    "Data": formatar_data_hora_recife(v["ocorrido_em"]),
                    "Status": ROTULOS_STATUS_VENDA.get(v["status_venda"], v["status_venda"]),
                    "Cliente": v["cliente_nome"],
                    "Papel": ROTULOS_PAPEL_CLIENTE.get(v["papel_cliente"], v["papel_cliente"]),
                    "Veículo": (
                        f"{v['veiculo_marca_modelo']} ({formatar_placa(v.get('veiculo_placa'))})"
                    ),
                    "Serviço": v["servico_nome"],
                    "Agenda": _formatar_agendamento(v.get("agenda_data"), v.get("agenda_turno")),
                    "Total": formatar_brl(v["valor_total"]),
                    "OS": (
                        ROTULOS_STATUS_OS.get(v["os_status_atual"], v["os_status_atual"])
                        if v.get("os_status_atual")
                        else "—"
                    ),
                }
                for v in vendas
            ],
            ("Status", "OS"),
        ),
        width="stretch",
        hide_index=True,
    )

    vendas_map = {str(v["id"]): v for v in vendas}
    _sincronizar_selecao("vendas_selecionada_id", list(vendas_map.keys()))

    c_sel, c_selo = st.columns([4, 1.25])
    sel_venda_id = c_sel.selectbox(
        "Selecionar orçamento / contrato",
        options=list(vendas_map.keys()),
        format_func=lambda vid: _formatar_opcao_venda(vendas_map[vid]),
        key="vendas_selecionada_id",
    )

    detalhe = _carregar_venda_detalhe(sel_venda_id)
    st_venda = detalhe["status_venda"]
    var_venda = (
        "ok"
        if st_venda == StatusVenda.CONTRATADO
        else ("warn" if st_venda == StatusVenda.ORCAMENTO else "neutral")
    )
    with c_selo:
        render_selo_selecao(ROTULOS_STATUS_VENDA.get(st_venda, st_venda), var_venda)
    _render_comprovante_venda(detalhe)
    _render_acoes_venda(detalhe, sel_venda_id, usuario, hoje_recife)


def main() -> None:
    usuario = obter_usuario_sessao()
    render_cabecalho_pagina(
        "📅 Vendas e Agenda",
        "Gestão semanal de vagas por turno, elaboração de orçamentos com pré-preenchimento "
        "do catálogo, contratação com abertura automática de OS e geração de recebíveis.",
        modulo="COMERCIAL & ATENDIMENTO · BALCÃO",
        usuario=usuario,
    )

    aba_agenda, aba_vendas = st.tabs(["Agenda", "Orçamentos e Contratos"])
    with aba_agenda:
        _render_aba_agenda(usuario)
    with aba_vendas:
        _render_aba_orcamentos_contratos(usuario)


main()
