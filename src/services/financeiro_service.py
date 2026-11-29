from __future__ import annotations

from collections.abc import Sequence
from datetime import date, datetime, time, timedelta
from decimal import ROUND_HALF_UP, Decimal, InvalidOperation
from typing import Any
from uuid import UUID

import psycopg
import streamlit as st

from src.core.auth import validar_ator_transacao, validar_retroatividade
from src.core.clock import TZ_RECIFE, dia_recife, garantir_aware_recife
from src.core.database import unit_of_work
from src.core.exceptions import RegraNegocioError, RetroatividadeInvalidaError
from src.db.financeiro_db import (
    buscar_titulo_por_id,
    buscar_titulo_status_por_id,
    cancelar_titulo_db,
    inserir_baixa,
    inserir_titulo,
    listar_baixas_titulo_db,
    listar_extrato_baixas_db,
    listar_titulos_status_db,
    obter_resumo_baixas_por_titulos,
    obter_resumo_baixas_titulo,
    obter_resumo_fluxo_caixa_db,
    travar_titulos_ativos_por_origens,
)
from src.domain.enums import (
    NATUREZAS_POR_TIPO,
    FormaPagamento,
    NaturezaTitulo,
    OrigemTitulo,
    SituacaoTitulo,
    TipoTitulo,
)
from src.domain.validators import (
    normalizar_decimal,
    normalizar_enum,
    normalizar_enum_opcional,
    normalizar_texto_obrigatorio,
    normalizar_texto_opcional,
    normalizar_uuid,
)

_CENTAVOS = Decimal("0.01")
_CAMPOS_MONETARIOS_FLUXO: tuple[str, ...] = (
    "honorarios_recebidos",
    "repasse_dua_entradas",
    "repasse_dua_saidas",
    "compras_insumos_pagas",
    "despesas_fixas_pagas",
    "estornos_reembolsos_pagos",
    "total_receitas_realizadas",
    "total_despesas_realizadas",
    "honorarios_a_receber",
    "repasse_dua_a_receber",
    "repasse_dua_a_pagar",
    "compras_insumos_a_pagar",
    "despesas_fixas_a_pagar",
    "estornos_reembolsos_a_pagar",
    "total_a_receber",
    "total_a_pagar",
    "a_receber_vencimento_periodo",
    "a_pagar_vencimento_periodo",
    "a_receber_em_atraso",
    "a_pagar_em_atraso",
)


def _exigir_conexao_transacional(conn: psycopg.Connection | None) -> psycopg.Connection:
    if conn is None:
        raise RegraNegocioError("Conexão transacional é obrigatória para esta operação.")
    return conn


def _normalizar_data(valor: date, *, nome_campo: str) -> date:
    if isinstance(valor, bool) or not isinstance(valor, date):
        raise RegraNegocioError(f"{nome_campo} deve ser uma data válida.")
    if isinstance(valor, datetime):
        if valor.tzinfo is None or valor.utcoffset() is None:
            raise RegraNegocioError(
                f"{nome_campo} em formato data/hora deve possuir fuso horário."
            )
        return dia_recife(valor)
    return valor


def _normalizar_intervalo_datas(
    data_inicio: date | None,
    data_fim: date | None,
    *,
    rotulo_inicio: str,
    rotulo_fim: str,
    msg_ordem: str,
) -> tuple[date | None, date | None]:
    inicio_norm = (
        _normalizar_data(data_inicio, nome_campo=rotulo_inicio)
        if data_inicio is not None
        else None
    )
    fim_norm = (
        _normalizar_data(data_fim, nome_campo=rotulo_fim) if data_fim is not None else None
    )
    if inicio_norm is not None and fim_norm is not None and inicio_norm > fim_norm:
        raise RegraNegocioError(msg_ordem)
    return inicio_norm, fim_norm


def _normalizar_valor_monetario(
    valor: Decimal | int | float | str,
    *,
    nome_campo: str,
) -> Decimal:
    """Valida valor positivo com no máximo 2 casas decimais (sem arredondamento oculto)."""
    if isinstance(valor, bool) or valor is None:
        raise RegraNegocioError(f"{nome_campo} deve ser um valor numérico válido.")

    try:
        bruto = valor.strip() if isinstance(valor, str) else str(valor)
        numero = valor if isinstance(valor, Decimal) else Decimal(bruto)
        if not numero.is_finite():
            raise RegraNegocioError(f"{nome_campo} deve ser um número finito.")
        if numero != numero.quantize(_CENTAVOS):
            raise RegraNegocioError(f"{nome_campo} deve possuir no máximo 2 casas decimais.")
    except (InvalidOperation, ValueError) as exc:
        raise RegraNegocioError(f"{nome_campo} deve ser um valor numérico válido.") from exc

    return normalizar_decimal(
        numero,
        nome_campo=nome_campo,
        casas=2,
        permitir_zero=False,
    )


def _validar_ocorrido_em_tipo(ocorrido_em: datetime) -> None:
    if not isinstance(ocorrido_em, datetime):
        raise RetroatividadeInvalidaError(
            "A data/hora da ocorrência deve ser um datetime com fuso horário."
        )
    if ocorrido_em.tzinfo is None or ocorrido_em.utcoffset() is None:
        raise RetroatividadeInvalidaError("A data/hora da ocorrência deve possuir fuso horário.")


def _validar_ocorrido_em_ator(ocorrido_em: datetime, perfil: str) -> datetime:
    _validar_ocorrido_em_tipo(ocorrido_em)
    validar_retroatividade(ocorrido_em, perfil)
    return garantir_aware_recife(ocorrido_em)


def _duas_casas(valor: Any) -> Decimal:
    numero = valor if isinstance(valor, Decimal) else Decimal(str(valor))
    return numero.quantize(_CENTAVOS, rounding=ROUND_HALF_UP)


def _limites_dia_recife(
    data_inicio: date | None,
    data_fim: date | None,
) -> tuple[datetime | None, datetime | None]:
    inicio_ts = (
        datetime.combine(data_inicio, time(0, 0, 0), tzinfo=TZ_RECIFE)
        if data_inicio is not None
        else None
    )
    if data_fim is None or data_fim == date.max:
        fim_exclusivo_ts = None
    else:
        fim_exclusivo_ts = datetime.combine(
            data_fim + timedelta(days=1), time(0, 0, 0), tzinfo=TZ_RECIFE
        )
    return inicio_ts, fim_exclusivo_ts


def _limpar_cache_ui() -> None:
    st.cache_data.clear()


def _validar_titulo_cancelavel_sem_baixa(
    titulo: dict[str, Any],
    resumo: dict[str, Any] | None,
    ocorrido_recife: datetime,
) -> None:
    if ocorrido_recife < garantir_aware_recife(titulo["ocorrido_em"]):
        raise RetroatividadeInvalidaError(
            "A data/hora do cancelamento não pode ser anterior à criação do título."
        )
    if resumo is not None and (
        resumo["quantidade_baixas"] > 0 or _duas_casas(resumo["total_pago"]) > Decimal("0.00")
    ):
        raise RegraNegocioError(
            "Não é possível cancelar título que já possui baixa financeira registrada."
        )


def _executar_cancelamento_unitario(
    uow_conn: psycopg.Connection,
    *,
    titulo_id: UUID,
    usuario_id: UUID | str,
    ocorrido_em: datetime,
    motivo: str,
    exigir_manual: bool,
) -> None:
    ator = validar_ator_transacao(uow_conn, usuario_id, exigir_admin=False)
    ocorrido_recife = _validar_ocorrido_em_ator(ocorrido_em, ator["perfil"])

    titulo = buscar_titulo_por_id(uow_conn, titulo_id, for_update=True)
    if exigir_manual and titulo["origem_tipo"] != OrigemTitulo.MANUAL:
        raise RegraNegocioError(
            "Somente títulos de origem MANUAL podem ser cancelados diretamente; "
            "cancele pela operação de origem."
        )
    if titulo["cancelado_em"] is not None:
        raise RegraNegocioError("Este título financeiro já está cancelado.")

    resumo = obter_resumo_baixas_titulo(uow_conn, titulo_id)
    _validar_titulo_cancelavel_sem_baixa(titulo, resumo, ocorrido_recife)

    cancelar_titulo_db(
        uow_conn,
        titulo_id,
        cancelado_por=ator["id"],
        cancelado_em=ocorrido_recife,
        motivo_cancelamento=motivo,
    )


def criar_titulo(
    conn: psycopg.Connection,
    *,
    tipo: str | TipoTitulo,
    natureza: str | NaturezaTitulo,
    descricao: str,
    valor_original: Decimal | int | float | str,
    data_vencimento: date,
    origem_tipo: str | OrigemTitulo,
    origem_id: UUID | str | None = None,
    usuario_id: UUID | str,
    ocorrido_em: datetime,
) -> UUID:
    """Cria um título financeiro dentro da transação (UoW) do módulo chamador."""
    tx_conn = _exigir_conexao_transacional(conn)
    _validar_ocorrido_em_tipo(ocorrido_em)

    tipo_enum = normalizar_enum(tipo, TipoTitulo, rotulo="Tipo de título")
    natureza_enum = normalizar_enum(natureza, NaturezaTitulo, rotulo="Natureza do título")
    if natureza_enum not in NATUREZAS_POR_TIPO[tipo_enum]:
        raise RegraNegocioError(
            f"Natureza '{natureza_enum.value}' é incompatível com título do tipo "
            f"'{tipo_enum.value}'."
        )

    descricao_norm = normalizar_texto_obrigatorio(descricao, nome_campo="Descrição")
    valor_norm = _normalizar_valor_monetario(valor_original, nome_campo="Valor original")
    vencimento_norm = _normalizar_data(data_vencimento, nome_campo="Data de vencimento")
    origem_enum = normalizar_enum(origem_tipo, OrigemTitulo, rotulo="Origem do título")

    if origem_enum == OrigemTitulo.MANUAL:
        if origem_id is not None:
            raise RegraNegocioError("Título com origem MANUAL não deve informar origem_id.")
        origem_uuid = None
    else:
        if origem_id is None:
            raise RegraNegocioError(f"Título com origem {origem_enum.value} exige origem_id.")
        origem_uuid = normalizar_uuid(origem_id, rotulo="origem")

    with unit_of_work(tx_conn) as uow_conn:
        ator = validar_ator_transacao(uow_conn, usuario_id, exigir_admin=False)
        ocorrido_recife = _validar_ocorrido_em_ator(ocorrido_em, ator["perfil"])

        return inserir_titulo(
            uow_conn,
            tipo=tipo_enum.value,
            natureza=natureza_enum.value,
            descricao=descricao_norm,
            valor_original=valor_norm,
            data_vencimento=vencimento_norm,
            origem_tipo=origem_enum.value,
            origem_id=origem_uuid,
            usuario_id=ator["id"],
            ocorrido_em=ocorrido_recife,
        )


def criar_titulo_manual(
    *,
    tipo: str | TipoTitulo,
    natureza: str | NaturezaTitulo,
    descricao: str,
    valor_original: Decimal | int | float | str,
    data_vencimento: date,
    usuario_id: UUID | str,
    ocorrido_em: datetime,
    conn: psycopg.Connection | None = None,
) -> UUID:
    """Cria um título financeiro com origem MANUAL em transação própria ou externa."""
    with unit_of_work(conn) as uow_conn:
        titulo_id = criar_titulo(
            uow_conn,
            tipo=tipo,
            natureza=natureza,
            descricao=descricao,
            valor_original=valor_original,
            data_vencimento=data_vencimento,
            origem_tipo=OrigemTitulo.MANUAL,
            origem_id=None,
            usuario_id=usuario_id,
            ocorrido_em=ocorrido_em,
        )
    if conn is None:
        _limpar_cache_ui()
    return titulo_id


def registrar_baixa(
    *,
    titulo_id: UUID | str,
    valor_pago: Decimal | int | float | str,
    forma_pagamento: str | FormaPagamento,
    usuario_id: UUID | str,
    ocorrido_em: datetime,
    observacao: str | None = None,
    conn: psycopg.Connection | None = None,
) -> UUID:
    """Registra uma baixa financeira (parcial ou total) respeitando lock e monotonicidade."""
    alvo_titulo_id = normalizar_uuid(titulo_id, rotulo="título")
    _validar_ocorrido_em_tipo(ocorrido_em)
    forma_enum = normalizar_enum(
        forma_pagamento, FormaPagamento, rotulo="Forma de pagamento"
    )
    valor_norm = _normalizar_valor_monetario(valor_pago, nome_campo="Valor pago")
    observacao_norm = normalizar_texto_opcional(observacao, nome_campo="Observação")

    with unit_of_work(conn) as uow_conn:
        ator = validar_ator_transacao(uow_conn, usuario_id, exigir_admin=False)
        ocorrido_recife = _validar_ocorrido_em_ator(ocorrido_em, ator["perfil"])

        titulo = buscar_titulo_por_id(uow_conn, alvo_titulo_id, for_update=True)
        if titulo["cancelado_em"] is not None:
            raise RegraNegocioError("Não é possível registrar baixa em título cancelado.")

        if ocorrido_recife < garantir_aware_recife(titulo["ocorrido_em"]):
            raise RetroatividadeInvalidaError(
                "A data/hora da baixa não pode ser anterior à criação do título."
            )

        resumo = obter_resumo_baixas_titulo(uow_conn, alvo_titulo_id)
        ultimo_ocorrido = resumo["ultimo_ocorrido_em"]
        if ultimo_ocorrido is not None and ocorrido_recife < garantir_aware_recife(ultimo_ocorrido):
            raise RetroatividadeInvalidaError(
                "A data/hora da baixa não pode ser anterior à última baixa do mesmo título."
            )

        total_pago = _duas_casas(resumo["total_pago"])
        saldo_aberto = _duas_casas(titulo["valor_original"]) - total_pago
        if saldo_aberto <= Decimal("0.00"):
            raise RegraNegocioError(
                "Título já está totalmente quitado (saldo em aberto igual a zero)."
            )
        if valor_norm > saldo_aberto:
            raise RegraNegocioError(
                f"Valor pago ({valor_norm}) excede o saldo em aberto do título ({saldo_aberto})."
            )

        baixa_id = inserir_baixa(
            uow_conn,
            titulo_id=alvo_titulo_id,
            valor_pago=valor_norm,
            forma_pagamento=forma_enum.value,
            observacao=observacao_norm,
            usuario_id=ator["id"],
            ocorrido_em=ocorrido_recife,
        )

    if conn is None:
        _limpar_cache_ui()
    return baixa_id


def cancelar_titulo_sem_baixa(
    conn: psycopg.Connection,
    *,
    titulo_id: UUID | str,
    usuario_id: UUID | str,
    ocorrido_em: datetime,
    motivo: str,
) -> None:
    """Cancela um título financeiro em aberto sem baixas dentro do UoW do chamador."""
    tx_conn = _exigir_conexao_transacional(conn)
    alvo_titulo_id = normalizar_uuid(titulo_id, rotulo="título")
    _validar_ocorrido_em_tipo(ocorrido_em)
    motivo_norm = normalizar_texto_obrigatorio(motivo, nome_campo="Motivo do cancelamento")

    with unit_of_work(tx_conn) as uow_conn:
        _executar_cancelamento_unitario(
            uow_conn,
            titulo_id=alvo_titulo_id,
            usuario_id=usuario_id,
            ocorrido_em=ocorrido_em,
            motivo=motivo_norm,
            exigir_manual=False,
        )


def cancelar_titulo_manual_sem_baixa(
    *,
    titulo_id: UUID | str,
    usuario_id: UUID | str,
    ocorrido_em: datetime,
    motivo: str,
    conn: psycopg.Connection | None = None,
) -> None:
    """Cancela diretamente um título de origem MANUAL em aberto e sem baixas."""
    alvo_titulo_id = normalizar_uuid(titulo_id, rotulo="título")
    _validar_ocorrido_em_tipo(ocorrido_em)
    motivo_norm = normalizar_texto_obrigatorio(motivo, nome_campo="Motivo do cancelamento")

    with unit_of_work(conn) as uow_conn:
        _executar_cancelamento_unitario(
            uow_conn,
            titulo_id=alvo_titulo_id,
            usuario_id=usuario_id,
            ocorrido_em=ocorrido_em,
            motivo=motivo_norm,
            exigir_manual=True,
        )
    if conn is None:
        _limpar_cache_ui()


def cancelar_titulos_por_origens_sem_baixa(
    conn: psycopg.Connection,
    *,
    origens: Sequence[tuple[str | OrigemTitulo, UUID | str]],
    usuario_id: UUID | str,
    ocorrido_em: datetime,
    motivo: str,
) -> list[UUID]:
    """Trava em ordem canônica (id ASC) e cancela títulos ativos sem baixa das origens."""
    tx_conn = _exigir_conexao_transacional(conn)
    _validar_ocorrido_em_tipo(ocorrido_em)
    motivo_norm = normalizar_texto_obrigatorio(motivo, nome_campo="Motivo do cancelamento")

    origens_norm: list[tuple[str, UUID]] = []
    vistos: set[tuple[str, UUID]] = set()
    for origem_tipo_bruto, origem_id_bruto in origens:
        origem_enum = normalizar_enum(
            origem_tipo_bruto, OrigemTitulo, rotulo="Origem do título"
        )
        if origem_enum == OrigemTitulo.MANUAL:
            raise RegraNegocioError(
                "Cancelamento em lote por origem não aceita origem MANUAL."
            )
        origem_uuid = normalizar_uuid(origem_id_bruto, rotulo="origem")
        par = (origem_enum.value, origem_uuid)
        if par not in vistos:
            vistos.add(par)
            origens_norm.append(par)

    with unit_of_work(tx_conn) as uow_conn:
        ator = validar_ator_transacao(uow_conn, usuario_id, exigir_admin=False)
        ocorrido_recife = _validar_ocorrido_em_ator(ocorrido_em, ator["perfil"])

        titulos = travar_titulos_ativos_por_origens(uow_conn, origens_norm)
        if not titulos:
            return []

        titulo_ids = [t["id"] for t in titulos]
        resumos = obter_resumo_baixas_por_titulos(uow_conn, titulo_ids)

        for titulo in titulos:
            _validar_titulo_cancelavel_sem_baixa(titulo, resumos.get(titulo["id"]), ocorrido_recife)

        for titulo in titulos:
            cancelar_titulo_db(
                uow_conn,
                titulo["id"],
                cancelado_por=ator["id"],
                cancelado_em=ocorrido_recife,
                motivo_cancelamento=motivo_norm,
            )

        return titulo_ids


def listar_titulos(
    tipo: str | TipoTitulo | None = None,
    situacao: str | SituacaoTitulo | None = None,
    apenas_atrasados: bool = False,
    natureza: str | NaturezaTitulo | None = None,
    conn: psycopg.Connection | None = None,
    *,
    origem_tipo: str | OrigemTitulo | None = None,
    origem_id: UUID | str | None = None,
    vencimento_inicio: date | None = None,
    vencimento_fim: date | None = None,
) -> list[dict[str, Any]]:
    """Lista títulos financeiros consolidados na view vw_titulos_status."""
    if not isinstance(apenas_atrasados, bool):
        raise RegraNegocioError("O filtro apenas_atrasados deve ser verdadeiro ou falso.")

    tipo_norm = normalizar_enum_opcional(tipo, TipoTitulo, rotulo="Tipo de título")
    situacao_norm = normalizar_enum_opcional(
        situacao, SituacaoTitulo, rotulo="Situação do título"
    )
    natureza_norm = normalizar_enum_opcional(
        natureza, NaturezaTitulo, rotulo="Natureza do título"
    )
    origem_tipo_norm = normalizar_enum_opcional(
        origem_tipo, OrigemTitulo, rotulo="Origem do título"
    )
    origem_uuid = normalizar_uuid(origem_id, rotulo="origem") if origem_id is not None else None
    venc_ini_norm, venc_fim_norm = _normalizar_intervalo_datas(
        vencimento_inicio,
        vencimento_fim,
        rotulo_inicio="Vencimento inicial",
        rotulo_fim="Vencimento final",
        msg_ordem="A data de vencimento inicial não pode ser posterior à final.",
    )

    with unit_of_work(conn) as uow_conn:
        return listar_titulos_status_db(
            uow_conn,
            tipo=tipo_norm,
            situacao=situacao_norm,
            apenas_atrasados=apenas_atrasados,
            natureza=natureza_norm,
            origem_tipo=origem_tipo_norm,
            origem_id=origem_uuid,
            vencimento_inicio=venc_ini_norm,
            vencimento_fim=venc_fim_norm,
        )


def obter_titulo(
    titulo_id: UUID | str,
    conn: psycopg.Connection | None = None,
) -> dict[str, Any]:
    """Obtém a situação consolidada (vw_titulos_status) de um título pelo UUID."""
    alvo_id = normalizar_uuid(titulo_id, rotulo="título")
    with unit_of_work(conn) as uow_conn:
        return buscar_titulo_status_por_id(uow_conn, alvo_id)


def listar_baixas_titulo(
    titulo_id: UUID | str,
    conn: psycopg.Connection | None = None,
) -> list[dict[str, Any]]:
    """Lista em ordem cronológica as baixas financeiras de um título existente."""
    alvo_id = normalizar_uuid(titulo_id, rotulo="título")
    with unit_of_work(conn) as uow_conn:
        buscar_titulo_por_id(uow_conn, alvo_id, for_update=False)
        return listar_baixas_titulo_db(uow_conn, alvo_id)


def listar_extrato_baixas(
    data_inicio: date | None = None,
    data_fim: date | None = None,
    tipo: str | TipoTitulo | None = None,
    conn: psycopg.Connection | None = None,
) -> list[dict[str, Any]]:
    """Lista o extrato cronológico de baixas financeiras (America/Recife)."""
    inicio_norm, fim_norm = _normalizar_intervalo_datas(
        data_inicio,
        data_fim,
        rotulo_inicio="Data inicial",
        rotulo_fim="Data final",
        msg_ordem="A data inicial não pode ser posterior à data final.",
    )
    tipo_norm = normalizar_enum_opcional(tipo, TipoTitulo, rotulo="Tipo de título")
    inicio_ts, fim_exclusivo_ts = _limites_dia_recife(inicio_norm, fim_norm)

    with unit_of_work(conn) as uow_conn:
        return listar_extrato_baixas_db(
            uow_conn,
            inicio_ts=inicio_ts,
            fim_exclusivo_ts=fim_exclusivo_ts,
            tipo=tipo_norm,
        )


def obter_resumo_fluxo_caixa(
    data_inicio: date,
    data_fim: date,
    conn: psycopg.Connection | None = None,
) -> dict[str, Any]:
    """Calcula resumo de Fluxo de Caixa (Realizado no período vs. Carteira em aberto).

    - Realizado: soma das baixas (`baixas_financeiras`) ocorridas em `[data_inicio, data_fim]`
      em `America/Recife`, separando honorários, repasses DUA (entrada/saída), compras de
      insumos, despesas fixas e estornos.
    - `saldo_projetado`: `saldo_realizado` do período + total `A Receber` em aberto - total
      `A Pagar` em aberto (`vw_titulos_status` com `situacao = 'ABERTO'`).
    - `saldo_projetado_periodo`: `saldo_realizado` do período + `a_receber_vencimento_periodo`
      - `a_pagar_vencimento_periodo` (restringindo vencimentos ao período filtrado).
    """
    inicio_norm, fim_norm = _normalizar_intervalo_datas(
        data_inicio,
        data_fim,
        rotulo_inicio="Data inicial",
        rotulo_fim="Data final",
        msg_ordem="A data inicial não pode ser posterior à data final.",
    )
    assert inicio_norm is not None and fim_norm is not None

    inicio_ts, fim_exclusivo_ts = _limites_dia_recife(inicio_norm, fim_norm)
    assert inicio_ts is not None

    with unit_of_work(conn) as uow_conn:
        bruto = obter_resumo_fluxo_caixa_db(
            uow_conn,
            data_inicio=inicio_norm,
            data_fim=fim_norm,
            inicio_ts=inicio_ts,
            fim_exclusivo_ts=fim_exclusivo_ts,
        )

    valores = {campo: _duas_casas(bruto[campo]) for campo in _CAMPOS_MONETARIOS_FLUXO}
    saldo_realizado = (
        valores["total_receitas_realizadas"] - valores["total_despesas_realizadas"]
    )
    saldo_projetado = saldo_realizado + valores["total_a_receber"] - valores["total_a_pagar"]
    saldo_projetado_periodo = (
        saldo_realizado
        + valores["a_receber_vencimento_periodo"]
        - valores["a_pagar_vencimento_periodo"]
    )

    return {
        "data_inicio": inicio_norm,
        "data_fim": fim_norm,
        **valores,
        "variacao_dua_realizada": (
            valores["repasse_dua_entradas"] - valores["repasse_dua_saidas"]
        ),
        "saldo_realizado": saldo_realizado,
        "saldo_projetado": saldo_projetado,
        "saldo_projetado_periodo": saldo_projetado_periodo,
        "qtd_titulos_abertos_receber": bruto["qtd_titulos_abertos_receber"],
        "qtd_titulos_abertos_pagar": bruto["qtd_titulos_abertos_pagar"],
        "qtd_titulos_atrasados_receber": bruto["qtd_titulos_atrasados_receber"],
        "qtd_titulos_atrasados_pagar": bruto["qtd_titulos_atrasados_pagar"],
    }
