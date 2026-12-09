-- ============================================================================
-- CONSULTAS DE SANIDADE DOS 10 KPIs ANALÍTICOS — ERP DESPACHANTE DETRAN-PE
-- Compatível com PostgreSQL 15 | Fuso Horário Canônico: America/Recife
-- ============================================================================

-- KPI 01: Receita de honorários por mês (competência x caixa)
WITH competencia AS (
    SELECT
        DATE_TRUNC('month', t.ocorrido_em AT TIME ZONE 'America/Recife')::date AS mes_ref,
        COUNT(*) AS qtd_titulos_competencia,
        ROUND(SUM(t.valor_original), 2) AS receita_competencia
    FROM titulos_financeiros t
    WHERE t.tipo = 'RECEITA'
      AND t.natureza = 'HONORARIO_SERVICO'
      AND t.cancelado_em IS NULL
    GROUP BY 1
),
caixa AS (
    SELECT
        DATE_TRUNC('month', b.ocorrido_em AT TIME ZONE 'America/Recife')::date AS mes_ref,
        COUNT(*) AS qtd_baixas_caixa,
        ROUND(SUM(b.valor_pago), 2) AS receita_caixa
    FROM baixas_financeiras b
    JOIN titulos_financeiros t ON t.id = b.titulo_id
    WHERE t.tipo = 'RECEITA'
      AND t.natureza = 'HONORARIO_SERVICO'
      AND t.cancelado_em IS NULL
    GROUP BY 1
)
SELECT
    COALESCE(comp.mes_ref, cx.mes_ref) AS mes_ref,
    COALESCE(comp.qtd_titulos_competencia, 0) AS qtd_titulos_competencia,
    COALESCE(comp.receita_competencia, 0.00) AS receita_competencia,
    COALESCE(cx.qtd_baixas_caixa, 0) AS qtd_baixas_caixa,
    COALESCE(cx.receita_caixa, 0.00) AS receita_caixa,
    ROUND(COALESCE(cx.receita_caixa, 0.00) - COALESCE(comp.receita_competencia, 0.00), 2) AS diferenca_caixa_competencia
FROM competencia comp
FULL OUTER JOIN caixa cx ON cx.mes_ref = comp.mes_ref
ORDER BY mes_ref ASC;


-- KPI 02: Repasses DUA por mês (entradas x saídas e variação real x estimado)
WITH caixa_dua AS (
    SELECT
        DATE_TRUNC('month', b.ocorrido_em AT TIME ZONE 'America/Recife')::date AS mes_ref,
        ROUND(
            COALESCE(SUM(b.valor_pago) FILTER (WHERE t.natureza = 'REPASSE_DUA_ENTRADA'), 0),
            2
        ) AS entradas_dua_caixa,
        ROUND(
            COALESCE(SUM(b.valor_pago) FILTER (WHERE t.natureza = 'REPASSE_DUA_SAIDA'), 0),
            2
        ) AS saidas_dua_caixa
    FROM baixas_financeiras b
    JOIN titulos_financeiros t ON t.id = b.titulo_id
    WHERE t.natureza IN ('REPASSE_DUA_ENTRADA', 'REPASSE_DUA_SAIDA')
      AND t.cancelado_em IS NULL
    GROUP BY 1
),
variacao_dua_os AS (
    SELECT
        DATE_TRUNC('month', td.ocorrido_em AT TIME ZONE 'America/Recife')::date AS mes_ref,
        COUNT(*) AS qtd_duas_repassadas,
        ROUND(SUM(vc.valor_taxas_detran), 2) AS dua_estimada_vendas,
        ROUND(SUM(os.valor_dua_real), 2) AS dua_real_paga,
        ROUND(SUM(vc.valor_taxas_detran - os.valor_dua_real), 2) AS variacao_absorvida_escritorio
    FROM ordens_servico os
    JOIN vendas_contratos vc ON vc.id = os.venda_id
    JOIN titulos_financeiros td
      ON td.origem_tipo = 'ORDEM_SERVICO'
     AND td.origem_id = os.id
     AND td.natureza = 'REPASSE_DUA_SAIDA'
     AND td.cancelado_em IS NULL
    WHERE os.dua_repassada = TRUE
      AND vc.status_venda = 'CONTRATADO'
    GROUP BY 1
)
SELECT
    COALESCE(cd.mes_ref, vd.mes_ref) AS mes_ref,
    COALESCE(cd.entradas_dua_caixa, 0.00) AS entradas_dua_caixa,
    COALESCE(cd.saidas_dua_caixa, 0.00) AS saidas_dua_caixa,
    ROUND(COALESCE(cd.entradas_dua_caixa, 0.00) - COALESCE(cd.saidas_dua_caixa, 0.00), 2) AS saldo_caixa_dua,
    COALESCE(vd.qtd_duas_repassadas, 0) AS qtd_duas_repassadas,
    COALESCE(vd.dua_estimada_vendas, 0.00) AS dua_estimada_vendas,
    COALESCE(vd.dua_real_paga, 0.00) AS dua_real_paga,
    COALESCE(vd.variacao_absorvida_escritorio, 0.00) AS variacao_absorvida_escritorio
FROM caixa_dua cd
FULL OUTER JOIN variacao_dua_os vd ON vd.mes_ref = cd.mes_ref
ORDER BY mes_ref ASC;


-- KPI 03: Margem líquida do escritório por mês
WITH meses AS (
    SELECT DISTINCT DATE_TRUNC('month', ocorrido_em AT TIME ZONE 'America/Recife')::date AS mes_ref
    FROM titulos_financeiros
    WHERE cancelado_em IS NULL
    UNION
    SELECT DISTINCT DATE_TRUNC('month', ocorrido_em AT TIME ZONE 'America/Recife')::date AS mes_ref
    FROM baixas_financeiras
    UNION
    SELECT DISTINCT DATE_TRUNC('month', ocorrido_em AT TIME ZONE 'America/Recife')::date AS mes_ref
    FROM movimentacoes_estoque
),
comp_titulos AS (
    SELECT
        DATE_TRUNC('month', t.ocorrido_em AT TIME ZONE 'America/Recife')::date AS mes_ref,
        COALESCE(SUM(t.valor_original) FILTER (WHERE t.natureza = 'HONORARIO_SERVICO'), 0) AS receita_hon_comp,
        COALESCE(
            SUM(t.valor_original) FILTER (
                WHERE t.natureza IN ('DESPESA_FIXA_OPERACIONAL', 'ESTORNO_REEMBOLSO')
            ),
            0
        ) AS despesas_fixas_comp
    FROM titulos_financeiros t
    WHERE t.cancelado_em IS NULL
    GROUP BY 1
),
consumo_estoque AS (
    SELECT
        DATE_TRUNC('month', me.ocorrido_em AT TIME ZONE 'America/Recife')::date AS mes_ref,
        COALESCE(SUM(ROUND(me.quantidade * me.custo_unitario_momento, 2)), 0) AS custo_insumos_consumidos
    FROM movimentacoes_estoque me
    WHERE me.tipo IN ('SAIDA_OPERACIONAL', 'SAIDA_CONSUMO_INTERNO', 'AJUSTE_SAIDA')
    GROUP BY 1
),
var_dua AS (
    SELECT
        DATE_TRUNC('month', td.ocorrido_em AT TIME ZONE 'America/Recife')::date AS mes_ref,
        COALESCE(SUM(vc.valor_taxas_detran - os.valor_dua_real), 0) AS variacao_dua_comp
    FROM ordens_servico os
    JOIN vendas_contratos vc ON vc.id = os.venda_id
    JOIN titulos_financeiros td
      ON td.origem_tipo = 'ORDEM_SERVICO'
     AND td.origem_id = os.id
     AND td.natureza = 'REPASSE_DUA_SAIDA'
     AND td.cancelado_em IS NULL
    WHERE os.dua_repassada = TRUE
      AND vc.status_venda = 'CONTRATADO'
    GROUP BY 1
),
caixa_mes AS (
    SELECT
        DATE_TRUNC('month', b.ocorrido_em AT TIME ZONE 'America/Recife')::date AS mes_ref,
        COALESCE(SUM(b.valor_pago) FILTER (WHERE t.natureza = 'HONORARIO_SERVICO'), 0) AS receita_hon_cx,
        COALESCE(SUM(b.valor_pago) FILTER (WHERE t.natureza = 'COMPRA_INSUMO'), 0) AS despesas_compras_cx,
        COALESCE(
            SUM(b.valor_pago) FILTER (
                WHERE t.natureza IN ('DESPESA_FIXA_OPERACIONAL', 'ESTORNO_REEMBOLSO')
            ),
            0
        ) AS despesas_fixas_cx,
        COALESCE(SUM(b.valor_pago) FILTER (WHERE t.natureza = 'REPASSE_DUA_ENTRADA'), 0)
        - COALESCE(SUM(b.valor_pago) FILTER (WHERE t.natureza = 'REPASSE_DUA_SAIDA'), 0) AS variacao_dua_cx
    FROM baixas_financeiras b
    JOIN titulos_financeiros t ON t.id = b.titulo_id
    WHERE t.cancelado_em IS NULL
    GROUP BY 1
)
SELECT
    m.mes_ref,
    ROUND(COALESCE(ct.receita_hon_comp, 0), 2) AS receita_honorarios_competencia,
    ROUND(COALESCE(ce.custo_insumos_consumidos, 0), 2) AS custo_insumos_consumidos,
    ROUND(COALESCE(ct.despesas_fixas_comp, 0), 2) AS despesas_fixas_competencia,
    ROUND(COALESCE(vd.variacao_dua_comp, 0), 2) AS variacao_dua_competencia,
    ROUND(
        COALESCE(ct.receita_hon_comp, 0)
        + COALESCE(vd.variacao_dua_comp, 0)
        - COALESCE(ce.custo_insumos_consumidos, 0)
        - COALESCE(ct.despesas_fixas_comp, 0),
        2
    ) AS lucro_liquido_competencia,
    ROUND(
        100.0 * (
            COALESCE(ct.receita_hon_comp, 0)
            + COALESCE(vd.variacao_dua_comp, 0)
            - COALESCE(ce.custo_insumos_consumidos, 0)
            - COALESCE(ct.despesas_fixas_comp, 0)
        ) / NULLIF(ct.receita_hon_comp, 0),
        2
    ) AS margem_liquida_competencia_pct,
    ROUND(COALESCE(cx.receita_hon_cx, 0), 2) AS receita_honorarios_caixa,
    ROUND(COALESCE(cx.despesas_compras_cx, 0), 2) AS despesas_compras_caixa,
    ROUND(COALESCE(cx.despesas_fixas_cx, 0), 2) AS despesas_fixas_caixa,
    ROUND(COALESCE(cx.variacao_dua_cx, 0), 2) AS variacao_dua_caixa,
    ROUND(
        COALESCE(cx.receita_hon_cx, 0)
        + COALESCE(cx.variacao_dua_cx, 0)
        - COALESCE(cx.despesas_compras_cx, 0)
        - COALESCE(cx.despesas_fixas_cx, 0),
        2
    ) AS resultado_liquido_caixa
FROM meses m
LEFT JOIN comp_titulos ct ON ct.mes_ref = m.mes_ref
LEFT JOIN consumo_estoque ce ON ce.mes_ref = m.mes_ref
LEFT JOIN var_dua vd ON vd.mes_ref = m.mes_ref
LEFT JOIN caixa_mes cx ON cx.mes_ref = m.mes_ref
ORDER BY m.mes_ref ASC;


-- KPI 04: Custo médio de insumos por OS e por tipo de serviço
WITH custo_por_os AS (
    SELECT
        os.id AS os_id,
        vc.servico_id,
        COALESCE(SUM(ROUND(me.quantidade * me.custo_unitario_momento, 2)), 0) AS custo_os
    FROM ordens_servico os
    JOIN vendas_contratos vc ON vc.id = os.venda_id
    LEFT JOIN movimentacoes_estoque me
      ON me.origem_tipo = 'ORDEM_SERVICO'
     AND me.origem_id = os.id
     AND me.tipo = 'SAIDA_OPERACIONAL'
    WHERE os.insumos_baixados = TRUE
    GROUP BY os.id, vc.servico_id
)
SELECT
    cs.nome AS servico,
    COUNT(cpo.os_id) AS qtd_os_com_baixa,
    ROUND(SUM(cpo.custo_os), 2) AS custo_total_insumos,
    ROUND(AVG(cpo.custo_os), 2) AS custo_medio_insumos_por_os,
    ROUND(MIN(cpo.custo_os), 2) AS custo_min_os,
    ROUND(MAX(cpo.custo_os), 2) AS custo_max_os
FROM catalogo_servicos cs
JOIN custo_por_os cpo ON cpo.servico_id = cs.id
GROUP BY cs.id, cs.nome
ORDER BY custo_medio_insumos_por_os DESC, cs.nome ASC;


-- KPI 05: Ticket médio e rentabilidade por tipo de serviço
WITH custo_insumos_os AS (
    SELECT
        me.origem_id AS os_id,
        COALESCE(SUM(ROUND(me.quantidade * me.custo_unitario_momento, 2)), 0) AS custo_insumos
    FROM movimentacoes_estoque me
    WHERE me.origem_tipo = 'ORDEM_SERVICO'
      AND me.tipo = 'SAIDA_OPERACIONAL'
    GROUP BY me.origem_id
),
economia_os AS (
    SELECT
        vc.servico_id,
        vc.valor_total,
        (vc.valor_honorarios - vc.valor_desconto) AS honorario_liquido,
        vc.valor_desconto,
        COALESCE(cio.custo_insumos, 0) AS custo_insumos,
        CASE
            WHEN os.dua_repassada = TRUE THEN (vc.valor_taxas_detran - os.valor_dua_real)
            ELSE 0
        END AS resultado_dua
    FROM vendas_contratos vc
    JOIN ordens_servico os ON os.venda_id = vc.id
    LEFT JOIN custo_insumos_os cio ON cio.os_id = os.id
    WHERE vc.status_venda = 'CONTRATADO'
)
SELECT
    cs.nome AS servico,
    COUNT(*) AS qtd_contratos,
    ROUND(AVG(eo.valor_total), 2) AS ticket_medio_total_cliente,
    ROUND(AVG(eo.honorario_liquido), 2) AS ticket_medio_honorario_liquido,
    ROUND(AVG(eo.valor_desconto), 2) AS desconto_medio,
    ROUND(AVG(eo.custo_insumos), 2) AS custo_medio_insumos,
    ROUND(AVG(eo.resultado_dua), 2) AS variacao_media_dua,
    ROUND(AVG(eo.honorario_liquido - eo.custo_insumos + eo.resultado_dua), 2) AS lucro_medio_por_servico,
    ROUND(
        100.0 * SUM(eo.honorario_liquido - eo.custo_insumos + eo.resultado_dua)
        / NULLIF(SUM(eo.honorario_liquido), 0),
        2
    ) AS rentabilidade_sobre_honorario_pct
FROM catalogo_servicos cs
JOIN economia_os eo ON eo.servico_id = cs.id
GROUP BY cs.id, cs.nome
ORDER BY lucro_medio_por_servico DESC, cs.nome ASC;


-- KPI 06: Lead time médio (dias) por serviço (data_conclusao - contratado_em)
SELECT
    cs.nome AS servico,
    COUNT(*) AS qtd_os_concluidas,
    cs.sla_dias_corridos AS sla_padrao_dias,
    ROUND(
        AVG(EXTRACT(EPOCH FROM (os.data_conclusao - vc.contratado_em)) / 86400.0)::numeric,
        2
    ) AS lead_time_medio_dias,
    ROUND(
        MIN(EXTRACT(EPOCH FROM (os.data_conclusao - vc.contratado_em)) / 86400.0)::numeric,
        2
    ) AS lead_time_min_dias,
    ROUND(
        MAX(EXTRACT(EPOCH FROM (os.data_conclusao - vc.contratado_em)) / 86400.0)::numeric,
        2
    ) AS lead_time_max_dias
FROM ordens_servico os
JOIN vendas_contratos vc ON vc.id = os.venda_id
JOIN catalogo_servicos cs ON cs.id = vc.servico_id
WHERE os.status_atual = 'CONCLUIDO'
  AND os.data_conclusao IS NOT NULL
  AND vc.contratado_em IS NOT NULL
GROUP BY cs.id, cs.nome, cs.sla_dias_corridos
ORDER BY lead_time_medio_dias DESC, cs.nome ASC;


-- KPI 07: Tempo médio por etapa no Detran-PE usando LEAD(ocorrido_em) OVER (PARTITION BY ordem_servico_id ORDER BY ocorrido_em, seq)
WITH etapas_cronologicas AS (
    SELECT
        ordem_servico_id,
        seq,
        status_novo AS etapa,
        ocorrido_em AS inicio_etapa,
        LEAD(ocorrido_em) OVER (
            PARTITION BY ordem_servico_id
            ORDER BY ocorrido_em, seq
        ) AS fim_etapa
    FROM historico_status_os
)
SELECT
    etapa,
    COUNT(*) AS qtd_passagens_encerradas,
    ROUND(
        AVG(EXTRACT(EPOCH FROM (fim_etapa - inicio_etapa)) / 3600.0)::numeric,
        2
    ) AS tempo_medio_horas,
    ROUND(
        AVG(EXTRACT(EPOCH FROM (fim_etapa - inicio_etapa)) / 86400.0)::numeric,
        2
    ) AS tempo_medio_dias,
    ROUND(
        MIN(EXTRACT(EPOCH FROM (fim_etapa - inicio_etapa)) / 3600.0)::numeric,
        2
    ) AS tempo_min_horas,
    ROUND(
        MAX(EXTRACT(EPOCH FROM (fim_etapa - inicio_etapa)) / 3600.0)::numeric,
        2
    ) AS tempo_max_horas
FROM etapas_cronologicas
WHERE fim_etapa IS NOT NULL
GROUP BY etapa
ORDER BY tempo_medio_horas DESC;


-- KPI 08: Taxa de cumprimento de SLA ((data_conclusao AT TIME ZONE 'America/Recife')::date <= data_prazo_sla)
SELECT
    cs.nome AS servico,
    cs.sla_dias_corridos AS sla_padrao_dias,
    COUNT(*) AS qtd_concluidas,
    COUNT(*) FILTER (
        WHERE (os.data_conclusao AT TIME ZONE 'America/Recife')::date <= os.data_prazo_sla
    ) AS qtd_dentro_sla,
    COUNT(*) FILTER (
        WHERE (os.data_conclusao AT TIME ZONE 'America/Recife')::date > os.data_prazo_sla
    ) AS qtd_fora_sla,
    ROUND(
        100.0 * COUNT(*) FILTER (
            WHERE (os.data_conclusao AT TIME ZONE 'America/Recife')::date <= os.data_prazo_sla
        ) / NULLIF(COUNT(*), 0),
        2
    ) AS taxa_cumprimento_sla_pct
FROM ordens_servico os
JOIN vendas_contratos vc ON vc.id = os.venda_id
JOIN catalogo_servicos cs ON cs.id = vc.servico_id
WHERE os.status_atual = 'CONCLUIDO'
  AND os.data_conclusao IS NOT NULL
GROUP BY cs.id, cs.nome, cs.sla_dias_corridos
ORDER BY taxa_cumprimento_sla_pct ASC, cs.nome ASC;


-- KPI 09: Taxa de ocupação da agenda por dia da semana e turno
SELECT
    EXTRACT(ISODOW FROM av.data_atendimento)::int AS ordem_dia_semana,
    CASE EXTRACT(ISODOW FROM av.data_atendimento)::int
        WHEN 1 THEN 'Segunda-feira'
        WHEN 2 THEN 'Terça-feira'
        WHEN 3 THEN 'Quarta-feira'
        WHEN 4 THEN 'Quinta-feira'
        WHEN 5 THEN 'Sexta-feira'
        WHEN 6 THEN 'Sábado'
        ELSE 'Domingo'
    END AS dia_semana,
    av.turno,
    COUNT(*) AS qtd_turnos_ofertados,
    SUM(av.capacidade_maxima) AS capacidade_total,
    SUM(av.vagas_ocupadas) AS vagas_ocupadas_total,
    SUM(av.capacidade_maxima - av.vagas_ocupadas) AS vagas_disponiveis_total,
    ROUND(
        100.0 * SUM(av.vagas_ocupadas) / NULLIF(SUM(av.capacidade_maxima), 0),
        2
    ) AS taxa_ocupacao_pct
FROM agenda_vagas av
GROUP BY 1, 2, av.turno
ORDER BY ordem_dia_semana ASC, CASE av.turno WHEN 'MANHA' THEN 1 ELSE 2 END ASC;


-- KPI 10: Inadimplência atual e ranking de motivos de pendência e cancelamento
WITH inadimplencia AS (
    SELECT
        'INADIMPLENCIA_ATUAL'::text AS categoria_indicador,
        vts.natureza::text AS item,
        DENSE_RANK() OVER (
            ORDER BY COALESCE(SUM(vts.saldo_aberto) FILTER (WHERE vts.em_atraso = TRUE), 0) DESC,
                     vts.natureza ASC
        )::int AS ranking,
        COUNT(*) FILTER (WHERE vts.em_atraso = TRUE)::int AS qtd_ocorrencias,
        ROUND(COALESCE(SUM(vts.saldo_aberto) FILTER (WHERE vts.em_atraso = TRUE), 0), 2) AS valor_brl,
        ROUND(
            100.0 * COALESCE(SUM(vts.saldo_aberto) FILTER (WHERE vts.em_atraso = TRUE), 0)
            / NULLIF(SUM(vts.valor_original), 0),
            2
        ) AS percentual_participacao
    FROM vw_titulos_status vts
    WHERE vts.tipo = 'RECEITA'
      AND vts.situacao != 'CANCELADO'
    GROUP BY vts.natureza
),
pendencias AS (
    SELECT
        'MOTIVO_PENDENCIA_DETRAN'::text AS categoria_indicador,
        h.motivo_pendencia::text AS item,
        DENSE_RANK() OVER (ORDER BY COUNT(*) DESC, h.motivo_pendencia ASC)::int AS ranking,
        COUNT(*)::int AS qtd_ocorrencias,
        0.00::numeric(12,2) AS valor_brl,
        ROUND(100.0 * COUNT(*) / NULLIF(SUM(COUNT(*)) OVER (), 0), 2) AS percentual_participacao
    FROM historico_status_os h
    WHERE h.status_novo = 'PENDENCIA_DETRAN'
      AND h.motivo_pendencia IS NOT NULL
    GROUP BY h.motivo_pendencia
),
cancelamentos AS (
    SELECT
        'MOTIVO_CANCELAMENTO_VENDA'::text AS categoria_indicador,
        vc.motivo_cancelamento::text AS item,
        DENSE_RANK() OVER (ORDER BY COUNT(*) DESC, vc.motivo_cancelamento ASC)::int AS ranking,
        COUNT(*)::int AS qtd_ocorrencias,
        ROUND(SUM(vc.valor_total), 2) AS valor_brl,
        ROUND(100.0 * COUNT(*) / NULLIF(SUM(COUNT(*)) OVER (), 0), 2) AS percentual_participacao
    FROM vendas_contratos vc
    WHERE vc.status_venda = 'CANCELADO'
      AND vc.motivo_cancelamento IS NOT NULL
    GROUP BY vc.motivo_cancelamento
)
SELECT
    categoria_indicador,
    item,
    ranking,
    qtd_ocorrencias,
    valor_brl,
    percentual_participacao
FROM (
    SELECT 1 AS ord, * FROM inadimplencia
    UNION ALL
    SELECT 2 AS ord, * FROM pendencias
    UNION ALL
    SELECT 3 AS ord, * FROM cancelamentos
) consolidado
ORDER BY ord ASC, ranking ASC, item ASC;
