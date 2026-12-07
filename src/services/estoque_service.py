from __future__ import annotations

from datetime import datetime
from decimal import ROUND_HALF_UP, Decimal
from typing import Any
from uuid import UUID

import psycopg
import streamlit as st

from src.core.auth import validar_ator_transacao, validar_retroatividade
from src.core.clock import agora, garantir_aware_recife
from src.core.database import unit_of_work
from src.core.exceptions import (
    EntidadeNaoEncontradaError,
    EstoqueInsuficienteError,
    RegraNegocioError,
    RetroatividadeInvalidaError,
)
from src.db.compras_estoque_db import (
    atualizar_saldo_e_custo_insumo_db,
    inserir_movimentacao_estoque_db,
    listar_extrato_estoque_db,
    listar_posicao_estoque_db,
    obter_ultimo_ocorrido_insumos_db,
    travar_insumos_por_ids,
)
from src.domain.enums import OrigemEstoque, TipoMovimentacaoEstoque
from src.domain.validators import (
    normalizar_decimal,
    normalizar_enum,
    normalizar_texto_obrigatorio,
    normalizar_texto_opcional,
    normalizar_uuid,
)

DUAS_CASAS = Decimal("0.01")
QUATRO_CASAS = Decimal("0.0001")

_TIPOS_ENTRADA = frozenset(
    {
        TipoMovimentacaoEstoque.ENTRADA_COMPRA,
        TipoMovimentacaoEstoque.AJUSTE_ENTRADA,
    }
)
_TIPOS_AJUSTE_PERMITIDOS = frozenset(
    {
        TipoMovimentacaoEstoque.AJUSTE_ENTRADA,
        TipoMovimentacaoEstoque.AJUSTE_SAIDA,
    }
)


def limpar_cache_ui() -> None:
    st.cache_data.clear()


def validar_ocorrido_em_tipo(ocorrido_em: datetime) -> None:
    if not isinstance(ocorrido_em, datetime):
        raise RetroatividadeInvalidaError(
            "A data/hora da ocorrência deve ser um datetime com fuso horário."
        )
    if ocorrido_em.tzinfo is None or ocorrido_em.utcoffset() is None:
        raise RetroatividadeInvalidaError("A data/hora da ocorrência deve possuir fuso horário.")


def validar_ocorrido_em_ator(ocorrido_em: datetime, perfil: str) -> datetime:
    validar_ocorrido_em_tipo(ocorrido_em)
    validar_retroatividade(ocorrido_em, perfil)
    return garantir_aware_recife(ocorrido_em)


def quantizar_duas_casas(valor: Any) -> Decimal:
    numero = valor if isinstance(valor, Decimal) else Decimal(str(valor))
    return numero.quantize(DUAS_CASAS, rounding=ROUND_HALF_UP)


def quantizar_quatro_casas(valor: Any) -> Decimal:
    numero = valor if isinstance(valor, Decimal) else Decimal(str(valor))
    return numero.quantize(QUATRO_CASAS, rounding=ROUND_HALF_UP)


def registrar_movimentacao_travada(
    conn: psycopg.Connection,
    *,
    insumo: dict[str, Any],
    ultimo_ocorrido_em: datetime | None,
    tipo: TipoMovimentacaoEstoque,
    quantidade: Decimal,
    custo_unitario_momento: Decimal,
    novo_custo_medio: Decimal | None,
    origem_tipo: OrigemEstoque,
    origem_id: UUID | None,
    motivo: str | None,
    usuario_id: UUID,
    ocorrido_recife: datetime,
) -> UUID:
    """Valida monotonicidade e saldo de insumo já travado, atualiza saldo e grava no ledger."""
    if ultimo_ocorrido_em is not None and ocorrido_recife < garantir_aware_recife(
        ultimo_ocorrido_em
    ):
        raise RetroatividadeInvalidaError(
            f"A data/hora da movimentação do insumo '{insumo['nome']}' não pode ser "
            "anterior à última movimentação registrada."
        )

    saldo_anterior = quantizar_duas_casas(insumo["saldo_atual"])
    qtd_norm = quantizar_duas_casas(quantidade)
    custo_momento_norm = quantizar_quatro_casas(custo_unitario_momento)

    if tipo in _TIPOS_ENTRADA:
        saldo_posterior = quantizar_duas_casas(saldo_anterior + qtd_norm)
    else:
        if saldo_anterior < qtd_norm:
            raise EstoqueInsuficienteError(
                f"Saldo insuficiente do insumo '{insumo['nome']}' "
                f"(disponível: {saldo_anterior}, necessário: {qtd_norm})."
            )
        saldo_posterior = quantizar_duas_casas(saldo_anterior - qtd_norm)

    atualizar_saldo_e_custo_insumo_db(
        conn,
        insumo["id"],
        saldo_atual=saldo_posterior,
        custo_medio_atual=novo_custo_medio,
        atualizado_por=usuario_id,
        atualizado_em=agora(),
    )

    return inserir_movimentacao_estoque_db(
        conn,
        insumo_id=insumo["id"],
        tipo=tipo.value,
        quantidade=qtd_norm,
        custo_unitario_momento=custo_momento_norm,
        saldo_anterior=saldo_anterior,
        saldo_posterior=saldo_posterior,
        origem_tipo=origem_tipo.value,
        origem_id=origem_id,
        motivo=motivo,
        usuario_id=usuario_id,
        ocorrido_em=ocorrido_recife,
    )


def _executar_movimentacao_manual(
    *,
    insumo_id: UUID | str,
    tipo: TipoMovimentacaoEstoque,
    quantidade: Decimal | int | float | str,
    motivo: str | None,
    usuario_id: UUID | str,
    ocorrido_em: datetime,
    exigir_admin: bool,
    conn: psycopg.Connection | None,
) -> UUID:
    alvo_insumo_id = normalizar_uuid(insumo_id, rotulo="insumo")
    validar_ocorrido_em_tipo(ocorrido_em)
    qtd_norm = normalizar_decimal(
        quantidade,
        nome_campo="Quantidade",
        casas=2,
        permitir_zero=False,
    )

    with unit_of_work(conn) as uow_conn:
        ator = validar_ator_transacao(uow_conn, usuario_id, exigir_admin=exigir_admin)
        ocorrido_recife = validar_ocorrido_em_ator(ocorrido_em, ator["perfil"])

        insumos_map = travar_insumos_por_ids(uow_conn, [alvo_insumo_id])
        insumo = insumos_map.get(alvo_insumo_id)
        if insumo is None:
            raise EntidadeNaoEncontradaError("Insumo não encontrado.")
        if tipo == TipoMovimentacaoEstoque.SAIDA_CONSUMO_INTERNO and not insumo["ativo"]:
            raise RegraNegocioError(
                f"Insumo '{insumo['nome']}' está inativo e não pode registrar consumo interno."
            )

        ultimos = obter_ultimo_ocorrido_insumos_db(uow_conn, [alvo_insumo_id])
        movimentacao_id = registrar_movimentacao_travada(
            uow_conn,
            insumo=insumo,
            ultimo_ocorrido_em=ultimos.get(alvo_insumo_id),
            tipo=tipo,
            quantidade=qtd_norm,
            custo_unitario_momento=quantizar_quatro_casas(insumo["custo_medio_atual"]),
            novo_custo_medio=None,
            origem_tipo=OrigemEstoque.MANUAL,
            origem_id=None,
            motivo=motivo,
            usuario_id=ator["id"],
            ocorrido_recife=ocorrido_recife,
        )

    if conn is None:
        limpar_cache_ui()
    return movimentacao_id


def registrar_consumo_interno(
    *,
    insumo_id: UUID | str,
    quantidade: Decimal | int | float | str,
    usuario_id: UUID | str,
    ocorrido_em: datetime,
    motivo: str | None = None,
    conn: psycopg.Connection | None = None,
) -> UUID:
    """Registra saída de consumo interno do escritório (ex.: troca de toner, papel A4)."""
    motivo_norm = normalizar_texto_opcional(motivo, nome_campo="Motivo")
    return _executar_movimentacao_manual(
        insumo_id=insumo_id,
        tipo=TipoMovimentacaoEstoque.SAIDA_CONSUMO_INTERNO,
        quantidade=quantidade,
        motivo=motivo_norm,
        usuario_id=usuario_id,
        ocorrido_em=ocorrido_em,
        exigir_admin=False,
        conn=conn,
    )


def registrar_ajuste_inventario(
    *,
    insumo_id: UUID | str,
    tipo_ajuste: str | TipoMovimentacaoEstoque,
    quantidade: Decimal | int | float | str,
    motivo: str,
    usuario_id: UUID | str,
    ocorrido_em: datetime,
    conn: psycopg.Connection | None = None,
) -> UUID:
    """Registra ajuste manual de inventário (exclusivo ADMIN e com motivo obrigatório)."""
    tipo_enum = normalizar_enum(
        tipo_ajuste, TipoMovimentacaoEstoque, rotulo="Tipo de ajuste"
    )
    if tipo_enum not in _TIPOS_AJUSTE_PERMITIDOS:
        raise RegraNegocioError(
            "Tipo de ajuste inválido. Informe AJUSTE_ENTRADA ou AJUSTE_SAIDA."
        )
    motivo_norm = normalizar_texto_obrigatorio(motivo, nome_campo="Motivo do ajuste")

    return _executar_movimentacao_manual(
        insumo_id=insumo_id,
        tipo=tipo_enum,
        quantidade=quantidade,
        motivo=motivo_norm,
        usuario_id=usuario_id,
        ocorrido_em=ocorrido_em,
        exigir_admin=True,
        conn=conn,
    )


def listar_posicao_estoque(
    apenas_criticos: bool = False,
    apenas_ativos: bool = True,
    conn: psycopg.Connection | None = None,
) -> list[dict[str, Any]]:
    """Lista posição atual de estoque dos insumos com destaque para itens críticos."""
    if not isinstance(apenas_criticos, bool):
        raise RegraNegocioError("O filtro apenas_criticos deve ser verdadeiro ou falso.")
    if not isinstance(apenas_ativos, bool):
        raise RegraNegocioError("O filtro apenas_ativos deve ser verdadeiro ou falso.")

    with unit_of_work(conn) as uow_conn:
        return listar_posicao_estoque_db(
            uow_conn,
            apenas_criticos=apenas_criticos,
            apenas_ativos=apenas_ativos,
        )


def listar_extrato_estoque(
    insumo_id: UUID | str | None = None,
    conn: psycopg.Connection | None = None,
) -> list[dict[str, Any]]:
    """Lista extrato cronológico (ocorrido_em, seq) do ledger de estoque."""
    insumo_uuid = (
        normalizar_uuid(insumo_id, rotulo="insumo") if insumo_id is not None else None
    )
    with unit_of_work(conn) as uow_conn:
        return listar_extrato_estoque_db(uow_conn, insumo_id=insumo_uuid)
