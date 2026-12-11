# Documentação Técnica — ERP Despachante Detran-PE (1ª VA)

**Instituição:** Universidade Federal do Agreste de Pernambuco (UFAPE)  
**Disciplina:** Sistemas de Informação e Tecnologias (Período 2026.2)  
**Autor:** Vítor Antônio Silvestre Santos  
**Docente:** Prof. Dr. Assuero Fonseca Ximenes  
**Aplicação publicada:** https://despachante-erp.streamlit.app  
**Repositório GitHub:** https://github.com/Vitorass0/despachante-ERP  

---

## Sumário

1. [Descrição do Sistema](#1-descrição-do-sistema)
2. [Descrição dos Módulos e seus Papéis](#2-descrição-dos-módulos-e-seus-papéis)
3. [Modelo de Dados (16 Tabelas, 1 View e Desnormalizações Intencionais)](#3-modelo-de-dados-16-tabelas-1-view-e-desnormalizações-intencionais)
4. [Integração entre Módulos](#4-integração-entre-módulos)
5. [Regras de Negócio (`RN-01` a `RN-20`)](#5-regras-de-negócio-rn-01-a-rn-20)
6. [Arquitetura, Decisões Técnicas e Alternativas Descartadas](#6-arquitetura-decisões-técnicas-e-alternativas-descartadas)

---

## 1. Descrição do Sistema

### 1.1. Contexto de Domínio (Despachante Documentalista — Detran-PE)

Um escritório de despachante documentalista credenciado para atuar junto ao **Departamento Estadual de Trânsito de Pernambuco (Detran-PE)** opera como intermediário técnico, documental e regulatório entre proprietários/adquirentes de veículos (pessoas físicas, frotistas, locadoras e concessionárias) e a autarquia estadual. Na rotina operacional de Pernambuco, cada processo veicular combina quatro dimensões interdependentes que frequentemente sofrem perdas financeiras e gargalos quando controladas em planilhas desconexas:

1. **Triagem documental e agendamento operacional:** recepção e conferência de documentos (CRV/ATPV-e, CNH, comprovantes de endereço, notas fiscais de fábrica para veículos zero quilômetro, procurações e contratos sociais), distribuídos conforme a capacidade física de atendimento por turno do escritório (`MANHA` e `TARDE`).
2. **Consumo físico de materiais de expediente:** montagem física e impressão de dossiês padronizados por tipo de serviço (capas de processo, envelopes pardos, pastas suspensas, papel A4 e insumos de impressão), adquiridos tanto de distribuidores cadastrados a prazo quanto em compras avulsas urgentes no comércio local.
3. **Tramitação regulatória junto ao Detran-PE:** emissão e recolhimento da guia **DUA (Documento Único de Arrecadação)**, realização de vistoria veicular obrigatória para serviços específicos (como Transferência de Propriedade), protocolo formal do processo, tratamento de eventuais exigências/pendências apontadas pelo órgão e acompanhamento de prazos acordados com o cliente (**SLA**).
4. **Gestão financeira com segregação entre receita própria e valores de terceiros:** no modelo econômico de um despachante, apenas os **honorários de serviço** constituem receita efetiva do escritório; os valores cobrados do cliente a título de **taxas do Detran-PE (DUA)** configuram recursos transitórios de repasse. Misturar esses dois fluxos distorce artificialmente o faturamento, oculta variações entre a taxa estimada na venda e a guia DUA real recolhida, e impede o cálculo fiel da margem líquida.

### 1.2. Objetivo do Sistema

O **ERP Despachante Detran-PE** tem dois objetivos centrais e complementares:

- **Gestão transacional integrada do *backoffice* interno:** controlar ponta a ponta o ciclo operacional, físico e financeiro do escritório — desde a aquisição e custeio de insumos até a contratação de serviços, ocupação da agenda, condução da esteira regulatória no Detran-PE e conciliação de contas a pagar/receber com baixas parciais e totais sob garantias estritas de atomicidade e integridade (**ACID**).
- **Geração de base histórica auditável para Inteligência de Negócios (BI):** preservar trilhas temporais imutáveis (*ledgers append-only*) com separação explícita entre o instante real do fato (`ocorrido_em`) e o instante de gravação (`registrado_em`), viabilizando análises gerenciais confiáveis de receita por competência vs. caixa, margem líquida, custo médio de insumos por serviço, *lead time*, gargalos por etapa no Detran-PE, cumprimento de SLA, ocupação de agenda e inadimplência.

### 1.3. Escopo e Fronteiras do Sistema

O sistema é **100% voltado à operação interna da empresa** (sem portal externo de autoatendimento para clientes finais).

| Classificação | Funcionalidades Contempladas / Delimitação |
| :--- | :--- |
| **Núcleo Entregue** | Autenticação Google OIDC com *allowlist* e perfis (`ADMIN` e `OPERADOR`); cadastros com inativação lógica (Clientes PF/PJ, Veículos usados e 0 km sem placa/Renavam, Fornecedores, Insumos com localização física, Catálogo de Serviços e Kits de Materiais); Compras (fornecedor ou avulsa, à vista ou a prazo, cancelamento/estorno sem baixa); Controle de Estoque com custo médio ponderado móvel em 4 casas, alerta de estoque crítico, consumo interno, ajuste de inventário e *ledger* imutável; Agenda por turno; Vendas (orçamento, desconto nos honorários, contratação atômica e cancelamento sem baixa); Esteira Operacional Detran-PE com máquina de estados, baixa automática de kit, repasse DUA e linha do tempo; Financeiro com títulos, múltiplas baixas parciais/totais e Fluxo de Caixa (realizado vs. projetado). |
| **Fora de Escopo (Evoluções Futuras)** | Portal web/app externo para acompanhamento pelo cliente; reagendamento automático de vagas já consumidas; *checklist* digital individualizado de documentos/ATPV-e; desmembramento de vistoria e emplacamento físico fora do *bucket* único de taxas Detran/DUA; parcelamento automático em múltiplos boletos na contratação; emissão nativa de NFS-e/PDF fiscal; operação multi-filial; painéis gráficos analíticos de BI (escopo dedicado à etapa seguinte da disciplina). |

### 1.4. Premissas de Domínio Adotadas

1. **Independência entre Veículo e Cliente (`papel_cliente`):** a tabela `veiculos` não possui chave estrangeira fixa `cliente_id`. Ao longo da vida útil de um automóvel, ele muda de titularidade em processos de compra, venda e procuração. O vínculo entre cliente e veículo ocorre no contrato (`vendas_contratos`), qualificado pelo atributo `papel_cliente` (`PROPRIETARIO`, `COMPRADOR`, `VENDEDOR` ou `PROCURADOR`).
2. **Suporte nativo a veículos 0 km (1º Emplacamento):** todo veículo exige `chassi` único, porém `placa` (padrão anterior `ABC1234` ou Mercosul `ABC1D23`) e `renavam` são opcionais no cadastro inicial e protegidos por índices únicos parciais (`WHERE coluna IS NOT NULL`), permitindo contratar o serviço de *1º Emplacamento / Registro* antes da atribuição da placa pelo Detran-PE.
3. **Bucket único de taxas Detran-PE e absorção de variação DUA:** na venda, o cliente contrata um valor estimado de taxas (`valor_taxas_detran`). No momento da emissão efetiva da guia junto ao Detran-PE (`registrar_repasse_dua`), grava-se o `valor_dua_real`. Eventuais diferenças centesimais ou residuais entre o estimado e o real são absorvidas pelo escritório e mensuradas explicitamente no fluxo de caixa e nos indicadores gerenciais.
4. **Desconto comercial restrito aos honorários:** descontos concedidos na negociação (`valor_desconto`) abatem exclusivamente a receita própria de honorários (`valor_desconto <= valor_honorarios`), jamais reduzindo o título de repasse da guia DUA.
5. **Vistoria condicional dirigida pelo catálogo:** nem todo serviço do Detran-PE exige laudo de vistoria (ex.: *Transferência de Propriedade* exige vistoria; *Licenciamento Anual CRLV-e* e *Comunicação de Venda* dispensam). A flag booleana `catalogo_servicos.exige_vistoria` parametriza dinamicamente as transições permitidas na máquina de estados da Ordem de Serviço.
6. **Insumos fisicamente consumidos não retornam ao estoque em cancelamentos tardios:** caso uma Ordem de Serviço seja cancelada após a saída de `AGUARDANDO_DOCUMENTOS` (etapa em que capas, pastas e impressões já foram utilizadas na montagem física do processo), os títulos financeiros em aberto sem baixa são cancelados, mas os materiais físicos consumidos permanecem baixados como custo operacional incorrido.

---

## 2. Descrição dos Módulos e seus Papéis

A aplicação organiza-se em **sete módulos funcionais de negócio** apoiados por um **núcleo transversal de autenticação, controle de acesso e transacionalidade**.

| Módulo | Interface (`src/ui/pages/`) | Serviço (`src/services/`) | Papel Principal e Responsabilidades | Governança RBAC |
| :--- | :--- | :--- | :--- | :--- |
| **Autenticação e Governança** | `app.py` | `core/auth.py` | Valida login Google OIDC (`email_verified`), confronta e-mail normalizado contra a *allowlist* na tabela `usuarios`, vincula `google_sub` no primeiro acesso e revalida `ativo` e `perfil` a cada requisição e dentro de cada transação de escrita. | Bloqueia usuários fora da *allowlist* ou inativos. |
| **Visão Geral (Torre de Controle)** | `01_visao_geral.py` | Leitura composta dos serviços | Painel operacional diário somente leitura: monitora OS ativas por etapa, fila crítica de SLA (atrasadas, vencendo hoje e em até 2 dias), alertas nominais de estoque crítico (`saldo_atual <= estoque_minimo`) e compromissos financeiros vencidos/do dia. | `ADMIN` e `OPERADOR` (leitura). |
| **Cadastros Base e Kits** | `02_cadastros.py` | `cadastros_service.py` | Gerencia Clientes (PF/PJ com validação Módulo 11), Veículos (usados e 0 km), Fornecedores, Insumos (com endereço físico `localizacao`) e Catálogo de Serviços com seus respectivos kits `materiais_do_servico`. Aplica *soft delete* (`ativo = FALSE`). | Escrita no Catálogo de Serviços e Kits exclusiva de `ADMIN`. |
| **Compras de Insumos** | `03_compras.py` | `compras_service.py` | Registra aquisições vinculadas a fornecedor cadastrado ou `compra_avulsa` no comércio local, em condição à vista ou a prazo. Na confirmação, recalcula o custo médio ponderado, alimenta o estoque e gera Conta a Pagar (com baixa imediata se à vista). | Cancelamento de compra já `CONFIRMADA` exclusivo de `ADMIN`. |
| **Controle de Estoque** | `04_estoque.py` | `estoque_service.py` | Exibe posição valorizada do inventário, alertas de reposição, extrato imutável do *ledger* `movimentacoes_estoque`, registro de saídas manuais de consumo interno (ex.: troca de toner) e ajustes formais de inventário com justificativa obrigatória. | Consumo interno: ambos; Ajuste de inventário: exclusivo `ADMIN`. |
| **Vendas e Agenda** | `05_vendas_agenda.py` | `vendas_service.py` | Controla a grade de capacidade por data e turno (`MANHA`/`TARDE`), elabora orçamentos com simulação de desconto sobre honorários, efetiva a contratação atômica (reserva de vaga + abertura de OS + *split* financeiro) e processa cancelamentos sem recebimento. | Criação/edição de capacidade na Agenda exclusiva de `ADMIN`. |
| **Operacional Detran-PE** | `06_operacional_detran.py` | `operacional_service.py` | Conduz o ciclo de vida regulatório da Ordem de Serviço segundo a máquina de estados do Detran-PE, dispara a baixa automática e única do kit de materiais, registra e liquida o repasse da guia DUA real, exige protocolo/motivos de pendência e audita a linha do tempo. | `ADMIN` e `OPERADOR` (retroatividade limitada a 7 dias para `OPERADOR`). |
| **Financeiro e Fluxo de Caixa** | `07_financeiro.py` | `financeiro_service.py` | Gerencia Contas a Receber e Contas a Pagar via `vw_titulos_status`, processa baixas parciais e totais no *ledger* `baixas_financeiras`, suporta títulos manuais/despesas fixas e reconcilia o Fluxo de Caixa Realizado vs. Projetado segregando Honorários, DUA e Insumos. | `ADMIN` e `OPERADOR` (retroatividade até 7 dias para `OPERADOR`). |

### Relação entre os Módulos

- **Autenticação e Governança** atua transversalmente em todos os demais módulos, fornecendo a identidade do ator para auditoria (`criado_por`, `executado_por`, `registrado_por`) e validando permissões dentro de cada transação.
- **Cadastros Base e Kits** fornece as entidades mestres (`clientes`, `veiculos`, `fornecedores`, `insumos`, `catalogo_servicos` e `materiais_do_servico`) consumidas por Compras, Estoque, Vendas e Operacional.
- **Compras de Insumos** alimenta **Controle de Estoque** (entradas e recálculo de custo médio ponderado) e **Financeiro** (título `COMPRA_INSUMO` e baixa imediata quando à vista).
- **Vendas e Agenda** reserva vagas de atendimento, instancia a Ordem de Serviço no **Operacional Detran-PE** e gera os títulos de receita segregados (`HONORARIO_SERVICO` e `REPASSE_DUA_ENTRADA`) no **Financeiro**.
- **Operacional Detran-PE** consome kits no **Controle de Estoque** (`SAIDA_OPERACIONAL`) e lança/liquida o repasse da guia DUA (`REPASSE_DUA_SAIDA`) no **Financeiro**.
- **Visão Geral** agrega em tempo real os indicadores operacionais e alertas de **Operacional**, **Estoque** e **Financeiro**.

---

## 3. Modelo de Dados (16 Tabelas, 1 View e Desnormalizações Intencionais)

O esquema relacional foi projetado para **PostgreSQL 15**, combinando integridade declarativa forte (35 chaves estrangeiras, 67 *constraints* `CHECK` e 3 índices únicos parciais), **três *ledgers* históricos imutáveis (*append-only*)** protegidos por *triggers* e **uma *view* analítica de posição financeira** com `security_invoker = true`.

- **DDL unificado para ferramentas CASE:** [`docs/mer/ddl_visualizacao_mer.sql`](https://github.com/Vitorass0/despachante-ERP/blob/main/docs/mer/ddl_visualizacao_mer.sql)
- **Diagrama MER vetorial exportado:** [`docs/mer/mer_16_tabelas.svg`](https://github.com/Vitorass0/despachante-ERP/blob/main/docs/mer/mer_16_tabelas.svg)

![Modelo Entidade-Relacionamento — 16 Tabelas e 1 View](https://raw.githubusercontent.com/Vitorass0/despachante-ERP/main/docs/mer/mer_16_tabelas.svg)

### 3.1. Diagrama Entidade-Relacionamento Estrutural (Mermaid)

```mermaid
erDiagram
    usuarios ||--o{ clientes : "cria_atualiza"
    usuarios ||--o{ veiculos : "cria_atualiza"
    usuarios ||--o{ catalogo_servicos : "cria_atualiza"
    usuarios ||--o{ fornecedores : "cria_atualiza"
    usuarios ||--o{ insumos : "cria_atualiza"
    usuarios ||--o{ agenda_vagas : "cria_atualiza"
    usuarios ||--o{ compras : "registra_cancela"
    usuarios ||--o{ movimentacoes_estoque : "executa"
    usuarios ||--o{ vendas_contratos : "vende_cancela"
    usuarios ||--o{ ordens_servico : "responsavel"
    usuarios ||--o{ historico_status_os : "transiciona"
    usuarios ||--o{ titulos_financeiros : "emite_cancela"
    usuarios ||--o{ baixas_financeiras : "liquida"

    catalogo_servicos ||--o{ materiais_do_servico : "define_kit"
    insumos ||--o{ materiais_do_servico : "compoe_kit"

    fornecedores |o--o{ compras : "fornece"
    compras ||--|{ itens_compra : "contem"
    insumos ||--o{ itens_compra : "adquirido_em"
    insumos ||--o{ movimentacoes_estoque : "movimenta"

    clientes ||--o{ vendas_contratos : "contrata"
    veiculos ||--o{ vendas_contratos : "objeto_de"
    catalogo_servicos ||--o{ vendas_contratos : "precifica"
    agenda_vagas |o--o{ vendas_contratos : "reserva_turno"

    vendas_contratos ||--o| ordens_servico : "gera_1_para_1"
    ordens_servico ||--|{ historico_status_os : "registra_etapas"

    titulos_financeiros ||--o{ baixas_financeiras : "recebe_pagamentos"

    usuarios {
        uuid id PK
        text email UK
        text google_sub UK
        varchar perfil
        boolean ativo
    }
    clientes {
        uuid id PK
        char tipo_pessoa
        varchar cpf_cnpj UK
        text nome_razao_social
        boolean ativo
    }
    veiculos {
        uuid id PK
        varchar chassi UK
        varchar placa "PARTIAL_UK"
        varchar renavam "PARTIAL_UK"
        text marca_modelo
        boolean ativo
    }
    catalogo_servicos {
        uuid id PK
        text nome UK
        numeric valor_honorario_padrao
        numeric valor_taxa_detran_estimada
        int sla_dias_corridos
        boolean exige_vistoria
    }
    fornecedores {
        uuid id PK
        text nome_fantasia
        varchar cnpj_cpf UK
        boolean ativo
    }
    insumos {
        uuid id PK
        text nome UK
        varchar localizacao
        numeric saldo_atual "DENORM"
        numeric estoque_minimo
        numeric custo_medio_atual "DENORM_4_CASAS"
    }
    materiais_do_servico {
        uuid id PK
        uuid servico_id FK
        uuid insumo_id FK
        numeric quantidade_padrao
    }
    compras {
        uuid id PK
        uuid fornecedor_id FK
        boolean compra_avulsa
        boolean pago_a_vista
        numeric valor_total "DENORM"
        varchar status
        timestamptz ocorrido_em
    }
    itens_compra {
        uuid id PK
        uuid compra_id FK
        uuid insumo_id FK
        numeric quantidade
        numeric custo_unitario
        numeric subtotal "GENERATED_STORED"
    }
    movimentacoes_estoque {
        uuid id PK
        bigint seq "IDENTITY"
        uuid insumo_id FK
        varchar tipo
        numeric quantidade
        numeric custo_unitario_momento
        numeric saldo_anterior
        numeric saldo_posterior
        varchar origem_tipo
        uuid origem_id
        timestamptz ocorrido_em
    }
    agenda_vagas {
        uuid id PK
        date data_atendimento "UK_COMPOSTA"
        varchar turno "UK_COMPOSTA"
        int capacidade_maxima
        int vagas_ocupadas "DENORM"
    }
    vendas_contratos {
        uuid id PK
        bigint codigo_venda UK
        uuid cliente_id FK
        varchar papel_cliente
        uuid veiculo_id FK
        uuid servico_id FK
        uuid agenda_vaga_id FK
        numeric valor_honorarios
        numeric valor_taxas_detran
        numeric valor_desconto
        numeric valor_total "GENERATED_STORED"
        varchar status_venda
        timestamptz contratado_em
    }
    ordens_servico {
        uuid id PK
        uuid venda_id "FK_UK"
        varchar numero_protocolo_detran
        varchar status_atual "DENORM"
        varchar motivo_pendencia
        numeric valor_dua_real
        date data_prazo_sla
        timestamptz data_conclusao
        boolean insumos_baixados
        boolean dua_repassada
    }
    historico_status_os {
        uuid id PK
        bigint seq "IDENTITY"
        uuid ordem_servico_id FK
        varchar status_anterior
        varchar status_novo
        varchar motivo_pendencia
        timestamptz ocorrido_em
    }
    titulos_financeiros {
        uuid id PK
        varchar tipo
        varchar natureza
        numeric valor_original
        date data_vencimento
        varchar origem_tipo
        uuid origem_id
        timestamptz ocorrido_em
        timestamptz cancelado_em
    }
    baixas_financeiras {
        uuid id PK
        bigint seq "IDENTITY"
        uuid titulo_id FK
        numeric valor_pago
        varchar forma_pagamento
        timestamptz ocorrido_em
    }
```

> **Nota sobre referências polimórficas:** `titulos_financeiros` e `movimentacoes_estoque` vinculam-se às suas entidades geradoras (`compras`, `vendas_contratos` e `ordens_servico`) por meio do par `(origem_tipo, origem_id)` validado por *constraints* `CHECK` (`chk_titulo_origem` e `chk_mov_tipo_origem`) e controlado na camada de serviços, evitando múltiplas chaves estrangeiras nulas na mesma tabela.

### 3.2. Síntese das 16 Tabelas e da View Analítica

| # | Subdomínio | Objeto | Natureza | Papel e Chaves de Integridade Relevantes |
| :-: | :--- | :--- | :--- | :--- |
| 1 | Acesso | `usuarios` | Cadastral | *Allowlist* Google OIDC (`email` minúsculo `UNIQUE`, `google_sub UNIQUE`) e perfil RBAC (`ADMIN`, `OPERADOR`). |
| 2 | Cadastros | `clientes` | Cadastral | Clientes `PF` (11 dígitos) e `PJ` (14 dígitos) validados por regex no banco (`chk_cliente_cpf_cnpj`) e Módulo 11 no domínio. |
| 3 | Cadastros | `veiculos` | Cadastral | Frota identificada por `chassi UNIQUE`; índices únicos parciais `uq_veiculos_placa` e `uq_veiculos_renavam` suportam 0 km. |
| 4 | Cadastros | `catalogo_servicos` | Cadastral | Tabela de preços padrão (honorários e taxas Detran estimadas), `sla_dias_corridos` e flag `exige_vistoria`. |
| 5 | Cadastros | `fornecedores` | Cadastral | Parceiros de suprimentos com `cnpj_cpf` opcional único e categorização. |
| 6 | Cadastros | `insumos` | Estado / Mestre | Materiais físicos com `localizacao`, `estoque_minimo`, `saldo_atual >= 0` e `custo_medio_atual` (`NUMERIC(14,4)`). |
| 7 | Cadastros | `materiais_do_servico` | Associativa | Composição padrão do kit consumido por serviço (`UNIQUE (servico_id, insumo_id)`). |
| 8 | Compras | `compras` | Transacional | Cabeçalho de compra (fornecedor ou `compra_avulsa`, à vista ou a prazo) governado por `chk_compra_origem` e `chk_compra_ciclo_vida`. |
| 9 | Compras | `itens_compra` | Detalhe Imutável | Itens adquiridos (`UNIQUE (compra_id, insumo_id)`), `subtotal` gerado e bloqueio pós-confirmação via `trg_itens_compra_somente_aberta`. |
| 10 | Estoque | `movimentacoes_estoque` | **Ledger Append-Only** | Razão físico-contábil imutável com validação aritmética linha a linha (`chk_mov_aritmetica`) e ordenação `(ocorrido_em, seq)`. |
| 11 | Agenda | `agenda_vagas` | Estado / Capacidade | Capacidade máxima e ocupação por `(data_atendimento, turno)` protegida por `chk_vagas_capacidade`. |
| 12 | Vendas | `vendas_contratos` | Transacional | Orçamento e contrato com `codigo_venda` sequencial, `papel_cliente`, teto de desconto (`chk_venda_desconto`) e marcos temporais. |
| 13 | Operacional | `ordens_servico` | Estado / Processo | Processo regulatório 1:1 com a venda (`venda_id UNIQUE`), SLA, protocolo Detran-PE, `valor_dua_real` e flags de idempotência. |
| 14 | Operacional | `historico_status_os` | **Ledger Append-Only** | Trilha cronológica imutável de todas as etapas e pendências no Detran-PE, base para cálculo de tempos de permanência via `LEAD()`. |
| 15 | Financeiro | `titulos_financeiros` | Transacional | Obrigações de competência (`RECEITA`/`DESPESA`) protegidas contra duplicidade pelo índice parcial `uq_titulo_origem_ativo`. |
| 16 | Financeiro | `baixas_financeiras` | **Ledger Append-Only** | Liquidações efetivas de caixa (parciais ou integrais) auditadas pelo trigger `trg_valida_baixa`. |
| V1 | Financeiro | `vw_titulos_status` | **View (`security_invoker`)** | Projeta em tempo real `total_pago`, `saldo_aberto`, `situacao` (`ABERTO`, `PAGO`, `CANCELADO`) e `em_atraso` no fuso `America/Recife`. |

### 3.3. Justificativa Técnica das Desnormalizações Intencionais

Embora o modelo preserve a 3ª Forma Normal (3FN) e mantenha os três *ledgers* como fonte primária de auditoria, seis atributos desnormalizados (além de colunas `GENERATED ALWAYS AS ... STORED`) foram introduzidos deliberadamente para eliminar gargalos de agregação repetitiva e viabilizar travas de concorrência e *constraints* declarativas imediatas:

1. **`insumos.saldo_atual` (`NUMERIC(12,2)`):**
   - *Alternativa normalizada:* calcular `SUM(+entradas - saídas)` varrendo `movimentacoes_estoque` a cada listagem de catálogo, painel de estoque crítico ou verificação pré-baixa.
   - *Justificativa e garantia:* permite *lock* pessimista direto na linha do insumo (`SELECT ... FROM insumos WHERE id = %s FOR UPDATE`), aplicação imediata da *constraint* `CHECK (saldo_atual >= 0)` no SGBD e leitura `O(1)` dos alertas de estoque crítico. É atualizado atomicamente pela função `registrar_movimentacao_travada` na mesma transação que grava `saldo_anterior` e `saldo_posterior` no *ledger*.
2. **`insumos.custo_medio_atual` (`NUMERIC(14,4)`):**
   - *Alternativa normalizada:* recomputar recursivamente o custo médio ponderado móvel desde a primeira compra histórica a cada saída operacional.
   - *Justificativa e garantia:* o custo médio ponderado móvel depende da sequência histórica intercalada de entradas e saídas (não sendo redutível a uma simples média global de compras). Mantê-lo em 4 casas decimais em `insumos` permite estampar instantaneamente `custo_unitario_momento` em cada saída de kit de OS ou consumo interno, preservando a precisão contábil de itens de baixo valor unitário (como folhas de papel A4 a `R$ 0,0520`).
3. **`agenda_vagas.vagas_ocupadas` (`INT`):**
   - *Alternativa normalizada:* executar `COUNT(*)` em `vendas_contratos WHERE status_venda = 'CONTRATADO'` a cada tentativa de agendamento.
   - *Justificativa e garantia:* `COUNT(*)` sob nível de isolamento padrão `READ COMMITTED` não impede que duas sessões concorrentes aprovem a última vaga simultaneamente (*write skew* / *overbooking*). Com o contador materializado na linha de `agenda_vagas`, `contratar_venda` adquire `FOR UPDATE` sobre a vaga e o próprio PostgreSQL impõe `chk_vagas_capacidade` (`vagas_ocupadas <= capacidade_maxima`).
4. **`ordens_servico.status_atual` (e `motivo_pendencia`):**
   - *Alternativa normalizada:* buscar o último evento (`ORDER BY ocorrido_em DESC, seq DESC LIMIT 1`) em `historico_status_os` para cada OS listada na esteira.
   - *Justificativa e garantia:* viabiliza o índice composto `idx_os_status_prazo (status_atual, data_prazo_sla)` usado pela Torre de Controle e pela fila operacional, além de permitir *constraints* cruzadas na própria tabela `ordens_servico` (`chk_os_protocolo`, `chk_os_conclusao_data` e `chk_os_pendencia_motivo`). Toda mudança em `avancar_status_os` ou `cancelar_venda_ou_os` atualiza `ordens_servico` e insere em `historico_status_os` dentro da mesma `unit_of_work`.
5. **`compras.valor_total` (`NUMERIC(12,2)`):**
   - *Alternativa normalizada:* agregar `SUM(subtotal)` de `itens_compra` em toda listagem e conciliação financeira.
   - *Justificativa e garantia:* consolidado em `confirmar_compra` exatamente no instante em que `status` muda para `CONFIRMADA` — momento a partir do qual o *trigger* `trg_itens_compra_somente_aberta` proíbe qualquer `INSERT`, `UPDATE` ou `DELETE` em `itens_compra`, tornando impossível a divergência entre `compras.valor_total` e a soma de seus itens ou o título `COMPRA_INSUMO`.
6. **`vendas_contratos.valor_total` e `itens_compra.subtotal` (`GENERATED ALWAYS AS ... STORED`):**
   - *Justificativa e garantia:* materializados nativamente pelo motor do PostgreSQL 15 (`valor_honorarios + valor_taxas_detran - valor_desconto` e `ROUND(quantidade * custo_unitario, 2)`), combinando performance de leitura direta com impossibilidade matemática de dessincronização entre colunas da mesma linha.

---

## 4. Integração entre Módulos

A comunicação entre módulos ocorre exclusivamente na camada `src/services/` dentro de uma única **Unidade de Trabalho ACID (`unit_of_work`)**. A camada `src/ui/` jamais executa SQL ou coordena etapas parciais fora de transação: se qualquer pré-condição falhar no meio de uma operação multi-módulo (por exemplo, falta de um único insumo do kit ao avançar uma OS ou estouro de capacidade na agenda), toda a transação sofre `ROLLBACK` atômico.

### 4.1. Fluxo Integrado 1: Compras -> Estoque -> Financeiro

```mermaid
sequenceDiagram
    autonumber
    actor Ator as "Usuário (ADMIN / OPERADOR)"
    participant UI as "Tela 03_compras.py"
    participant CS as "compras_service"
    participant ES as "estoque_service"
    participant FS as "financeiro_service"
    participant DB as "PostgreSQL 15 (ACID)"

    Ator->>UI: Submete compra (Fornecedor ou Avulsa, À vista ou A prazo)
    UI->>CS: registrar_e_confirmar_compra(..., itens, ocorrido_em)
    CS->>DB: BEGIN (unit_of_work)
    CS->>DB: Revalida ator ativo/perfil + retroatividade (clock America/Recife)
    CS->>DB: INSERT compras (ABERTA) + INSERT itens_compra (subtotal STORED)
    CS->>DB: SELECT compras FOR UPDATE
    CS->>DB: SELECT insumos ORDER BY id ASC FOR UPDATE
    loop Para cada item (ordem canônica insumo_id ASC)
        CS->>CS: Valida monotonicidade (ocorrido_em >= MAX ledger do insumo)
        CS->>CS: Recalcula custo_medio_atual ponderado (4 casas decimais)
        CS->>ES: registrar_movimentacao_travada(ENTRADA_COMPRA, origem=COMPRA)
        ES->>DB: UPDATE insumos + INSERT movimentacoes_estoque
    end
    CS->>DB: UPDATE compras SET status='CONFIRMADA', confirmado_em, valor_total
    CS->>FS: criar_titulo(DESPESA, COMPRA_INSUMO, origem=COMPRA)
    FS->>DB: INSERT titulos_financeiros (protegido por uq_titulo_origem_ativo)
    alt Compra com pago_a_vista == TRUE
        CS->>FS: registrar_baixa(titulo_id, valor_total, forma_pagamento)
        FS->>DB: SELECT titulos_financeiros FOR UPDATE + INSERT baixas_financeiras
    end
    CS->>DB: COMMIT
    CS-->>UI: compra_id (limpa cache da UI)
```

### 4.2. Fluxo Integrado 2: Vendas/Agenda -> Operacional -> Estoque/Financeiro

```mermaid
sequenceDiagram
    autonumber
    actor Ator as "Usuário (ADMIN / OPERADOR)"
    participant UI as "Telas 05_vendas / 06_operacional"
    participant VS as "vendas_service"
    participant OS as "operacional_service"
    participant ES as "estoque_service"
    participant FS as "financeiro_service"
    participant DB as "PostgreSQL 15 (ACID)"

    Ator->>UI: Cria orçamento (cliente, veículo, serviço, desconto, vaga)
    UI->>VS: criar_orcamento(...)
    VS->>DB: INSERT vendas_contratos (status='ORCAMENTO', sem ocupar vaga)

    Ator->>UI: Confirma contratação da venda
    UI->>VS: contratar_venda(venda_id, ocorrido_em)
    VS->>DB: BEGIN (locks: vendas_contratos -> agenda_vagas)
    alt Possui agenda_vaga_id vinculada
        VS->>DB: Valida data_atendimento >= hoje e vagas_ocupadas < capacidade
        VS->>DB: UPDATE agenda_vagas SET vagas_ocupadas = vagas_ocupadas + 1
    end
    VS->>DB: UPDATE vendas_contratos SET status_venda='CONTRATADO', contratado_em
    VS->>DB: INSERT ordens_servico (AGUARDANDO_DOCUMENTOS, data_prazo_sla)
    VS->>DB: INSERT historico_status_os (seq 1: NULL -> AGUARDANDO_DOCUMENTOS)
    VS->>FS: criar_titulo(RECEITA, HONORARIO_SERVICO, honorarios - desconto)
    opt valor_taxas_detran > 0
        VS->>FS: criar_titulo(RECEITA, REPASSE_DUA_ENTRADA, valor_taxas_detran)
    end
    VS->>DB: COMMIT

    Ator->>UI: Avança OS de AGUARDANDO_DOCUMENTOS para AGUARDANDO_DUA
    UI->>OS: avancar_status_os(os_id, AGUARDANDO_DUA, ocorrido_em)
    OS->>DB: BEGIN (locks: vendas_contratos -> ordens_servico -> insumos id ASC)
    OS->>OS: validar_transicao() + verifica insumos_baixados == FALSE
    loop Para cada item em materiais_do_servico (insumo_id ASC)
        OS->>ES: registrar_movimentacao_travada(SAIDA_OPERACIONAL, origem=ORDEM_SERVICO)
        ES->>DB: Valida saldo >= qtd + UPDATE insumos + INSERT movimentacoes_estoque
    end
    OS->>DB: UPDATE ordens_servico (AGUARDANDO_DUA, insumos_baixados=TRUE)
    OS->>DB: INSERT historico_status_os
    OS->>DB: COMMIT

    Ator->>UI: Registra pagamento da guia DUA ao Detran-PE (quando taxa > 0)
    UI->>OS: registrar_repasse_dua(os_id, valor_dua_real, forma_pagamento)
    OS->>DB: BEGIN (locks: vendas_contratos -> ordens_servico -> titulos)
    OS->>DB: UPDATE ordens_servico (valor_dua_real, dua_repassada=TRUE)
    OS->>FS: criar_titulo(DESPESA, REPASSE_DUA_SAIDA) + registrar_baixa integral
    OS->>DB: COMMIT

    Ator->>UI: Conduz Vistoria (se exigida) -> Protocolo -> Conclusão
    UI->>OS: avancar_status_os(os_id, PROTOCOLADO_DETRAN / CONCLUIDO)
    OS->>DB: Exige dua_repassada (se taxa > 0), vistoria válida e numero_protocolo_detran; grava data_conclusao
```

### 4.3. Fluxos Integrados de Cancelamento

- **Cancelamento de Compra Confirmada (`compras_service.cancelar_compra`):** restrito a `ADMIN` e a compras a prazo sem nenhuma baixa financeira; executa na mesma transação o lançamento compensatório `ESTORNO_COMPRA` no estoque (verificando saldo suficiente) e o cancelamento do título `COMPRA_INSUMO`.
- **Cancelamento de Venda/OS (`vendas_service.cancelar_venda_ou_os`):** bloqueado se a OS estiver `CONCLUIDO` ou se qualquer título vinculado possuir baixa; cancela atomicamente a venda, a OS (gravando o evento no `historico_status_os`), os títulos em aberto e libera a vaga futura na `agenda_vagas` sem estornar materiais físicos já consumidos.

---

## 5. Regras de Negócio (`RN-01` a `RN-20`)

A tabela a seguir consolida as **20 regras de negócio** estruturais do sistema, explicitando sua motivação no domínio de despachantes do Detran-PE e as camadas exatas que as impõem (**defesa em profundidade**: validação semântica no `service` combinada com barreiras físicas `CHECK`, `UNIQUE` e `trigger` no PostgreSQL).

| Código | Regra de Negócio | Justificativa de Domínio / Engenharia | Camada(s) que Garante(m) |
| :---: | :--- | :--- | :--- |
| **RN-01** | **Autenticação via *allowlist* e revalidação transacional de RBAC:** apenas usuários ativos pré-cadastrados em `usuarios` com `email_verified = TRUE` acessam o sistema, e toda escrita revalida `ativo = TRUE` e `perfil` direto no banco. | Impede acesso externo ao escritório e garante revogação instantânea de credenciais sem depender do estado em memória da sessão web. | **`CHECK`** (`usuarios_email_check`, `usuarios_perfil_check`) + **`service`** (`auth.resolver_usuario_logado`, `auth.validar_ator_transacao`). |
| **RN-02** | **Validação matemática e normalização de CPF/CNPJ:** clientes `PF` exigem 11 dígitos e `PJ` 14 dígitos numéricos únicos, rejeitando sequências repetidas e dígitos verificadores Módulo 11 inválidos. | Evita cadastros inválidos que seriam rejeitados no protocolo eletrônico do Detran-PE e previne duplicidade cadastral por formatação. | **`CHECK`** (`chk_cliente_cpf_cnpj`, `fornecedores_cnpj_cpf_check`) + **`UNIQUE`** (`cpf_cnpj`) + **`service`** (`validators.normalizar_e_validar_cpf_cnpj`). |
| **RN-03** | **Veículos 0 km sem placa/Renavam e unicidade condicional:** `chassi` é obrigatório e único; `placa` (padrão antigo ou Mercosul) e `renavam` são opcionais, mas únicos quando preenchidos. | Viabiliza processos de *1º Emplacamento / Registro* de veículos recém-faturados pela concessionária antes da geração da placa pelo Detran-PE. | **`CHECK`** (`veiculos_chassi_check`, `veiculos_placa_check`, `veiculos_renavam_check`) + **`UNIQUE parcial`** (`uq_veiculos_placa`, `uq_veiculos_renavam`) + **`service`** (`cadastros_service.criar_veiculo`). |
| **RN-04** | **Inativação lógica (*soft delete*) em todos os cadastros mestres:** clientes, veículos, fornecedores, insumos e serviços não são removidos fisicamente, sendo bloqueados para novas operações quando `ativo = FALSE`. | Preserva a integridade referencial de contratos, notas de compra e auditorias históricas vinculadas ao cadastro inativado. | **`FK`** (sem `ON DELETE CASCADE` nos mestres) + **`service`** (`cadastros_service.alterar_status_*` e guardas em compras/vendas/estoque). |
| **RN-05** | **Limite de retroatividade por perfil e bloqueio de fatos futuros:** nenhuma operação aceita `ocorrido_em > agora()`; `OPERADOR` retroage no máximo 7 dias corridos, enquanto `ADMIN` possui retroatividade ilimitada para regularizações e carga histórica. | Permite lançar movimentações do expediente recente sem abrir brecha para adulteração retroativa de meses fechados por operadores. | **`service`** (`auth.validar_retroatividade` integrado a `clock.agora()` em `America/Recife`). |
| **RN-06** | **Monotonicidade temporal estrita por entidade:** sob *lock* `FOR UPDATE`, nenhum evento em insumo, compra, venda, OS ou título financeiro aceita `ocorrido_em` anterior ao evento pai ou ao `MAX(ocorrido_em)` já gravado na respectiva trilha. | Impede inversões causais na linha do tempo (como concluir uma OS antes do protocolo, pagar um título antes de sua emissão ou distorcer saldos históricos de estoque). | **`CHECK`** (`chk_compra_ciclo_vida`, `chk_venda_ciclo_vida`, `chk_titulo_cancelamento`) + **`trigger`** (`trg_valida_baixa`) + **`service`** (`estoque_service`, `operacional_service`, `financeiro_service`). |
| **RN-07** | **Imutabilidade absoluta (*append-only*) dos três *ledgers*:** registros em `movimentacoes_estoque`, `historico_status_os` e `baixas_financeiras` jamais podem sofrer `UPDATE`, `DELETE` ou `TRUNCATE`. | Garante trilha de auditoria contábil e operacional à prova de adulteração. No MVP, as correções compensatórias ocorrem no **estoque**, por lançamentos `ESTORNO_COMPRA`, `AJUSTE_ENTRADA` e `AJUSTE_SAIDA`, e os reembolsos são lançados como título de despesa com natureza `ESTORNO_REEMBOLSO`. Baixas já liquidadas em `baixas_financeiras` são **finais** nesta etapa: não há estorno de baixa. | **`trigger`** (`trg_imutavel_mov_estoque`, `trg_imutavel_hist_os`, `trg_imutavel_baixas_fin` e respectivos `trg_truncate_*` via `fn_bloquear_mutacao_append_only`). |
| **RN-08** | **Exclusividade mútua entre Fornecedor Cadastrado e Compra Avulsa:** compras com `compra_avulsa = TRUE` exigem `local_compra_avulsa` preenchido e `fornecedor_id IS NULL`; compras regulares exigem `fornecedor_id` ativo e `local_compra_avulsa IS NULL`. | Atende à realidade operacional de compras emergenciais em papelarias locais sem poluir o cadastro mestre de fornecedores recorrentes. | **`CHECK`** (`chk_compra_origem`, `chk_compra_avista_forma`) + **`service`** (`compras_service.criar_compra_aberta`). |
| **RN-09** | **Congelamento dos itens de compra após confirmação:** itens de `itens_compra` só podem ser inseridos, alterados ou removidos enquanto a compra estiver em status `ABERTA`. | Impede divergência retroativa entre os itens da nota, o custo médio calculado no estoque e o valor do título `COMPRA_INSUMO` gerado no financeiro. | **`trigger`** (`trg_itens_compra_somente_aberta` via `fn_itens_compra_somente_aberta`) + **`service`** (`compras_service.confirmar_compra`). |
| **RN-10** | **Custo médio ponderado móvel em 4 casas decimais e proibição de saldo negativo:** entradas de compra recalculam `custo_medio_atual` (`NUMERIC(14,4)`); saídas e ajustes consomem pelo custo médio vigente e são bloqueados se `quantidade > saldo_atual`. | Evita erro de arredondamento em insumos unitários de centavos (folhas A4) e impede estoque físico negativo mesmo sob acessos simultâneos. | **`CHECK`** (`insumos_saldo_atual_check`, `chk_mov_aritmetica`, `chk_mov_ajuste_motivo`) + **`service`** (`compras_service.confirmar_compra`, `estoque_service.registrar_movimentacao_travada`). |
| **RN-11** | **Cancelamento de compra confirmada restrito a `ADMIN` e sem baixas:** uma compra `CONFIRMADA` só pode ser cancelada por `ADMIN`, desde que não tenha sido paga à vista, seu título não possua nenhuma baixa e haja saldo físico para `ESTORNO_COMPRA`. | Protege a integridade do caixa já realizado e evita que o estorno físico gere saldo negativo em itens já consumidos por Ordens de Serviço. | **`service`** (`compras_service.cancelar_compra` + `financeiro_service.cancelar_titulos_por_origens_sem_baixa`) + **`CHECK`** (`insumos_saldo_atual_check`). |
| **RN-12** | **Controle atômico de capacidade da Agenda por data e turno:** orçamentos não reservam vaga; a ocupação ocorre na contratação, exigindo `data_atendimento >= data_contratacao` e `vagas_ocupadas < capacidade_maxima`. | Evita bloqueio prematuro da agenda por orçamentos não fechados e elimina *overbooking* de atendimento nos turnos `MANHA` e `TARDE`. | **`CHECK`** (`chk_vagas_capacidade`, `agenda_vagas_turno_check`) + **`UNIQUE`** (`data_atendimento, turno`) + **`service`** (`vendas_service.contratar_venda`). |
| **RN-13** | **Desconto limitado aos honorários e *split* financeiro automático na contratação:** `0 <= valor_desconto <= valor_honorarios`; ao contratar, o sistema gera títulos separados para `HONORARIO_SERVICO` (honorários líquidos) e `REPASSE_DUA_ENTRADA` (taxas Detran, gerado somente quando `valor_taxas_detran > 0`; serviços com taxa R$ 0,00, como o 1º Emplacamento, não geram título de repasse nem exigem guia DUA). | Separa desde a origem a receita própria tributável do escritório dos valores transitórios de taxas estaduais do Detran-PE. | **`CHECK`** (`chk_venda_desconto`, `chk_tipo_natureza`) + **`service`** (`vendas_service.criar_orcamento`, `vendas_service.contratar_venda`). |
| **RN-14** | **Baixa automática e idempotente do kit de materiais da OS:** ao sair pela primeira vez de `AGUARDANDO_DOCUMENTOS` rumo a uma etapa operacional ativa, o sistema baixa automaticamente `materiais_do_servico` e marca `insumos_baixados = TRUE`. | Elimina esquecimento de apontamento manual de papelaria pela equipe e garante que idas e vindas por pendência jamais baixem o kit em duplicidade. | **`CHECK`** (`chk_mov_tipo_origem`) + **`service`** (`operacional_service.avancar_status_os` -> `_baixar_kit_materiais_os`). |
| **RN-15** | **Máquina de estados regulatória e vistoria condicional:** transições de OS obedecem estritamente ao grafo do Detran-PE; `EM_VISTORIA` é proibida quando `exige_vistoria = FALSE` e obrigatória antes de `PROTOCOLADO_DETRAN` quando `exige_vistoria = TRUE`; uma reprovação (`PENDENCIA_DETRAN` com `motivo_pendencia = 'REPROVACAO_VISTORIA'`) invalida a vistoria anterior até nova passagem por `EM_VISTORIA`. | Reflete fielmente o rito processual do Detran-PE, impedindo protocolo de transferência sem laudo de vistoria válido ou cobrança operacional indevida em serviços simples. | **`service`** (`state_machine.validar_transicao` + verificação em `historico_status_os` por `operacional_service.avancar_status_os`). |
| **RN-16** | **Pré-requisitos de Protocolo Detran-PE (Guia DUA quitada e nº de protocolo):** avançar para `PROTOCOLADO_DETRAN` exige `numero_protocolo_detran` preenchido e, quando `valor_taxas_detran > 0`, exige `dua_repassada = TRUE` com timestamp não posterior ao protocolo. | No Detran-PE, nenhum processo com taxa associada é efetivamente protocolado/concluído sem o recolhimento prévio da guia DUA e geração de número de protocolo. | **`CHECK`** (`chk_os_protocolo`, `chk_os_dua`) + **`service`** (`operacional_service.registrar_repasse_dua`, `operacional_service.avancar_status_os`). |
| **RN-17** | **Tipificação obrigatória de pendências e marco de conclusão:** entrar em `PENDENCIA_DETRAN` exige `motivo_pendencia` categórico (limpo ao sair da pendência); entrar em `CONCLUIDO` preenche obrigatoriamente `data_conclusao`. | Viabiliza o diagnóstico estatístico dos motivos reais de retrabalho junto ao Detran-PE e o cálculo exato de *lead time* e cumprimento de SLA. | **`CHECK`** (`chk_os_pendencia_motivo`, `chk_hist_os_pendencia`, `chk_os_conclusao_data`) + **`service`** (`operacional_service.avancar_status_os`). |
| **RN-18** | **Cancelamento integrado de Venda/OS bloqueado após movimentação financeira:** vendas contratadas só podem ser canceladas se a OS não estiver concluída e nenhum título vinculado (receitas da venda ou saída DUA da OS) possuir baixa registrada. | Evita inconsistência contábil de cancelar obrigações com dinheiro já transitado em caixa; libera a vaga futura na agenda sem estornar insumos físicos já gastos. | **`service`** (`vendas_service.cancelar_venda_ou_os` + `financeiro_service.cancelar_titulos_por_origens_sem_baixa`) + **`CHECK`** (`chk_venda_ciclo_vida`). |
| **RN-19** | **Idempotência de títulos por origem e natureza:** para uma mesma entidade geradora (`VENDA`, `COMPRA` ou `ORDEM_SERVICO`), só pode existir um título ativo (`cancelado_em IS NULL`) de cada `natureza`. | Protege contra duplo clique na interface ou retentativas de rede que poderiam duplicar cobranças ao cliente ou repasses de DUA. | **`UNIQUE parcial`** (`uq_titulo_origem_ativo`) + **`CHECK`** (`chk_titulo_origem`) + **`service`** (`financeiro_service.criar_titulo`). |
| **RN-20** | **Proteção de liquidação financeira (baixas parciais/totais até o limite do saldo):** um título cancelado não aceita baixas, e a soma acumulada de `baixas_financeiras.valor_pago` jamais pode ultrapassar `titulos_financeiros.valor_original`. | Permite receber sinais parciais e quitar compras em parcelas mantendo integridade matemática absoluta do saldo em aberto em `vw_titulos_status`. | **`trigger`** (`trg_valida_baixa` com `FOR UPDATE` em `titulos_financeiros`) + **`CHECK`** (`baixas_financeiras_valor_pago_check`) + **`service`** (`financeiro_service.registrar_baixa`). |

---

## 6. Arquitetura, Decisões Técnicas e Alternativas Descartadas

### 6.1. Arquitetura em Camadas Estritas

O sistema adota uma arquitetura modular em quatro camadas com fluxo unidirecional de dependências e isolamento completo entre apresentação e persistência:

```mermaid
flowchart TB
    subgraph Client["Camada de Apresentação (Streamlit Web UI)"]
        APP["app.py (Gate Google OIDC + st.navigation)"]
        PAGES["src/ui/pages/01..07 (Formulários st.form, Cards e Tabelas)"]
        COMP["src/ui/components.py & styles.py (Design System e Formatadores BRL)"]
    end

    subgraph AppLayer["Camada de Aplicação e Transação (ACID)"]
        AUTH["src/core/auth.py (Allowlist, RBAC Transacional e Retroatividade)"]
        SERV["src/services/*_service.py (Orquestração Multi-Módulo e Ordem de Locks)"]
        UOW["src/core/database.py (psycopg_pool + unit_of_work / Savepoints)"]
        CLK["src/core/clock.py (Relógio Injetável America/Recife)"]
    end

    subgraph DomainLayer["Camada de Domínio Puro (Zero I/O)"]
        SM["src/domain/state_machine.py (Grafo de Estados Detran-PE)"]
        VAL["src/domain/validators.py (Módulo 11 CPF/CNPJ, Placa, Chassi, Decimal)"]
        ENUM["src/domain/enums.py & core/exceptions.py (Tipos e Erros Semânticos)"]
    end

    subgraph DataLayer["Camada de Acesso a Dados e Persistência"]
        REPOS["src/db/*_db.py (Consultas SQL Parametrizadas psycopg 3)"]
        PG[("PostgreSQL 15 (Supabase Session Pooler :5432 / Docker Local :5433)<br/>16 Tabelas | 1 View Security Invoker | 67 CHECKs | 8 Triggers | RLS Deny-All")]
    end

    APP --> AUTH
    APP --> PAGES
    PAGES --> COMP
    PAGES --> SERV
    SERV --> AUTH
    SERV --> CLK
    SERV --> DOMAIN_REF["Validações de Domínio"]
    DOMAIN_REF --- SM
    DOMAIN_REF --- VAL
    DOMAIN_REF --- ENUM
    SERV --> UOW
    SERV --> REPOS
    UOW --> PG
    REPOS --> PG
```

- **`src/ui/` (Apresentação):** zero instruções SQL. Renderiza estado, encapsula entradas em `st.form` para evitar reexecuções parciais, aplica cache de leitura curta (`@st.cache_data(ttl=30)`) invalidado após cada mutação e traduz subclasses de `ErroDominio` em mensagens claras ao usuário sem expor *tracebacks* ou detalhes internos de infraestrutura.
- **`src/domain/` (Domínio Puro):** funções determinísticas sem I/O de rede ou banco (`state_machine.py`, `validators.py`, `enums.py`), testáveis em milissegundos.
- **`src/services/` + `src/core/` (Aplicação e Infraestrutura Transacional):** fronteira de segurança e consistência. Abre `unit_of_work`, revalida o ator no banco, impõe a ordem canônica de *locks*, coordena múltiplos repositórios e garante `Decimal` de ponta a ponta.
- **`src/db/` + `migrations/` (Persistência):** SQL explícito e parametrizado (`%s`) sobre `psycopg 3` com `dict_row`, apoiado por *constraints*, *triggers* e políticas de segurança no próprio PostgreSQL 15.

### 6.2. Decisões Arquiteturais e Alternativas Descartadas

#### 1. Supavisor Session Pooler (porta `5432`) + `psycopg 3` vs. Transaction Pooler (`6543`), Conexão Direta e ORMs
- **Decisão adotada:** conexão ao Supabase PostgreSQL via **Supavisor em modo *Session Pooler* (porta `5432`)** gerenciada por um `ConnectionPool` (`psycopg_pool`) em `@st.cache_resource` com `min_size=1`, `max_size=4`, `max_lifetime=1800`, *healthcheck* ativo `check_connection` e *callback* `configure` que fixa `SET TIME ZONE 'America/Recife'` na abertura de cada sessão.
- **Alternativas descartadas:**
  - *Conexão direta ao host primário do Supabase:* descartada porque opera exclusivamente sobre IPv6 na camada gratuita, sendo incompatível com o roteamento de saída IPv4 do *Streamlit Community Cloud*.
  - *Transaction Pooler na porta `6543` (PgBouncer transaction mode):* descartada porque o modo transacional recicla a conexão física entre comandos fora de blocos explícitos, invalidando parâmetros de sessão (`SET TIME ZONE`) e recursos de *prepared statements* do `psycopg 3`. Como o ERP é de uso interno da equipe do escritório (baixa concorrência de sessões simultâneas), um *pool* enxuto de até 4 conexões persistentes na porta `5432` entrega latência mínima e semântica completa de sessão PostgreSQL.
  - *ORM pesado (SQLAlchemy ORM / Django ORM):* descartado em favor de SQL parametrizado explícito em `src/db/`. Em sistemas financeiros e de estoque com ordem estrita de `SELECT ... FOR UPDATE`, colunas `GENERATED ALWAYS`, *views* `security_invoker` e consultas analíticas com *window functions*, SQL explícito evita *queries* ocultas (`N+1`), dá controle exato sobre a ordem de aquisição de *locks* e mantém total transparência sobre o plano de execução.

#### 2. Bitemporalidade Pragmática (`ocorrido_em` vs. `registrado_em`) e Relógio Injetável (`America/Recife`)
- **Decisão adotada:** toda tabela transacional e todo *ledger* separa `ocorrido_em` (quando o fato real ocorreu na operação do escritório, informado/validado contra `clock.agora()` em `America/Recife`) de `registrado_em` (`DEFAULT NOW()`, carimbo imutável de auditoria do servidor). Nos *ledgers*, a chave de ordenação combina `(ocorrido_em, seq)` com coluna `BIGINT GENERATED ALWAYS AS IDENTITY`.
- **Alternativas descartadas:**
  - *Coluna única `created_at = NOW()`:* descartada porque inviabiliza registrar no sistema, às 17h de segunda-feira, um pagamento ou protocolo ocorrido na sexta-feira anterior sem distorcer a competência mensal, o *lead time* real no Detran-PE e a verificação de cumprimento de SLA, além de impedir a geração realista de séries históricas sem adulterar o relógio do SGBD.
  - *Uso direto de `datetime.now()` espalhado pelo código:* descartado porque servidores em nuvem executam em `UTC` (o que deslocaria lançamentos feitos após as 21h em Pernambuco para o dia seguinte) e tornaria testes determinísticos impossíveis. O módulo `src/core/clock.py` centraliza `ZoneInfo("America/Recife")` e permite injeção controlada (`set_clock_provider` / `usar_relogio`).

#### 3. Separação Contábil entre Títulos (`titulos_financeiros`) e Baixas (`baixas_financeiras`)
- **Decisão adotada:** modelagem financeira em duas entidades distintas — a obrigação contratual/competência (`titulos_financeiros`, cujo `valor_original` é imutável) e o evento de caixa (`baixas_financeiras`, *ledger append-only* de pagamentos/recebimentos) — consolidadas dinamicamente pela *view* `vw_titulos_status`.
- **Alternativas descartadas:**
  - *Tabela única de contas com colunas `status = 'PAGO'`, `data_pagamento` e `valor_pago` sobrescritas via `UPDATE`:* descartada porque destrói o histórico quando o cliente paga um sinal parcial de 50% na contratação (ex.: via PIX) e quita os 50% restantes na retirada do documento (ex.: no cartão), além de impossibilitar o confronto entre **Regime de Competência** (mês do fato gerador) e **Regime de Caixa** (mês do efetivo ingresso financeiro) exigido nos KPIs gerenciais.
  - *Coluna física `em_atraso BOOLEAN` atualizada por rotina agendada (*cron job*):* descartada porque exige infraestrutura extra de agendamento e fica defasada entre execuções. Calcular `em_atraso` dinamicamente em `vw_titulos_status` comparando `data_vencimento < (NOW() AT TIME ZONE 'America/Recife')::date` garante precisão instantânea à meia-noite local sem qualquer *job* externo.

#### 4. Segurança em Profundidade: RLS *Deny-All* na Data API + Revalidação de Identidade no Banco
- **Decisão adotada:** a migration `005_triggers_rls_security.sql` habilita `ROW LEVEL SECURITY` em todas as 16 tabelas do schema `public` **sem criar políticas permissivas** e revoga todos os privilégios (`REVOKE ALL`) das roles públicas `anon` e `authenticated` do Supabase, enquanto `vw_titulos_status` declara `WITH (security_invoker = true)`. Paralelamente, o backend Python autentica o usuário via Google OIDC (`st.login`) e revalida `usuarios.ativo` e `usuarios.perfil` dentro de cada transação SQL.
- **Alternativas descartadas:**
  - *Expor tabelas via PostgREST/Supabase Client no frontend com regras RLS baseadas em JWT do navegador:* descartada porque em uma arquitetura *server-side* com Streamlit não há razão para manter a API REST pública do banco aberta à internet. O bloqueio total (*deny-all*) da Data API elimina toda uma superfície de ataque (enumeração de endpoints PostgREST ou erro de configuração em *policies* complexas), concentrando o acesso exclusivamente na conexão autenticada do servidor Python.
  - *Confiar apenas no perfil salvo em `st.session_state` no momento do login:* descartada porque um colaborador desligado ou rebaixado de `ADMIN` para `OPERADOR` continuaria executando operações privilegiadas até o fim do *cookie* de sessão.

#### 5. Ordem Canônica Global de Locks (`FOR UPDATE`) e Testes ACID via Savepoints
- **Decisão adotada:** todas as transações multi-tabela adquirem *locks* pessimistas seguindo rigorosamente a mesma topologia global:
  `vendas_contratos` -> `ordens_servico` -> `agenda_vagas (id ASC)` -> `insumos (id ASC)` -> `titulos_financeiros (id ASC)` -> `baixas_financeiras` (e `compras` -> `insumos (id ASC)` -> `titulos_financeiros (id ASC)`).
  Na camada de qualidade, `unit_of_work(conn=None)` detecta automaticamente quando recebe uma conexão de teste já aberta (`with conn.transaction(force_rollback=True)`) e utiliza `SAVEPOINT`s nativos do `psycopg 3`.
- **Alternativas descartadas:**
  - *Adquirir locks conforme a ordem acidental de chamadas de cada função ou usar `SERIALIZABLE` global sem ordenação:* descartada porque travar `ordens_servico` antes de `vendas_contratos` em uma rota e o inverso em outra (ou travar insumos de um kit fora da ordem lexicográfica `id ASC`) provoca *deadlocks* clássicos sob concorrência.
  - *Limpar banco de testes com `DELETE` ou `TRUNCATE` ao fim de cada teste:* descartada porque os próprios *triggers* `trg_imutavel_*` e `trg_truncate_*` proíbem apagar registros dos *ledgers*. O isolamento por transação externa com `force_rollback=True` e *savepoints* internos permite testar tanto caminhos felizes quanto exceções de *constraints*/*triggers* contra uma instância real do PostgreSQL 15 sem deixar nenhum resíduo entre testes.

### 6.3. LGPD, Backup, Disponibilidade em Nuvem e Prontidão para a 2ª VA (BI)

- **Dados da carga histórica:** toda a carga produzida por `scripts/seed_historico.py` é 100% fictícia (CPF/CNPJ gerados pelo algoritmo Módulo 11, placas, chassis e Renavam sintéticos), sem nenhum dado pessoal real de clientes.
- **Proteção de dados pessoais (CPF, CNH e demais cadastros):** o acesso é restrito em camadas — autenticação via Google OIDC (`st.login`), *allowlist* de usuários ativos em `usuarios` com revalidação transacional de perfil e RLS *deny-all* nas 16 tabelas do schema `public` (sem políticas permissivas e com `REVOKE ALL` para `anon` e `authenticated`), o que impede a leitura pela Data API do Supabase.
- **Backup:** os backups automáticos são gerenciados pelo Supabase; a cobertura e a retenção dependem do plano contratado do projeto. Em produção com dados reais, convém confirmar o plano e a política de retenção vigentes.
- **Disponibilidade em nuvem (Keep-Alive automatizado):** para evitar a pausa por inatividade do plano gratuito do Supabase, o repositório executa diariamente o workflow `.github/workflows/supabase-keepalive.yml` rodando `scripts/healthcheck_supabase.py` em sessão estritamente somente leitura (`conn.read_only = True`) via Supavisor Session Pooler (`:5432`), validando conectividade em `America/Recife`, as 16 tabelas com RLS ativo e a *view* `vw_titulos_status` sem gravar dados artificiais.
- **Prontidão analítica para a 2ª VA (BI):** os três *ledgers* imutáveis (`movimentacoes_estoque`, `historico_status_os` e `baixas_financeiras`), a bitemporalidade (`ocorrido_em` vs. `registrado_em`) e a *view* `vw_titulos_status` sustentam uma base histórica cronológica de 75 dias gerada integralmente pelos `services/` do ERP e validada pelas 10 consultas de sanidade em `tests/sql/sanity_kpis_2va.sql`, garantindo aderência direta à camada gerencial da 2ª VA.