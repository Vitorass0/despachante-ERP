from __future__ import annotations

from datetime import UTC, date, datetime, timedelta
from zoneinfo import ZoneInfo

import pytest

from src.core.auth import validar_retroatividade
from src.core.clock import (
    TZ_RECIFE,
    agora,
    combinar_data_ui,
    dia_recife,
    reset_clock_provider,
    set_clock_provider,
    usar_relogio,
)
from src.core.exceptions import PermissaoNegadaError, RetroatividadeInvalidaError
from src.domain.enums import PerfilUsuario


@pytest.fixture(autouse=True)
def _restaurar_relogio():
    yield
    reset_clock_provider()


class TestClock:
    def test_tz_recife_eh_america_recife(self):
        assert TZ_RECIFE == ZoneInfo("America/Recife")

    def test_agora_22h30_recife_mantem_mesmo_dia_local(self):
        # 22:30 em Recife (-03:00) corresponde a 01:30 do dia seguinte em UTC.
        instante_utc = datetime(2026, 11, 29, 1, 30, 0, tzinfo=UTC)
        set_clock_provider(lambda: instante_utc)

        atual = agora()

        assert atual.tzinfo == TZ_RECIFE
        assert atual.hour == 22
        assert atual.minute == 30
        assert atual.date() == date(2026, 11, 28)

    def test_agora_rejeita_datetime_naive_do_provider(self):
        set_clock_provider(lambda: datetime(2026, 11, 28, 10, 0, 0))

        with pytest.raises(ValueError):
            agora()

    def test_combinar_data_ui_para_hoje_usa_hora_atual(self):
        instante = datetime(2026, 11, 28, 22, 30, 45, tzinfo=TZ_RECIFE)
        set_clock_provider(lambda: instante)

        resultado = combinar_data_ui(date(2026, 11, 28))

        assert resultado == instante
        assert resultado.tzinfo == TZ_RECIFE

    def test_combinar_data_ui_para_outra_data_usa_meio_dia_recife(self):
        instante = datetime(2026, 11, 28, 22, 30, 45, tzinfo=TZ_RECIFE)
        set_clock_provider(lambda: instante)

        resultado = combinar_data_ui(date(2026, 11, 20))

        assert resultado == datetime(2026, 11, 20, 12, 0, 0, tzinfo=TZ_RECIFE)

    def test_dia_recife_e_combinar_com_datetime_aware(self):
        instante_utc = datetime(2026, 11, 29, 1, 30, 0, tzinfo=UTC)
        set_clock_provider(lambda: datetime(2026, 11, 28, 22, 30, 0, tzinfo=TZ_RECIFE))

        assert dia_recife(instante_utc) == date(2026, 11, 28)
        assert combinar_data_ui(instante_utc) == datetime(2026, 11, 28, 22, 30, 0, tzinfo=TZ_RECIFE)

    def test_combinar_data_ui_titulo_criado_ontem_16h_baixa_ontem_usa_minimo(self):
        """Regressão: título criado ontem às 16:00 não pode receber baixa de ontem às 12:00."""
        agora_ref = datetime(2026, 11, 28, 9, 0, 0, tzinfo=TZ_RECIFE)
        criado_em = datetime(2026, 11, 27, 16, 0, 0, tzinfo=TZ_RECIFE)
        set_clock_provider(lambda: agora_ref)

        resultado = combinar_data_ui(date(2026, 11, 27), minimo=criado_em)

        assert resultado == criado_em
        assert resultado.tzinfo == TZ_RECIFE
        assert resultado >= criado_em
        assert dia_recife(resultado) == date(2026, 11, 27)

    def test_combinar_data_ui_minimo_no_mesmo_dia_mas_antes_do_meio_dia_mantem_12h(self):
        agora_ref = datetime(2026, 11, 28, 9, 0, 0, tzinfo=TZ_RECIFE)
        criado_em = datetime(2026, 11, 27, 8, 15, 0, tzinfo=TZ_RECIFE)
        set_clock_provider(lambda: agora_ref)

        resultado = combinar_data_ui(date(2026, 11, 27), minimo=criado_em)

        assert resultado == datetime(2026, 11, 27, 12, 0, 0, tzinfo=TZ_RECIFE)

    def test_combinar_data_ui_minimo_exatamente_ao_meio_dia_mantem_12h(self):
        agora_ref = datetime(2026, 11, 28, 9, 0, 0, tzinfo=TZ_RECIFE)
        criado_em = datetime(2026, 11, 27, 12, 0, 0, tzinfo=TZ_RECIFE)
        set_clock_provider(lambda: agora_ref)

        resultado = combinar_data_ui(date(2026, 11, 27), minimo=criado_em)

        assert resultado == datetime(2026, 11, 27, 12, 0, 0, tzinfo=TZ_RECIFE)

    def test_combinar_data_ui_minimo_em_outro_dia_mantem_12h(self):
        agora_ref = datetime(2026, 11, 28, 9, 0, 0, tzinfo=TZ_RECIFE)
        criado_em = datetime(2026, 11, 25, 17, 0, 0, tzinfo=TZ_RECIFE)
        set_clock_provider(lambda: agora_ref)

        resultado = combinar_data_ui(date(2026, 11, 27), minimo=criado_em)

        assert resultado == datetime(2026, 11, 27, 12, 0, 0, tzinfo=TZ_RECIFE)

    def test_combinar_data_ui_sem_minimo_mantem_comportamento_anterior(self):
        agora_ref = datetime(2026, 11, 28, 9, 0, 0, tzinfo=TZ_RECIFE)
        set_clock_provider(lambda: agora_ref)

        assert combinar_data_ui(date(2026, 11, 27)) == datetime(
            2026, 11, 27, 12, 0, 0, tzinfo=TZ_RECIFE
        )
        assert combinar_data_ui(date(2026, 11, 27), minimo=None) == datetime(
            2026, 11, 27, 12, 0, 0, tzinfo=TZ_RECIFE
        )

    def test_combinar_data_ui_data_de_hoje_ignora_minimo(self):
        agora_ref = datetime(2026, 11, 28, 9, 0, 0, tzinfo=TZ_RECIFE)
        criado_em = datetime(2026, 11, 28, 8, 0, 0, tzinfo=TZ_RECIFE)
        set_clock_provider(lambda: agora_ref)

        assert combinar_data_ui(date(2026, 11, 28), minimo=criado_em) == agora_ref

    def test_combinar_data_ui_minimo_em_utc_e_convertido_para_dia_de_recife(self):
        agora_ref = datetime(2026, 11, 28, 9, 0, 0, tzinfo=TZ_RECIFE)
        # 16:00 em Recife (UTC-3) == 19:00 UTC do mesmo dia.
        criado_em_utc = datetime(2026, 11, 27, 19, 0, 0, tzinfo=UTC)
        set_clock_provider(lambda: agora_ref)

        resultado = combinar_data_ui(date(2026, 11, 27), minimo=criado_em_utc)

        assert resultado == criado_em_utc
        assert resultado.tzinfo == TZ_RECIFE

    def test_combinar_data_ui_minimo_no_fim_do_dia_anterior_nao_excede_agora(self):
        """Mínimo às 23:00 de ontem: resultado é o próprio mínimo e nunca fica no futuro."""
        agora_ref = datetime(2026, 11, 28, 0, 30, 0, tzinfo=TZ_RECIFE)
        criado_em = datetime(2026, 11, 27, 23, 0, 0, tzinfo=TZ_RECIFE)
        set_clock_provider(lambda: agora_ref)

        resultado = combinar_data_ui(date(2026, 11, 27), minimo=criado_em)

        assert resultado == criado_em
        assert resultado <= agora_ref

    def test_combinar_data_ui_minimo_naive_lanca_erro(self):
        agora_ref = datetime(2026, 11, 28, 9, 0, 0, tzinfo=TZ_RECIFE)
        set_clock_provider(lambda: agora_ref)

        with pytest.raises(ValueError):
            combinar_data_ui(date(2026, 11, 27), minimo=datetime(2026, 11, 27, 16, 0, 0))

    def test_usar_relogio_restaura_provider_anterior(self):
        base = datetime(2026, 11, 28, 10, 0, 0, tzinfo=TZ_RECIFE)
        interno = datetime(2026, 11, 29, 12, 0, 0, tzinfo=TZ_RECIFE)
        set_clock_provider(lambda: base)

        with usar_relogio(lambda: interno):
            assert agora() == interno

        assert agora() == base


class TestValidarRetroatividade:
    def test_operador_8_dias_atras_lanca_erro_e_5_dias_passa(self):
        referencia = datetime(2026, 11, 28, 15, 0, 0, tzinfo=TZ_RECIFE)
        set_clock_provider(lambda: referencia)

        validar_retroatividade(referencia - timedelta(days=5), PerfilUsuario.OPERADOR)

        with pytest.raises(RetroatividadeInvalidaError):
            validar_retroatividade(referencia - timedelta(days=8), PerfilUsuario.OPERADOR)

    def test_operador_limite_exato_7_dias_na_ui_passa(self):
        referencia = datetime(2026, 11, 28, 18, 0, 0, tzinfo=TZ_RECIFE)
        set_clock_provider(lambda: referencia)

        data_7_dias_atras = combinar_data_ui(date(2026, 11, 21))
        validar_retroatividade(data_7_dias_atras, PerfilUsuario.OPERADOR)

    def test_admin_60_dias_atras_passa_e_futuro_lanca_erro(self):
        referencia = datetime(2026, 11, 28, 15, 0, 0, tzinfo=TZ_RECIFE)
        set_clock_provider(lambda: referencia)

        validar_retroatividade(referencia - timedelta(days=60), PerfilUsuario.ADMIN)

        with pytest.raises(RetroatividadeInvalidaError):
            validar_retroatividade(referencia + timedelta(seconds=1), PerfilUsuario.ADMIN)

    def test_operador_no_futuro_lanca_erro(self):
        referencia = datetime(2026, 11, 28, 15, 0, 0, tzinfo=TZ_RECIFE)
        set_clock_provider(lambda: referencia)

        with pytest.raises(RetroatividadeInvalidaError):
            validar_retroatividade(referencia + timedelta(minutes=1), PerfilUsuario.OPERADOR)

    def test_ocorrido_em_naive_lanca_erro(self):
        referencia = datetime(2026, 11, 28, 15, 0, 0, tzinfo=TZ_RECIFE)
        set_clock_provider(lambda: referencia)

        with pytest.raises(RetroatividadeInvalidaError):
            validar_retroatividade(datetime(2026, 11, 28, 14, 0, 0), PerfilUsuario.ADMIN)

    def test_perfil_desconhecido_lanca_permissao_negada(self):
        referencia = datetime(2026, 11, 28, 15, 0, 0, tzinfo=TZ_RECIFE)
        set_clock_provider(lambda: referencia)

        with pytest.raises(PermissaoNegadaError):
            validar_retroatividade(referencia, "SUPERVISOR")

    def test_ocorrido_em_utc_equivalente_passa_e_futuro_utc_falha(self):
        referencia = datetime(2026, 11, 28, 22, 30, 0, tzinfo=TZ_RECIFE)
        set_clock_provider(lambda: referencia)

        mesmo_instante_utc = datetime(2026, 11, 29, 1, 30, 0, tzinfo=UTC)
        validar_retroatividade(mesmo_instante_utc, PerfilUsuario.OPERADOR)

        futuro_utc = datetime(2026, 11, 29, 1, 31, 0, tzinfo=UTC)
        with pytest.raises(RetroatividadeInvalidaError):
            validar_retroatividade(futuro_utc, PerfilUsuario.ADMIN)
