"""
Estilos globais e componentes HTML reutilizáveis para uma interface clean estilo SaaS.
Todos os componentes quebram linha automaticamente (nenhum texto é cortado com "...").
"""

import math
from html import escape
from typing import Iterable, List, Optional, Sequence, Tuple

import streamlit as st

CSS_GLOBAL = """
<style>
@import url('https://fonts.googleapis.com/css2?family=Plus+Jakarta+Sans:wght@400;500;600;700;800&display=swap');

/* Base e Tipografia */
html, body, [class*="css"] {
    font-family: 'Plus Jakarta Sans', -apple-system, BlinkMacSystemFont, 'Segoe UI', sans-serif;
}
.block-container { padding-top: 1.5rem; padding-bottom: 3rem; max-width: 1280px; }
h1, h2, h3, h4 {
    letter-spacing: -0.02em;
    font-weight: 700;
}
section[data-testid="stSidebar"] { min-width: 310px; }
section[data-testid="stSidebar"] .block-container { padding-top: 1.2rem; }

/* Remove truncamento padrão em rótulos de widgets */
label, [data-testid="stWidgetLabel"] p, [data-testid="stMarkdownContainer"] p {
    white-space: normal !important; overflow: visible !important; text-overflow: clip !important;
}

/* Containers com borda viram cards modernos com sombra e hover */
[data-testid="stVerticalBlockBorderWrapper"]:has(> div > [data-testid="stVerticalBlock"]) {
    border-radius: 16px !important;
    border: 1px solid rgba(15, 23, 42, 0.08) !important;
    box-shadow: 0 1px 2px rgba(15, 23, 42, 0.03), 0 8px 22px -8px rgba(15, 23, 42, 0.07);
    transition: transform 180ms ease, box-shadow 180ms ease, border-color 180ms ease;
    padding: 0.25rem;
}
[data-testid="stVerticalBlockBorderWrapper"]:has(> div > [data-testid="stVerticalBlock"]):hover {
    transform: translateY(-2px);
    border-color: rgba(37, 99, 235, 0.22) !important;
    box-shadow: 0 4px 12px rgba(15, 23, 42, 0.05), 0 16px 30px -12px rgba(15, 23, 42, 0.12);
}

/* Botões modernos */
[data-testid="stButton"] > button, [data-testid="stDownloadButton"] > button {
    border-radius: 10px !important;
    font-weight: 600 !important;
    font-size: 13px !important;
    letter-spacing: -0.01em;
    transition: all 160ms ease !important;
}
[data-testid="stButton"] > button[kind="secondary"] {
    border: 1px solid rgba(15, 23, 42, 0.11) !important;
}
[data-testid="stButton"] > button[kind="secondary"]:hover {
    border-color: rgba(37, 99, 235, 0.35) !important;
    background-color: rgba(37, 99, 235, 0.04) !important;
}

/* Abas, inputs e pílulas */
[data-baseweb="tab-list"] { gap: 8px; }
[data-baseweb="tab"] {
    border-radius: 10px !important;
    padding: 6px 14px !important;
    font-weight: 600 !important;
}
[data-baseweb="input"] > div, [data-baseweb="select"] > div {
    border-radius: 10px !important;
}

/* Cabeçalho do terreno */
.vb-header { border: 1px solid rgba(15, 23, 42, 0.08); border-radius: 14px; padding: 18px 22px;
             background: #ffffff; margin-bottom: 18px;
             box-shadow: 0 1px 2px rgba(15, 23, 42, 0.03), 0 8px 20px -6px rgba(15, 23, 42, 0.05); }
.vb-header-top { display: flex; flex-wrap: wrap; justify-content: space-between; gap: 12px; align-items: flex-start; }
.vb-eyebrow { font-size: 11.5px; color: #64748b; text-transform: uppercase; letter-spacing: .06em; font-weight: 600; }
.vb-title { font-size: 22px; font-weight: 700; color: #0f172a; margin: 4px 0 6px 0; word-break: break-word; }
.vb-sub { font-size: 13.5px; color: #475569; word-break: break-word; }
.vb-badge { display: inline-block; background: #fef3c7; color: #92400e; border: 1px solid #fcd34d;
            font-weight: 650; font-size: 13px; padding: 6px 12px; border-radius: 999px; white-space: normal; }

/* Títulos de seção */
.vb-section { margin: 24px 0 12px 0; padding-bottom: 7px; border-bottom: 1px solid rgba(148, 163, 184, 0.24); }
.vb-section h4 { margin: 0; font-size: 16.5px; font-weight: 700; color: var(--text-color, #0f172a); letter-spacing: -0.015em; }
.vb-section p { margin: 4px 0 0 0; font-size: 13px; color: #64748b; }

/* Cards KPI */
.vb-grid { display: grid; grid-template-columns: repeat(auto-fit, minmax(190px, 1fr)); gap: 12px; margin-bottom: 6px; }
.vb-card { background: #ffffff; border: 1px solid rgba(15, 23, 42, 0.08); border-radius: 14px; padding: 15px 17px;
           box-shadow: 0 1px 2px rgba(15, 23, 42, 0.03), 0 8px 20px -6px rgba(15, 23, 42, 0.05); }
.vb-card-label { font-size: 12px; font-weight: 600; color: #64748b; line-height: 1.35; word-break: break-word; text-transform: uppercase; letter-spacing: .03em; }
.vb-card-value { font-size: 22px; font-weight: 750; color: #0f172a; margin-top: 5px;
                 line-height: 1.2; word-break: break-word; font-variant-numeric: tabular-nums; }
.vb-card-note { font-size: 12px; color: #475569; margin-top: 5px; line-height: 1.35; word-break: break-word; font-variant-numeric: tabular-nums; }

/* Tabelas */
.vb-table-wrap { border: 1px solid rgba(15, 23, 42, 0.08); border-radius: 14px; overflow-x: auto; background: #fff;
                 box-shadow: 0 1px 2px rgba(15, 23, 42, 0.03), 0 8px 20px -6px rgba(15, 23, 42, 0.05); }
.vb-table { width: 100%; border-collapse: collapse; font-size: 13.5px; font-variant-numeric: tabular-nums; }
.vb-table th { text-align: left; background: #f8fafc; color: #334155; font-weight: 650;
               padding: 10px 12px; border-bottom: 1px solid #e2e8f0; white-space: normal; }
.vb-table td { padding: 9px 12px; border-bottom: 1px solid #f1f5f9; color: #0f172a;
               white-space: normal; word-break: break-word; vertical-align: top; }
.vb-table tr:last-child td { border-bottom: none; }
.vb-row-total td { background: #fffbeb !important; font-weight: 650; border-top: 2px solid #f59e0b !important; color: #78350f !important; }

/* Caixas de texto informativas */
.vb-note { background: #f8fafc; border: 1px solid rgba(15, 23, 42, 0.08); border-radius: 12px; padding: 12px 14px;
           font-size: 13.5px; color: #334155; line-height: 1.5; word-break: break-word; }
.vb-warn { background: #fffbeb; border: 1px solid #fde68a; color: #78350f; }
.vb-alert { background: #fef2f2; border: 1px solid #fecaca; color: #7f1d1d; }

/* Card moderno da obra (.ob-*) */
.ob-card-top { display: flex; justify-content: space-between; align-items: flex-start; gap: 10px; }
.ob-card-title { font-size: 16px; font-weight: 700; color: var(--text-color, #0f172a); line-height: 1.3; word-break: break-word; }
.ob-card-sub { font-size: 12.5px; color: #64748b; margin-top: 3px; font-weight: 500; }
.ob-pill { display: inline-flex; align-items: center; gap: 6px; font-size: 11.5px; font-weight: 650;
           padding: 4px 10px; border-radius: 999px; white-space: nowrap; }
.ob-dot { width: 6px; height: 6px; border-radius: 999px; display: inline-block; flex-shrink: 0; }
.ob-pill-ok { background: rgba(16, 185, 129, 0.12); color: #065f46; border: 1px solid rgba(16, 185, 129, 0.28); }
.ob-pill-ok .ob-dot { background: #10b981; }
.ob-pill-warn { background: rgba(245, 158, 11, 0.14); color: #92400e; border: 1px solid rgba(245, 158, 11, 0.30); }
.ob-pill-warn .ob-dot { background: #f59e0b; }
.ob-pill-alert { background: rgba(239, 68, 68, 0.12); color: #991b1b; border: 1px solid rgba(239, 68, 68, 0.28); }
.ob-pill-alert .ob-dot { background: #ef4444; }

.ob-prog-row { display: flex; justify-content: space-between; align-items: center; gap: 12px; margin: 14px 0 10px 0; }
.ob-ring-wrap { display: flex; align-items: center; gap: 12px; }
.ob-pct-big { font-size: 26px; font-weight: 800; color: var(--text-color, #0f172a); line-height: 1; font-variant-numeric: tabular-nums; letter-spacing: -0.02em; }
.ob-pct-meta { font-size: 12px; color: #64748b; margin-top: 3px; font-variant-numeric: tabular-nums; }
.ob-orc-badge { font-size: 11.5px; font-weight: 600; color: #475569; background: rgba(148, 163, 184, 0.14);
                padding: 4px 9px; border-radius: 8px; font-variant-numeric: tabular-nums; white-space: nowrap; }

.ob-stages { display: grid; grid-template-columns: repeat(7, 1fr); gap: 5px; margin: 4px 0 14px 0; }
.ob-stage-seg { height: 7px; border-radius: 999px; background: rgba(148, 163, 184, 0.22); overflow: hidden; }
.ob-stage-fill { height: 100%; border-radius: 999px; }

.ob-meta-footer { display: flex; justify-content: space-between; align-items: center; gap: 8px; flex-wrap: wrap;
                  padding-top: 10px; margin-bottom: 8px; border-top: 1px solid rgba(148, 163, 184, 0.22); }
.ob-avatar { width: 24px; height: 24px; border-radius: 999px; background: rgba(37, 99, 235, 0.12);
             color: #1d4ed8; font-size: 10.5px; font-weight: 750; display: inline-flex;
             align-items: center; justify-content: center; flex-shrink: 0; }
.ob-meta-item { display: inline-flex; align-items: center; gap: 7px; font-size: 12px; color: #64748b; font-weight: 500; }
.ob-bloq-tag { font-size: 11px; font-weight: 650; color: #991b1b; background: rgba(239, 68, 68, 0.12);
               border: 1px solid rgba(239, 68, 68, 0.25); padding: 2px 8px; border-radius: 999px; }
</style>
"""


def aplicar_estilos() -> None:
    st.markdown(CSS_GLOBAL, unsafe_allow_html=True)


def preservar_campos(prefixo: str) -> None:
    """O Streamlit apaga campos de páginas que não estão abertas; regravá-los aqui mantém os valores."""
    for chave in list(st.session_state.keys()):
        if str(chave).startswith(prefixo):
            st.session_state[chave] = st.session_state[chave]


def _html(conteudo: str) -> None:
    st.markdown(conteudo, unsafe_allow_html=True)


def titulo_secao(titulo: str, subtitulo: Optional[str] = None) -> None:
    sub = f"<p>{escape(subtitulo)}</p>" if subtitulo else ""
    _html(f'<div class="vb-section"><h4>{escape(titulo)}</h4>{sub}</div>')


def grade_cards(cards: Iterable[Tuple[str, str, Optional[str]]]) -> None:
    """cards = [(rótulo, valor, nota_opcional), ...]"""
    partes: List[str] = ['<div class="vb-grid">']
    for rotulo, valor, texto_nota in cards:
        nota_html = f'<div class="vb-card-note">{escape(texto_nota)}</div>' if texto_nota else ""
        partes.append(
            '<div class="vb-card">'
            f'<div class="vb-card-label">{escape(rotulo)}</div>'
            f'<div class="vb-card-value">{escape(valor)}</div>'
            f"{nota_html}"
            "</div>"
        )
    partes.append("</div>")
    _html("".join(partes))


def tabela(
    cabecalhos: Sequence[str],
    linhas: Sequence[Sequence[object]],
    destacar_ultima_linha: bool = False,
) -> None:
    partes: List[str] = ['<div class="vb-table-wrap"><table class="vb-table"><thead><tr>']
    partes.extend(f"<th>{escape(str(c))}</th>" for c in cabecalhos)
    partes.append("</tr></thead><tbody>")
    total = len(linhas)
    for idx, linha in enumerate(linhas):
        classe = ' class="vb-row-total"' if (destacar_ultima_linha and idx == total - 1) else ""
        partes.append(f"<tr{classe}>" + "".join(f"<td>{escape(str(v))}</td>" for v in linha) + "</tr>")
    partes.append("</tbody></table></div>")
    _html("".join(partes))


def nota(texto: str, tipo: str = "") -> None:
    """tipo: '' (neutro), 'warn' (atenção) ou 'alert' (crítico)."""
    classe = {"warn": " vb-warn", "alert": " vb-alert"}.get(tipo, "")
    _html(f'<div class="vb-note{classe}">{escape(texto)}</div>')


def cabecalho_terreno(eyebrow: str, titulo: str, subtitulo: str, badge: str) -> None:
    _html(
        '<div class="vb-header"><div class="vb-header-top"><div>'
        f'<div class="vb-eyebrow">{escape(eyebrow)}</div>'
        f'<div class="vb-title">{escape(titulo)}</div>'
        f'<div class="vb-sub">{escape(subtitulo)}</div>'
        f'</div><div><span class="vb-badge">{escape(badge)}</span></div></div></div>'
    )


def iniciais_nome(nome: str) -> str:
    """Extrai até 2 iniciais limpas do nome do responsável (ex.: 'Mestre João Carlos' -> 'JC')."""
    bruto = (nome or "").strip()
    if not bruto or bruto.lower() in (
        "sem mestre",
        "não definido",
        "nao definido",
        "não atribuído",
        "nao atribuido",
        "-",
        "—",
    ):
        return "--"

    prefixos_ignorar = {"mestre", "eng.", "eng", "engª", "dr.", "dr", "sr.", "sr"}
    conectores = {"de", "da", "do", "dos", "das", "e"}
    partes = [p for p in bruto.split() if p]
    while len(partes) > 1 and partes[0].lower() in prefixos_ignorar:
        partes.pop(0)
    significativas = [p for p in partes if p.lower() not in conectores]
    if not significativas:
        significativas = partes
    if len(significativas) == 1:
        return significativas[0][:2].upper()
    return f"{significativas[0][0]}{significativas[-1][0]}".upper()


def anel_progresso_svg(percentual: float, cor: str, tamanho: int = 52) -> str:
    """Gera um anel SVG circular limpo representando o avanço percentual."""
    pct = max(0.0, min(100.0, float(percentual)))
    stroke_w = 5
    centro = tamanho / 2.0
    raio = centro - stroke_w / 2.0 - 1.0
    circ = 2.0 * math.pi * raio
    dash = circ * (pct / 100.0)
    return (
        f'<svg width="{tamanho}" height="{tamanho}" viewBox="0 0 {tamanho} {tamanho}" '
        f'style="flex-shrink:0;transform:rotate(-90deg);">'
        f'<circle cx="{centro:.1f}" cy="{centro:.1f}" r="{raio:.1f}" fill="none" '
        f'stroke="rgba(148,163,184,0.24)" stroke-width="{stroke_w}"/>'
        f'<circle cx="{centro:.1f}" cy="{centro:.1f}" r="{raio:.1f}" fill="none" '
        f'stroke="{escape(cor)}" stroke-width="{stroke_w}" stroke-linecap="round" '
        f'stroke-dasharray="{dash:.2f} {circ:.2f}"/>'
        f'</svg>'
    )


def cartao_obra_moderno(
    nome: str,
    subtitulo: str,
    saude: str,
    avanco_real_pct: float,
    avanco_previsto_pct: float,
    mes_atual: int,
    prazo_meses: int,
    mestre_nome: str,
    frente_atual: str,
    orcamento_pct: float,
    bloqueios: int,
    etapas_info: Sequence[Tuple[str, float, bool]],
) -> None:
    """Renderiza o corpo visual de um Card Moderno de Obra estilo SaaS."""
    av_real = max(0.0, min(100.0, float(avanco_real_pct)))
    av_prev = max(0.0, min(100.0, float(avanco_previsto_pct)))
    orc_pct = max(0.0, float(orcamento_pct))

    if saude == "Atrasado / Bloqueado":
        classe_pill, label_pill, cor_arco = "ob-pill-alert", "Alerta", "#ef4444"
    elif saude == "Atenção":
        classe_pill, label_pill, cor_arco = "ob-pill-warn", "Atenção", "#f59e0b"
    else:
        classe_pill, label_pill, cor_arco = "ob-pill-ok", "No Prazo", "#2563eb"

    segmentos: List[str] = []
    for etapa_nome, pct_et, com_prob in etapas_info:
        pct_lim = max(0.0, min(100.0, float(pct_et)))
        if com_prob:
            cor_seg = "#ef4444"
            larg_seg = max(35.0, pct_lim)
            dica = f"{etapa_nome}: {pct_lim:.0f}% (bloqueio)"
        elif pct_lim >= 99.9:
            cor_seg = "#10b981"
            larg_seg = 100.0
            dica = f"{etapa_nome}: 100%"
        elif pct_lim > 0.0:
            cor_seg = "#3b82f6"
            larg_seg = max(18.0, pct_lim)
            dica = f"{etapa_nome}: {pct_lim:.0f}%"
        else:
            cor_seg = "transparent"
            larg_seg = 0.0
            dica = f"{etapa_nome}: 0%"

        segmentos.append(
            f'<div class="ob-stage-seg" title="{escape(dica)}">'
            f'<div class="ob-stage-fill" style="width:{larg_seg:.0f}%;background:{cor_seg};"></div>'
            f"</div>"
        )

    bloq_html = (
        f'<span class="ob-bloq-tag">{int(bloqueios)} bloq.</span>'
        if bloqueios > 0
        else ""
    )
    iniciais = iniciais_nome(mestre_nome)
    mestre_exib = (mestre_nome or "").strip() or "Sem mestre"

    html_card = (
        f'<div class="ob-card-top">'
        f'<div>'
        f'<div class="ob-card-title">{escape(nome)}</div>'
        f'<div class="ob-card-sub">{escape(subtitulo)}</div>'
        f'</div>'
        f'<span class="ob-pill {classe_pill}"><span class="ob-dot"></span>{escape(label_pill)}</span>'
        f'</div>'
        f'<div class="ob-prog-row">'
        f'<div class="ob-ring-wrap">'
        f'{anel_progresso_svg(av_real, cor_arco, 52)}'
        f'<div>'
        f'<div class="ob-pct-big">{av_real:.0f}%</div>'
        f'<div class="ob-pct-meta">Previsto {av_prev:.0f}% · Mês {int(mes_atual)}/{int(prazo_meses)}</div>'
        f'</div>'
        f'</div>'
        f'<span class="ob-orc-badge">{orc_pct:.0f}% orç.</span>'
        f'</div>'
        f'<div class="ob-stages">{"".join(segmentos)}</div>'
        f'<div class="ob-meta-footer">'
        f'<div class="ob-meta-item">'
        f'<span class="ob-avatar">{escape(iniciais)}</span>'
        f'<span>{escape(mestre_exib)} · Frente: {escape(frente_atual)}</span>'
        f'</div>'
        f'{bloq_html}'
        f'</div>'
    )
    _html(html_card)
