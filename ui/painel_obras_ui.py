"""
Interface Streamlit da Tela de Cards das Obras (Gerenciamento de Obras):
- 4 indicadores principais da carteira
- Barra de filtros rápidos por pílulas e busca direto na tela
- Galeria de Cards modernos por obra (Anel SVG, 7 etapas construtivas, avatar do mestre e ações diretas)
- Análise comparativa (Altair + tabela por etapa) e exportação .xlsx em expander recolhido
"""

from html import escape
from typing import Any, Dict, List

import altair as alt
import pandas as pd
import streamlit as st

from domain.obras_models import (
    SERVICOS_TORRE,
    EmpreendimentoObra,
    LinhaAndamentoObra,
    MestreObra,
)
from services.excel_exporter import gerar_xlsx_bytes
from services.obras_engine import (
    calcular_resumo_carteira,
    listar_andamento_todas_obras,
    montar_abas_xlsx_obras,
)
from services.obras_repository import ObrasRepository
from ui.gestao_obras_ui import (
    _importar_estudo_para_repositorio,
    _page_link_seguro,
    abrir_modal_apagar_obra,
    abrir_modal_editar_obra,
    abrir_modal_nova_obra,
)
from ui.styles import (
    aplicar_estilos,
    cartao_obra_moderno,
    grade_cards,
    nota,
    preservar_campos,
    titulo_secao,
)


_ORDENACOES: Dict[str, str] = {
    "criticas": "Críticas / Maior atraso",
    "maior_avanco": "Maior avanço (%)",
    "menor_avanco": "Menor avanço (%)",
    "maior_orcamento": "Maior orçamento (R$)",
    "nome": "Nome (A–Z)",
}

_PILULAS_FILTRO: List[str] = ["Todas", "Em Obra", "Pré-Obra", "No Prazo", "Com Alerta"]

_TEMAS_ALTAIR: Dict[str, Dict[str, str]] = {
    "light": {
        "real": "#2563eb",
        "previsto": "#cbd5e1",
        "texto": "#0b0b0b",
        "texto2": "#52514e",
        "grade": "#e5e7eb",
        "base": "#cbd5e1",
    },
    "dark": {
        "real": "#3b82f6",
        "previsto": "#64748b",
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
    mestres: List[MestreObra],
    todos_emps: List[EmpreendimentoObra],
) -> str:
    with st.sidebar:
        st.markdown("### Visão")
        nomes_mestres = sorted(
            {m.nome for m in mestres if m.nome.strip()}
            | {e.mestre_nome for e in todos_emps if (e.mestre_nome or "").strip()}
        )
        mestre_sel = st.selectbox(
            "Filtrar por Mestre",
            options=["Todos"] + nomes_mestres,
            index=0,
            key="painel_filtro_mestre",
        )
        st.divider()
        _page_link_seguro(
            "pages/3_Gestao_Obras.py",
            label="Abrir Torre & Mestre →",
            icon="🏗️",
        )
    return mestre_sel


def _renderizar_cartoes_obras(linhas: List[LinhaAndamentoObra]) -> None:
    """Renderiza galeria visual moderna (2 cards por linha) com ações diretas."""
    for idx in range(0, len(linhas), 2):
        par = linhas[idx : idx + 2]
        cols = st.columns(2, gap="medium")
        for col, ln in zip(cols, par):
            etapas_info = [
                (
                    rot,
                    float(ln.avanco_por_servico.get(cod, 0.0)),
                    cod in ln.servicos_com_problema,
                )
                for cod, rot, _ in SERVICOS_TORRE
            ]
            with col:
                with st.container(border=True):
                    cartao_obra_moderno(
                        nome=ln.nome,
                        subtitulo=ln.status_empreendimento,
                        saude=ln.saude,
                        avanco_real_pct=ln.avanco_fisico_pct,
                        avanco_previsto_pct=ln.avanco_previsto_pct,
                        mes_atual=ln.mes_atual_obra,
                        prazo_meses=ln.prazo_obra_meses,
                        mestre_nome=ln.mestre_nome,
                        frente_atual=ln.pavimento_frente_atual,
                        orcamento_pct=ln.consumo_orcamento_pct,
                        bloqueios=ln.celulas_problema,
                        etapas_info=etapas_info,
                    )

                    b1, b2, b3 = st.columns([1.45, 0.85, 0.85])
                    if b1.button(
                        "Abrir Torre →",
                        type="primary",
                        width="stretch",
                        key=f"painel_abrir_{ln.empreendimento_id}",
                    ):
                        st.session_state["obras_emp_foco_id"] = ln.empreendimento_id
                        st.session_state["obras_versao_matriz"] = (
                            int(st.session_state.get("obras_versao_matriz", 0)) + 1
                        )
                        try:
                            st.switch_page("pages/3_Gestao_Obras.py")
                        except Exception:
                            st.info(
                                "Obra selecionada! Abra 'Gestão de Obras' no menu lateral para editar a torre."
                            )
                    if b2.button(
                        "Editar",
                        width="stretch",
                        key=f"painel_editar_{ln.empreendimento_id}",
                    ):
                        abrir_modal_editar_obra(ln.empreendimento_id)
                    if b3.button(
                        "Apagar",
                        width="stretch",
                        key=f"painel_apagar_{ln.empreendimento_id}",
                    ):
                        abrir_modal_apagar_obra(ln.empreendimento_id)


def _renderizar_raio_x_disciplinas(linhas: List[LinhaAndamentoObra]) -> None:
    ths_srv = "".join(
        f'<th style="padding:8px 6px;text-align:center;font-size:11.5px;background:#f8fafc;color:#334155;'
        f'border-bottom:2px solid #e2e8f0;min-width:90px;">{escape(rot)}</th>'
        for _, rot, _ in SERVICOS_TORRE
    )

    trs: List[str] = []
    for ln in linhas:
        tds_srv: List[str] = []
        for cod_srv, rot_srv, _ in SERVICOS_TORRE:
            pct = float(ln.avanco_por_servico.get(cod_srv, 0.0))
            tem_prob = cod_srv in ln.servicos_com_problema
            if tem_prob:
                bg, fg, bd = "rgba(239,68,68,0.12)", "#991b1b", "rgba(239,68,68,0.30)"
                label = f"{pct:.0f}% !"
            elif pct >= 99.9:
                bg, fg, bd = "rgba(16,185,129,0.12)", "#065f46", "rgba(16,185,129,0.30)"
                label = "100%"
            elif pct > 0.0:
                bg, fg, bd = "rgba(37,99,235,0.10)", "#1e40af", "rgba(37,99,235,0.28)"
                label = f"{pct:.0f}%"
            else:
                bg, fg, bd = "#f8fafc", "#64748b", "#e2e8f0"
                label = "0%"

            tooltip = f"{ln.nome} · {rot_srv}: {pct:.1f}%" + (" (bloqueado)" if tem_prob else "")
            tds_srv.append(
                f'<td title="{escape(tooltip)}" style="padding:6px 4px;border-bottom:1px solid #f1f5f9;">'
                f'<div style="background:{bg};color:{fg};border:1px solid {bd};border-radius:8px;'
                f'padding:5px 4px;text-align:center;font-size:11.5px;font-weight:650;">{escape(label)}</div>'
                f'</td>'
            )

        trs.append(
            f'<tr>'
            f'<td style="padding:7px 10px;border-bottom:1px solid #f1f5f9;min-width:190px;">'
            f'<div style="font-weight:650;font-size:13px;color:#0f172a;">{escape(ln.nome)}</div>'
            f'</td>'
            f'<td style="padding:7px 8px;border-bottom:1px solid #f1f5f9;font-weight:700;font-size:12.5px;color:#0f172a;">'
            f'{ln.avanco_fisico_pct:.0f}%</td>'
            + "".join(tds_srv)
            + '</tr>'
        )

    html_tabela = (
        '<div class="vb-table-wrap">'
        '<table style="width:100%;border-collapse:collapse;">'
        '<thead><tr>'
        '<th style="padding:9px 10px;text-align:left;font-size:12px;background:#f8fafc;color:#334155;border-bottom:2px solid #e2e8f0;">Obra</th>'
        '<th style="padding:9px 8px;text-align:left;font-size:12px;background:#f8fafc;color:#334155;border-bottom:2px solid #e2e8f0;">Geral</th>'
        f'{ths_srv}'
        '</tr></thead>'
        f'<tbody>{"".join(trs)}</tbody>'
        '</table></div>'
    )
    st.markdown(html_tabela, unsafe_allow_html=True)


def _estilo_grafico(grafico: alt.Chart, t: Dict[str, str]) -> alt.Chart:
    return (
        grafico.configure(background="transparent", font="Plus Jakarta Sans, sans-serif")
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
                "serie": "Avanço Real (%)",
                "valor": ln.avanco_fisico_pct,
                "status": ln.status_empreendimento,
            }
        )
        registros.append(
            {
                "obra": ln.nome,
                "serie": "Previsto (%)",
                "valor": ln.avanco_previsto_pct,
                "status": ln.status_empreendimento,
            }
        )
    df = pd.DataFrame(registros)
    chart = (
        alt.Chart(df)
        .mark_bar(cornerRadiusEnd=4)
        .encode(
            y=alt.Y("obra:N", title=None, sort=ordem_obras, axis=alt.Axis(labelLimit=220)),
            yOffset="serie:N",
            x=alt.X("valor:Q", title="Avanço (%)", scale=alt.Scale(domain=[0, 100])),
            color=alt.Color(
                "serie:N",
                scale=alt.Scale(
                    domain=["Avanço Real (%)", "Previsto (%)"],
                    range=[t["real"], t["previsto"]],
                ),
            ),
            tooltip=[
                alt.Tooltip("obra:N", title="Obra"),
                alt.Tooltip("serie:N", title="Indicador"),
                alt.Tooltip("valor:Q", title="Percentual (%)", format=".1f"),
                alt.Tooltip("status:N", title="Status"),
            ],
        )
        .properties(height=max(200, 56 * len(linhas)))
    )
    return _estilo_grafico(chart, t)


def renderizar_pagina_gerenciamento_obras() -> None:
    """Renderiza a Tela de Cards das Obras moderna estilo SaaS."""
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

    tem_estudo = bool(
        st.session_state.get("estudo_viabilidade_atual") or st.session_state.get("resultado_terreno")
    )
    if tem_estudo:
        ctop_tit, ctop_imp, ctop_nova = st.columns([2.3, 1.0, 0.9], vertical_alignment="center")
        if ctop_imp.button(
            "Importar Estudo",
            width="stretch",
            key="painel_btn_importar_topo",
        ):
            emp_imp = _importar_estudo_para_repositorio(repo)
            if emp_imp is not None:
                st.session_state["obras_emp_foco_id"] = emp_imp.id
                st.session_state["painel_feedback"] = f"Obra '{emp_imp.nome}' importada."
                st.rerun()
    else:
        ctop_tit, ctop_nova = st.columns([3.1, 0.9], vertical_alignment="center")

    with ctop_tit:
        st.markdown("## Gerenciamento de Obras")
        st.caption("Acompanhamento visual de todas as obras, avanço físico e status da carteira.")
    if ctop_nova.button("+ Nova Obra", type="primary", width="stretch", key="painel_btn_nova_obra"):
        abrir_modal_nova_obra()

    for chave_fb in ("painel_feedback", "obras_modal_feedback"):
        feedback = st.session_state.pop(chave_fb, None)
        if feedback:
            st.success(feedback)

    mestre_sel = _renderizar_barra_lateral(mestres, todos_emps)

    if not todos_emps:
        nota("Nenhuma obra cadastrada. Crie uma nova obra ou restaure os exemplos.", "warn")
        if st.button("Restaurar Obras de Exemplo", key="painel_btn_restaurar_vazio"):
            repo.restaurar_exemplos_demo()
            st.rerun()
        return

    resumo_global = calcular_resumo_carteira(todos_emps, mestres, todas_pendencias, todos_diarios)

    # -----------------------------------------------------------------------
    # 4 Indicadores Principais da Carteira
    # -----------------------------------------------------------------------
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
                "Obras Ativas",
                f"{resumo_global.em_obra} em obra",
                f"{resumo_global.total_empreendimentos} cadastradas",
            ),
            (
                "Avanço Médio",
                f"{resumo_global.avanco_medio_ponderado_pct:.0f}%",
                "Média ponderada por área",
            ),
            (
                "Saúde da Carteira",
                f"{qtd_ok} no prazo · {qtd_at} atenção · {qtd_bl} alerta",
                "Distribuição de prazos e bloqueios",
            ),
            (
                "Orçamento Consumido",
                f"{pct_orc:.0f}%",
                f"R$ {_fmt_num(resumo_global.custo_realizado_total_rs / 1e6, 'mi', 1)} de R$ {_fmt_num(resumo_global.orcamento_total_rs / 1e6, 'mi', 1)}",
            ),
        ]
    )

    # -----------------------------------------------------------------------
    # Barra de Filtros Rápidos direto na Tela
    # -----------------------------------------------------------------------
    st.write("")
    f_pills_col, f_busca_col, f_ord_col = st.columns([2.2, 1.15, 1.05], vertical_alignment="center")
    with f_pills_col:
        if hasattr(st, "pills"):
            pilula_sel = st.pills(
                "Filtro rápido",
                options=_PILULAS_FILTRO,
                default="Todas",
                label_visibility="collapsed",
                key="painel_pilula_rapida",
            )
        else:
            pilula_sel = st.radio(
                "Filtro rápido",
                options=_PILULAS_FILTRO,
                horizontal=True,
                label_visibility="collapsed",
                key="painel_pilula_rapida",
            )
    pilula_ativa = pilula_sel or "Todas"

    busca_inline = f_busca_col.text_input(
        "Buscar",
        placeholder="Buscar obra, bairro ou mestre…",
        label_visibility="collapsed",
        key="painel_busca_inline",
    )
    ordenacao_sel = f_ord_col.selectbox(
        "Ordenar",
        options=list(_ORDENACOES.keys()),
        format_func=lambda k: _ORDENACOES[k],
        index=0,
        label_visibility="collapsed",
        key="painel_ordenacao",
    )

    filtro_grupo_arg = "Estudo & Pré-Obra" if pilula_ativa == "Pré-Obra" else "Todos"
    filtro_saude_arg = "No Prazo" if pilula_ativa == "No Prazo" else "Todas"

    linhas = listar_andamento_todas_obras(
        empreendimentos=todos_emps,
        mestres=mestres,
        pendencias=todas_pendencias,
        diarios=todos_diarios,
        filtro_texto=busca_inline,
        filtro_grupo_fase=filtro_grupo_arg,
        filtro_saude=filtro_saude_arg,
        filtro_mestre=mestre_sel,
        ordenacao=ordenacao_sel,
    )

    if pilula_ativa == "Em Obra":
        linhas = [ln for ln in linhas if ln.grupo_fase in ("Infra & Estrutura", "Acabamentos & Vistoria")]
    elif pilula_ativa == "Com Alerta":
        linhas = [ln for ln in linhas if ln.saude in ("Atenção", "Atrasado / Bloqueado")]

    if not linhas:
        nota("Nenhuma obra encontrada para os filtros selecionados.", "warn")
        return

    # -----------------------------------------------------------------------
    # Galeria de Cards das Obras
    # -----------------------------------------------------------------------
    titulo_secao(f"Obras ({len(linhas)})")
    _renderizar_cartoes_obras(linhas)

    # -----------------------------------------------------------------------
    # Análise Comparativa e Exportação (Recolhidos por Padrão)
    # -----------------------------------------------------------------------
    st.write("")
    with st.expander("Análise comparativa e exportação (.xlsx)", expanded=False):
        st.altair_chart(_grafico_real_vs_previsto(linhas, _tema_altair()), width="stretch", theme=None)
        st.write("")
        _renderizar_raio_x_disciplinas(linhas)
        st.write("")
        abas_xlsx = montar_abas_xlsx_obras(
            empreendimentos=todos_emps,
            mestres=mestres,
            pendencias=todas_pendencias,
            diarios=todos_diarios,
            emp_foco_id=linhas[0].empreendimento_id,
        )
        xlsx_bytes = gerar_xlsx_bytes(abas_xlsx)
        st.download_button(
            "Baixar Planilha (.xlsx)",
            data=xlsx_bytes,
            file_name="CARTEIRA_GERENCIAMENTO_OBRAS.xlsx",
            mime="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
            type="primary",
            width="stretch",
            key="painel_btn_download_xlsx",
        )
