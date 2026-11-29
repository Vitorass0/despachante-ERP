from __future__ import annotations


class ErroDominio(Exception):
    """Exceção base para violações de regra de negócio, permissão e domínio."""


class PermissaoNegadaError(ErroDominio):
    """Lançada quando o usuário não está autorizado, está inativo ou não possui perfil exigido."""


class RetroatividadeInvalidaError(ErroDominio):
    """Lançada quando ocorrido_em viola limite de retroatividade, futuro ou monotonicidade."""


class EstoqueInsuficienteError(ErroDominio):
    """Lançada quando o saldo de insumo não cobre a movimentação solicitada."""


class VagaEsgotadaError(ErroDominio):
    """Lançada quando o turno selecionado na agenda não possui vagas disponíveis."""


class TransicaoInvalidaError(ErroDominio):
    """Lançada quando uma transição de status da Ordem de Serviço viola a máquina de estados."""


class EntidadeNaoEncontradaError(ErroDominio):
    """Lançada quando o registro solicitado não existe no banco de dados."""


class RegraNegocioError(ErroDominio):
    """Lançada para violações gerais de regras de negócio e integridade de entrada."""
