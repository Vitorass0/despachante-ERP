from __future__ import annotations

from collections.abc import Mapping, Sequence
from datetime import date, datetime
from decimal import Decimal
from typing import Any
from uuid import UUID

import psycopg

from src.core.auth import validar_ator_transacao
from src.core.clock import dia_recife, garantir_aware_recife
from src.core.database import unit_of_work
from src.core.exceptions import (
    EntidadeNaoEncontradaError,
    PermissaoNegadaError,
    RegraNegocioError,
    RetroatividadeInvalidaError,
)
from src.db.cadastros_db import buscar_fornecedor_por_id
from src.db.compras_estoque_db import (
    atualizar_compra_cancelada_db,
    atualizar_compra_confirmada_db,
    buscar_compra_detalhada_db,
    buscar_compra_por_id,
    buscar_insumos_por_ids,
    inserir_compra,
    inserir_itens_compra,
    listar_compras_db,
    listar_itens_compra_db,
    obter_ultimo_ocorrido_insumos_db,
    travar_insumos_por_ids,
)
from src.domain.enums import (
    FormaPagamento,
    NaturezaTitulo,
    OrigemEstoque,
    OrigemTitulo,
    PerfilUsuario,
    StatusCompra,
    TipoMovimentacaoEstoque,
    TipoTitulo,
)
from src.domain.validators import (
    normalizar_decimal,
    normalizar_enum_opcional,
    normalizar_texto_obrigatorio,
    normalizar_texto_opcional,
    normalizar_uuid,
)
from src.services.estoque_service import (
    limpar_cache_ui,
    quantizar_duas_casas,
    quantizar_quatro_casas,
    registrar_movimentacao_travada,
    validar_ocorrido_em_ator,
    validar_ocorrido_em_tipo,
)
from src.services.financeiro_service import (
    cancelar_titulos_por_origens_sem_baixa,
    criar_titulo,
    registrar_baixa,
)

_MAX_NUMERIC_14_4 = Decimal("9999999999.9999")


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


def _normalizar_forma_pagamento_opcional(
    forma_pagamento: str | FormaPagamento | None,
) -> str | None:
    if isinstance(forma_pagamento, str) and not forma_pagamento.strip():
        return None
    return normalizar_enum_opcional(
        forma_pagamento, FormaPagamento, rotulo="Forma de pagamento"
    )


def _normalizar_itens_compra(
    itens: Sequence[Mapping[str, Any]],
) -> list[tuple[UUID, Decimal, Decimal]]:
    if isinstance(itens, (str, bytes)) or not isinstance(itens, Sequence) or len(itens) == 0:
        raise RegraNegocioError("A compra deve possuir ao menos um item.")

    itens_normalizados: list[tuple[UUID, Decimal, Decimal]] = []
    insumos_vistos: set[UUID] = set()

    for item in itens:
        if not isinstance(item, Mapping):
            raise RegraNegocioError("Formato inválido de item da compra.")
        if "insumo_id" not in item or "quantidade" not in item or "custo_unitario" not in item:
            raise RegraNegocioError(
                "Cada item da compra deve informar insumo_id, quantidade e custo_unitario."
            )

        insumo_uuid = normalizar_uuid(item["insumo_id"], rotulo="insumo")
        if insumo_uuid in insumos_vistos:
            raise RegraNegocioError("Insumo duplicado nos itens da compra.")
        insumos_vistos.add(insumo_uuid)

        qtd_norm = normalizar_decimal(
            item["quantidade"],
            nome_campo="Quantidade",
            casas=2,
            permitir_zero=False,
        )
        custo_norm = normalizar_decimal(
            item["custo_unitario"],
            nome_campo="Custo unitário",
            casas=4,
            permitir_zero=True,
            max_valor=_MAX_NUMERIC_14_4,
        )
        itens_normalizados.append((insumo_uuid, qtd_norm, custo_norm))

    return itens_normalizados


def _montar_descricao_titulo_compra(
    conn: psycopg.Connection,
    compra: dict[str, Any],
) -> str:
    if compra["compra_avulsa"]:
        base = f"Compra avulsa - {compra['local_compra_avulsa']}"
    else:
        fornecedor = buscar_fornecedor_por_id(conn, compra["fornecedor_id"], for_update=False)
        base = f"Compra - {fornecedor['nome_fantasia']}"

    if compra["numero_documento"]:
        return f"{base} (Doc: {compra['numero_documento']})"
    return base


def _calcular_novo_custo_medio(
    *,
    saldo_anterior: Decimal,
    custo_medio_atual: Decimal,
    quantidade: Decimal,
    custo_unitario: Decimal,
) -> Decimal:
    saldo_ant_norm = quantizar_duas_casas(saldo_anterior)
    custo_ant_norm = quantizar_quatro_casas(custo_medio_atual)
    qtd_norm = quantizar_duas_casas(quantidade)
    custo_unit_norm = quantizar_quatro_casas(custo_unitario)

    numerador = (saldo_ant_norm * custo_ant_norm) + (qtd_norm * custo_unit_norm)
    denominador = saldo_ant_norm + qtd_norm
    return quantizar_quatro_casas(numerador / denominador)


def criar_compra_aberta(
    *,
    compra_avulsa: bool,
    fornecedor_id: UUID | str | None = None,
    local_compra_avulsa: str | None = None,
    numero_documento: str | None = None,
    pago_a_vista: bool = False,
    forma_pagamento: str | FormaPagamento | None = None,
    data_vencimento: date,
    itens: Sequence[Mapping[str, Any]],
    usuario_id: UUID | str,
    ocorrido_em: datetime,
    observacao: str | None = None,
    conn: psycopg.Connection | None = None,
) -> UUID:
    """Cria uma compra em status ABERTA com seus itens sem afetar estoque nem financeiro."""
    if not isinstance(compra_avulsa, bool):
        raise RegraNegocioError("O campo compra_avulsa deve ser verdadeiro ou falso.")
    if not isinstance(pago_a_vista, bool):
        raise RegraNegocioError("O campo pago_a_vista deve ser verdadeiro ou falso.")

    validar_ocorrido_em_tipo(ocorrido_em)
    vencimento_norm = _normalizar_data(data_vencimento, nome_campo="Data de vencimento")
    numero_doc_norm = normalizar_texto_opcional(
        numero_documento, nome_campo="Número do documento", max_len=50
    )
    observacao_norm = normalizar_texto_opcional(observacao, nome_campo="Observação")
    forma_norm = _normalizar_forma_pagamento_opcional(forma_pagamento)

    if pago_a_vista and forma_norm is None:
        raise RegraNegocioError("Compra paga à vista exige informar a forma de pagamento.")

    if compra_avulsa:
        if fornecedor_id is not None:
            raise RegraNegocioError(
                "Compra avulsa não deve vincular fornecedor cadastrado."
            )
        fornecedor_uuid: UUID | None = None
        local_norm: str | None = normalizar_texto_obrigatorio(
            local_compra_avulsa, nome_campo="Local da compra avulsa"
        )
    else:
        if fornecedor_id is None:
            raise RegraNegocioError(
                "Compra com fornecedor exige selecionar um fornecedor cadastrado."
            )
        fornecedor_uuid = normalizar_uuid(fornecedor_id, rotulo="fornecedor")
        local_norm = normalizar_texto_opcional(
            local_compra_avulsa, nome_campo="Local da compra avulsa"
        )
        if local_norm is not None:
            raise RegraNegocioError(
                "Compra com fornecedor cadastrado não deve informar local de compra avulsa."
            )

    itens_norm = _normalizar_itens_compra(itens)
    valor_total_previsto = sum(
        (quantizar_duas_casas(qtd * custo) for _, qtd, custo in itens_norm),
        Decimal("0.00"),
    )

    with unit_of_work(conn) as uow_conn:
        ator = validar_ator_transacao(uow_conn, usuario_id, exigir_admin=False)
        ocorrido_recife = validar_ocorrido_em_ator(ocorrido_em, ator["perfil"])

        if fornecedor_uuid is not None:
            fornecedor = buscar_fornecedor_por_id(
                uow_conn, fornecedor_uuid, for_update=False
            )
            if not fornecedor["ativo"]:
                raise RegraNegocioError(
                    f"Fornecedor '{fornecedor['nome_fantasia']}' está inativo e não pode "
                    "ser utilizado em novas compras."
                )

        insumos_map = buscar_insumos_por_ids(
            uow_conn,
            [insumo_uuid for insumo_uuid, _, _ in itens_norm],
            for_update=False,
        )
        for insumo_uuid, _, _ in itens_norm:
            insumo = insumos_map.get(insumo_uuid)
            if insumo is None:
                raise EntidadeNaoEncontradaError("Insumo informado na compra não encontrado.")
            if not insumo["ativo"]:
                raise RegraNegocioError(
                    f"O insumo '{insumo['nome']}' está inativo e não pode ser adicionado "
                    "a novas compras."
                )

        compra_id = inserir_compra(
            uow_conn,
            fornecedor_id=fornecedor_uuid,
            compra_avulsa=compra_avulsa,
            local_compra_avulsa=local_norm,
            numero_documento=numero_doc_norm,
            pago_a_vista=pago_a_vista,
            forma_pagamento=forma_norm,
            data_vencimento=vencimento_norm,
            valor_total=valor_total_previsto,
            observacao=observacao_norm,
            usuario_id=ator["id"],
            ocorrido_em=ocorrido_recife,
        )
        inserir_itens_compra(uow_conn, compra_id, itens_norm)

    if conn is None:
        limpar_cache_ui()
    return compra_id


def confirmar_compra(
    *,
    compra_id: UUID | str,
    usuario_id: UUID | str,
    ocorrido_em: datetime,
    conn: psycopg.Connection | None = None,
) -> None:
    """Confirma compra ABERTA em transação ACID: entra no estoque, recalcula custo e gera título."""
    alvo_compra_id = normalizar_uuid(compra_id, rotulo="compra")
    validar_ocorrido_em_tipo(ocorrido_em)

    with unit_of_work(conn) as uow_conn:
        ator = validar_ator_transacao(uow_conn, usuario_id, exigir_admin=False)
        ocorrido_recife = validar_ocorrido_em_ator(ocorrido_em, ator["perfil"])

        # Ordem de locks: compras (FOR UPDATE) -> insumos (id ASC FOR UPDATE) -> titulos_financeiros
        compra = buscar_compra_por_id(uow_conn, alvo_compra_id, for_update=True)
        if compra["status"] != StatusCompra.ABERTA:
            raise RegraNegocioError(
                f"Compra não pode ser confirmada pois está com status '{compra['status']}'."
            )
        if ocorrido_recife < garantir_aware_recife(compra["ocorrido_em"]):
            raise RetroatividadeInvalidaError(
                "A data/hora da confirmação não pode ser anterior ao registro da compra."
            )

        itens = listar_itens_compra_db(uow_conn, alvo_compra_id)
        if not itens:
            raise RegraNegocioError("A compra deve possuir ao menos um item para confirmar.")

        valor_total = sum(
            (quantizar_duas_casas(item["subtotal"]) for item in itens),
            Decimal("0.00"),
        )
        if valor_total <= Decimal("0.00"):
            raise RegraNegocioError(
                "O valor total da compra deve ser maior que zero para confirmação."
            )

        insumo_ids = [item["insumo_id"] for item in itens]
        insumos_map = travar_insumos_por_ids(uow_conn, insumo_ids)
        ultimos_ocorridos = obter_ultimo_ocorrido_insumos_db(uow_conn, insumo_ids)

        for item in itens:
            insumo = insumos_map.get(item["insumo_id"])
            if insumo is None:
                raise EntidadeNaoEncontradaError("Insumo da compra não encontrado.")
            if not insumo["ativo"]:
                raise RegraNegocioError(
                    f"O insumo '{insumo['nome']}' está inativo e não pode dar entrada "
                    "na confirmação da compra."
                )

            novo_custo = _calcular_novo_custo_medio(
                saldo_anterior=insumo["saldo_atual"],
                custo_medio_atual=insumo["custo_medio_atual"],
                quantidade=item["quantidade"],
                custo_unitario=item["custo_unitario"],
            )
            registrar_movimentacao_travada(
                uow_conn,
                insumo=insumo,
                ultimo_ocorrido_em=ultimos_ocorridos.get(item["insumo_id"]),
                tipo=TipoMovimentacaoEstoque.ENTRADA_COMPRA,
                quantidade=item["quantidade"],
                custo_unitario_momento=item["custo_unitario"],
                novo_custo_medio=novo_custo,
                origem_tipo=OrigemEstoque.COMPRA,
                origem_id=alvo_compra_id,
                motivo=None,
                usuario_id=ator["id"],
                ocorrido_recife=ocorrido_recife,
            )

        atualizar_compra_confirmada_db(
            uow_conn,
            alvo_compra_id,
            confirmado_em=ocorrido_recife,
            valor_total=valor_total,
        )

        descricao_titulo = _montar_descricao_titulo_compra(uow_conn, compra)
        titulo_id = criar_titulo(
            uow_conn,
            tipo=TipoTitulo.DESPESA,
            natureza=NaturezaTitulo.COMPRA_INSUMO,
            descricao=descricao_titulo,
            valor_original=valor_total,
            data_vencimento=compra["data_vencimento"],
            origem_tipo=OrigemTitulo.COMPRA,
            origem_id=alvo_compra_id,
            usuario_id=ator["id"],
            ocorrido_em=ocorrido_recife,
        )

        if compra["pago_a_vista"]:
            registrar_baixa(
                titulo_id=titulo_id,
                valor_pago=valor_total,
                forma_pagamento=compra["forma_pagamento"],
                usuario_id=ator["id"],
                ocorrido_em=ocorrido_recife,
                observacao="Pagamento à vista na confirmação da compra",
                conn=uow_conn,
            )

    if conn is None:
        limpar_cache_ui()


def registrar_e_confirmar_compra(
    *,
    compra_avulsa: bool,
    fornecedor_id: UUID | str | None = None,
    local_compra_avulsa: str | None = None,
    numero_documento: str | None = None,
    pago_a_vista: bool = False,
    forma_pagamento: str | FormaPagamento | None = None,
    data_vencimento: date,
    itens: Sequence[Mapping[str, Any]],
    usuario_id: UUID | str,
    ocorrido_em: datetime,
    observacao: str | None = None,
    conn: psycopg.Connection | None = None,
) -> UUID:
    """Cria e confirma a compra atomicamente na mesma transação ACID."""
    with unit_of_work(conn) as uow_conn:
        compra_id = criar_compra_aberta(
            compra_avulsa=compra_avulsa,
            fornecedor_id=fornecedor_id,
            local_compra_avulsa=local_compra_avulsa,
            numero_documento=numero_documento,
            pago_a_vista=pago_a_vista,
            forma_pagamento=forma_pagamento,
            data_vencimento=data_vencimento,
            itens=itens,
            usuario_id=usuario_id,
            ocorrido_em=ocorrido_em,
            observacao=observacao,
            conn=uow_conn,
        )
        confirmar_compra(
            compra_id=compra_id,
            usuario_id=usuario_id,
            ocorrido_em=ocorrido_em,
            conn=uow_conn,
        )

    if conn is None:
        limpar_cache_ui()
    return compra_id


def cancelar_compra(
    *,
    compra_id: UUID | str,
    usuario_id: UUID | str,
    ocorrido_em: datetime,
    motivo: str,
    conn: psycopg.Connection | None = None,
) -> None:
    """Cancela compra ABERTA (qualquer perfil) ou CONFIRMADA (ADMIN, sem baixas e com saldo)."""
    alvo_compra_id = normalizar_uuid(compra_id, rotulo="compra")
    validar_ocorrido_em_tipo(ocorrido_em)
    motivo_norm = normalizar_texto_obrigatorio(motivo, nome_campo="Motivo do cancelamento")

    with unit_of_work(conn) as uow_conn:
        ator = validar_ator_transacao(uow_conn, usuario_id, exigir_admin=False)
        ocorrido_recife = validar_ocorrido_em_ator(ocorrido_em, ator["perfil"])

        # Ordem de locks: compras (FOR UPDATE) -> insumos (id ASC) -> titulos_financeiros
        compra = buscar_compra_por_id(uow_conn, alvo_compra_id, for_update=True)
        if compra["status"] == StatusCompra.CANCELADA:
            raise RegraNegocioError("Esta compra já está cancelada.")

        obs_anterior = (compra["observacao"] or "").strip()
        registro_cancelamento = f"[Cancelamento] {motivo_norm}"
        nova_observacao = (
            f"{obs_anterior}\n{registro_cancelamento}" if obs_anterior else registro_cancelamento
        )

        if compra["status"] == StatusCompra.ABERTA:
            if ocorrido_recife < garantir_aware_recife(compra["ocorrido_em"]):
                raise RetroatividadeInvalidaError(
                    "A data/hora do cancelamento não pode ser anterior ao registro da compra."
                )
            atualizar_compra_cancelada_db(
                uow_conn,
                alvo_compra_id,
                cancelado_em=ocorrido_recife,
                cancelado_por=ator["id"],
                observacao=nova_observacao,
            )
        elif compra["status"] == StatusCompra.CONFIRMADA:
            if ator["perfil"] != PerfilUsuario.ADMIN:
                raise PermissaoNegadaError(
                    "Cancelamento de compra confirmada é permitido somente para perfil ADMIN."
                )
            if ocorrido_recife < garantir_aware_recife(compra["confirmado_em"]):
                raise RetroatividadeInvalidaError(
                    "A data/hora do cancelamento não pode ser anterior à confirmação da compra."
                )
            if compra["pago_a_vista"]:
                raise RegraNegocioError("Compra paga à vista não pode ser cancelada.")

            itens = listar_itens_compra_db(uow_conn, alvo_compra_id)
            insumo_ids = [item["insumo_id"] for item in itens]
            insumos_map = travar_insumos_por_ids(uow_conn, insumo_ids)
            ultimos_ocorridos = obter_ultimo_ocorrido_insumos_db(uow_conn, insumo_ids)

            for item in itens:
                insumo = insumos_map.get(item["insumo_id"])
                if insumo is None:
                    raise EntidadeNaoEncontradaError("Insumo da compra não encontrado.")
                # Simplificação documentada: estorno não recalcula custo_medio_atual
                registrar_movimentacao_travada(
                    uow_conn,
                    insumo=insumo,
                    ultimo_ocorrido_em=ultimos_ocorridos.get(item["insumo_id"]),
                    tipo=TipoMovimentacaoEstoque.ESTORNO_COMPRA,
                    quantidade=item["quantidade"],
                    custo_unitario_momento=item["custo_unitario"],
                    novo_custo_medio=None,
                    origem_tipo=OrigemEstoque.COMPRA,
                    origem_id=alvo_compra_id,
                    motivo=motivo_norm,
                    usuario_id=ator["id"],
                    ocorrido_recife=ocorrido_recife,
                )

            cancelar_titulos_por_origens_sem_baixa(
                uow_conn,
                origens=[(OrigemTitulo.COMPRA, alvo_compra_id)],
                usuario_id=ator["id"],
                ocorrido_em=ocorrido_recife,
                motivo=motivo_norm,
            )

            atualizar_compra_cancelada_db(
                uow_conn,
                alvo_compra_id,
                cancelado_em=ocorrido_recife,
                cancelado_por=ator["id"],
                observacao=nova_observacao,
            )
        else:
            raise RegraNegocioError(f"Status de compra inesperado: {compra['status']}.")

    if conn is None:
        limpar_cache_ui()


def listar_compras(
    status: str | StatusCompra | None = None,
    compra_avulsa: bool | None = None,
    conn: psycopg.Connection | None = None,
) -> list[dict[str, Any]]:
    """Lista compras registradas com dados do fornecedor e situação do título vinculado."""
    status_norm = normalizar_enum_opcional(status, StatusCompra, rotulo="Status da compra")
    if compra_avulsa is not None and not isinstance(compra_avulsa, bool):
        raise RegraNegocioError("O filtro compra_avulsa deve ser verdadeiro ou falso.")

    with unit_of_work(conn) as uow_conn:
        return listar_compras_db(
            uow_conn,
            status=status_norm,
            compra_avulsa=compra_avulsa,
        )


def obter_compra(
    compra_id: UUID | str,
    conn: psycopg.Connection | None = None,
) -> dict[str, Any]:
    """Obtém detalhes completos de uma compra e seus itens pelo UUID."""
    alvo_id = normalizar_uuid(compra_id, rotulo="compra")
    with unit_of_work(conn) as uow_conn:
        compra = buscar_compra_detalhada_db(uow_conn, alvo_id)
        compra["itens"] = listar_itens_compra_db(uow_conn, alvo_id)
        return compra
