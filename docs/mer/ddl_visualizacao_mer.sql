-- ============================================================================
-- DDL UNIFICADO PARA VISUALIZAÇÃO DO MER — ERP DESPACHANTE DETRAN-PE (16 TABELAS)
-- Importe em dbdiagram.io (Import -> PostgreSQL), ChartDB, DrawSQL ou DBeaver
-- ============================================================================

CREATE TABLE usuarios (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    email TEXT NOT NULL UNIQUE,
    nome TEXT NOT NULL,
    google_sub TEXT UNIQUE,
    perfil VARCHAR(15) NOT NULL,
    ativo BOOLEAN NOT NULL DEFAULT TRUE,
    ultimo_login_em TIMESTAMPTZ,
    registrado_em TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE TABLE clientes (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    tipo_pessoa CHAR(2) NOT NULL,
    cpf_cnpj VARCHAR(14) NOT NULL UNIQUE,
    nome_razao_social TEXT NOT NULL,
    telefone VARCHAR(20) NOT NULL,
    email TEXT,
    cnh VARCHAR(20),
    ativo BOOLEAN NOT NULL DEFAULT TRUE,
    criado_por UUID NOT NULL REFERENCES usuarios(id),
    registrado_em TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    atualizado_por UUID REFERENCES usuarios(id),
    atualizado_em TIMESTAMPTZ
);

CREATE TABLE veiculos (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    chassi VARCHAR(25) NOT NULL UNIQUE,
    placa VARCHAR(7),
    renavam VARCHAR(11),
    marca_modelo TEXT NOT NULL,
    ano_modelo INT,
    cor VARCHAR(30),
    ativo BOOLEAN NOT NULL DEFAULT TRUE,
    criado_por UUID NOT NULL REFERENCES usuarios(id),
    registrado_em TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    atualizado_por UUID REFERENCES usuarios(id),
    atualizado_em TIMESTAMPTZ
);

CREATE TABLE catalogo_servicos (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    nome TEXT NOT NULL UNIQUE,
    descricao TEXT,
    valor_honorario_padrao NUMERIC(12,2) NOT NULL,
    valor_taxa_detran_estimada NUMERIC(12,2) NOT NULL,
    sla_dias_corridos INT NOT NULL,
    exige_vistoria BOOLEAN NOT NULL DEFAULT TRUE,
    ativo BOOLEAN NOT NULL DEFAULT TRUE,
    criado_por UUID NOT NULL REFERENCES usuarios(id),
    registrado_em TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    atualizado_por UUID REFERENCES usuarios(id),
    atualizado_em TIMESTAMPTZ
);

CREATE TABLE fornecedores (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    nome_fantasia TEXT NOT NULL,
    cnpj_cpf VARCHAR(14) UNIQUE,
    telefone VARCHAR(20),
    categoria VARCHAR(50),
    ativo BOOLEAN NOT NULL DEFAULT TRUE,
    criado_por UUID NOT NULL REFERENCES usuarios(id),
    registrado_em TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    atualizado_por UUID REFERENCES usuarios(id),
    atualizado_em TIMESTAMPTZ
);

CREATE TABLE insumos (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    nome TEXT NOT NULL UNIQUE,
    categoria VARCHAR(50) NOT NULL,
    unidade_medida VARCHAR(15) NOT NULL,
    localizacao VARCHAR(60) NOT NULL,
    saldo_atual NUMERIC(12,2) NOT NULL DEFAULT 0,
    estoque_minimo NUMERIC(12,2) NOT NULL DEFAULT 0,
    custo_medio_atual NUMERIC(14,4) NOT NULL DEFAULT 0,
    ativo BOOLEAN NOT NULL DEFAULT TRUE,
    criado_por UUID NOT NULL REFERENCES usuarios(id),
    registrado_em TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    atualizado_por UUID REFERENCES usuarios(id),
    atualizado_em TIMESTAMPTZ
);

CREATE TABLE materiais_do_servico (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    servico_id UUID NOT NULL REFERENCES catalogo_servicos(id),
    insumo_id UUID NOT NULL REFERENCES insumos(id),
    quantidade_padrao NUMERIC(12,2) NOT NULL,
    UNIQUE (servico_id, insumo_id)
);

CREATE TABLE compras (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    fornecedor_id UUID REFERENCES fornecedores(id),
    compra_avulsa BOOLEAN NOT NULL DEFAULT FALSE,
    local_compra_avulsa TEXT,
    numero_documento VARCHAR(50),
    pago_a_vista BOOLEAN NOT NULL DEFAULT FALSE,
    forma_pagamento VARCHAR(30),
    data_vencimento DATE NOT NULL,
    valor_total NUMERIC(12,2) NOT NULL DEFAULT 0,
    status VARCHAR(15) NOT NULL DEFAULT 'ABERTA',
    observacao TEXT,
    usuario_id UUID NOT NULL REFERENCES usuarios(id),
    ocorrido_em TIMESTAMPTZ NOT NULL,
    confirmado_em TIMESTAMPTZ,
    cancelado_em TIMESTAMPTZ,
    cancelado_por UUID REFERENCES usuarios(id),
    registrado_em TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE TABLE itens_compra (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    compra_id UUID NOT NULL REFERENCES compras(id) ON DELETE CASCADE,
    insumo_id UUID NOT NULL REFERENCES insumos(id),
    quantidade NUMERIC(12,2) NOT NULL,
    custo_unitario NUMERIC(14,4) NOT NULL,
    subtotal NUMERIC(12,2) NOT NULL,
    UNIQUE (compra_id, insumo_id)
);

CREATE TABLE movimentacoes_estoque (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    seq BIGINT NOT NULL,
    insumo_id UUID NOT NULL REFERENCES insumos(id),
    tipo VARCHAR(25) NOT NULL,
    quantidade NUMERIC(12,2) NOT NULL,
    custo_unitario_momento NUMERIC(14,4) NOT NULL,
    saldo_anterior NUMERIC(12,2) NOT NULL,
    saldo_posterior NUMERIC(12,2) NOT NULL,
    origem_tipo VARCHAR(20) NOT NULL,
    origem_id UUID,
    motivo TEXT,
    usuario_id UUID NOT NULL REFERENCES usuarios(id),
    ocorrido_em TIMESTAMPTZ NOT NULL,
    registrado_em TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE TABLE agenda_vagas (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    data_atendimento DATE NOT NULL,
    turno VARCHAR(10) NOT NULL,
    capacidade_maxima INT NOT NULL,
    vagas_ocupadas INT NOT NULL DEFAULT 0,
    criado_por UUID NOT NULL REFERENCES usuarios(id),
    registrado_em TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    atualizado_por UUID REFERENCES usuarios(id),
    atualizado_em TIMESTAMPTZ,
    UNIQUE (data_atendimento, turno)
);

CREATE TABLE vendas_contratos (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    codigo_venda BIGINT NOT NULL UNIQUE,
    cliente_id UUID NOT NULL REFERENCES clientes(id),
    papel_cliente VARCHAR(20) NOT NULL DEFAULT 'PROPRIETARIO',
    veiculo_id UUID NOT NULL REFERENCES veiculos(id),
    servico_id UUID NOT NULL REFERENCES catalogo_servicos(id),
    agenda_vaga_id UUID REFERENCES agenda_vagas(id),
    valor_honorarios NUMERIC(12,2) NOT NULL,
    valor_taxas_detran NUMERIC(12,2) NOT NULL,
    valor_desconto NUMERIC(12,2) NOT NULL DEFAULT 0,
    valor_total NUMERIC(12,2) NOT NULL,
    data_vencimento_recebimento DATE NOT NULL,
    status_venda VARCHAR(15) NOT NULL DEFAULT 'ORCAMENTO',
    motivo_cancelamento VARCHAR(40),
    usuario_id UUID NOT NULL REFERENCES usuarios(id),
    ocorrido_em TIMESTAMPTZ NOT NULL,
    contratado_em TIMESTAMPTZ,
    cancelado_em TIMESTAMPTZ,
    cancelado_por UUID REFERENCES usuarios(id),
    registrado_em TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE TABLE ordens_servico (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    venda_id UUID NOT NULL UNIQUE REFERENCES vendas_contratos(id),
    numero_protocolo_detran VARCHAR(40),
    status_atual VARCHAR(25) NOT NULL,
    motivo_pendencia VARCHAR(40),
    valor_dua_real NUMERIC(12,2),
    data_prazo_sla DATE NOT NULL,
    data_conclusao TIMESTAMPTZ,
    insumos_baixados BOOLEAN NOT NULL DEFAULT FALSE,
    dua_repassada BOOLEAN NOT NULL DEFAULT FALSE,
    responsavel_id UUID NOT NULL REFERENCES usuarios(id),
    observacoes TEXT,
    ocorrido_em TIMESTAMPTZ NOT NULL,
    registrado_em TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE TABLE historico_status_os (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    seq BIGINT NOT NULL,
    ordem_servico_id UUID NOT NULL REFERENCES ordens_servico(id),
    status_anterior VARCHAR(25),
    status_novo VARCHAR(25) NOT NULL,
    motivo_pendencia VARCHAR(40),
    observacao TEXT,
    usuario_id UUID NOT NULL REFERENCES usuarios(id),
    ocorrido_em TIMESTAMPTZ NOT NULL,
    registrado_em TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE TABLE titulos_financeiros (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    tipo VARCHAR(10) NOT NULL,
    natureza VARCHAR(30) NOT NULL,
    descricao TEXT NOT NULL,
    valor_original NUMERIC(12,2) NOT NULL,
    data_vencimento DATE NOT NULL,
    origem_tipo VARCHAR(20) NOT NULL,
    origem_id UUID,
    usuario_id UUID NOT NULL REFERENCES usuarios(id),
    ocorrido_em TIMESTAMPTZ NOT NULL,
    cancelado_em TIMESTAMPTZ,
    cancelado_por UUID REFERENCES usuarios(id),
    motivo_cancelamento TEXT,
    registrado_em TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE TABLE baixas_financeiras (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    seq BIGINT NOT NULL,
    titulo_id UUID NOT NULL REFERENCES titulos_financeiros(id),
    valor_pago NUMERIC(12,2) NOT NULL,
    forma_pagamento VARCHAR(30) NOT NULL,
    observacao TEXT,
    usuario_id UUID NOT NULL REFERENCES usuarios(id),
    ocorrido_em TIMESTAMPTZ NOT NULL,
    registrado_em TIMESTAMPTZ NOT NULL DEFAULT NOW()
);
