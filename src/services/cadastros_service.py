from __future__ import annotations

from collections.abc import Callable, Mapping, Sequence
from decimal import Decimal
from typing import Any
from uuid import UUID

import psycopg
import streamlit as st

from src.core.auth import validar_ator_transacao
from src.core.clock import agora
from src.core.database import unit_of_work
from src.core.exceptions import RegraNegocioError
from src.db.cadastros_db import (
    alterar_status_cliente_db,
    alterar_status_fornecedor_db,
    alterar_status_insumo_db,
    alterar_status_servico_db,
    alterar_status_veiculo_db,
    atualizar_cliente_db,
    atualizar_fornecedor_db,
    atualizar_insumo_db,
    atualizar_servico_db,
    atualizar_veiculo_db,
    buscar_cliente_por_id,
    buscar_fornecedor_por_id,
    buscar_insumo_por_id,
    buscar_insumos_por_ids_para_update,
    buscar_servico_por_id,
    buscar_veiculo_por_id,
    inserir_cliente,
    inserir_fornecedor,
    inserir_insumo,
    inserir_servico,
    inserir_veiculo,
    listar_clientes_db,
    listar_fornecedores_db,
    listar_insumos_db,
    listar_materiais_servico_db,
    listar_servicos_db,
    listar_veiculos_db,
    substituir_materiais_servico_db,
)
from src.domain.enums import TipoPessoa
from src.domain.validators import (
    normalizar_ano_modelo,
    normalizar_decimal,
    normalizar_e_validar_chassi,
    normalizar_e_validar_cpf_cnpj,
    normalizar_e_validar_cpf_cnpj_opcional,
    normalizar_e_validar_placa,
    normalizar_e_validar_renavam,
    normalizar_email,
    normalizar_inteiro_positivo,
    normalizar_texto_obrigatorio,
    normalizar_texto_opcional,
)

_NAO_INFORMADO: Any = object()


def _parse_uuid(valor: UUID | str, *, rotulo: str) -> UUID:
    if isinstance(valor, UUID):
        return valor
    try:
        return UUID(str(valor))
    except (ValueError, TypeError) as exc:
        raise RegraNegocioError(f"Identificador de {rotulo} inválido.") from exc


def _resolver(novo: Any, atual: Any) -> Any:
    return atual if novo is _NAO_INFORMADO else novo


def _limpar_cache_ui() -> None:
    st.cache_data.clear()


def _executar_alteracao_status(
    registro_id: UUID | str,
    *,
    rotulo: str,
    ativo: bool,
    usuario_id: UUID | str,
    exigir_admin: bool,
    fn_db: Callable[..., dict[str, Any]],
    conn: psycopg.Connection | None,
) -> dict[str, Any]:
    if not isinstance(ativo, bool):
        raise RegraNegocioError("O status ativo deve ser verdadeiro ou falso.")
    alvo_id = _parse_uuid(registro_id, rotulo=rotulo)

    with unit_of_work(conn) as uow_conn:
        ator = validar_ator_transacao(uow_conn, usuario_id, exigir_admin=exigir_admin)
        atualizado = fn_db(
            uow_conn,
            alvo_id,
            ativo=ativo,
            atualizado_por=ator["id"],
            atualizado_em=agora(),
        )
    _limpar_cache_ui()
    return atualizado


# ---------------------------------------------------------------------------
# Clientes
# ---------------------------------------------------------------------------


def criar_cliente(
    *,
    tipo_pessoa: str | TipoPessoa,
    cpf_cnpj: str,
    nome_razao_social: str,
    telefone: str,
    email: str | None = None,
    cnh: str | None = None,
    usuario_id: UUID | str,
    conn: psycopg.Connection | None = None,
) -> UUID:
    """Valida, normaliza e cadastra um novo cliente (PF ou PJ) dentro de UoW."""
    with unit_of_work(conn) as uow_conn:
        ator = validar_ator_transacao(uow_conn, usuario_id, exigir_admin=False)
        cpf_cnpj_norm = normalizar_e_validar_cpf_cnpj(tipo_pessoa, cpf_cnpj)
        tipo_norm = TipoPessoa(str(tipo_pessoa).strip().upper()).value
        nome_norm = normalizar_texto_obrigatorio(
            nome_razao_social, nome_campo="Nome / Razão Social"
        )
        telefone_norm = normalizar_texto_obrigatorio(telefone, nome_campo="Telefone", max_len=20)
        email_norm = normalizar_email(email)
        cnh_norm = normalizar_texto_opcional(cnh, nome_campo="CNH", max_len=20)

        cliente_id = inserir_cliente(
            uow_conn,
            tipo_pessoa=tipo_norm,
            cpf_cnpj=cpf_cnpj_norm,
            nome_razao_social=nome_norm,
            telefone=telefone_norm,
            email=email_norm,
            cnh=cnh_norm,
            criado_por=ator["id"],
        )
    _limpar_cache_ui()
    return cliente_id


def atualizar_cliente(
    cliente_id: UUID | str,
    *,
    tipo_pessoa: str | TipoPessoa = _NAO_INFORMADO,
    cpf_cnpj: str = _NAO_INFORMADO,
    nome_razao_social: str = _NAO_INFORMADO,
    telefone: str = _NAO_INFORMADO,
    email: str | None = _NAO_INFORMADO,
    cnh: str | None = _NAO_INFORMADO,
    usuario_id: UUID | str,
    conn: psycopg.Connection | None = None,
) -> dict[str, Any]:
    """Atualiza dados cadastrais do cliente com auditoria e revalidação integral."""
    alvo_id = _parse_uuid(cliente_id, rotulo="cliente")
    with unit_of_work(conn) as uow_conn:
        ator = validar_ator_transacao(uow_conn, usuario_id, exigir_admin=False)
        atual = buscar_cliente_por_id(uow_conn, alvo_id, for_update=True)

        tipo_raw = _resolver(tipo_pessoa, atual["tipo_pessoa"])
        doc_raw = _resolver(cpf_cnpj, atual["cpf_cnpj"])
        cpf_cnpj_norm = normalizar_e_validar_cpf_cnpj(tipo_raw, doc_raw)
        tipo_norm = TipoPessoa(str(tipo_raw).strip().upper()).value
        nome_norm = normalizar_texto_obrigatorio(
            _resolver(nome_razao_social, atual["nome_razao_social"]),
            nome_campo="Nome / Razão Social",
        )
        telefone_norm = normalizar_texto_obrigatorio(
            _resolver(telefone, atual["telefone"]),
            nome_campo="Telefone",
            max_len=20,
        )
        email_norm = normalizar_email(_resolver(email, atual["email"]))
        cnh_norm = normalizar_texto_opcional(
            _resolver(cnh, atual["cnh"]), nome_campo="CNH", max_len=20
        )

        atualizado = atualizar_cliente_db(
            uow_conn,
            alvo_id,
            tipo_pessoa=tipo_norm,
            cpf_cnpj=cpf_cnpj_norm,
            nome_razao_social=nome_norm,
            telefone=telefone_norm,
            email=email_norm,
            cnh=cnh_norm,
            atualizado_por=ator["id"],
            atualizado_em=agora(),
        )
    _limpar_cache_ui()
    return atualizado


def alterar_status_cliente(
    cliente_id: UUID | str,
    ativo: bool,
    *,
    usuario_id: UUID | str,
    conn: psycopg.Connection | None = None,
) -> dict[str, Any]:
    """Ativa ou inativa logicamente (soft delete) um cliente."""
    return _executar_alteracao_status(
        cliente_id,
        rotulo="cliente",
        ativo=ativo,
        usuario_id=usuario_id,
        exigir_admin=False,
        fn_db=alterar_status_cliente_db,
        conn=conn,
    )


def listar_clientes(
    apenas_ativos: bool = True,
    busca: str | None = None,
    conn: psycopg.Connection | None = None,
) -> list[dict[str, Any]]:
    """Lista clientes filtrados por status ativo e termo de busca."""
    with unit_of_work(conn) as uow_conn:
        return listar_clientes_db(uow_conn, apenas_ativos=apenas_ativos, busca=busca)


def obter_cliente(
    cliente_id: UUID | str,
    conn: psycopg.Connection | None = None,
) -> dict[str, Any]:
    """Obtém um cliente pelo UUID."""
    alvo_id = _parse_uuid(cliente_id, rotulo="cliente")
    with unit_of_work(conn) as uow_conn:
        return buscar_cliente_por_id(uow_conn, alvo_id)


# ---------------------------------------------------------------------------
# Veículos
# ---------------------------------------------------------------------------


def criar_veiculo(
    *,
    chassi: str,
    marca_modelo: str,
    placa: str | None = None,
    renavam: str | None = None,
    ano_modelo: int | None = None,
    cor: str | None = None,
    usuario_id: UUID | str,
    conn: psycopg.Connection | None = None,
) -> UUID:
    """Cadastra veículo, aceitando placa e Renavam nulos (1º Emplacamento 0 km)."""
    with unit_of_work(conn) as uow_conn:
        ator = validar_ator_transacao(uow_conn, usuario_id, exigir_admin=False)
        chassi_norm = normalizar_e_validar_chassi(chassi)
        placa_norm = normalizar_e_validar_placa(placa)
        renavam_norm = normalizar_e_validar_renavam(renavam)
        marca_norm = normalizar_texto_obrigatorio(marca_modelo, nome_campo="Marca / Modelo")
        ano_norm = normalizar_ano_modelo(ano_modelo)
        cor_norm = normalizar_texto_opcional(cor, nome_campo="Cor", max_len=30)

        veiculo_id = inserir_veiculo(
            uow_conn,
            chassi=chassi_norm,
            placa=placa_norm,
            renavam=renavam_norm,
            marca_modelo=marca_norm,
            ano_modelo=ano_norm,
            cor=cor_norm,
            criado_por=ator["id"],
        )
    _limpar_cache_ui()
    return veiculo_id


def atualizar_veiculo(
    veiculo_id: UUID | str,
    *,
    chassi: str = _NAO_INFORMADO,
    marca_modelo: str = _NAO_INFORMADO,
    placa: str | None = _NAO_INFORMADO,
    renavam: str | None = _NAO_INFORMADO,
    ano_modelo: int | None = _NAO_INFORMADO,
    cor: str | None = _NAO_INFORMADO,
    usuario_id: UUID | str,
    conn: psycopg.Connection | None = None,
) -> dict[str, Any]:
    """Atualiza dados do veículo (inclusive atribuição de placa/Renavam após emplacamento)."""
    alvo_id = _parse_uuid(veiculo_id, rotulo="veículo")
    with unit_of_work(conn) as uow_conn:
        ator = validar_ator_transacao(uow_conn, usuario_id, exigir_admin=False)
        atual = buscar_veiculo_por_id(uow_conn, alvo_id, for_update=True)

        chassi_norm = normalizar_e_validar_chassi(_resolver(chassi, atual["chassi"]))
        placa_norm = normalizar_e_validar_placa(_resolver(placa, atual["placa"]))
        renavam_norm = normalizar_e_validar_renavam(_resolver(renavam, atual["renavam"]))
        marca_norm = normalizar_texto_obrigatorio(
            _resolver(marca_modelo, atual["marca_modelo"]),
            nome_campo="Marca / Modelo",
        )
        ano_norm = normalizar_ano_modelo(_resolver(ano_modelo, atual["ano_modelo"]))
        cor_norm = normalizar_texto_opcional(
            _resolver(cor, atual["cor"]), nome_campo="Cor", max_len=30
        )

        atualizado = atualizar_veiculo_db(
            uow_conn,
            alvo_id,
            chassi=chassi_norm,
            placa=placa_norm,
            renavam=renavam_norm,
            marca_modelo=marca_norm,
            ano_modelo=ano_norm,
            cor=cor_norm,
            atualizado_por=ator["id"],
            atualizado_em=agora(),
        )
    _limpar_cache_ui()
    return atualizado


def alterar_status_veiculo(
    veiculo_id: UUID | str,
    ativo: bool,
    *,
    usuario_id: UUID | str,
    conn: psycopg.Connection | None = None,
) -> dict[str, Any]:
    """Ativa ou inativa logicamente (soft delete) um veículo."""
    return _executar_alteracao_status(
        veiculo_id,
        rotulo="veículo",
        ativo=ativo,
        usuario_id=usuario_id,
        exigir_admin=False,
        fn_db=alterar_status_veiculo_db,
        conn=conn,
    )


def listar_veiculos(
    apenas_ativos: bool = True,
    busca: str | None = None,
    conn: psycopg.Connection | None = None,
) -> list[dict[str, Any]]:
    """Lista veículos filtrados por status ativo e termo de busca."""
    with unit_of_work(conn) as uow_conn:
        return listar_veiculos_db(uow_conn, apenas_ativos=apenas_ativos, busca=busca)


def obter_veiculo(
    veiculo_id: UUID | str,
    conn: psycopg.Connection | None = None,
) -> dict[str, Any]:
    """Obtém um veículo pelo UUID."""
    alvo_id = _parse_uuid(veiculo_id, rotulo="veículo")
    with unit_of_work(conn) as uow_conn:
        return buscar_veiculo_por_id(uow_conn, alvo_id)


# ---------------------------------------------------------------------------
# Fornecedores
# ---------------------------------------------------------------------------


def criar_fornecedor(
    *,
    nome_fantasia: str,
    cnpj_cpf: str | None = None,
    telefone: str | None = None,
    categoria: str | None = None,
    usuario_id: UUID | str,
    conn: psycopg.Connection | None = None,
) -> UUID:
    """Cadastra um novo fornecedor com CPF/CNPJ opcional validado."""
    with unit_of_work(conn) as uow_conn:
        ator = validar_ator_transacao(uow_conn, usuario_id, exigir_admin=False)
        nome_norm = normalizar_texto_obrigatorio(nome_fantasia, nome_campo="Nome Fantasia")
        doc_norm = normalizar_e_validar_cpf_cnpj_opcional(cnpj_cpf)
        telefone_norm = normalizar_texto_opcional(telefone, nome_campo="Telefone", max_len=20)
        categoria_norm = normalizar_texto_opcional(categoria, nome_campo="Categoria", max_len=50)

        fornecedor_id = inserir_fornecedor(
            uow_conn,
            nome_fantasia=nome_norm,
            cnpj_cpf=doc_norm,
            telefone=telefone_norm,
            categoria=categoria_norm,
            criado_por=ator["id"],
        )
    _limpar_cache_ui()
    return fornecedor_id


def atualizar_fornecedor(
    fornecedor_id: UUID | str,
    *,
    nome_fantasia: str = _NAO_INFORMADO,
    cnpj_cpf: str | None = _NAO_INFORMADO,
    telefone: str | None = _NAO_INFORMADO,
    categoria: str | None = _NAO_INFORMADO,
    usuario_id: UUID | str,
    conn: psycopg.Connection | None = None,
) -> dict[str, Any]:
    """Atualiza dados cadastrais de um fornecedor."""
    alvo_id = _parse_uuid(fornecedor_id, rotulo="fornecedor")
    with unit_of_work(conn) as uow_conn:
        ator = validar_ator_transacao(uow_conn, usuario_id, exigir_admin=False)
        atual = buscar_fornecedor_por_id(uow_conn, alvo_id, for_update=True)

        nome_norm = normalizar_texto_obrigatorio(
            _resolver(nome_fantasia, atual["nome_fantasia"]),
            nome_campo="Nome Fantasia",
        )
        doc_norm = normalizar_e_validar_cpf_cnpj_opcional(_resolver(cnpj_cpf, atual["cnpj_cpf"]))
        telefone_norm = normalizar_texto_opcional(
            _resolver(telefone, atual["telefone"]),
            nome_campo="Telefone",
            max_len=20,
        )
        categoria_norm = normalizar_texto_opcional(
            _resolver(categoria, atual["categoria"]),
            nome_campo="Categoria",
            max_len=50,
        )

        atualizado = atualizar_fornecedor_db(
            uow_conn,
            alvo_id,
            nome_fantasia=nome_norm,
            cnpj_cpf=doc_norm,
            telefone=telefone_norm,
            categoria=categoria_norm,
            atualizado_por=ator["id"],
            atualizado_em=agora(),
        )
    _limpar_cache_ui()
    return atualizado


def alterar_status_fornecedor(
    fornecedor_id: UUID | str,
    ativo: bool,
    *,
    usuario_id: UUID | str,
    conn: psycopg.Connection | None = None,
) -> dict[str, Any]:
    """Ativa ou inativa logicamente (soft delete) um fornecedor."""
    return _executar_alteracao_status(
        fornecedor_id,
        rotulo="fornecedor",
        ativo=ativo,
        usuario_id=usuario_id,
        exigir_admin=False,
        fn_db=alterar_status_fornecedor_db,
        conn=conn,
    )


def listar_fornecedores(
    apenas_ativos: bool = True,
    busca: str | None = None,
    conn: psycopg.Connection | None = None,
) -> list[dict[str, Any]]:
    """Lista fornecedores filtrados por status ativo e termo de busca."""
    with unit_of_work(conn) as uow_conn:
        return listar_fornecedores_db(uow_conn, apenas_ativos=apenas_ativos, busca=busca)


def obter_fornecedor(
    fornecedor_id: UUID | str,
    conn: psycopg.Connection | None = None,
) -> dict[str, Any]:
    """Obtém um fornecedor pelo UUID."""
    alvo_id = _parse_uuid(fornecedor_id, rotulo="fornecedor")
    with unit_of_work(conn) as uow_conn:
        return buscar_fornecedor_por_id(uow_conn, alvo_id)


# ---------------------------------------------------------------------------
# Insumos
# ---------------------------------------------------------------------------


def criar_insumo(
    *,
    nome: str,
    categoria: str,
    unidade_medida: str,
    localizacao: str,
    estoque_minimo: Decimal | int | float | str = Decimal("0.00"),
    usuario_id: UUID | str,
    conn: psycopg.Connection | None = None,
) -> UUID:
    """Cadastra insumo (sem alterar saldo ou custo médio, que pertencem a Compras/Estoque)."""
    with unit_of_work(conn) as uow_conn:
        ator = validar_ator_transacao(uow_conn, usuario_id, exigir_admin=False)
        nome_norm = normalizar_texto_obrigatorio(nome, nome_campo="Nome do insumo")
        categoria_norm = normalizar_texto_obrigatorio(
            categoria, nome_campo="Categoria", max_len=50
        )
        unidade_norm = normalizar_texto_obrigatorio(
            unidade_medida, nome_campo="Unidade de medida", max_len=15
        )
        local_norm = normalizar_texto_obrigatorio(
            localizacao, nome_campo="Localização", max_len=60
        )
        minimo_norm = normalizar_decimal(
            estoque_minimo, nome_campo="Estoque mínimo", casas=2, permitir_zero=True
        )

        insumo_id = inserir_insumo(
            uow_conn,
            nome=nome_norm,
            categoria=categoria_norm,
            unidade_medida=unidade_norm,
            localizacao=local_norm,
            estoque_minimo=minimo_norm,
            criado_por=ator["id"],
        )
    _limpar_cache_ui()
    return insumo_id


def atualizar_insumo(
    insumo_id: UUID | str,
    *,
    nome: str = _NAO_INFORMADO,
    categoria: str = _NAO_INFORMADO,
    unidade_medida: str = _NAO_INFORMADO,
    localizacao: str = _NAO_INFORMADO,
    estoque_minimo: Decimal | int | float | str = _NAO_INFORMADO,
    usuario_id: UUID | str,
    conn: psycopg.Connection | None = None,
) -> dict[str, Any]:
    """Atualiza metadados cadastrais de um insumo sem tocar em saldo ou custo médio."""
    alvo_id = _parse_uuid(insumo_id, rotulo="insumo")
    with unit_of_work(conn) as uow_conn:
        ator = validar_ator_transacao(uow_conn, usuario_id, exigir_admin=False)
        atual = buscar_insumo_por_id(uow_conn, alvo_id, for_update=True)

        nome_norm = normalizar_texto_obrigatorio(
            _resolver(nome, atual["nome"]), nome_campo="Nome do insumo"
        )
        categoria_norm = normalizar_texto_obrigatorio(
            _resolver(categoria, atual["categoria"]),
            nome_campo="Categoria",
            max_len=50,
        )
        unidade_norm = normalizar_texto_obrigatorio(
            _resolver(unidade_medida, atual["unidade_medida"]),
            nome_campo="Unidade de medida",
            max_len=15,
        )
        local_norm = normalizar_texto_obrigatorio(
            _resolver(localizacao, atual["localizacao"]),
            nome_campo="Localização",
            max_len=60,
        )
        minimo_norm = normalizar_decimal(
            _resolver(estoque_minimo, atual["estoque_minimo"]),
            nome_campo="Estoque mínimo",
            casas=2,
            permitir_zero=True,
        )

        atualizado = atualizar_insumo_db(
            uow_conn,
            alvo_id,
            nome=nome_norm,
            categoria=categoria_norm,
            unidade_medida=unidade_norm,
            localizacao=local_norm,
            estoque_minimo=minimo_norm,
            atualizado_por=ator["id"],
            atualizado_em=agora(),
        )
    _limpar_cache_ui()
    return atualizado


def alterar_status_insumo(
    insumo_id: UUID | str,
    ativo: bool,
    *,
    usuario_id: UUID | str,
    conn: psycopg.Connection | None = None,
) -> dict[str, Any]:
    """Ativa ou inativa logicamente (soft delete) um insumo."""
    return _executar_alteracao_status(
        insumo_id,
        rotulo="insumo",
        ativo=ativo,
        usuario_id=usuario_id,
        exigir_admin=False,
        fn_db=alterar_status_insumo_db,
        conn=conn,
    )


def listar_insumos(
    apenas_ativos: bool = True,
    busca: str | None = None,
    conn: psycopg.Connection | None = None,
) -> list[dict[str, Any]]:
    """Lista insumos filtrados por status ativo e termo de busca."""
    with unit_of_work(conn) as uow_conn:
        return listar_insumos_db(uow_conn, apenas_ativos=apenas_ativos, busca=busca)


def obter_insumo(
    insumo_id: UUID | str,
    conn: psycopg.Connection | None = None,
) -> dict[str, Any]:
    """Obtém um insumo pelo UUID."""
    alvo_id = _parse_uuid(insumo_id, rotulo="insumo")
    with unit_of_work(conn) as uow_conn:
        return buscar_insumo_por_id(uow_conn, alvo_id)


# ---------------------------------------------------------------------------
# Catálogo de Serviços e Materiais do Serviço (escritas exclusivas de ADMIN)
# ---------------------------------------------------------------------------


def criar_servico(
    *,
    nome: str,
    valor_honorario_padrao: Decimal | int | float | str,
    valor_taxa_detran_estimada: Decimal | int | float | str,
    sla_dias_corridos: int,
    exige_vistoria: bool = True,
    descricao: str | None = None,
    usuario_id: UUID | str,
    conn: psycopg.Connection | None = None,
) -> UUID:
    """Cria serviço no catálogo do despachante (exclusivo ADMIN)."""
    if not isinstance(exige_vistoria, bool):
        raise RegraNegocioError("O campo exige vistoria deve ser verdadeiro ou falso.")

    with unit_of_work(conn) as uow_conn:
        ator = validar_ator_transacao(uow_conn, usuario_id, exigir_admin=True)
        nome_norm = normalizar_texto_obrigatorio(nome, nome_campo="Nome do serviço")
        desc_norm = normalizar_texto_opcional(descricao, nome_campo="Descrição")
        honorario_norm = normalizar_decimal(
            valor_honorario_padrao, nome_campo="Honorário padrão", casas=2, permitir_zero=True
        )
        taxa_norm = normalizar_decimal(
            valor_taxa_detran_estimada,
            nome_campo="Taxa Detran estimada",
            casas=2,
            permitir_zero=True,
        )
        sla_norm = normalizar_inteiro_positivo(sla_dias_corridos, nome_campo="SLA (dias corridos)")

        servico_id = inserir_servico(
            uow_conn,
            nome=nome_norm,
            descricao=desc_norm,
            valor_honorario_padrao=honorario_norm,
            valor_taxa_detran_estimada=taxa_norm,
            sla_dias_corridos=sla_norm,
            exige_vistoria=exige_vistoria,
            criado_por=ator["id"],
        )
    _limpar_cache_ui()
    return servico_id


def atualizar_servico(
    servico_id: UUID | str,
    *,
    nome: str = _NAO_INFORMADO,
    descricao: str | None = _NAO_INFORMADO,
    valor_honorario_padrao: Decimal | int | float | str = _NAO_INFORMADO,
    valor_taxa_detran_estimada: Decimal | int | float | str = _NAO_INFORMADO,
    sla_dias_corridos: int = _NAO_INFORMADO,
    exige_vistoria: bool = _NAO_INFORMADO,
    usuario_id: UUID | str,
    conn: psycopg.Connection | None = None,
) -> dict[str, Any]:
    """Atualiza serviço do catálogo (exclusivo ADMIN)."""
    alvo_id = _parse_uuid(servico_id, rotulo="serviço")
    with unit_of_work(conn) as uow_conn:
        ator = validar_ator_transacao(uow_conn, usuario_id, exigir_admin=True)
        atual = buscar_servico_por_id(uow_conn, alvo_id, for_update=True)

        vistoria_raw = _resolver(exige_vistoria, atual["exige_vistoria"])
        if not isinstance(vistoria_raw, bool):
            raise RegraNegocioError("O campo exige vistoria deve ser verdadeiro ou falso.")

        nome_norm = normalizar_texto_obrigatorio(
            _resolver(nome, atual["nome"]), nome_campo="Nome do serviço"
        )
        desc_norm = normalizar_texto_opcional(
            _resolver(descricao, atual["descricao"]), nome_campo="Descrição"
        )
        honorario_norm = normalizar_decimal(
            _resolver(valor_honorario_padrao, atual["valor_honorario_padrao"]),
            nome_campo="Honorário padrão",
            casas=2,
            permitir_zero=True,
        )
        taxa_norm = normalizar_decimal(
            _resolver(valor_taxa_detran_estimada, atual["valor_taxa_detran_estimada"]),
            nome_campo="Taxa Detran estimada",
            casas=2,
            permitir_zero=True,
        )
        sla_norm = normalizar_inteiro_positivo(
            _resolver(sla_dias_corridos, atual["sla_dias_corridos"]),
            nome_campo="SLA (dias corridos)",
        )

        atualizado = atualizar_servico_db(
            uow_conn,
            alvo_id,
            nome=nome_norm,
            descricao=desc_norm,
            valor_honorario_padrao=honorario_norm,
            valor_taxa_detran_estimada=taxa_norm,
            sla_dias_corridos=sla_norm,
            exige_vistoria=vistoria_raw,
            atualizado_por=ator["id"],
            atualizado_em=agora(),
        )
    _limpar_cache_ui()
    return atualizado


def alterar_status_servico(
    servico_id: UUID | str,
    ativo: bool,
    *,
    usuario_id: UUID | str,
    conn: psycopg.Connection | None = None,
) -> dict[str, Any]:
    """Ativa ou inativa logicamente um serviço do catálogo (exclusivo ADMIN)."""
    return _executar_alteracao_status(
        servico_id,
        rotulo="serviço",
        ativo=ativo,
        usuario_id=usuario_id,
        exigir_admin=True,
        fn_db=alterar_status_servico_db,
        conn=conn,
    )


def definir_materiais_servico(
    servico_id: UUID | str,
    materiais: Sequence[Mapping[str, Any]],
    *,
    usuario_id: UUID | str,
    conn: psycopg.Connection | None = None,
) -> list[dict[str, Any]]:
    """Substitui atomicamente o kit de materiais consumidos por um serviço (exclusivo ADMIN)."""
    alvo_id = _parse_uuid(servico_id, rotulo="serviço")
    if not isinstance(materiais, Sequence) or isinstance(materiais, (str, bytes)):
        raise RegraNegocioError("Lista de materiais do kit inválida.")

    itens_normalizados: list[tuple[UUID, Decimal]] = []
    vistos: set[UUID] = set()

    for item in materiais:
        if not isinstance(item, Mapping) or "insumo_id" not in item:
            raise RegraNegocioError("Cada material do kit deve informar insumo_id e quantidade.")
        insumo_uuid = _parse_uuid(item["insumo_id"], rotulo="insumo")
        if insumo_uuid in vistos:
            raise RegraNegocioError("Insumo duplicado na composição do kit do serviço.")
        vistos.add(insumo_uuid)

        qtd_bruta = item.get("quantidade_padrao")
        if qtd_bruta is None:
            qtd_bruta = item.get("quantidade")
        qtd_norm = normalizar_decimal(
            qtd_bruta,
            nome_campo="Quantidade padrão",
            casas=2,
            permitir_zero=False,
        )
        itens_normalizados.append((insumo_uuid, qtd_norm))

    with unit_of_work(conn) as uow_conn:
        ator = validar_ator_transacao(uow_conn, usuario_id, exigir_admin=True)
        buscar_servico_por_id(uow_conn, alvo_id, for_update=True)

        insumos_map = buscar_insumos_por_ids_para_update(
            uow_conn, [insumo_id for insumo_id, _ in itens_normalizados]
        )
        for insumo_id, _ in itens_normalizados:
            insumo = insumos_map.get(insumo_id)
            if insumo is None:
                raise RegraNegocioError("Insumo informado para o kit do serviço não existe.")
            if not insumo["ativo"]:
                raise RegraNegocioError(
                    f"O insumo '{insumo['nome']}' está inativo e não pode compor o kit."
                )

        resultado = substituir_materiais_servico_db(
            uow_conn,
            alvo_id,
            itens_normalizados,
            atualizado_por=ator["id"],
            atualizado_em=agora(),
        )
    _limpar_cache_ui()
    return resultado


def listar_servicos(
    apenas_ativos: bool = True,
    busca: str | None = None,
    conn: psycopg.Connection | None = None,
) -> list[dict[str, Any]]:
    """Lista serviços do catálogo com contagem do kit de materiais."""
    with unit_of_work(conn) as uow_conn:
        return listar_servicos_db(uow_conn, apenas_ativos=apenas_ativos, busca=busca)


def listar_materiais_servico(
    servico_id: UUID | str,
    conn: psycopg.Connection | None = None,
) -> list[dict[str, Any]]:
    """Lista os insumos que compõem o kit de um serviço."""
    alvo_id = _parse_uuid(servico_id, rotulo="serviço")
    with unit_of_work(conn) as uow_conn:
        buscar_servico_por_id(uow_conn, alvo_id)
        return listar_materiais_servico_db(uow_conn, alvo_id)


def obter_servico(
    servico_id: UUID | str,
    conn: psycopg.Connection | None = None,
) -> dict[str, Any]:
    """Obtém um serviço do catálogo pelo UUID."""
    alvo_id = _parse_uuid(servico_id, rotulo="serviço")
    with unit_of_work(conn) as uow_conn:
        return buscar_servico_por_id(uow_conn, alvo_id)
