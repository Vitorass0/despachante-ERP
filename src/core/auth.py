from __future__ import annotations

from datetime import datetime
from uuid import UUID

import psycopg
from psycopg.rows import dict_row

from src.core.clock import TZ_RECIFE, agora
from src.core.database import unit_of_work
from src.core.exceptions import PermissaoNegadaError, RetroatividadeInvalidaError
from src.domain.enums import PerfilUsuario

MAX_DIAS_RETROATIVIDADE_OPERADOR = 7


def resolver_usuario_logado(
    email: str,
    google_sub: str,
    email_verified: bool,
    conn: psycopg.Connection | None = None,
) -> dict:
    """Valida login Google contra a allowlist do banco e registra google_sub e último acesso."""
    if email_verified is not True:
        raise PermissaoNegadaError("Acesso negado: e-mail Google não verificado.")

    if not isinstance(email, str):
        raise PermissaoNegadaError("Acesso negado: e-mail inválido.")
    email_normalizado = email.strip().lower()
    if not email_normalizado:
        raise PermissaoNegadaError("Acesso negado: e-mail não informado pela autenticação.")

    if not isinstance(google_sub, str):
        raise PermissaoNegadaError("Acesso negado: identificador Google (sub) inválido.")
    sub_normalizado = google_sub.strip()
    if not sub_normalizado:
        raise PermissaoNegadaError("Acesso negado: identificador Google (sub) ausente.")

    with unit_of_work(conn) as uow_conn:
        with uow_conn.cursor(row_factory=dict_row) as cur:
            usuario = cur.execute(
                """
                SELECT id, email, nome, google_sub, perfil, ativo, ultimo_login_em, registrado_em
                FROM usuarios
                WHERE email = %s
                FOR UPDATE
                """,
                (email_normalizado,),
            ).fetchone()

            if usuario is None:
                raise PermissaoNegadaError(
                    "Acesso negado: conta não cadastrada na lista de usuários autorizados."
                )

            if not usuario["ativo"]:
                raise PermissaoNegadaError("Acesso negado: usuário inativo no sistema.")

            sub_cadastrado = (usuario["google_sub"] or "").strip()
            if sub_cadastrado and sub_cadastrado != sub_normalizado:
                raise PermissaoNegadaError(
                    "Acesso negado: identificador Google divergente do vínculo cadastrado."
                )

            instante_login = agora()
            try:
                atualizado = cur.execute(
                    """
                    UPDATE usuarios
                    SET google_sub = %s,
                        ultimo_login_em = %s
                    WHERE id = %s
                    RETURNING id, email, nome, google_sub, perfil, ativo,
                              ultimo_login_em, registrado_em
                    """,
                    (sub_normalizado, instante_login, usuario["id"]),
                ).fetchone()
            except psycopg.errors.UniqueViolation as exc:
                raise PermissaoNegadaError(
                    "Acesso negado: identificador Google já vinculado a outro usuário."
                ) from exc

    return dict(atualizado)


def validar_ator_transacao(
    conn: psycopg.Connection,
    usuario_id: UUID | str,
    exigir_admin: bool = False,
) -> dict:
    """Revalida no banco (dentro da transação) se o ator está ativo e possui o perfil exigido."""
    try:
        ator_uuid = usuario_id if isinstance(usuario_id, UUID) else UUID(str(usuario_id))
    except (ValueError, TypeError) as exc:
        raise PermissaoNegadaError("Identificador de usuário inválido.") from exc

    with conn.cursor(row_factory=dict_row) as cur:
        usuario = cur.execute(
            """
            SELECT id, email, nome, google_sub, perfil, ativo, ultimo_login_em, registrado_em
            FROM usuarios
            WHERE id = %s
            """,
            (ator_uuid,),
        ).fetchone()

    if usuario is None:
        raise PermissaoNegadaError("Usuário da operação não encontrado.")

    if not usuario["ativo"]:
        raise PermissaoNegadaError("Usuário inativo não pode executar operações.")

    if exigir_admin and usuario["perfil"] != PerfilUsuario.ADMIN:
        raise PermissaoNegadaError("Operação permitida somente para perfil ADMIN.")

    return dict(usuario)


def revalidar_usuario_sessao(
    usuario_id: UUID | str,
    conn: psycopg.Connection | None = None,
) -> dict:
    """Revalida na transação se o usuário autenticado continua ativo e obtém o perfil atual."""
    with unit_of_work(conn) as uow_conn:
        return validar_ator_transacao(uow_conn, usuario_id, exigir_admin=False)


def validar_retroatividade(ocorrido_em: datetime, perfil: str) -> None:
    """Valida se ocorrido_em não está no futuro e respeita o limite de retroatividade do perfil.

    - ADMIN: sem limite de retroatividade no passado; proibido no futuro.
    - OPERADOR: retroatividade máxima de 7 dias corridos em America/Recife (compatível com
      datas selecionadas na UI via `combinar_data_ui`, que fixa datas passadas às 12:00:00).
    """
    if ocorrido_em.tzinfo is None or ocorrido_em.utcoffset() is None:
        raise RetroatividadeInvalidaError("A data/hora da ocorrência deve possuir fuso horário.")

    referencia = agora()
    ocorrido_recife = ocorrido_em.astimezone(TZ_RECIFE)

    if ocorrido_recife > referencia:
        raise RetroatividadeInvalidaError("A data/hora da ocorrência não pode ser futura.")

    try:
        perfil_enum = PerfilUsuario(perfil)
    except ValueError as exc:
        raise PermissaoNegadaError(f"Perfil de usuário desconhecido: {perfil}") from exc

    if perfil_enum == PerfilUsuario.ADMIN:
        return

    dias_retroativos = (referencia.date() - ocorrido_recife.date()).days
    if dias_retroativos > MAX_DIAS_RETROATIVIDADE_OPERADOR:
        raise RetroatividadeInvalidaError(
            f"Perfil OPERADOR pode retroagir no máximo {MAX_DIAS_RETROATIVIDADE_OPERADOR} dias."
        )
