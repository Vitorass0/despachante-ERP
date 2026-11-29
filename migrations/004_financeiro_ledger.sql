-- 004_financeiro_ledger.sql
-- titulos_financeiros = obrigação (a pagar/receber). baixas_financeiras = caixa realizado (append-only).

CREATE TABLE titulos_financeiros (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    tipo VARCHAR(10) NOT NULL CHECK (tipo IN ('RECEITA', 'DESPESA')),
    natureza VARCHAR(30) NOT NULL CHECK (natureza IN (
        'HONORARIO_SERVICO', 'REPASSE_DUA_ENTRADA', 'REPASSE_DUA_SAIDA',
        'COMPRA_INSUMO', 'DESPESA_FIXA_OPERACIONAL', 'ESTORNO_REEMBOLSO')),
    descricao TEXT NOT NULL,
    valor_original NUMERIC(12,2) NOT NULL CHECK (valor_original > 0),
    data_vencimento DATE NOT NULL,
    origem_tipo VARCHAR(20) NOT NULL CHECK (origem_tipo IN ('VENDA', 'COMPRA', 'ORDEM_SERVICO', 'MANUAL')),
    origem_id UUID,
    usuario_id UUID NOT NULL REFERENCES usuarios(id),
    ocorrido_em TIMESTAMPTZ NOT NULL,
    cancelado_em TIMESTAMPTZ,
    cancelado_por UUID REFERENCES usuarios(id),
    motivo_cancelamento TEXT,
    registrado_em TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    CONSTRAINT chk_tipo_natureza CHECK (
        (tipo = 'RECEITA' AND natureza IN ('HONORARIO_SERVICO', 'REPASSE_DUA_ENTRADA'))
        OR (tipo = 'DESPESA' AND natureza IN
            ('REPASSE_DUA_SAIDA', 'COMPRA_INSUMO', 'DESPESA_FIXA_OPERACIONAL', 'ESTORNO_REEMBOLSO'))
    ),
    CONSTRAINT chk_titulo_origem CHECK ((origem_tipo = 'MANUAL') = (origem_id IS NULL)),
    CONSTRAINT chk_titulo_cancelamento CHECK (
        (cancelado_em IS NULL AND cancelado_por IS NULL)
        OR (cancelado_em IS NOT NULL AND cancelado_por IS NOT NULL AND cancelado_em >= ocorrido_em)
    )
);

-- Idempotência: impede título ativo duplicado (duplo clique/rerun)
CREATE UNIQUE INDEX uq_titulo_origem_ativo
    ON titulos_financeiros (origem_tipo, origem_id, natureza)
    WHERE origem_id IS NOT NULL AND cancelado_em IS NULL;
CREATE INDEX idx_titulos_vencimento ON titulos_financeiros (data_vencimento);
CREATE INDEX idx_titulos_ocorrido ON titulos_financeiros (ocorrido_em);

CREATE TABLE baixas_financeiras (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    seq BIGINT GENERATED ALWAYS AS IDENTITY,
    titulo_id UUID NOT NULL REFERENCES titulos_financeiros(id),
    valor_pago NUMERIC(12,2) NOT NULL CHECK (valor_pago > 0),
    forma_pagamento VARCHAR(30) NOT NULL CHECK (forma_pagamento IN
        ('PIX', 'DINHEIRO', 'CARTAO_CREDITO', 'CARTAO_DEBITO', 'BOLETO', 'TRANSFERENCIA')),
    observacao TEXT,
    usuario_id UUID NOT NULL REFERENCES usuarios(id),
    ocorrido_em TIMESTAMPTZ NOT NULL,
    registrado_em TIMESTAMPTZ NOT NULL DEFAULT NOW()
);
CREATE INDEX idx_baixas_titulo ON baixas_financeiras (titulo_id, ocorrido_em ASC, seq ASC);

-- Defesa em profundidade: bloqueia baixa em título cancelado, anterior ao título ou acima do saldo
CREATE FUNCTION fn_valida_baixa() RETURNS TRIGGER AS $$
DECLARE
    v_valor NUMERIC(12,2);
    v_cancelado TIMESTAMPTZ;
    v_ocorrido TIMESTAMPTZ;
    v_pago NUMERIC(12,2);
BEGIN
    SELECT valor_original, cancelado_em, ocorrido_em
      INTO v_valor, v_cancelado, v_ocorrido
      FROM titulos_financeiros WHERE id = NEW.titulo_id FOR UPDATE;
    IF v_cancelado IS NOT NULL THEN
        RAISE EXCEPTION 'Título % está cancelado: baixa não permitida', NEW.titulo_id;
    END IF;
    IF NEW.ocorrido_em < v_ocorrido THEN
        RAISE EXCEPTION 'Baixa não pode ser anterior ao título %', NEW.titulo_id;
    END IF;
    SELECT COALESCE(SUM(valor_pago), 0) INTO v_pago FROM baixas_financeiras WHERE titulo_id = NEW.titulo_id;
    IF v_pago + NEW.valor_pago > v_valor THEN
        RAISE EXCEPTION 'Baixa de % excede o saldo do título % (valor %, já pago %)',
            NEW.valor_pago, NEW.titulo_id, v_valor, v_pago;
    END IF;
    RETURN NEW;
END;
$$ LANGUAGE plpgsql;

CREATE TRIGGER trg_valida_baixa
    BEFORE INSERT ON baixas_financeiras
    FOR EACH ROW EXECUTE FUNCTION fn_valida_baixa();

-- Situação derivada: ABERTO/PAGO/CANCELADO + saldo_aberto + em_atraso (independentes)
CREATE VIEW vw_titulos_status WITH (security_invoker = true) AS
SELECT
    t.*,
    COALESCE(SUM(b.valor_pago), 0) AS total_pago,
    CASE WHEN t.cancelado_em IS NOT NULL THEN 0
         ELSE GREATEST(t.valor_original - COALESCE(SUM(b.valor_pago), 0), 0) END AS saldo_aberto,
    CASE WHEN t.cancelado_em IS NOT NULL THEN 'CANCELADO'
         WHEN COALESCE(SUM(b.valor_pago), 0) >= t.valor_original THEN 'PAGO'
         ELSE 'ABERTO' END AS situacao,
    (t.cancelado_em IS NULL
     AND COALESCE(SUM(b.valor_pago), 0) < t.valor_original
     AND t.data_vencimento < (NOW() AT TIME ZONE 'America/Recife')::date) AS em_atraso
FROM titulos_financeiros t
LEFT JOIN baixas_financeiras b ON b.titulo_id = t.id
GROUP BY t.id;
