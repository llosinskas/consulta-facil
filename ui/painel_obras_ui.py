"""
Interface Streamlit da Página Panorâmica de Gerenciamento de Obras:
visão consolidada de todas as obras da carteira, pipeline por fase, raio-X por disciplina,
gráficos comparativos (Altair) e tabela mestre editável em lote.
"""

from datetime import datetime
from html import escape
from typing import Any, Dict, List
from uuid import uuid4

import altair as alt
import pandas as pd
import streamlit as st

from domain.obras_models import (
    GRUPOS_FASE_OBRA,
    SERVICOS_TORRE,
    STATUS_EMPREENDIMENTO,
    EmpreendimentoObra,
    LinhaAndamentoObra,
    MestreObra,
)
from services.excel_exporter import gerar_xlsx_bytes
from services.obras_engine import (
    calcular_resumo_carteira,
    gerar_pavimentos_padrao_obra,
    inicializar_matriz_torre,
    listar_andamento_todas_obras,
    montar_abas_xlsx_obras,
)
from services.obras_repository import ObrasRepository
from ui.gestao_obras_ui import _importar_estudo_para_repositorio, _page_link_seguro
from ui.styles import (
    aplicar_estilos,
    grade_cards,
    nota,
    preservar_campos,
    titulo_secao,
)


_SAUDE_CFG: Dict[str, Dict[str, str]] = {
    "No Prazo": {"badge": "🟢 No Prazo", "bg": "#dcfce7", "fg": "#166534", "border": "#86efac"},
    "Atenção": {"badge": "🟡 Atenção", "bg": "#fef3c7", "fg": "#92400e", "border": "#fcd34d"},
    "Atrasado / Bloqueado": {"badge": "🔴 Atrasado / Bloqueado", "bg": "#fee2e2", "fg": "#991b1b", "border": "#fca5a5"},
}

_FASE_CFG: Dict[str, Dict[str, str]] = {
    "Estudo & Pré-Obra": {"bg": "#eef2ff", "fg": "#3730a3", "border": "#c7d2fe", "icone": "📐"},
    "Infra & Estrutura": {"bg": "#eff6ff", "fg": "#1e40af", "border": "#bfdbfe", "icone": "🏗️"},
    "Acabamentos & Vistoria": {"bg": "#ecfdf5", "fg": "#065f46", "border": "#a7f3d0", "icone": "🎨"},
    "Entregues / Paralisadas": {"bg": "#f3f4f6", "fg": "#374151", "border": "#d1d5db", "icone": "🏁"},
}

_ORDENACOES: Dict[str, str] = {
    "criticas": "Críticas / Maior atraso primeiro",
    "maior_avanco": "Maior avanço (%)",
    "menor_avanco": "Menor avanço (%)",
    "maior_orcamento": "Maior orçamento (R$)",
    "nome": "Nome (A–Z)",
}

_TEMAS_ALTAIR: Dict[str, Dict[str, str]] = {
    "light": {
        "real": "#2563eb",
        "previsto": "#94a3b8",
        "orcado": "#f59e0b",
        "texto": "#0b0b0b",
        "texto2": "#52514e",
        "grade": "#e5e7eb",
        "base": "#cbd5e1",
    },
    "dark": {
        "real": "#3b82f6",
        "previsto": "#64748b",
        "orcado": "#fbbf24",
        "texto": "#f0efec",
        "texto2": "#c3c2b7",
        "grade": "#2c2c2a",
        "base": "#383835",
    },
}


def _tema_altair() -> Dict[str, str]:
    tipo = getattr(st.context.theme, "type", None) if hasattr(st.context, "theme") else None
    return _TEMAS_ALTAIR["dark" if tipo == "dark" else "light"]


def _fmt_num(val: Any, sufixo: str = "", casas: int = 2) -> str:
    if val is None or val == "":
        return "NA"
    try:
        v = float(val)
    except (TypeError, ValueError):
        return str(val)
    fmt = f"{v:,.{casas}f}".replace(",", "X").replace(".", ",").replace("X", ".")
    return f"{fmt} {sufixo}".strip()


def _renderizar_barra_lateral(
    repo: ObrasRepository,
    mestres: List[MestreObra],
    todos_emps: List[EmpreendimentoObra],
) -> Dict[str, str]:
    with st.sidebar:
        st.markdown("### Filtros das Obras")
        busca_txt = st.text_input(
            "Buscar por nome, SQL, endereço ou mestre",
            placeholder="Ex.: Vila Mariana, ZEU, João…",
            key="painel_filtro_texto",
        )
        grupo_sel = st.selectbox(
            "Macro-Fase",
            options=["Todos"] + list(GRUPOS_FASE_OBRA),
            index=0,
            key="painel_filtro_grupo",
        )
        saude_sel = st.selectbox(
            "Saúde da Obra",
            options=["Todas", "No Prazo", "Atenção", "Atrasado / Bloqueado"],
            index=0,
            key="painel_filtro_saude",
        )
        nomes_mestres = sorted(
            {m.nome for m in mestres if m.nome.strip()}
            | {e.mestre_nome for e in todos_emps if (e.mestre_nome or "").strip()}
        )
        mestre_sel = st.selectbox(
            "Mestre de Obras",
            options=["Todos"] + nomes_mestres,
            index=0,
            key="painel_filtro_mestre",
        )
        ordenacao_sel = st.selectbox(
            "Ordenar por",
            options=list(_ORDENACOES.keys()),
            format_func=lambda k: _ORDENACOES[k],
            index=0,
            key="painel_ordenacao",
        )

        st.divider()
        st.markdown("### 🔗 Integração e Navegação")
        if st.session_state.get("estudo_viabilidade_atual") or st.session_state.get("resultado_terreno"):
            if st.button(
                "📥 Importar / Atualizar Estudo Atual",
                type="primary",
                width="stretch",
                key="painel_btn_importar_estudo",
            ):
                emp_imp = _importar_estudo_para_repositorio(repo)
                if emp_imp is not None:
                    st.session_state["obras_emp_foco_id"] = emp_imp.id
                    st.session_state["painel_versao_editor"] = (
                        int(st.session_state.get("painel_versao_editor", 0)) + 1
                    )
                    st.session_state["obras_versao_matriz"] = (
                        int(st.session_state.get("obras_versao_matriz", 0)) + 1
                    )
                    st.session_state["painel_feedback"] = (
                        f"Empreendimento '{emp_imp.nome}' importado/atualizado ({len(emp_imp.pavimentos)} pavs)."
                    )
                    st.rerun()

        _page_link_seguro(
            "pages/3_Gestao_Obras.py",
            label="Abrir Detalhe da Torre & Mestre →",
            icon="🏗️",
        )

        with st.expander("➕ Cadastrar Nova Obra", expanded=False):
            with st.form("painel_form_nova_obra", clear_on_submit=True):
                nome_in = st.text_input("Nome da Obra *", placeholder="Ex.: Residencial Jardins")
                end_in = st.text_input("Endereço", placeholder="Rua / Av., Bairro — SP")
                sql_in = st.text_input("SQL (opcional)", placeholder="000.000.0000")
                status_in = st.selectbox("Status Inicial", options=list(STATUS_EMPREENDIMENTO), index=2)
                opcoes_m = ["Não atribuído"] + [m.nome for m in mestres]
                mestre_in = st.selectbox("Mestre de Obras", options=opcoes_m)
                eng_in = st.text_input("Engenheiro Residente", placeholder="Eng. Responsável")
                c1, c2 = st.columns(2)
                sub_in = c1.number_input("Subsolos", min_value=0, max_value=5, value=1, step=1)
                tipo_in = c2.number_input("Pav. Tipo", min_value=1, max_value=40, value=8, step=1)
                c3, c4 = st.columns(2)
                laje_in = c3.number_input("Área/laje (m²)", min_value=50.0, value=320.0, step=25.0)
                uh_in = c4.number_input("UH/tipo", min_value=0, max_value=40, value=6, step=1)
                c5, c6 = st.columns(2)
                orc_in = c5.number_input("Orçamento (R$)", min_value=0.0, value=7500000.0, step=100000.0)
                prazo_in = c6.number_input("Prazo (meses)", min_value=1, max_value=60, value=24, step=1)

                if st.form_submit_button("Cadastrar Obra", width="stretch"):
                    if not nome_in.strip():
                        st.warning("Informe o nome da obra.")
                    else:
                        pavs = gerar_pavimentos_padrao_obra(
                            num_subsolos=int(sub_in),
                            incluir_terreo=True,
                            num_pav_tipo=int(tipo_in),
                            incluir_atico=True,
                            area_laje_m2=float(laje_in),
                            uh_por_tipo=int(uh_in),
                        )
                        mestre_obj = next((m for m in mestres if m.nome == mestre_in), None)
                        nova = EmpreendimentoObra(
                            id=f"emp_{uuid4().hex[:8]}",
                            nome=nome_in.strip(),
                            endereco=end_in.strip(),
                            sqls=sql_in.strip(),
                            status_empreendimento=status_in,
                            mestre_id=mestre_obj.id if mestre_obj else None,
                            mestre_nome=mestre_obj.nome if mestre_obj else "",
                            engenheiro_responsavel=eng_in.strip(),
                            area_construida_m2=round(sum(p.area_m2 for p in pavs), 2),
                            total_unidades=sum(p.unidades for p in pavs),
                            orcamento_obra_rs=float(orc_in),
                            prazo_obra_meses=int(prazo_in),
                            pavimentos=pavs,
                            matriz_status=inicializar_matriz_torre(pavs),
                        )
                        repo.salvar_empreendimento(nova)
                        st.session_state["painel_versao_editor"] = (
                            int(st.session_state.get("painel_versao_editor", 0)) + 1
                        )
                        st.session_state["painel_feedback"] = f"Obra '{nova.nome}' cadastrada."
                        st.rerun()

    return {
        "texto": busca_txt,
        "grupo": grupo_sel,
        "saude": saude_sel,
        "mestre": mestre_sel,
        "ordenacao": ordenacao_sel,
    }


def _renderizar_pipeline_fases(linhas: List[LinhaAndamentoObra]) -> None:
    por_grupo: Dict[str, List[LinhaAndamentoObra]] = {g: [] for g in GRUPOS_FASE_OBRA}
    for ln in linhas:
        por_grupo.setdefault(ln.grupo_fase, []).append(ln)

    cols = st.columns(len(GRUPOS_FASE_OBRA), gap="medium")
    for col, grupo in zip(cols, GRUPOS_FASE_OBRA):
        cfg = _FASE_CFG[grupo]
        itens = por_grupo.get(grupo, [])
        with col:
            st.markdown(
                f'<div style="background:{cfg["bg"]};border:1px solid {cfg["border"]};border-radius:10px;'
                f'padding:8px 12px;margin-bottom:10px;display:flex;justify-content:space-between;align-items:center;">'
                f'<span style="font-weight:700;font-size:13.5px;color:{cfg["fg"]};">'
                f'{cfg["icone"]} {escape(grupo)}</span>'
                f'<span style="background:#ffffff;color:{cfg["fg"]};border:1px solid {cfg["border"]};'
                f'font-weight:700;font-size:12px;padding:1px 8px;border-radius:999px;">{len(itens)}</span>'
                f'</div>',
                unsafe_allow_html=True,
            )
            if not itens:
                st.markdown(
                    '<div style="border:1px dashed #d1d5db;border-radius:10px;padding:14px;'
                    'text-align:center;font-size:12.5px;color:#9ca3af;">Nenhuma obra nesta fase</div>',
                    unsafe_allow_html=True,
                )
                continue

            for ln in itens:
                saude = _SAUDE_CFG.get(ln.saude, _SAUDE_CFG["No Prazo"])
                av_real = max(0.0, min(100.0, ln.avanco_fisico_pct))
                av_prev = max(0.0, min(100.0, ln.avanco_previsto_pct))
                cor_barra = "#dc2626" if ln.saude == "Atrasado / Bloqueado" else ("#d97706" if ln.saude == "Atenção" else "#2563eb")
                st.markdown(
                    f'<div style="background:#ffffff;border:1px solid #e5e7eb;border-radius:10px;'
                    f'padding:11px 12px;margin-bottom:10px;">'
                    f'<div style="font-weight:650;font-size:13.5px;color:#111827;line-height:1.3;">'
                    f'{escape(ln.nome)}</div>'
                    f'<div style="margin:5px 0 6px 0;display:flex;justify-content:space-between;align-items:center;gap:6px;flex-wrap:wrap;">'
                    f'<span style="font-size:11px;color:#4b5563;">{escape(ln.status_empreendimento)}</span>'
                    f'<span style="font-size:10.5px;font-weight:650;padding:2px 7px;border-radius:999px;'
                    f'background:{saude["bg"]};color:{saude["fg"]};border:1px solid {saude["border"]};">'
                    f'{escape(saude["badge"])}</span>'
                    f'</div>'
                    f'<div style="display:flex;justify-content:space-between;font-size:11.5px;color:#374151;margin-bottom:3px;">'
                    f'<span>Real: <strong>{av_real:.1f}%</strong></span>'
                    f'<span>Prev: {av_prev:.1f}% · Mês {ln.mes_atual_obra}/{ln.prazo_obra_meses}</span>'
                    f'</div>'
                    f'<div style="position:relative;height:8px;background:#e5e7eb;border-radius:999px;overflow:hidden;">'
                    f'<div style="width:{av_real:.1f}%;height:100%;background:{cor_barra};border-radius:999px;"></div>'
                    f'<div title="Previsto {av_prev:.1f}%" style="position:absolute;top:0;bottom:0;left:{av_prev:.1f}%;'
                    f'width:2px;background:#111827;opacity:0.7;"></div>'
                    f'</div>'
                    f'<div style="font-size:11.5px;color:#4b5563;margin-top:7px;line-height:1.35;">'
                    f'<div><strong>Frente:</strong> {escape(ln.pavimento_frente_atual)}</div>'
                    f'<div><strong>Mestre:</strong> {escape(ln.mestre_nome or "Não definido")}</div>'
                    f'</div>'
                    f'<div style="display:flex;justify-content:space-between;font-size:11px;color:#6b7280;margin-top:6px;">'
                    f'<span>👷 {ln.efetivo_atual} em campo</span>'
                    f'<span>🚨 {ln.pendencias_abertas} pend. · 🟥 {ln.celulas_problema} bloq.</span>'
                    f'</div>'
                    f'</div>',
                    unsafe_allow_html=True,
                )


def _renderizar_raio_x_disciplinas(linhas: List[LinhaAndamentoObra]) -> None:
    ths_srv = "".join(
        f'<th style="padding:8px 6px;text-align:center;font-size:11.5px;background:#f8fafc;color:#1f2937;'
        f'border-bottom:2px solid #cbd5e1;min-width:94px;">{escape(rot)}</th>'
        for _, rot, _ in SERVICOS_TORRE
    )

    trs: List[str] = []
    for ln in linhas:
        saude = _SAUDE_CFG.get(ln.saude, _SAUDE_CFG["No Prazo"])
        av_real = max(0.0, min(100.0, ln.avanco_fisico_pct))
        tds_srv: List[str] = []
        for cod_srv, rot_srv, _ in SERVICOS_TORRE:
            pct = float(ln.avanco_por_servico.get(cod_srv, 0.0))
            tem_prob = cod_srv in ln.servicos_com_problema
            if tem_prob:
                bg, fg, bd = "#fee2e2", "#991b1b", "#fca5a5"
                label = f"🟥 {pct:.0f}%"
            elif pct >= 99.9:
                bg, fg, bd = "#dcfce7", "#166534", "#86efac"
                label = f"🟩 {pct:.0f}%"
            elif pct > 0.0:
                bg, fg, bd = "#dbeafe", "#1e40af", "#93c5fd"
                label = f"🟦 {pct:.0f}%"
            else:
                bg, fg, bd = "#f8fafc", "#64748b", "#e2e8f0"
                label = "⬜ 0%"

            tooltip = f"{ln.nome} · {rot_srv}: {pct:.1f}%" + (" (possui frente com 🟥 Problema)" if tem_prob else "")
            tds_srv.append(
                f'<td title="{escape(tooltip)}" style="padding:6px 4px;border-bottom:1px solid #f1f5f9;">'
                f'<div style="background:{bg};color:{fg};border:1px solid {bd};border-radius:7px;'
                f'padding:5px 4px;text-align:center;font-size:11.5px;font-weight:650;">{escape(label)}</div>'
                f'</td>'
            )

        trs.append(
            f'<tr>'
            f'<td style="padding:7px 10px;border-bottom:1px solid #f1f5f9;min-width:210px;">'
            f'<div style="font-weight:650;font-size:13px;color:#111827;">{escape(ln.nome)}</div>'
            f'<div style="font-size:11px;color:#6b7280;">SQL {escape(ln.sqls or "—")} · {escape(ln.mestre_nome or "Sem mestre")}</div>'
            f'</td>'
            f'<td style="padding:7px 8px;border-bottom:1px solid #f1f5f9;min-width:140px;">'
            f'<div style="font-size:12px;color:#1f2937;font-weight:550;">{escape(ln.status_empreendimento)}</div>'
            f'<div style="font-size:11px;color:#6b7280;">Mês {ln.mes_atual_obra}/{ln.prazo_obra_meses} · {escape(ln.pavimento_frente_atual)}</div>'
            f'</td>'
            f'<td style="padding:7px 8px;border-bottom:1px solid #f1f5f9;white-space:nowrap;">'
            f'<span style="font-size:11px;font-weight:650;padding:3px 8px;border-radius:999px;'
            f'background:{saude["bg"]};color:{saude["fg"]};border:1px solid {saude["border"]};">'
            f'{escape(saude["badge"])}</span>'
            f'</td>'
            f'<td style="padding:7px 8px;border-bottom:1px solid #f1f5f9;min-width:105px;">'
            f'<div style="font-weight:700;font-size:12.5px;color:#111827;">{av_real:.1f}% '
            f'<span style="font-weight:400;font-size:11px;color:#6b7280;">({ln.desvio_prazo_pct:+.1f} p.p.)</span></div>'
            f'<div style="height:6px;background:#e5e7eb;border-radius:999px;overflow:hidden;margin-top:3px;">'
            f'<div style="width:{av_real:.1f}%;height:100%;background:#2563eb;"></div>'
            f'</div>'
            f'</td>'
            + "".join(tds_srv)
            + '</tr>'
        )

    html_tabela = (
        '<div style="border:1px solid #e5e7eb;border-radius:12px;overflow-x:auto;background:#ffffff;margin-top:8px;">'
        '<table style="width:100%;border-collapse:collapse;">'
        '<thead><tr>'
        '<th style="padding:9px 10px;text-align:left;font-size:12px;background:#f8fafc;color:#1f2937;border-bottom:2px solid #cbd5e1;">Obra &amp; Mestre</th>'
        '<th style="padding:9px 8px;text-align:left;font-size:12px;background:#f8fafc;color:#1f2937;border-bottom:2px solid #cbd5e1;">Status / Prazo</th>'
        '<th style="padding:9px 8px;text-align:left;font-size:12px;background:#f8fafc;color:#1f2937;border-bottom:2px solid #cbd5e1;">Saúde</th>'
        '<th style="padding:9px 8px;text-align:left;font-size:12px;background:#f8fafc;color:#1f2937;border-bottom:2px solid #cbd5e1;">Avanço Geral</th>'
        f'{ths_srv}'
        '</tr></thead>'
        f'<tbody>{"".join(trs)}</tbody>'
        '</table></div>'
    )
    st.markdown(html_tabela, unsafe_allow_html=True)


def _estilo_grafico(grafico: alt.Chart, t: Dict[str, str]) -> alt.Chart:
    return (
        grafico.configure(background="transparent", font="sans-serif")
        .configure_view(stroke=None)
        .configure_axis(
            labelColor=t["texto2"],
            titleColor=t["texto2"],
            gridColor=t["grade"],
            domainColor=t["base"],
            tickColor=t["base"],
            labelFontSize=11.5,
            titleFontSize=12,
            titleFontWeight="normal",
        )
        .configure_legend(
            labelColor=t["texto2"],
            titleColor=t["texto2"],
            labelFontSize=12,
            orient="top",
            title=None,
        )
    )


def _grafico_real_vs_previsto(linhas: List[LinhaAndamentoObra], t: Dict[str, str]) -> alt.Chart:
    registros: List[Dict[str, Any]] = []
    ordem_obras = [ln.nome for ln in linhas]
    for ln in linhas:
        registros.append(
            {
                "obra": ln.nome,
                "serie": "Físico Real (%)",
                "valor": ln.avanco_fisico_pct,
                "status": ln.status_empreendimento,
                "desvio": f"{ln.desvio_prazo_pct:+.1f} p.p.",
            }
        )
        registros.append(
            {
                "obra": ln.nome,
                "serie": "Previsto pelo Prazo (%)",
                "valor": ln.avanco_previsto_pct,
                "status": ln.status_empreendimento,
                "desvio": f"{ln.desvio_prazo_pct:+.1f} p.p.",
            }
        )
    df = pd.DataFrame(registros)
    chart = (
        alt.Chart(df)
        .mark_bar(cornerRadiusEnd=3)
        .encode(
            y=alt.Y("obra:N", title=None, sort=ordem_obras, axis=alt.Axis(labelLimit=200)),
            yOffset="serie:N",
            x=alt.X("valor:Q", title="Avanço (%)", scale=alt.Scale(domain=[0, 100])),
            color=alt.Color(
                "serie:N",
                scale=alt.Scale(
                    domain=["Físico Real (%)", "Previsto pelo Prazo (%)"],
                    range=[t["real"], t["previsto"]],
                ),
            ),
            tooltip=[
                alt.Tooltip("obra:N", title="Obra"),
                alt.Tooltip("serie:N", title="Indicador"),
                alt.Tooltip("valor:Q", title="Percentual (%)", format=".1f"),
                alt.Tooltip("desvio:N", title="Desvio"),
                alt.Tooltip("status:N", title="Status"),
            ],
        )
        .properties(height=max(220, 62 * len(linhas)))
    )
    return _estilo_grafico(chart, t)


def _grafico_fisico_vs_orcamento(linhas: List[LinhaAndamentoObra], t: Dict[str, str]) -> alt.Chart:
    registros: List[Dict[str, Any]] = []
    ordem_obras = [ln.nome for ln in linhas]
    for ln in linhas:
        registros.append(
            {
                "obra": ln.nome,
                "serie": "Físico Executado (%)",
                "valor": ln.avanco_fisico_pct,
                "desvio_fin": f"{ln.desvio_custo_fisico_pct:+.1f} p.p.",
            }
        )
        registros.append(
            {
                "obra": ln.nome,
                "serie": "Orçamento Consumido (%)",
                "valor": min(150.0, ln.consumo_orcamento_pct),
                "desvio_fin": f"{ln.desvio_custo_fisico_pct:+.1f} p.p.",
            }
        )
    df = pd.DataFrame(registros)
    max_x = max(100.0, float(df["valor"].max())) if not df.empty else 100.0
    chart = (
        alt.Chart(df)
        .mark_bar(cornerRadiusEnd=3)
        .encode(
            y=alt.Y("obra:N", title=None, sort=ordem_obras, axis=alt.Axis(labelLimit=200)),
            yOffset="serie:N",
            x=alt.X("valor:Q", title="Execução (%)", scale=alt.Scale(domain=[0, max_x])),
            color=alt.Color(
                "serie:N",
                scale=alt.Scale(
                    domain=["Físico Executado (%)", "Orçamento Consumido (%)"],
                    range=[t["real"], t["orcado"]],
                ),
            ),
            tooltip=[
                alt.Tooltip("obra:N", title="Obra"),
                alt.Tooltip("serie:N", title="Indicador"),
                alt.Tooltip("valor:Q", title="Percentual (%)", format=".1f"),
                alt.Tooltip("desvio_fin:N", title="Consumo - Físico"),
            ],
        )
        .properties(height=max(220, 62 * len(linhas)))
    )
    return _estilo_grafico(chart, t)


def renderizar_pagina_gerenciamento_obras() -> None:
    """Renderiza a página panorâmica com todas as obras e o andamento físico e financeiro."""
    aplicar_estilos()
    preservar_campos("apv_")
    preservar_campos("viab_")
    st.session_state.setdefault("painel_versao_editor", 0)
    st.session_state.setdefault("obras_versao_matriz", 0)

    repo = ObrasRepository()
    repo.garantir_dados_exemplo()

    mestres = repo.listar_mestres()
    todos_emps = repo.listar_empreendimentos()
    todas_pendencias = repo.listar_pendencias()
    todos_diarios = repo.listar_diarios()

    st.markdown("## Gerenciamento de Obras — Visão Geral da Carteira")
    st.caption(
        "Acompanhe em um único painel todas as obras, a fase atual de cada empreendimento, "
        "o andamento físico por disciplina, o consumo orçamentário e o ritmo frente ao prazo."
    )

    feedback = st.session_state.pop("painel_feedback", None)
    if feedback:
        st.success(feedback)

    filtros = _renderizar_barra_lateral(repo, mestres, todos_emps)

    if not todos_emps:
        nota(
            "Nenhuma obra cadastrada ainda. Use a barra lateral para cadastrar uma obra ou importar um estudo.",
            "warn",
        )
        if st.button("🔄 Restaurar Obras de Exemplo", key="painel_btn_restaurar_vazio"):
            repo.restaurar_exemplos_demo()
            st.rerun()
        return

    resumo_global = calcular_resumo_carteira(todos_emps, mestres, todas_pendencias, todos_diarios)
    linhas = listar_andamento_todas_obras(
        empreendimentos=todos_emps,
        mestres=mestres,
        pendencias=todas_pendencias,
        diarios=todos_diarios,
        filtro_texto=filtros["texto"],
        filtro_grupo_fase=filtros["grupo"],
        filtro_saude=filtros["saude"],
        filtro_mestre=filtros["mestre"],
        ordenacao=filtros["ordenacao"],
    )

    # -----------------------------------------------------------------------
    # 1. KPIs Executivos Consolidados
    # -----------------------------------------------------------------------
    titulo_secao(
        "Resumo Executivo da Carteira",
        "Indicadores consolidados de todas as obras registradas.",
    )

    inds = list(resumo_global.indicadores_por_obra.values())
    qtd_ok = sum(1 for i in inds if i.saude == "No Prazo")
    qtd_at = sum(1 for i in inds if i.saude == "Atenção")
    qtd_bl = sum(1 for i in inds if i.saude == "Atrasado / Bloqueado")
    pct_orc = (
        (resumo_global.custo_realizado_total_rs / resumo_global.orcamento_total_rs) * 100.0
        if resumo_global.orcamento_total_rs > 0
        else 0.0
    )

    grade_cards(
        [
            (
                "Total de Obras",
                f"{resumo_global.total_empreendimentos} obras",
                f"{resumo_global.em_obra} em obra · {resumo_global.pre_obra_ou_estudo} pré-obra · {resumo_global.concluidos} entregue(s)",
            ),
            (
                "Andamento Físico Geral",
                _fmt_num(resumo_global.avanco_medio_ponderado_pct, "%", 1),
                "Média ponderada por área construída",
            ),
            (
                "Saúde da Carteira",
                f"🟢 {qtd_ok} · 🟡 {qtd_at} · 🔴 {qtd_bl}",
                "No prazo / Atenção / Atrasado ou bloqueado",
            ),
            (
                "Execução Orçamentária",
                f"R$ {_fmt_num(resumo_global.custo_realizado_total_rs / 1e6, 'mi', 2)}",
                f"de R$ {_fmt_num(resumo_global.orcamento_total_rs / 1e6, 'mi', 2)} ({pct_orc:.1f}%)",
            ),
            (
                "Canteiros Hoje",
                f"{resumo_global.efetivo_campo_total} profissionais",
                f"{resumo_global.pendencias_abertas_total} pendência(s) ({resumo_global.pendencias_criticas_total} crítica(s))",
            ),
        ]
    )

    if not linhas:
        nota(
            "Nenhuma obra encontrada para os filtros selecionados na barra lateral. "
            "Limpe os filtros para visualizar toda a carteira.",
            "warn",
        )
        return

    # -----------------------------------------------------------------------
    # 2. Quadro Panorâmico por Fase (Estilo Trello — 4 Colunas)
    # -----------------------------------------------------------------------
    titulo_secao(
        f"Andamento por Fase ({len(linhas)} obra(s) exibida(s))",
        "Distribuição visual das obras por etapa do ciclo construtivo, com marcador vertical do prazo previsto.",
    )
    _renderizar_pipeline_fases(linhas)

    # -----------------------------------------------------------------------
    # 3. Raio-X Comparativo por Disciplina (Obras × 7 Serviços)
    # -----------------------------------------------------------------------
    titulo_secao(
        "Raio-X Comparativo de Andamento por Disciplina",
        "Percentual executado de cada serviço por obra e destaque automático (🟥) para frentes bloqueadas.",
    )
    _renderizar_raio_x_disciplinas(linhas)

    st.write("")
    nomes_linhas = {
        ln.empreendimento_id: f"{ln.nome} ({ln.avanco_fisico_pct:.1f}% · {ln.saude})"
        for ln in linhas
    }
    ca1, ca2 = st.columns([1.8, 1.3], vertical_alignment="bottom")
    emp_abrir_id = ca1.selectbox(
        "Selecionar obra para detalhar na Matriz da Torre por Pavimento",
        options=[ln.empreendimento_id for ln in linhas],
        format_func=lambda eid: nomes_linhas[eid],
        key="painel_sel_abrir_torre",
    )
    if ca2.button(
        "🔍 Abrir Matriz da Torre por Pavimento & Mestre desta Obra",
        type="primary",
        width="stretch",
        key="painel_btn_abrir_torre",
    ):
        st.session_state["obras_emp_foco_id"] = emp_abrir_id
        st.session_state["obras_versao_matriz"] = (
            int(st.session_state.get("obras_versao_matriz", 0)) + 1
        )
        try:
            st.switch_page("pages/3_Gestao_Obras.py")
        except Exception:
            st.info(
                "Obra selecionada! Abra a página 'Gestão de Obras' no menu lateral para editar a torre."
            )

    # -----------------------------------------------------------------------
    # 4. Gráficos Comparativos de Andamento (Altair)
    # -----------------------------------------------------------------------
    titulo_secao(
        "Comparativo Visual de Ritmo e Orçamento",
        "Compara o avanço físico real com o ritmo esperado do prazo e com o percentual financeiro consumido.",
    )
    tema = _tema_altair()
    cg1, cg2 = st.columns(2, gap="large")
    with cg1:
        st.markdown("**Avanço Físico Real (%) × Previsto pelo Prazo (%)**")
        st.altair_chart(_grafico_real_vs_previsto(linhas, tema), width="stretch", theme=None)
    with cg2:
        st.markdown("**Avanço Físico Executado (%) × Orçamento Consumido (%)**")
        st.altair_chart(_grafico_fisico_vs_orcamento(linhas, tema), width="stretch", theme=None)

    # -----------------------------------------------------------------------
    # 5. Tabela Mestre Editável em Lote + Exportação Excel
    # -----------------------------------------------------------------------
    titulo_secao(
        "Atualização Rápida da Carteira & Exportação",
        "Edite status, responsável, mês atual, prazo ou custo realizado diretamente na tabela abaixo.",
    )

    opcoes_mestre_ed = ["Não definido"] + sorted(
        {m.nome for m in mestres if m.nome.strip()}
        | {e.mestre_nome for e in todos_emps if (e.mestre_nome or "").strip()}
    )
    emp_por_id = {e.id: e for e in todos_emps}
    df_ed_base = pd.DataFrame(
        [
            {
                "ID": ln.empreendimento_id,
                "Obra": ln.nome,
                "Status": ln.status_empreendimento,
                "Mestre": ln.mestre_nome or "Não definido",
                "Engenheiro": ln.engenheiro_responsavel,
                "Mês Atual": int(ln.mes_atual_obra),
                "Prazo (meses)": int(ln.prazo_obra_meses),
                "Realizado (R$)": float(ln.custo_realizado_rs),
                "Avanço (%)": float(ln.avanco_fisico_pct),
            }
            for ln in linhas
        ]
    )

    versao_ed = int(st.session_state.get("painel_versao_editor", 0))
    df_editado = st.data_editor(
        df_ed_base,
        hide_index=True,
        width="stretch",
        column_config={
            "ID": None,
            "Obra": st.column_config.TextColumn("Obra", disabled=True),
            "Status": st.column_config.SelectboxColumn(
                "Status",
                options=list(STATUS_EMPREENDIMENTO),
                required=True,
            ),
            "Mestre": st.column_config.SelectboxColumn(
                "Mestre",
                options=opcoes_mestre_ed,
                required=True,
            ),
            "Engenheiro": st.column_config.TextColumn("Engenheiro"),
            "Mês Atual": st.column_config.NumberColumn("Mês Atual", min_value=0, max_value=72, step=1),
            "Prazo (meses)": st.column_config.NumberColumn("Prazo (meses)", min_value=1, max_value=72, step=1),
            "Realizado (R$)": st.column_config.NumberColumn("Realizado (R$)", min_value=0.0, step=50000.0, format="R$ %.0f"),
            "Avanço (%)": st.column_config.NumberColumn("Avanço (%)", disabled=True, format="%.1f%%"),
        },
        key=f"painel_editor_obras_{versao_ed}",
    )

    mestre_id_por_nome = {m.nome: m.id for m in mestres}
    houve_alteracao = False
    for _, row_ed in df_editado.iterrows():
        eid = str(row_ed["ID"])
        emp_orig = emp_por_id.get(eid)
        if emp_orig is None:
            continue
        novo_st = str(row_ed["Status"])
        novo_m_nome = "" if str(row_ed["Mestre"]) == "Não definido" else str(row_ed["Mestre"])
        novo_eng = str(row_ed["Engenheiro"] or "").strip()
        novo_mes = int(row_ed["Mês Atual"] or 0)
        novo_prazo = max(1, int(row_ed["Prazo (meses)"] or 1))
        novo_realizado = float(row_ed["Realizado (R$)"] or 0.0)

        if (
            emp_orig.status_empreendimento != novo_st
            or (emp_orig.mestre_nome or "") != novo_m_nome
            or (emp_orig.engenheiro_responsavel or "") != novo_eng
            or int(emp_orig.mes_atual_obra) != novo_mes
            or int(emp_orig.prazo_obra_meses) != novo_prazo
            or abs(float(emp_orig.custo_realizado_rs) - novo_realizado) > 0.01
        ):
            emp_orig.status_empreendimento = novo_st
            emp_orig.mestre_nome = novo_m_nome
            emp_orig.mestre_id = mestre_id_por_nome.get(novo_m_nome) if novo_m_nome else None
            emp_orig.engenheiro_responsavel = novo_eng
            emp_orig.mes_atual_obra = novo_mes
            emp_orig.prazo_obra_meses = novo_prazo
            emp_orig.custo_realizado_rs = novo_realizado
            emp_orig.atualizado_em = datetime.now().strftime("%Y-%m-%d %H:%M")
            repo.salvar_empreendimento(emp_orig)
            houve_alteracao = True

    if houve_alteracao:
        st.session_state["painel_versao_editor"] = versao_ed + 1
        st.session_state["painel_feedback"] = "Alterações salvas na carteira de obras."
        st.rerun()

    st.write("")
    abas_xlsx = montar_abas_xlsx_obras(
        empreendimentos=todos_emps,
        mestres=mestres,
        pendencias=todas_pendencias,
        diarios=todos_diarios,
        emp_foco_id=emp_abrir_id,
    )
    xlsx_bytes = gerar_xlsx_bytes(abas_xlsx)
    st.download_button(
        "📥 Baixar Planilha Gerencial de Todas as Obras (.xlsx)",
        data=xlsx_bytes,
        file_name="CARTEIRA_GERENCIAMENTO_OBRAS.xlsx",
        mime="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        type="primary",
        width="stretch",
        key="painel_btn_download_xlsx",
    )
