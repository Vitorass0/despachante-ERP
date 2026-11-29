from __future__ import annotations

from decimal import Decimal
from uuid import UUID, uuid4

import pytest

from src.core.exceptions import RegraNegocioError
from src.domain.enums import TipoPessoa, TipoTitulo
from src.domain.validators import (
    normalizar_ano_modelo,
    normalizar_decimal,
    normalizar_e_validar_chassi,
    normalizar_e_validar_cpf_cnpj,
    normalizar_e_validar_cpf_cnpj_opcional,
    normalizar_e_validar_placa,
    normalizar_e_validar_renavam,
    normalizar_email,
    normalizar_enum,
    normalizar_enum_opcional,
    normalizar_inteiro_positivo,
    normalizar_texto_obrigatorio,
    normalizar_texto_opcional,
    normalizar_uuid,
)


class TestCpfCnpjValidator:
    @pytest.mark.parametrize(
        ("entrada", "esperado"),
        [
            ("529.982.247-25", "52998224725"),
            ("52998224725", "52998224725"),
            (" 111.444.777-35 ", "11144477735"),
            ("987.654.321-00", "98765432100"),
            ("012.345.678-90", "01234567890"),
        ],
    )
    def test_cpf_valido_retorna_11_digitos_normalizados(self, entrada: str, esperado: str):
        assert normalizar_e_validar_cpf_cnpj("PF", entrada) == esperado
        assert normalizar_e_validar_cpf_cnpj(TipoPessoa.PF, entrada) == esperado

    @pytest.mark.parametrize(
        "cpf_invalido",
        [
            "11111111111",
            "000.000.000-00",
            "999.999.999-99",
            "529.982.247-26",
            "529.982.247-15",
            "5299822472",
            "529982247250",
            "11.222.333/0001-81",
            "529.982.247-2a",
            "5299822472²",
            "",
            "   ",
            None,
        ],
    )
    def test_cpf_invalido_lanca_regra_negocio_error(self, cpf_invalido: str | None):
        with pytest.raises(RegraNegocioError):
            normalizar_e_validar_cpf_cnpj("PF", cpf_invalido)

    @pytest.mark.parametrize(
        ("entrada", "esperado"),
        [
            ("11.222.333/0001-81", "11222333000181"),
            ("11222333000181", "11222333000181"),
            (" 11.444.777/0001-61 ", "11444777000161"),
            ("00.000.000/0001-91", "00000000000191"),
        ],
    )
    def test_cnpj_valido_retorna_14_digitos_normalizados(self, entrada: str, esperado: str):
        assert normalizar_e_validar_cpf_cnpj("PJ", entrada) == esperado
        assert normalizar_e_validar_cpf_cnpj(TipoPessoa.PJ, entrada) == esperado

    @pytest.mark.parametrize(
        "cnpj_invalido",
        [
            "00000000000000",
            "11.111.111/1111-11",
            "11.222.333/0001-82",
            "11.222.333/0001-91",
            "529.982.247-25",
            "1122233300018",
            "11.222.333/0001-8a",
            "",
            None,
        ],
    )
    def test_cnpj_invalido_lanca_regra_negocio_error(self, cnpj_invalido: str | None):
        with pytest.raises(RegraNegocioError):
            normalizar_e_validar_cpf_cnpj("PJ", cnpj_invalido)

    def test_tipo_pessoa_invalido_lanca_regra_negocio_error(self):
        with pytest.raises(RegraNegocioError):
            normalizar_e_validar_cpf_cnpj("MEI", "52998224725")

    def test_cpf_cnpj_opcional_aceita_nulo_e_valida_cpf_ou_cnpj(self):
        assert normalizar_e_validar_cpf_cnpj_opcional(None) is None
        assert normalizar_e_validar_cpf_cnpj_opcional("") is None
        assert normalizar_e_validar_cpf_cnpj_opcional("   ") is None
        assert normalizar_e_validar_cpf_cnpj_opcional("529.982.247-25") == "52998224725"
        assert normalizar_e_validar_cpf_cnpj_opcional("11.222.333/0001-81") == "11222333000181"

        with pytest.raises(RegraNegocioError):
            normalizar_e_validar_cpf_cnpj_opcional("123456789012")
        with pytest.raises(RegraNegocioError):
            normalizar_e_validar_cpf_cnpj_opcional("11111111111")


class TestPlacaChassiRenavamEmailValidators:
    @pytest.mark.parametrize(
        ("entrada", "esperado"),
        [
            ("abc-1234", "ABC1234"),
            (" ABC 1234 ", "ABC1234"),
            ("abc1d23", "ABC1D23"),
            ("abc-1d23", "ABC1D23"),
            ("KLP9Z00", "KLP9Z00"),
            (None, None),
            ("", None),
            ("   ", None),
        ],
    )
    def test_placa_normalizada_ou_nula(self, entrada: str | None, esperado: str | None):
        assert normalizar_e_validar_placa(entrada) == esperado

    @pytest.mark.parametrize(
        "placa_invalida",
        [
            "1234567",
            "AB12345",
            "ABCD123",
            "ABC1D2E",
            "ABC12D3",
            "---",
            "ABC-12345",
            "ABß1234",
        ],
    )
    def test_placa_invalida_lanca_regra_negocio_error(self, placa_invalida: str):
        with pytest.raises(RegraNegocioError):
            normalizar_e_validar_placa(placa_invalida)

    @pytest.mark.parametrize(
        ("entrada", "esperado"),
        [
            ("9bw-zzz377 vt004251", "9BWZZZ377VT004251"),
            (" ab123 ", "AB123"),
            ("A" * 25, "A" * 25),
        ],
    )
    def test_chassi_valido_normalizado(self, entrada: str, esperado: str):
        assert normalizar_e_validar_chassi(entrada) == esperado

    @pytest.mark.parametrize(
        "chassi_invalido",
        [
            None,
            "",
            "   ",
            "AB12",
            "A" * 26,
            "9BW*ZZZ377VT004251",
            "9BWßZZ377VT004251",
        ],
    )
    def test_chassi_invalido_lanca_regra_negocio_error(self, chassi_invalido: str | None):
        with pytest.raises(RegraNegocioError):
            normalizar_e_validar_chassi(chassi_invalido)

    @pytest.mark.parametrize(
        ("entrada", "esperado"),
        [
            (None, None),
            ("", None),
            ("   ", None),
            ("123456789", "123456789"),
            ("012.345.678-90", "01234567890"),
        ],
    )
    def test_renavam_normalizado_ou_nulo(self, entrada: str | None, esperado: str | None):
        assert normalizar_e_validar_renavam(entrada) == esperado

    @pytest.mark.parametrize("renavam_invalido", ["12345678", "123456789012", "123456789a", "---"])
    def test_renavam_invalido_lanca_regra_negocio_error(self, renavam_invalido: str):
        with pytest.raises(RegraNegocioError):
            normalizar_e_validar_renavam(renavam_invalido)

    @pytest.mark.parametrize(
        ("entrada", "esperado"),
        [
            (None, None),
            ("", None),
            ("   ", None),
            ("  Cliente.PE@Detran.GOV.BR  ", "cliente.pe@detran.gov.br"),
        ],
    )
    def test_email_normalizado_ou_nulo(self, entrada: str | None, esperado: str | None):
        assert normalizar_email(entrada) == esperado

    @pytest.mark.parametrize(
        "email_invalido",
        ["sem-arroba", "a b@c.com", "@dominio.com", "a@b", "a@b.", "a@b..com"],
    )
    def test_email_invalido_lanca_regra_negocio_error(self, email_invalido: str):
        with pytest.raises(RegraNegocioError):
            normalizar_email(email_invalido)


class TestHelpersPrimitivos:
    def test_normalizar_decimal_e_inteiro_positivo(self):
        assert normalizar_decimal("150.5", nome_campo="valor") == Decimal("150.50")
        assert normalizar_decimal(0, nome_campo="valor", permitir_zero=True) == Decimal("0.00")
        zero_negativo = normalizar_decimal("-0.00", nome_campo="valor", permitir_zero=True)
        assert zero_negativo == Decimal("0.00")
        assert not zero_negativo.is_signed()
        assert normalizar_inteiro_positivo(5, nome_campo="sla") == 5

        with pytest.raises(RegraNegocioError):
            normalizar_decimal(True, nome_campo="valor")  # type: ignore[arg-type]
        with pytest.raises(RegraNegocioError):
            normalizar_decimal("0", nome_campo="qtd", permitir_zero=False)
        with pytest.raises(RegraNegocioError):
            normalizar_decimal("0.001", nome_campo="qtd", permitir_zero=False)
        with pytest.raises(RegraNegocioError):
            normalizar_decimal("-1.00", nome_campo="valor")
        with pytest.raises(RegraNegocioError):
            normalizar_decimal("-0.001", nome_campo="valor")
        with pytest.raises(RegraNegocioError):
            normalizar_decimal("NaN", nome_campo="valor")
        with pytest.raises(RegraNegocioError):
            normalizar_decimal("1e30", nome_campo="valor")
        with pytest.raises(RegraNegocioError):
            normalizar_decimal("1e1000", nome_campo="valor")
        with pytest.raises(RegraNegocioError):
            normalizar_decimal("10000000000.00", nome_campo="valor")
        with pytest.raises(RegraNegocioError):
            normalizar_inteiro_positivo(0, nome_campo="sla")
        with pytest.raises(RegraNegocioError):
            normalizar_inteiro_positivo(2_147_483_648, nome_campo="sla")
        with pytest.raises(RegraNegocioError):
            normalizar_inteiro_positivo(True, nome_campo="sla")

    def test_normalizar_ano_modelo_e_textos(self):
        assert normalizar_ano_modelo(None) is None
        assert normalizar_ano_modelo(2026) == 2026
        with pytest.raises(RegraNegocioError):
            normalizar_ano_modelo(1949)
        with pytest.raises(RegraNegocioError):
            normalizar_ano_modelo(2101)
        with pytest.raises(RegraNegocioError):
            normalizar_ano_modelo(True)  # type: ignore[arg-type]

        assert normalizar_texto_obrigatorio("  Nome  ", nome_campo="Nome", max_len=20) == "Nome"
        with pytest.raises(RegraNegocioError):
            normalizar_texto_obrigatorio("   ", nome_campo="Nome")
        with pytest.raises(RegraNegocioError):
            normalizar_texto_obrigatorio("abcde", nome_campo="Sigla", max_len=4)

        assert normalizar_texto_opcional("   ", nome_campo="Obs") is None
        assert normalizar_texto_opcional("  Azul ", nome_campo="Cor", max_len=30) == "Azul"

    def test_normalizar_uuid_e_enum(self):
        uid = uuid4()
        assert normalizar_uuid(uid, rotulo="título") == uid
        assert isinstance(normalizar_uuid(str(uid), rotulo="título"), UUID)
        assert normalizar_uuid(str(uid), rotulo="título") == uid

        for invalido in ("nao-e-uuid", "", None, 123):
            with pytest.raises(RegraNegocioError, match="título"):
                normalizar_uuid(invalido, rotulo="título")  # type: ignore[arg-type]

        assert normalizar_enum(TipoTitulo.RECEITA, TipoTitulo, rotulo="Tipo") == TipoTitulo.RECEITA
        assert normalizar_enum(" receita ", TipoTitulo, rotulo="Tipo") == TipoTitulo.RECEITA
        assert normalizar_enum_opcional(None, TipoTitulo, rotulo="Tipo") is None
        assert normalizar_enum_opcional("despesa", TipoTitulo, rotulo="Tipo") == "DESPESA"

        for enum_invalido in ("OUTRO", "", None, 42):
            with pytest.raises(RegraNegocioError, match="Tipo"):
                normalizar_enum(enum_invalido, TipoTitulo, rotulo="Tipo")
