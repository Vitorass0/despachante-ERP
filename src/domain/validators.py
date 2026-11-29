from __future__ import annotations

import re
from collections.abc import Sequence
from decimal import ROUND_HALF_UP, Decimal, InvalidOperation
from enum import StrEnum
from typing import Any, TypeVar
from uuid import UUID

from src.core.exceptions import RegraNegocioError
from src.domain.enums import TipoPessoa

_EnumT = TypeVar("_EnumT", bound=StrEnum)

_REGEX_DIGITOS_ASCII = re.compile(r"^[0-9]+$")
_REGEX_PLACA = re.compile(r"^[A-Z]{3}[0-9][A-Z0-9][0-9]{2}$")
_REGEX_CHASSI = re.compile(r"^[A-Z0-9]{5,25}$")
_REGEX_RENAVAM = re.compile(r"^[0-9]{9,11}$")
_REGEX_EMAIL = re.compile(r"^[^@\s]+@(?:[^@\s.]+\.)+[^@\s.]+$")
_MAX_INT4 = 2_147_483_647
_MAX_NUMERIC_12_2 = Decimal("9999999999.99")

_PESOS_CPF_1 = tuple(range(10, 1, -1))
_PESOS_CPF_2 = tuple(range(11, 1, -1))
_PESOS_CNPJ_1 = (5, 4, 3, 2, 9, 8, 7, 6, 5, 4, 3, 2)
_PESOS_CNPJ_2 = (6, 5, 4, 3, 2, 9, 8, 7, 6, 5, 4, 3, 2)


def _extrair_digitos_documento(valor: str | None, rotulo: str) -> str:
    if not isinstance(valor, str) or not valor.strip():
        raise RegraNegocioError(f"{rotulo} é obrigatório.")
    limpo = re.sub(r"[\s.\-/]", "", valor.strip())
    if not _REGEX_DIGITOS_ASCII.fullmatch(limpo):
        raise RegraNegocioError(f"{rotulo} deve conter apenas dígitos numéricos.")
    return limpo


def _calcular_dv_mod11(prefixo: str, pesos: Sequence[int]) -> int:
    soma = sum(int(digito) * peso for digito, peso in zip(prefixo, pesos, strict=True))
    resto = soma % 11
    return 0 if resto < 2 else 11 - resto


def _validar_documento_mod11(
    digitos: str,
    tamanho_esperado: int,
    pesos_dv1: Sequence[int],
    pesos_dv2: Sequence[int],
    rotulo: str,
) -> str:
    if len(digitos) != tamanho_esperado:
        raise RegraNegocioError(f"{rotulo} deve conter exatamente {tamanho_esperado} dígitos.")
    if len(set(digitos)) == 1:
        raise RegraNegocioError(f"{rotulo} inválido.")

    base = tamanho_esperado - 2
    dv1 = _calcular_dv_mod11(digitos[:base], pesos_dv1)
    dv2 = _calcular_dv_mod11(digitos[: base + 1], pesos_dv2)
    if int(digitos[base]) != dv1 or int(digitos[base + 1]) != dv2:
        raise RegraNegocioError(f"{rotulo} inválido: dígitos verificadores não conferem.")
    return digitos


def normalizar_e_validar_cpf_cnpj(tipo_pessoa: str | TipoPessoa, valor: str | None) -> str:
    """Normaliza CPF/CNPJ para dígitos e valida tamanho, repetição e dígitos verificadores."""
    if not isinstance(tipo_pessoa, str):
        raise RegraNegocioError("Tipo de pessoa inválido. Informe PF ou PJ.")
    try:
        tipo_enum = TipoPessoa(tipo_pessoa.strip().upper())
    except ValueError as exc:
        raise RegraNegocioError("Tipo de pessoa inválido. Informe PF ou PJ.") from exc

    rotulo = "CPF" if tipo_enum == TipoPessoa.PF else "CNPJ"
    digitos = _extrair_digitos_documento(valor, rotulo)

    if tipo_enum == TipoPessoa.PF:
        return _validar_documento_mod11(digitos, 11, _PESOS_CPF_1, _PESOS_CPF_2, "CPF")
    return _validar_documento_mod11(digitos, 14, _PESOS_CNPJ_1, _PESOS_CNPJ_2, "CNPJ")


def normalizar_e_validar_cpf_cnpj_opcional(valor: str | None) -> str | None:
    """Valida CPF (11 dígitos) ou CNPJ (14 dígitos) opcional, retornando None se vazio."""
    if valor is None:
        return None
    if not isinstance(valor, str):
        raise RegraNegocioError("CPF/CNPJ deve ser informado como texto.")
    if not valor.strip():
        return None

    digitos = _extrair_digitos_documento(valor, "CPF/CNPJ")
    if len(digitos) == 11:
        return _validar_documento_mod11(digitos, 11, _PESOS_CPF_1, _PESOS_CPF_2, "CPF")
    if len(digitos) == 14:
        return _validar_documento_mod11(digitos, 14, _PESOS_CNPJ_1, _PESOS_CNPJ_2, "CNPJ")
    raise RegraNegocioError("CPF/CNPJ deve conter 11 dígitos (CPF) ou 14 dígitos (CNPJ).")


def normalizar_e_validar_placa(placa: str | None) -> str | None:
    """Normaliza placa (antiga ou Mercosul) em maiúsculas sem hífen/espaço; aceita vazio/None."""
    if placa is None:
        return None
    if not isinstance(placa, str):
        raise RegraNegocioError("Placa deve ser informada como texto.")
    if not placa.strip():
        return None

    sem_separadores = re.sub(r"[\s\-]", "", placa.strip())
    if not sem_separadores.isascii():
        raise RegraNegocioError(
            "Placa inválida. Utilize apenas letras (A-Z) e números (0-9)."
        )
    normalizada = sem_separadores.upper()
    if not _REGEX_PLACA.fullmatch(normalizada):
        raise RegraNegocioError(
            "Placa inválida. Utilize o padrão antigo (ABC-1234) ou Mercosul (ABC1D23)."
        )
    return normalizada


def normalizar_e_validar_chassi(chassi: str | None) -> str:
    """Normaliza chassi em maiúsculas sem hífen/espaço e valida o formato alfanumérico (5-25)."""
    if not isinstance(chassi, str) or not chassi.strip():
        raise RegraNegocioError("Chassi do veículo é obrigatório.")

    sem_separadores = re.sub(r"[\s\-]", "", chassi.strip())
    if not sem_separadores.isascii():
        raise RegraNegocioError(
            "Chassi inválido. Deve conter apenas caracteres ASCII alfanuméricos (A-Z e 0-9)."
        )
    normalizado = sem_separadores.upper()
    if not _REGEX_CHASSI.fullmatch(normalizado):
        raise RegraNegocioError(
            "Chassi inválido. Deve conter entre 5 e 25 caracteres alfanuméricos (A-Z e 0-9)."
        )
    return normalizado


def normalizar_e_validar_renavam(renavam: str | None) -> str | None:
    """Normaliza Renavam opcional para dígitos e valida comprimento de 9 a 11 dígitos."""
    if renavam is None:
        return None
    if not isinstance(renavam, str):
        raise RegraNegocioError("Renavam deve ser informado como texto.")
    if not renavam.strip():
        return None

    limpo = re.sub(r"[\s.\-/]", "", renavam.strip())
    if not _REGEX_RENAVAM.fullmatch(limpo):
        raise RegraNegocioError("Renavam inválido. Deve conter entre 9 e 11 dígitos numéricos.")
    return limpo


def normalizar_email(email: str | None) -> str | None:
    """Normaliza e-mail opcional em minúsculas; retorna None se vazio."""
    if email is None:
        return None
    if not isinstance(email, str):
        raise RegraNegocioError("E-mail deve ser informado como texto.")
    limpo = email.strip().lower()
    if not limpo:
        return None
    if not _REGEX_EMAIL.fullmatch(limpo):
        raise RegraNegocioError("E-mail inválido.")
    return limpo


def normalizar_texto_obrigatorio(
    valor: str | None,
    *,
    nome_campo: str,
    max_len: int | None = None,
) -> str:
    """Remove espaços nas extremidades e exige texto não vazio dentro do tamanho máximo."""
    if not isinstance(valor, str) or not valor.strip():
        raise RegraNegocioError(f"{nome_campo} é obrigatório.")
    limpo = valor.strip()
    if max_len is not None and len(limpo) > max_len:
        raise RegraNegocioError(f"{nome_campo} deve ter no máximo {max_len} caracteres.")
    return limpo


def normalizar_texto_opcional(
    valor: str | None,
    *,
    nome_campo: str,
    max_len: int | None = None,
) -> str | None:
    """Remove espaços nas extremidades de texto opcional; retorna None se vazio."""
    if valor is None:
        return None
    if not isinstance(valor, str):
        raise RegraNegocioError(f"{nome_campo} deve ser informado como texto.")
    limpo = valor.strip()
    if not limpo:
        return None
    if max_len is not None and len(limpo) > max_len:
        raise RegraNegocioError(f"{nome_campo} deve ter no máximo {max_len} caracteres.")
    return limpo


def normalizar_ano_modelo(ano: int | None) -> int | None:
    """Valida ano_modelo opcional dentro do intervalo permitido no banco (1950..2100)."""
    if ano is None:
        return None
    if isinstance(ano, bool) or not isinstance(ano, int):
        raise RegraNegocioError("Ano/modelo deve ser um número inteiro válido.")
    if ano < 1950 or ano > 2100:
        raise RegraNegocioError("Ano/modelo deve estar entre 1950 e 2100.")
    return ano


def normalizar_decimal(
    valor: Decimal | int | float | str,
    *,
    nome_campo: str,
    casas: int = 2,
    permitir_zero: bool = True,
    max_valor: Decimal | None = _MAX_NUMERIC_12_2,
) -> Decimal:
    """Converte e valida número decimal finito conforme precisão e limite suportado."""
    if isinstance(valor, bool) or valor is None:
        raise RegraNegocioError(f"{nome_campo} deve ser um valor numérico válido.")

    quant = Decimal(10) ** -casas
    try:
        bruto = valor.strip() if isinstance(valor, str) else str(valor)
        numero = valor if isinstance(valor, Decimal) else Decimal(bruto)
        if not numero.is_finite():
            raise RegraNegocioError(f"{nome_campo} deve ser um número finito.")
        if numero < 0:
            raise RegraNegocioError(f"{nome_campo} não pode ser negativo.")
        arredondado = numero.quantize(quant, rounding=ROUND_HALF_UP)
        if arredondado == 0:
            arredondado = Decimal("0").quantize(quant)
    except (InvalidOperation, ValueError) as exc:
        raise RegraNegocioError(f"{nome_campo} deve ser um valor numérico válido.") from exc

    if not permitir_zero and arredondado <= Decimal("0"):
        raise RegraNegocioError(f"{nome_campo} deve ser maior que zero.")
    if max_valor is not None and arredondado > max_valor:
        raise RegraNegocioError(f"{nome_campo} excede o limite máximo permitido ({max_valor}).")
    return arredondado


def normalizar_inteiro_positivo(valor: int, *, nome_campo: str) -> int:
    """Valida inteiro estritamente positivo (> 0) compatível com INT4, rejeitando booleanos."""
    if isinstance(valor, bool) or not isinstance(valor, int):
        raise RegraNegocioError(f"{nome_campo} deve ser um número inteiro válido.")
    if valor <= 0:
        raise RegraNegocioError(f"{nome_campo} deve ser maior que zero.")
    if valor > _MAX_INT4:
        raise RegraNegocioError(f"{nome_campo} excede o limite máximo permitido.")
    return valor


def normalizar_uuid(valor: UUID | str, *, rotulo: str) -> UUID:
    """Converte string ou UUID em UUID válido, lançando RegraNegocioError amigável."""
    if isinstance(valor, UUID):
        return valor
    if not isinstance(valor, str):
        raise RegraNegocioError(f"Identificador de {rotulo} inválido.")
    try:
        return UUID(valor.strip())
    except ValueError as exc:
        raise RegraNegocioError(f"Identificador de {rotulo} inválido.") from exc


def normalizar_enum(valor: Any, enum_cls: type[_EnumT], *, rotulo: str) -> _EnumT:
    """Normaliza instância ou texto (case/whitespace-insensitive) para StrEnum esperado."""
    if isinstance(valor, enum_cls):
        return valor
    if not isinstance(valor, str):
        raise RegraNegocioError(f"{rotulo} inválido.")
    try:
        return enum_cls(valor.strip().upper())
    except ValueError as exc:
        raise RegraNegocioError(f"{rotulo} inválido.") from exc


def normalizar_enum_opcional(
    valor: Any,
    enum_cls: type[_EnumT],
    *,
    rotulo: str,
) -> str | None:
    """Normaliza enum opcional, retornando o valor textual canônico ou None."""
    if valor is None:
        return None
    return normalizar_enum(valor, enum_cls, rotulo=rotulo).value
