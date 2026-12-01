from __future__ import annotations

import streamlit as st

_ENTERPRISE_CSS = """
<style>
@import url('https://fonts.googleapis.com/css2?family=Inter:wght@400;500;600;700&family=JetBrains+Mono:wght@500;600&display=swap');

:root {
  --erp-canvas: #F8FAFC;
  --erp-surface: #FFFFFF;
  --erp-surface-muted: #F1F5F9;
  --erp-border: #E2E8F0;
  --erp-border-strong: #CBD5E1;
  --erp-text-primary: #0F172A;
  --erp-text-secondary: #334155;
  --erp-text-muted: #64748B;
  --erp-brand: #0F4C81;
  --erp-brand-hover: #0B3B66;
  --erp-brand-soft: #EFF6FF;
  --erp-brand-border: #BFDBFE;
  --erp-ok-bg: #ECFDF5;
  --erp-ok-border: #A7F3D0;
  --erp-ok-text: #065F46;
  --erp-warn-bg: #FFFBEB;
  --erp-warn-border: #FDE68A;
  --erp-warn-text: #92400E;
  --erp-err-bg: #FEF2F2;
  --erp-err-border: #FECACA;
  --erp-err-text: #991B1B;
  --erp-radius-sm: 8px;
  --erp-radius-md: 12px;
  --erp-shadow-xs: 0 1px 2px rgba(15, 23, 42, 0.04);
  --erp-shadow-sm: 0 1px 3px rgba(15, 23, 42, 0.06), 0 1px 2px rgba(15, 23, 42, 0.04);
}

html, body, [class*="css"] {
  font-family: 'Inter', -apple-system, BlinkMacSystemFont, 'Segoe UI', sans-serif;
  -webkit-font-smoothing: antialiased;
}

[data-testid="stMainBlockContainer"] {
  max-width: 1440px;
  padding-top: 1.5rem;
  padding-bottom: 3.5rem;
}

h1, h2, h3, h4 {
  color: var(--erp-text-primary);
  letter-spacing: -0.022em;
}

h1 {
  font-size: 1.75rem !important;
  font-weight: 700 !important;
  padding-top: 0 !important;
  margin-bottom: 0.15rem !important;
}

/* Sidebar Enterprise Chrome */
[data-testid="stSidebar"] {
  background-color: #FFFFFF;
  border-right: 1px solid var(--erp-border);
}

[data-testid="stSidebarNav"] {
  padding-top: 0.5rem;
}

[data-testid="stSidebarNav"] span {
  font-weight: 500;
}

/* KPI Metric Cards (Stripe / Linear 2-tier surface hierarchy) */
[data-testid="stMetric"] {
  background: var(--erp-surface);
  border: 1px solid var(--erp-border);
  border-radius: var(--erp-radius-md);
  padding: 0.9rem 1.05rem;
  min-height: 6.5rem;
  box-shadow: var(--erp-shadow-xs);
  transition: border-color 0.15s ease;
}

[data-testid="stMetric"]:hover {
  border-color: var(--erp-border-strong);
}

[data-testid="stVerticalBlockBorderWrapper"] [data-testid="stMetric"] {
  background: var(--erp-canvas);
  box-shadow: none;
  min-height: 5.8rem;
  padding: 0.75rem 0.9rem;
}

[data-testid="stColumn"] > div
  > [data-testid="stElementContainer"]:first-child [data-testid="stCheckbox"] {
  padding-top: 1.65rem;
}

.erp-sel-selo {
  margin-top: 1.72rem;
  min-height: 2.48rem;
  display: flex;
  align-items: center;
  justify-content: center;
  padding: 0.25rem 0.75rem;
  border-radius: 8px;
  font-size: 0.74rem;
  font-weight: 700;
  letter-spacing: 0.035em;
  text-transform: uppercase;
  border: 1px solid var(--erp-border);
  border-left-width: 4px;
  white-space: nowrap;
  overflow: hidden;
  text-overflow: ellipsis;
}

.erp-sel-err {
  background: #FEF2F2;
  color: #991B1B;
  border-color: #FECACA;
  border-left-color: #DC2626;
}

.erp-sel-warn {
  background: #FFFBEB;
  color: #92400E;
  border-color: #FDE68A;
  border-left-color: #D97706;
}

.erp-sel-ok {
  background: #ECFDF5;
  color: #065F46;
  border-color: #A7F3D0;
  border-left-color: #059669;
}

.erp-sel-brand {
  background: #EFF6FF;
  color: #1E40AF;
  border-color: #BFDBFE;
  border-left-color: #0F4C81;
}

.erp-sel-neutral {
  background: #F1F5F9;
  color: #475569;
  border-color: #CBD5E1;
  border-left-color: #64748B;
}

[data-testid="stMetricLabel"] p {
  font-size: 0.73rem !important;
  font-weight: 600 !important;
  text-transform: uppercase;
  letter-spacing: 0.045em;
  color: var(--erp-text-muted) !important;
}

[data-testid="stMetricValue"] {
  font-size: 1.45rem !important;
  font-weight: 700 !important;
  letter-spacing: -0.02em;
  color: var(--erp-text-primary) !important;
  font-variant-numeric: tabular-nums;
}

[data-testid="stMetricDelta"] {
  font-size: 0.78rem !important;
  font-weight: 500 !important;
  font-variant-numeric: tabular-nums;
}

/* Bordered Containers (Elevated Surface Cards) */
[data-testid="stVerticalBlockBorderWrapper"] {
  background: var(--erp-surface);
  border: 1px solid var(--erp-border) !important;
  border-radius: var(--erp-radius-md) !important;
  box-shadow: var(--erp-shadow-xs);
}

/* Tabs */
[data-testid="stTabs"] [data-baseweb="tab-list"] {
  gap: 0.35rem;
  border-bottom: 1px solid var(--erp-border);
  padding-bottom: 0;
}

[data-testid="stTabs"] [data-baseweb="tab"] {
  height: 2.65rem;
  padding: 0 1rem;
  font-size: 0.88rem;
  font-weight: 600;
  border-radius: 8px 8px 0 0;
}

/* Expanders & Forms */
[data-testid="stExpander"] {
  background: var(--erp-surface);
  border: 1px solid var(--erp-border) !important;
  border-radius: 10px !important;
  box-shadow: var(--erp-shadow-xs);
}

[data-testid="stExpander"] summary p {
  font-weight: 600 !important;
  font-size: 0.92rem !important;
  color: var(--erp-text-primary);
}

[data-testid="stForm"] {
  background: var(--erp-surface);
  border: 1px solid var(--erp-border) !important;
  border-radius: 10px !important;
  padding: 1.1rem 1.15rem !important;
}

[data-testid="stExpander"] [data-testid="stForm"],
[data-testid="stVerticalBlockBorderWrapper"] [data-testid="stForm"] {
  background: var(--erp-canvas);
  border-color: var(--erp-border) !important;
}

/* Dataframes & Buttons */
[data-testid="stDataFrame"] {
  border: 1px solid var(--erp-border);
  border-radius: 10px;
  overflow: hidden;
  font-variant-numeric: tabular-nums;
}

[data-testid="stBaseButton-primary"],
[data-testid="stBaseButton-secondary"],
[data-testid="stFormSubmitButton"] button {
  border-radius: var(--erp-radius-sm) !important;
  font-weight: 600 !important;
  min-height: 2.45rem;
}

[data-testid="stAlert"] {
  border-radius: 10px !important;
}

hr {
  margin: 1.35rem 0 !important;
  border-color: var(--erp-border) !important;
}

/* Bespoke Enterprise Domain Primitives */
.erp-brand-box {
  padding: 0.85rem 0.95rem;
  background: linear-gradient(135deg, #0F172A 0%, #0F4C81 100%);
  border-radius: 10px;
  color: #FFFFFF;
  margin-bottom: 0.75rem;
}

.erp-brand-kicker {
  font-size: 0.65rem;
  font-weight: 700;
  letter-spacing: 0.09em;
  text-transform: uppercase;
  color: #93C5FD;
  margin-bottom: 0.15rem;
}

.erp-brand-title {
  font-size: 0.98rem;
  font-weight: 700;
  letter-spacing: -0.01em;
  line-height: 1.25;
}

.erp-user-box {
  padding: 0.75rem 0.85rem;
  background: var(--erp-canvas);
  border: 1px solid var(--erp-border);
  border-radius: 10px;
  margin-bottom: 0.55rem;
}

.erp-user-top {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 0.5rem;
  margin-bottom: 0.25rem;
}

.erp-user-name {
  font-size: 0.86rem;
  font-weight: 600;
  color: var(--erp-text-primary);
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}

.erp-user-email {
  font-size: 0.75rem;
  color: var(--erp-text-muted);
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}

.erp-pill {
  display: inline-flex;
  align-items: center;
  gap: 0.3rem;
  padding: 0.16rem 0.52rem;
  border-radius: 999px;
  font-size: 0.7rem;
  font-weight: 600;
  letter-spacing: 0.025em;
  font-variant-numeric: tabular-nums;
  border: 1px solid transparent;
  white-space: nowrap;
}

.erp-pill-brand {
  background: var(--erp-brand-soft);
  color: var(--erp-brand);
  border-color: var(--erp-brand-border);
}

.erp-pill-ok {
  background: var(--erp-ok-bg);
  color: var(--erp-ok-text);
  border-color: var(--erp-ok-border);
}

.erp-pill-warn {
  background: var(--erp-warn-bg);
  color: var(--erp-warn-text);
  border-color: var(--erp-warn-border);
}

.erp-pill-err {
  background: var(--erp-err-bg);
  color: var(--erp-err-text);
  border-color: var(--erp-err-border);
}

.erp-pill-neutral {
  background: var(--erp-surface-muted);
  color: var(--erp-text-secondary);
  border-color: var(--erp-border);
}

.erp-eyebrow-row {
  display: flex;
  align-items: center;
  justify-content: space-between;
  flex-wrap: wrap;
  gap: 0.5rem;
  margin-bottom: 0.25rem;
}

.erp-eyebrow {
  font-size: 0.72rem;
  font-weight: 700;
  text-transform: uppercase;
  letter-spacing: 0.07em;
  color: var(--erp-brand);
}

.erp-pills-inline {
  display: flex;
  align-items: center;
  flex-wrap: wrap;
  gap: 0.4rem;
}

.erp-sec-header {
  display: flex;
  align-items: baseline;
  justify-content: space-between;
  flex-wrap: wrap;
  gap: 0.5rem;
  margin: 1.25rem 0 0.65rem 0;
  padding-bottom: 0.45rem;
  border-bottom: 1px solid var(--erp-border);
}

.erp-sec-title {
  font-size: 1.02rem;
  font-weight: 700;
  color: var(--erp-text-primary);
  letter-spacing: -0.015em;
}

.erp-sec-sub {
  font-size: 0.8rem;
  color: var(--erp-text-muted);
}

.erp-banner {
  display: flex;
  align-items: center;
  justify-content: space-between;
  flex-wrap: wrap;
  gap: 0.75rem;
  padding: 0.85rem 1.1rem;
  border-radius: var(--erp-radius-md);
  border: 1px solid var(--erp-border);
  margin: 0.65rem 0 1rem 0;
}

.erp-banner-ok {
  background: linear-gradient(90deg, #ECFDF5 0%, #FFFFFF 65%);
  border-color: var(--erp-ok-border);
}

.erp-banner-warn {
  background: linear-gradient(90deg, #FFFBEB 0%, #FFFFFF 65%);
  border-color: var(--erp-warn-border);
}

.erp-banner-err {
  background: linear-gradient(90deg, #FEF2F2 0%, #FFFFFF 65%);
  border-color: var(--erp-err-border);
}

.erp-banner-title {
  font-size: 0.9rem;
  font-weight: 700;
  color: var(--erp-text-primary);
}

.erp-banner-desc {
  font-size: 0.8rem;
  color: var(--erp-text-secondary);
  margin-top: 0.1rem;
}

.erp-mono {
  font-family: 'JetBrains Mono', ui-monospace, SFMono-Regular, Menlo, monospace;
  font-size: 0.8rem;
  font-variant-numeric: tabular-nums;
  background: var(--erp-surface-muted);
  border: 1px solid var(--erp-border);
  border-radius: 6px;
  padding: 0.1rem 0.42rem;
  color: var(--erp-text-primary);
}

.erp-plate {
  display: inline-block;
  font-family: 'JetBrains Mono', ui-monospace, monospace;
  font-size: 0.78rem;
  font-weight: 700;
  letter-spacing: 0.05em;
  background: #F8FAFC;
  border: 1.5px solid #0F172A;
  border-top: 4px solid #0F4C81;
  border-radius: 5px;
  padding: 0.08rem 0.48rem;
  color: #0F172A;
}

/* KV Dossier Card */
.erp-kv-card {
  background: var(--erp-canvas);
  border: 1px solid var(--erp-border);
  border-radius: 10px;
  padding: 0.8rem 0.95rem;
  height: 100%;
}

.erp-kv-heading {
  font-size: 0.72rem;
  font-weight: 700;
  text-transform: uppercase;
  letter-spacing: 0.055em;
  color: var(--erp-text-muted);
  margin-bottom: 0.55rem;
  padding-bottom: 0.35rem;
  border-bottom: 1px solid var(--erp-border);
}

.erp-kv-row {
  display: flex;
  justify-content: space-between;
  align-items: baseline;
  gap: 0.6rem;
  padding: 0.22rem 0;
  font-size: 0.83rem;
}

.erp-kv-key {
  color: var(--erp-text-muted);
  font-weight: 500;
  flex-shrink: 0;
}

.erp-kv-val {
  color: var(--erp-text-primary);
  font-weight: 600;
  text-align: right;
  font-variant-numeric: tabular-nums;
  word-break: break-word;
}

/* Detran-PE Pipeline Stepper */
.erp-stepper {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 0.35rem;
  padding: 0.85rem 1rem;
  background: var(--erp-canvas);
  border: 1px solid var(--erp-border);
  border-radius: 10px;
  margin: 0.65rem 0 0.85rem 0;
  overflow-x: auto;
}

.erp-step {
  display: flex;
  align-items: center;
  gap: 0.45rem;
  flex: 1;
  min-width: 120px;
}

.erp-step-dot {
  width: 24px;
  height: 24px;
  border-radius: 999px;
  display: inline-flex;
  align-items: center;
  justify-content: center;
  font-size: 0.72rem;
  font-weight: 700;
  flex-shrink: 0;
}

.erp-step-done .erp-step-dot {
  background: #059669;
  color: #FFFFFF;
}

.erp-step-active .erp-step-dot {
  background: var(--erp-brand);
  color: #FFFFFF;
  box-shadow: 0 0 0 3px #DBEAFE;
}

.erp-step-blocked .erp-step-dot {
  background: #DC2626;
  color: #FFFFFF;
  box-shadow: 0 0 0 3px #FEE2E2;
}

.erp-step-todo .erp-step-dot {
  background: #E2E8F0;
  color: #64748B;
}

.erp-step-label {
  font-size: 0.78rem;
  font-weight: 600;
  line-height: 1.2;
  color: var(--erp-text-secondary);
}

.erp-step-active .erp-step-label {
  color: var(--erp-brand);
  font-weight: 700;
}

.erp-step-blocked .erp-step-label {
  color: #991B1B;
  font-weight: 700;
}

.erp-step-todo .erp-step-label {
  color: var(--erp-text-muted);
  font-weight: 500;
}

/* Progress Bar (Settlement / Capacity) */
.erp-prog-wrap {
  margin: 0.55rem 0 0.75rem 0;
}

.erp-prog-meta {
  display: flex;
  justify-content: space-between;
  font-size: 0.76rem;
  font-weight: 600;
  color: var(--erp-text-muted);
  margin-bottom: 0.3rem;
  font-variant-numeric: tabular-nums;
}

.erp-prog-track {
  width: 100%;
  height: 8px;
  background: var(--erp-surface-muted);
  border-radius: 999px;
  overflow: hidden;
  border: 1px solid var(--erp-border);
}

.erp-prog-bar {
  height: 100%;
  border-radius: 999px;
  transition: width 0.25s ease;
}

/* Weekly Agenda Shift Card */
.erp-day-title {
  display: flex;
  align-items: center;
  justify-content: space-between;
  font-size: 0.82rem;
  font-weight: 700;
  color: var(--erp-text-primary);
  padding-bottom: 0.4rem;
  margin-bottom: 0.45rem;
  border-bottom: 1px solid var(--erp-border);
}

.erp-shift-box {
  border-radius: 8px;
  padding: 0.42rem 0.55rem;
  margin-bottom: 0.4rem;
  border: 1px solid var(--erp-border);
  background: var(--erp-canvas);
  font-size: 0.76rem;
  font-variant-numeric: tabular-nums;
}

.erp-shift-ok {
  background: #F0FDF4;
  border-color: #BBF7D0;
}

.erp-shift-warn {
  background: #FFFBEB;
  border-color: #FDE68A;
}

.erp-shift-full {
  background: #FEF2F2;
  border-color: #FECACA;
}

/* Auth Feature Panel */
.erp-auth-panel {
  background: var(--erp-surface);
  border: 1px solid var(--erp-border);
  border-radius: var(--erp-radius-md);
  padding: 1.35rem 1.5rem;
  box-shadow: var(--erp-shadow-sm);
}

.erp-auth-list {
  margin: 0.65rem 0 0 0;
  padding-left: 1.1rem;
  color: var(--erp-text-secondary);
  font-size: 0.86rem;
  line-height: 1.65;
}
</style>
"""


def aplicar_tema_enterprise() -> None:
    """Injeta tokens visuais e regras CSS escopadas da camada Streamlit."""
    st.markdown(_ENTERPRISE_CSS, unsafe_allow_html=True)
