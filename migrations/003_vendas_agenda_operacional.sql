-- 003_vendas_agenda_operacional.sql

CREATE TABLE agenda_vagas (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    data_atendimento DATE NOT NULL,
    turno VARCHAR(10) NOT NULL CHECK (turno IN ('MANHA', 'TARDE')),
    capacidade_maxima INT NOT NULL CHECK (capacidade_maxima > 0),
    vagas_ocupadas INT NOT NULL DEFAULT 0 CHECK (vagas_ocupadas >= 0),
    criado_por UUID NOT NULL REFERENCES usuarios(id),
    registrado_em TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    atualizado_por UUID REFERENCES usuarios(id),
    atualizado_em TIMESTAMPTZ,
    UNIQUE (data_atendimento, turno),
    CONSTRAINT chk_vagas_capacidade CHECK (vagas_ocupadas <= capacidade_maxima)
);

-- Contrato de serviço: honorários (receita) + taxas/repasses Detran (pass-through)
CREATE TABLE vendas_contratos (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    codigo_venda BIGINT GENERATED ALWAYS AS IDENTITY UNIQUE,
    cliente_id UUID NOT NULL REFERENCES clientes(id),
    papel_cliente VARCHAR(20) NOT NULL DEFAULT 'PROPRIETARIO'
        CHECK (papel_cliente IN ('PROPRIETARIO', 'COMPRADOR', 'VENDEDOR', 'PROCURADOR')),
    veiculo_id UUID NOT NULL REFERENCES veiculos(id),
    servico_id UUID NOT NULL REFERENCES catalogo_servicos(id),
    agenda_vaga_id UUID REFERENCES agenda_vagas(id),
    valor_honorarios NUMERIC(12,2) NOT NULL CHECK (valor_honorarios >= 0),
    valor_taxas_detran NUMERIC(12,2) NOT NULL CHECK (valor_taxas_detran >= 0),
    valor_desconto NUMERIC(12,2) NOT NULL DEFAULT 0 CHECK (valor_desconto >= 0),
    valor_total NUMERIC(12,2) GENERATED ALWAYS AS (valor_honorarios + valor_taxas_detran - valor_desconto) STORED,
    data_vencimento_recebimento DATE NOT NULL,
    status_venda VARCHAR(15) NOT NULL DEFAULT 'ORCAMENTO'
        CHECK (status_venda IN ('ORCAMENTO', 'CONTRATADO', 'CANCELADO')),
    motivo_cancelamento VARCHAR(40) CHECK (motivo_cancelamento IS NULL OR motivo_cancelamento IN (
        'DESISTENCIA_CLIENTE', 'DOCUMENTACAO_IRREGULAR', 'ERRO_LANCAMENTO', 'INADIMPLENCIA', 'OUTRO')),
    usuario_id UUID NOT NULL REFERENCES usuarios(id),
    ocorrido_em TIMESTAMPTZ NOT NULL,
    contratado_em TIMESTAMPTZ,
    cancelado_em TIMESTAMPTZ,
    cancelado_por UUID REFERENCES usuarios(id),
    registrado_em TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    CONSTRAINT chk_venda_desconto CHECK (valor_desconto <= valor_honorarios),
    CONSTRAINT chk_venda_ciclo_vida CHECK (
        (status_venda = 'ORCAMENTO' AND contratado_em IS NULL AND cancelado_em IS NULL
            AND motivo_cancelamento IS NULL AND cancelado_por IS NULL)
        OR (status_venda = 'CONTRATADO' AND contratado_em IS NOT NULL AND cancelado_em IS NULL
            AND motivo_cancelamento IS NULL AND cancelado_por IS NULL AND contratado_em >= ocorrido_em)
        OR (status_venda = 'CANCELADO' AND cancelado_em IS NOT NULL AND motivo_cancelamento IS NOT NULL
            AND cancelado_por IS NOT NULL AND cancelado_em >= COALESCE(contratado_em, ocorrido_em))
    )
);
CREATE INDEX idx_vendas_cliente ON vendas_contratos (cliente_id);
CREATE INDEX idx_vendas_veiculo ON vendas_contratos (veiculo_id);
CREATE INDEX idx_vendas_agenda ON vendas_contratos (agenda_vaga_id);
CREATE INDEX idx_vendas_contratado ON vendas_contratos (contratado_em);

-- Ordem de Serviço: acompanhamento do processo no Detran-PE (criada em contratar_venda)
CREATE TABLE ordens_servico (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    venda_id UUID NOT NULL UNIQUE REFERENCES vendas_contratos(id),
    numero_protocolo_detran VARCHAR(40),
    status_atual VARCHAR(25) NOT NULL CHECK (status_atual IN (
        'AGUARDANDO_DOCUMENTOS', 'AGUARDANDO_DUA', 'EM_VISTORIA', 'PROTOCOLADO_DETRAN',
        'PENDENCIA_DETRAN', 'CONCLUIDO', 'CANCELADO')),
    motivo_pendencia VARCHAR(40) CHECK (motivo_pendencia IS NULL OR motivo_pendencia IN (
        'FALTA_DOCUMENTO_CLIENTE', 'MULTA_OU_DEBITO_ABERTO', 'REPROVACAO_VISTORIA',
        'EXIGENCIA_DETRAN', 'SISTEMA_DETRAN_INDISPONIVEL')),
    valor_dua_real NUMERIC(12,2) CHECK (valor_dua_real IS NULL OR valor_dua_real > 0),
    data_prazo_sla DATE NOT NULL,
    data_conclusao TIMESTAMPTZ,
    insumos_baixados BOOLEAN NOT NULL DEFAULT FALSE,
    dua_repassada BOOLEAN NOT NULL DEFAULT FALSE,
    responsavel_id UUID NOT NULL REFERENCES usuarios(id),
    observacoes TEXT,
    ocorrido_em TIMESTAMPTZ NOT NULL,
    registrado_em TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    CONSTRAINT chk_os_pendencia_motivo CHECK ((status_atual = 'PENDENCIA_DETRAN') = (motivo_pendencia IS NOT NULL)),
    CONSTRAINT chk_os_conclusao_data CHECK ((status_atual = 'CONCLUIDO') = (data_conclusao IS NOT NULL)),
    CONSTRAINT chk_os_dua CHECK (dua_repassada = (valor_dua_real IS NOT NULL)),
    CONSTRAINT chk_os_protocolo CHECK (
        status_atual NOT IN ('PROTOCOLADO_DETRAN', 'CONCLUIDO') OR NULLIF(TRIM(numero_protocolo_detran), '') IS NOT NULL
    )
);
CREATE INDEX idx_os_status_prazo ON ordens_servico (status_atual, data_prazo_sla);

-- Ledger append-only das etapas da OS (base do SLA por etapa e ranking de pendências na 2ª VA)
CREATE TABLE historico_status_os (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    seq BIGINT GENERATED ALWAYS AS IDENTITY,
    ordem_servico_id UUID NOT NULL REFERENCES ordens_servico(id),
    status_anterior VARCHAR(25) CHECK (status_anterior IS NULL OR status_anterior IN (
        'AGUARDANDO_DOCUMENTOS', 'AGUARDANDO_DUA', 'EM_VISTORIA', 'PROTOCOLADO_DETRAN',
        'PENDENCIA_DETRAN', 'CONCLUIDO', 'CANCELADO')),
    status_novo VARCHAR(25) NOT NULL CHECK (status_novo IN (
        'AGUARDANDO_DOCUMENTOS', 'AGUARDANDO_DUA', 'EM_VISTORIA', 'PROTOCOLADO_DETRAN',
        'PENDENCIA_DETRAN', 'CONCLUIDO', 'CANCELADO')),
    motivo_pendencia VARCHAR(40) CHECK (motivo_pendencia IS NULL OR motivo_pendencia IN (
        'FALTA_DOCUMENTO_CLIENTE', 'MULTA_OU_DEBITO_ABERTO', 'REPROVACAO_VISTORIA',
        'EXIGENCIA_DETRAN', 'SISTEMA_DETRAN_INDISPONIVEL')),
    observacao TEXT,
    usuario_id UUID NOT NULL REFERENCES usuarios(id),
    ocorrido_em TIMESTAMPTZ NOT NULL,
    registrado_em TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    CONSTRAINT chk_hist_os_pendencia CHECK ((status_novo = 'PENDENCIA_DETRAN') = (motivo_pendencia IS NOT NULL))
);
CREATE INDEX idx_hist_os_ordem ON historico_status_os (ordem_servico_id, ocorrido_em ASC, seq ASC);
