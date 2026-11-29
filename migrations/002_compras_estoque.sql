-- 002_compras_estoque.sql
-- ocorrido_em = quando o fato aconteceu (validado <= agora e monotônico pelos services)
-- registrado_em = auditoria do sistema (sempre NOW())

CREATE TABLE compras (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    fornecedor_id UUID REFERENCES fornecedores(id),
    compra_avulsa BOOLEAN NOT NULL DEFAULT FALSE,
    local_compra_avulsa TEXT,
    numero_documento VARCHAR(50),
    pago_a_vista BOOLEAN NOT NULL DEFAULT FALSE,
    forma_pagamento VARCHAR(30) CHECK (forma_pagamento IS NULL OR forma_pagamento IN
        ('PIX', 'DINHEIRO', 'CARTAO_CREDITO', 'CARTAO_DEBITO', 'BOLETO', 'TRANSFERENCIA')),
    data_vencimento DATE NOT NULL,
    valor_total NUMERIC(12,2) NOT NULL DEFAULT 0 CHECK (valor_total >= 0),
    status VARCHAR(15) NOT NULL DEFAULT 'ABERTA' CHECK (status IN ('ABERTA', 'CONFIRMADA', 'CANCELADA')),
    observacao TEXT,
    usuario_id UUID NOT NULL REFERENCES usuarios(id),
    ocorrido_em TIMESTAMPTZ NOT NULL,
    confirmado_em TIMESTAMPTZ,
    cancelado_em TIMESTAMPTZ,
    cancelado_por UUID REFERENCES usuarios(id),
    registrado_em TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    CONSTRAINT chk_compra_origem CHECK (
        (compra_avulsa = TRUE AND fornecedor_id IS NULL AND NULLIF(TRIM(local_compra_avulsa), '') IS NOT NULL)
        OR (compra_avulsa = FALSE AND fornecedor_id IS NOT NULL AND local_compra_avulsa IS NULL)
    ),
    CONSTRAINT chk_compra_avista_forma CHECK (pago_a_vista = FALSE OR forma_pagamento IS NOT NULL),
    CONSTRAINT chk_compra_ciclo_vida CHECK (
        (status = 'ABERTA' AND confirmado_em IS NULL AND cancelado_em IS NULL AND cancelado_por IS NULL)
        OR (status = 'CONFIRMADA' AND confirmado_em IS NOT NULL AND cancelado_em IS NULL
            AND cancelado_por IS NULL AND confirmado_em >= ocorrido_em)
        OR (status = 'CANCELADA' AND cancelado_em IS NOT NULL AND cancelado_por IS NOT NULL
            AND cancelado_em >= COALESCE(confirmado_em, ocorrido_em))
    )
);
CREATE INDEX idx_compras_fornecedor ON compras (fornecedor_id);
CREATE INDEX idx_compras_ocorrido ON compras (ocorrido_em);

CREATE TABLE itens_compra (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    compra_id UUID NOT NULL REFERENCES compras(id) ON DELETE CASCADE,
    insumo_id UUID NOT NULL REFERENCES insumos(id),
    quantidade NUMERIC(12,2) NOT NULL CHECK (quantidade > 0),
    custo_unitario NUMERIC(14,4) NOT NULL CHECK (custo_unitario >= 0),
    subtotal NUMERIC(12,2) GENERATED ALWAYS AS (ROUND(quantidade * custo_unitario, 2)) STORED,
    UNIQUE (compra_id, insumo_id)
);
CREATE INDEX idx_itens_compra_insumo ON itens_compra (insumo_id);

-- Itens só podem mudar enquanto a compra está ABERTA
CREATE FUNCTION fn_itens_compra_somente_aberta() RETURNS TRIGGER AS $$
DECLARE
    v_compra UUID;
    v_status TEXT;
BEGIN
    IF TG_OP = 'DELETE' THEN v_compra := OLD.compra_id; ELSE v_compra := NEW.compra_id; END IF;
    SELECT status INTO v_status FROM compras WHERE id = v_compra;
    IF v_status IS DISTINCT FROM 'ABERTA' THEN
        RAISE EXCEPTION 'Itens da compra % não podem ser alterados: status %', v_compra, v_status;
    END IF;
    IF TG_OP = 'DELETE' THEN RETURN OLD; END IF;
    RETURN NEW;
END;
$$ LANGUAGE plpgsql;

CREATE TRIGGER trg_itens_compra_somente_aberta
    BEFORE INSERT OR UPDATE OR DELETE ON itens_compra
    FOR EACH ROW EXECUTE FUNCTION fn_itens_compra_somente_aberta();

-- Ledger append-only de estoque (ordenação canônica: ORDER BY ocorrido_em, seq)
CREATE TABLE movimentacoes_estoque (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    seq BIGINT GENERATED ALWAYS AS IDENTITY,
    insumo_id UUID NOT NULL REFERENCES insumos(id),
    tipo VARCHAR(25) NOT NULL CHECK (tipo IN (
        'ENTRADA_COMPRA', 'ESTORNO_COMPRA', 'SAIDA_OPERACIONAL',
        'SAIDA_CONSUMO_INTERNO', 'AJUSTE_ENTRADA', 'AJUSTE_SAIDA'
    )),
    quantidade NUMERIC(12,2) NOT NULL CHECK (quantidade > 0),
    custo_unitario_momento NUMERIC(14,4) NOT NULL CHECK (custo_unitario_momento >= 0),
    saldo_anterior NUMERIC(12,2) NOT NULL CHECK (saldo_anterior >= 0),
    saldo_posterior NUMERIC(12,2) NOT NULL CHECK (saldo_posterior >= 0),
    origem_tipo VARCHAR(20) NOT NULL CHECK (origem_tipo IN ('COMPRA', 'ORDEM_SERVICO', 'MANUAL')),
    origem_id UUID,
    motivo TEXT,
    usuario_id UUID NOT NULL REFERENCES usuarios(id),
    ocorrido_em TIMESTAMPTZ NOT NULL,
    registrado_em TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    CONSTRAINT chk_mov_aritmetica CHECK (
        (tipo IN ('ENTRADA_COMPRA', 'AJUSTE_ENTRADA') AND saldo_posterior = saldo_anterior + quantidade)
        OR (tipo IN ('ESTORNO_COMPRA', 'SAIDA_OPERACIONAL', 'SAIDA_CONSUMO_INTERNO', 'AJUSTE_SAIDA')
            AND saldo_posterior = saldo_anterior - quantidade)
    ),
    CONSTRAINT chk_mov_tipo_origem CHECK (
        (tipo IN ('ENTRADA_COMPRA', 'ESTORNO_COMPRA') AND origem_tipo = 'COMPRA')
        OR (tipo = 'SAIDA_OPERACIONAL' AND origem_tipo = 'ORDEM_SERVICO')
        OR (tipo IN ('SAIDA_CONSUMO_INTERNO', 'AJUSTE_ENTRADA', 'AJUSTE_SAIDA') AND origem_tipo = 'MANUAL')
    ),
    CONSTRAINT chk_mov_origem_id CHECK ((origem_tipo = 'MANUAL') = (origem_id IS NULL)),
    CONSTRAINT chk_mov_ajuste_motivo CHECK (
        tipo NOT IN ('AJUSTE_ENTRADA', 'AJUSTE_SAIDA') OR NULLIF(TRIM(motivo), '') IS NOT NULL
    )
);
CREATE INDEX idx_mov_estoque_insumo_ocorrido ON movimentacoes_estoque (insumo_id, ocorrido_em DESC, seq DESC);
