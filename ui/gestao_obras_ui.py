"""
Interface Streamlit da Ideia 3 — Gestão de Obras e Mestre:
- Carteira de Empreendimentos com status e semáforo de saúde
- Mapa Visual da Torre por Pavimento (Matriz Pavimento × Serviço) + atualização em lote
- Central do Mestre (Pendências por andar, carga por mestre, diário de efetivo/clima e exportação .xlsx/JSON)
"""

from datetime import date, datetime
from html import escape
from typing import Any, Dict, List, Optional
from uuid import uuid4

import pandas as pd
import streamlit as st

from domain.obras_models import (
    CLIMAS_DIARIO,
    PRIORIDADES_PENDENCIA,
    SERVICOS_TORRE,
    STATUS_CELULA_TORRE,
    STATUS_EMPREENDIMENTO,
    STATUS_PENDENCIA,
    EmpreendimentoObra,
    IndicadoresObra,
    MestreObra,
    PendenciaCampo,
    RegistroDiarioMestre,
    codigo_para_rotulo_celula,
    nome_servico_torre,
    rotulo_para_codigo_celula,
    rotulos_status_celula,
)
from services.excel_exporter import gerar_xlsx_bytes
from services.financeiro_cronograma_engine import calcular_retorno_financeiro_e_cronograma
from services.obras_engine import (
    aplicar_status_em_lote,
    calcular_resumo_carteira,
    criar_empreendimento_de_viabilidade,
    gerar_pavimentos_padrao_obra,
    inicializar_matriz_torre,
    montar_abas_xlsx_obras,
)
from services.obras_repository import ObrasRepository
from services.quadro_areas_engine import (
    calcular_quadro_areas,
    distribuir_areas_automaticas_por_terreno,
)
from services.viabilidade_bridge import calcular_indices_legais, extrair_entrada_geo
from ui.styles import (
    aplicar_estilos,
    cabecalho_terreno,
    grade_cards,
    nota,
    preservar_campos,
    tabela,
    titulo_secao,
)


_ESTILO_CELULA_TORRE: Dict[str, Dict[str, str]] = {
    "PENDENTE": {"bg": "#f8fafc", "border": "#e2e8f0", "text": "#64748b", "curto": "⬜ Pendente"},
    "COM_MESTRE": {"bg": "#dbeafe", "border": "#93c5fd", "text": "#1e40af", "curto": "🟦 Com Mestre"},
    "VISTORIA": {"bg": "#fef3c7", "border": "#fcd34d", "text": "#92400e", "curto": "🟨 Vistoria"},
    "CONCLUIDO": {"bg": "#dcfce7", "border": "#86efac", "text": "#166534", "curto": "🟩 Concluído"},
    "PROBLEMA": {"bg": "#fee2e2", "border": "#fca5a5", "text": "#991b1b", "curto": "🟥 Problema"},
}

_SAUDE_VISUAL: Dict[str, Dict[str, str]] = {
    "No Prazo": {"badge": "🟢 No Prazo", "bg": "#dcfce7", "fg": "#166534", "border": "#86efac"},
    "Atenção": {"badge": "🟡 Atenção", "bg": "#fef3c7", "fg": "#92400e", "border": "#fcd34d"},
    "Atrasado / Bloqueado": {"badge": "🔴 Atrasado / Bloqueado", "bg": "#fee2e2", "fg": "#991b1b", "border": "#fca5a5"},
}


def _fmt_num(val: Any, sufixo: str = "", casas: int = 2) -> str:
    if val is None or val == "":
        return "NA"
    try:
        v = float(val)
    except (TypeError, ValueError):
        return str(val)
    fmt = f"{v:,.{casas}f}".replace(",", "X").replace(".", ",").replace("X", ".")
    return f"{fmt} {sufixo}".strip()


def _page_link_seguro(destino: str, label: str, icon: str = "") -> None:
    """Renderiza `st.page_link` em apps multipágina, com fallback em execução isolada."""
    try:
        st.page_link(destino, label=label, icon=icon or None)
    except Exception:
        st.caption(f"{icon} {label}".strip())


def _importar_estudo_para_repositorio(repo: ObrasRepository) -> Optional[EmpreendimentoObra]:
    """
    Constrói ou atualiza um `EmpreendimentoObra` a partir do estudo de viabilidade ativo
    ou do terreno consultado no `st.session_state`.
    """
    estudo = st.session_state.get("estudo_viabilidade_atual")
    if isinstance(estudo, dict) and estudo.get("entrada") and estudo.get("quadro"):
        entrada = estudo["entrada"]
        indices = estudo["indices"]
        quadro = estudo["quadro"]
        fin_cron = estudo.get("fin_cron")
        sistema = estudo.get("sistema_construtivo") or "Alvenaria Estrutural"
        nome = estudo.get("nome") or ""
    else:
        resultado = st.session_state.get("resultado_terreno")
        if resultado is None:
            return None
        entrada = extrair_entrada_geo(resultado)
        indices = calcular_indices_legais(entrada, "EHIS_COTA")
        cota_ref = float(entrada.cota_terreno_m or 784.4)
        pavs = distribuir_areas_automaticas_por_terreno(indices, cota_terreno_m=cota_ref)
        quadro = calcular_quadro_areas(pavs, indices, cota_terreno_m=cota_ref)
        sistema = "Alvenaria Estrutural"
        fin_cron = calcular_retorno_financeiro_e_cronograma(entrada, indices, quadro, sistema)
        nome = f"Estudo {' + '.join(entrada.sqls[:2])}" if entrada.sqls else "Estudo GeoSampa"

    sqls_txt = " + ".join(entrada.sqls) if entrada.sqls else ""
    existente = repo.buscar_por_sql_ou_nome(sqls=sqls_txt, nome=nome)
    emp = criar_empreendimento_de_viabilidade(
        nome=nome,
        entrada=entrada,
        indices=indices,
        quadro=quadro,
        fin_cron=fin_cron,
        sistema_construtivo=sistema,
        emp_existente=existente,
    )
    repo.salvar_empreendimento(emp)
    return emp


def _renderizar_barra_lateral(
    repo: ObrasRepository,
    mestres: List[MestreObra],
    todos_emps: List[EmpreendimentoObra],
) -> tuple[str, str]:
    with st.sidebar:
        st.markdown("### Filtros da Carteira")
        status_filtro = st.selectbox(
            "Filtrar por Status",
            options=["Todos"] + list(STATUS_EMPREENDIMENTO),
            index=0,
            key="obras_filtro_status",
        )

        nomes_mestres = sorted(
            {
                m.nome
                for m in mestres
                if m.nome.strip()
            }
            | {
                e.mestre_nome
                for e in todos_emps
                if (e.mestre_nome or "").strip()
            }
        )
        mestre_filtro = st.selectbox(
            "Filtrar por Mestre de Obras",
            options=["Todos"] + nomes_mestres,
            index=0,
            key="obras_filtro_mestre",
        )

        st.divider()
        st.markdown("### 🔗 Estudo de Viabilidade")
        estudo = st.session_state.get("estudo_viabilidade_atual")
        resultado = st.session_state.get("resultado_terreno")
        if estudo or resultado:
            if isinstance(estudo, dict) and estudo.get("entrada"):
                ent = estudo["entrada"]
                sql_resumo = " + ".join(ent.sqls[:2]) if ent.sqls else "Terreno atual"
                st.caption(f"Estudo ativo: **{estudo.get('nome') or sql_resumo}** ({ent.zona or '-'})")
            else:
                sql_resumo = " + ".join(l.sql_formatado for l in resultado.lotes[:2])
                st.caption(f"Terreno na sessão: **SQL {sql_resumo}**")

            if st.button(
                "📥 Importar / Atualizar Estudo Atual",
                type="primary",
                width="stretch",
                key="btn_importar_estudo_sidebar",
            ):
                emp_imp = _importar_estudo_para_repositorio(repo)
                if emp_imp is not None:
                    st.session_state["obras_emp_foco_id"] = emp_imp.id
                    st.session_state["obras_versao_matriz"] = (
                        int(st.session_state.get("obras_versao_matriz", 0)) + 1
                    )
                    st.session_state["obras_feedback"] = (
                        f"Empreendimento '{emp_imp.nome}' salvo/atualizado com {len(emp_imp.pavimentos)} pavimentos."
                    )
                    st.rerun()
        else:
            st.caption("Consulte um terreno na página principal para importar os pavimentos automaticamente.")

        st.divider()
        with st.expander("➕ Novo Empreendimento Manual", expanded=False):
            with st.form("form_novo_emp_manual", clear_on_submit=True):
                nome_in = st.text_input("Nome do Empreendimento *", placeholder="Ex.: Residencial Moema")
                end_in = st.text_input("Endereço", placeholder="Rua / Av., Bairro — SP")
                sql_in = st.text_input("SQL (opcional)", placeholder="000.000.0000")
                status_in = st.selectbox(
                    "Status Inicial",
                    options=list(STATUS_EMPREENDIMENTO),
                    index=2,
                )
                opcoes_m = ["Não atribuído"] + [m.nome for m in mestres]
                mestre_in = st.selectbox("Mestre Responsável", options=opcoes_m, index=0)
                eng_in = st.text_input("Engenheiro Residente", placeholder="Eng. Responsável")
                c1, c2 = st.columns(2)
                sub_in = c1.number_input("Subsolos", min_value=0, max_value=5, value=1, step=1)
                tipo_in = c2.number_input("Pav. Tipo", min_value=1, max_value=40, value=8, step=1)
                c3, c4 = st.columns(2)
                terreo_in = c3.checkbox("Térreo", value=True)
                atico_in = c4.checkbox("Ático", value=True)
                c5, c6 = st.columns(2)
                laje_in = c5.number_input("Área/laje (m²)", min_value=50.0, value=350.0, step=25.0)
                uh_in = c6.number_input("UH/tipo", min_value=0, max_value=40, value=6, step=1)
                c7, c8 = st.columns(2)
                orc_in = c7.number_input("Orçamento (R$)", min_value=0.0, value=8000000.0, step=100000.0)
                prazo_in = c8.number_input("Prazo (meses)", min_value=1, max_value=60, value=24, step=1)

                criar_emp = st.form_submit_button("Cadastrar Empreendimento", width="stretch")
                if criar_emp:
                    if not nome_in.strip():
                        st.warning("Informe o nome do empreendimento.")
                    else:
                        pavs = gerar_pavimentos_padrao_obra(
                            num_subsolos=int(sub_in),
                            incluir_terreo=bool(terreo_in),
                            num_pav_tipo=int(tipo_in),
                            incluir_atico=bool(atico_in),
                            area_laje_m2=float(laje_in),
                            uh_por_tipo=int(uh_in),
                        )
                        mestre_obj = next((m for m in mestres if m.nome == mestre_in), None)
                        novo_emp = EmpreendimentoObra(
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
                        repo.salvar_empreendimento(novo_emp)
                        st.session_state["obras_emp_foco_id"] = novo_emp.id
                        st.session_state["obras_versao_matriz"] = (
                            int(st.session_state.get("obras_versao_matriz", 0)) + 1
                        )
                        st.session_state["obras_feedback"] = f"Empreendimento '{novo_emp.nome}' criado."
                        st.rerun()

        with st.expander("👷 Novo Mestre de Obras", expanded=False):
            with st.form("form_novo_mestre", clear_on_submit=True):
                m_nome = st.text_input("Nome do Mestre *", placeholder="Ex.: Mestre Carlos Eduardo")
                m_tel = st.text_input("Telefone / WhatsApp", placeholder="(11) 99999-0000")
                m_esp = st.text_input("Especialidade", value="Geral / Edificações")
                criar_m = st.form_submit_button("Cadastrar Mestre", width="stretch")
                if criar_m:
                    if not m_nome.strip():
                        st.warning("Informe o nome do mestre.")
                    else:
                        novo_m = MestreObra(
                            id=f"mestre_{uuid4().hex[:8]}",
                            nome=m_nome.strip(),
                            telefone=m_tel.strip(),
                            especialidade=m_esp.strip() or "Geral / Edificações",
                        )
                        repo.salvar_mestre(novo_m)
                        st.session_state["obras_feedback"] = f"Mestre '{novo_m.nome}' cadastrado."
                        st.rerun()

    return status_filtro, mestre_filtro


def _renderizar_carteira_visual(
    emps: List[EmpreendimentoObra],
    indicadores: Dict[str, IndicadoresObra],
    emp_foco_id: str,
) -> None:
    cards_html: List[str] = [
        '<div style="display:grid;grid-template-columns:repeat(auto-fit,minmax(310px,1fr));gap:14px;margin-top:8px;">'
    ]
    for emp in emps:
        ind = indicadores[emp.id]
        saude_cfg = _SAUDE_VISUAL.get(ind.saude, _SAUDE_VISUAL["No Prazo"])
        borda_foco = "2px solid #2563eb" if emp.id == emp_foco_id else "1px solid #e5e7eb"
        fundo_foco = "#f8faff" if emp.id == emp_foco_id else "#ffffff"
        tag_foco = (
            '<span style="font-size:11px;font-weight:700;color:#1d4ed8;background:#dbeafe;'
            'padding:2px 8px;border-radius:999px;margin-left:6px;">EM FOCO</span>'
            if emp.id == emp_foco_id
            else ""
        )
        av_real = max(0.0, min(100.0, ind.avanco_fisico_pct))
        av_prev = max(0.0, min(100.0, ind.avanco_previsto_pct))

        cards_html.append(
            f'<div style="background:{fundo_foco};border:{borda_foco};border-radius:12px;padding:14px 16px;">'
            f'<div style="display:flex;justify-content:space-between;align-items:flex-start;gap:8px;flex-wrap:wrap;">'
            f'<div style="font-weight:650;font-size:15.5px;color:#111827;">{escape(emp.nome)}{tag_foco}</div>'
            f'<span style="font-size:11.5px;font-weight:650;padding:3px 9px;border-radius:999px;'
            f'background:{saude_cfg["bg"]};color:{saude_cfg["fg"]};border:1px solid {saude_cfg["border"]};">'
            f'{escape(saude_cfg["badge"])}</span>'
            f'</div>'
            f'<div style="font-size:12.5px;color:#4b5563;margin-top:4px;">'
            f'<strong>Status:</strong> {escape(emp.status_empreendimento)}</div>'
            f'<div style="font-size:12.5px;color:#4b5563;margin-top:2px;">'
            f'<strong>Mestre:</strong> {escape(emp.mestre_nome or "Não definido")} · '
            f'<strong>Frente:</strong> {escape(ind.pavimento_frente_atual)}</div>'
            f'<div style="margin-top:10px;">'
            f'<div style="display:flex;justify-content:space-between;font-size:12px;color:#374151;margin-bottom:4px;">'
            f'<span>Físico Real: <strong>{av_real:.1f}%</strong></span>'
            f'<span>Previsto: {av_prev:.1f}% ({ind.desvio_prazo_pct:+.1f} p.p.)</span>'
            f'</div>'
            f'<div style="position:relative;height:10px;background:#e5e7eb;border-radius:999px;overflow:hidden;">'
            f'<div style="width:{av_real:.1f}%;height:100%;background:#2563eb;border-radius:999px;"></div>'
            f'<div title="Previsto {av_prev:.1f}%" style="position:absolute;top:0;bottom:0;left:{av_prev:.1f}%;'
            f'width:2px;background:#111827;opacity:0.65;"></div>'
            f'</div></div>'
            f'<div style="display:flex;justify-content:space-between;font-size:12px;color:#6b7280;margin-top:9px;">'
            f'<span>{len(emp.pavimentos)} pavs · {emp.total_unidades} UH</span>'
            f'<span>🚨 {ind.pendencias_abertas} pendência(s) · 🟥 {ind.celulas_problema} bloqueio(s)</span>'
            f'</div>'
            f'</div>'
        )
    cards_html.append("</div>")
    st.markdown("".join(cards_html), unsafe_allow_html=True)


def _renderizar_elevacao_torre(
    emp: EmpreendimentoObra,
    ind: IndicadoresObra,
    pendencias_obra: List[PendenciaCampo],
    apenas_ativos: bool,
) -> None:
    matriz = inicializar_matriz_torre(emp.pavimentos, emp.matriz_status)
    pends_abertas_map: Dict[tuple, List[PendenciaCampo]] = {}
    for pd_item in pendencias_obra:
        if pd_item.status != "Resolvida":
            pends_abertas_map.setdefault((pd_item.pavimento_nome, pd_item.servico_codigo), []).append(pd_item)

    pavs_desc = sorted(emp.pavimentos, key=lambda p: p.ordem, reverse=True)
    if apenas_ativos:
        filtrados = []
        for pav in pavs_desc:
            linha = matriz.get(pav.nome, {})
            tem_ativo = any(st_cod in ("COM_MESTRE", "VISTORIA", "PROBLEMA") for st_cod in linha.values())
            tem_pend = any(
                (pav.nome, cod) in pends_abertas_map for cod, _, _ in SERVICOS_TORRE
            )
            if tem_ativo or tem_pend:
                filtrados.append(pav)
        if filtrados:
            pavs_desc = filtrados

    ths_srv = "".join(
        f'<th style="padding:8px 6px;text-align:center;font-size:12px;background:#f8fafc;color:#1f2937;'
        f'border-bottom:2px solid #cbd5e1;min-width:112px;">'
        f'{escape(rot)}<br><span style="font-weight:400;font-size:11px;color:#6b7280;">({peso:.0f}%)</span></th>'
        for _, rot, peso in SERVICOS_TORRE
    )

    linhas_html: List[str] = []
    for pav in pavs_desc:
        linha = matriz.get(pav.nome, {})
        av_pav = ind.avanco_por_pavimento.get(pav.nome, 0.0)
        uh_txt = f" · {pav.unidades} UH" if pav.unidades > 0 else ""
        tds_srv: List[str] = []
        for cod_srv, rot_srv, _ in SERVICOS_TORRE:
            st_cod = linha.get(cod_srv, "PENDENTE")
            st_css = _ESTILO_CELULA_TORRE.get(st_cod, _ESTILO_CELULA_TORRE["PENDENTE"])
            pends_cel = pends_abertas_map.get((pav.nome, cod_srv), [])
            badge_pend = f' <span style="font-size:10.5px;">⚠️{len(pends_cel)}</span>' if pends_cel else ""
            rot_completo = codigo_para_rotulo_celula(st_cod)
            titulos_pends = " | ".join(p.titulo for p in pends_cel[:2])
            tooltip = f"{pav.nome} · {rot_srv}: {rot_completo}"
            if titulos_pends:
                tooltip += f" — Pendências: {titulos_pends}"

            tds_srv.append(
                f'<td title="{escape(tooltip)}" style="padding:5px 4px;border-bottom:1px solid #f1f5f9;">'
                f'<div style="background:{st_css["bg"]};border:1px solid {st_css["border"]};'
                f'color:{st_css["text"]};border-radius:7px;padding:6px 5px;font-size:11.5px;'
                f'font-weight:600;text-align:center;white-space:nowrap;">'
                f'{escape(st_css["curto"])}{badge_pend}</div></td>'
            )

        linhas_html.append(
            f'<tr>'
            f'<td style="padding:6px 10px;border-bottom:1px solid #f1f5f9;background:#ffffff;min-width:155px;">'
            f'<div style="font-weight:650;font-size:13px;color:#111827;">{escape(pav.nome)}</div>'
            f'<div style="font-size:11px;color:#6b7280;">{pav.cota_m:+.2f} m · {pav.area_m2:,.0f} m²{escape(uh_txt)}</div>'
            f'</td>'
            f'<td style="padding:6px 8px;border-bottom:1px solid #f1f5f9;min-width:86px;text-align:right;">'
            f'<div style="font-weight:650;font-size:12.5px;color:#1f2937;">{av_pav:.1f}%</div>'
            f'<div style="height:6px;background:#e5e7eb;border-radius:999px;overflow:hidden;margin-top:3px;">'
            f'<div style="width:{min(100.0, av_pav):.1f}%;height:100%;background:#10b981;"></div>'
            f'</div></td>'
            + "".join(tds_srv)
            + '</tr>'
        )

    tds_rodape = "".join(
        f'<td style="padding:8px 6px;text-align:center;font-weight:700;font-size:12px;'
        f'background:#fffbeb;color:#78350f;border-top:2px solid #f59e0b;">'
        f'{ind.avanco_por_servico.get(cod, 0.0):.1f}%</td>'
        for cod, _, _ in SERVICOS_TORRE
    )

    tabela_html = (
        '<div style="border:1px solid #e5e7eb;border-radius:12px;overflow-x:auto;background:#ffffff;margin-top:8px;">'
        '<table style="width:100%;border-collapse:collapse;">'
        '<thead><tr>'
        '<th style="padding:8px 10px;text-align:left;font-size:12px;background:#f8fafc;color:#1f2937;border-bottom:2px solid #cbd5e1;">Pavimento (Topo → Base)</th>'
        '<th style="padding:8px 8px;text-align:right;font-size:12px;background:#f8fafc;color:#1f2937;border-bottom:2px solid #cbd5e1;">Avanço</th>'
        f'{ths_srv}'
        '</tr></thead>'
        f'<tbody>{"".join(linhas_html)}'
        '<tr>'
        '<td style="padding:8px 10px;font-weight:700;font-size:12.5px;background:#fffbeb;color:#78350f;border-top:2px solid #f59e0b;">TOTAL DA TORRE</td>'
        f'<td style="padding:8px 8px;text-align:right;font-weight:700;font-size:12.5px;background:#fffbeb;color:#78350f;border-top:2px solid #f59e0b;">{ind.avanco_fisico_pct:.1f}%</td>'
        f'{tds_rodape}'
        '</tr></tbody></table></div>'
    )
    st.markdown(tabela_html, unsafe_allow_html=True)


def renderizar_pagina_gestao_obras() -> None:
    """Renderiza a página completa de Gestão de Obras, Matriz da Torre e Central do Mestre."""
    aplicar_estilos()
    preservar_campos("apv_")
    preservar_campos("viab_")
    st.session_state.setdefault("obras_versao_matriz", 0)

    repo = ObrasRepository()
    repo.garantir_dados_exemplo()

    mestres = repo.listar_mestres()
    todos_emps = repo.listar_empreendimentos()
    todas_pendencias = repo.listar_pendencias()
    todos_diarios = repo.listar_diarios()

    col_tit, col_lnk = st.columns([2.2, 1.1], vertical_alignment="center")
    with col_tit:
        st.markdown("## Gestão de Obras e Mestre")
        st.caption(
            "Acompanhamento executivo da carteira de empreendimentos, mapa visual da torre por pavimento "
            "e central de pendências e efetivo do Mestre de Obras."
        )
    with col_lnk:
        _page_link_seguro(
            "pages/4_Gerenciamento_Obras.py",
            label="Ver Painel Geral de Todas as Obras e Andamento →",
            icon="📊",
        )

    feedback = st.session_state.pop("obras_feedback", None)
    if feedback:
        st.success(feedback)

    status_filtro, mestre_filtro = _renderizar_barra_lateral(repo, mestres, todos_emps)

    if not todos_emps:
        nota(
            "Nenhum empreendimento cadastrado ainda. Use a barra lateral para importar o estudo atual "
            "ou cadastrar um empreendimento manualmente.",
            "warn",
        )
        if st.button("🔄 Restaurar Exemplos de Demonstração", key="btn_restaurar_vazio"):
            repo.restaurar_exemplos_demo()
            st.rerun()
        return

    resumo = calcular_resumo_carteira(todos_emps, mestres, todas_pendencias, todos_diarios)

    # -----------------------------------------------------------------------
    # SEÇÃO 1 — Carteira de Empreendimentos & Indicadores Executivos
    # -----------------------------------------------------------------------
    titulo_secao(
        "Carteira de Empreendimentos",
        "Visão consolidada do portfólio, saúde dos prazos, pendências em campo e orçamento.",
    )

    pct_orc = (
        (resumo.custo_realizado_total_rs / resumo.orcamento_total_rs) * 100.0
        if resumo.orcamento_total_rs > 0
        else 0.0
    )
    grade_cards(
        [
            (
                "Empreendimentos Ativos",
                f"{resumo.em_obra} em obra",
                f"{resumo.total_empreendimentos} total · {resumo.pre_obra_ou_estudo} pré-obra · {resumo.concluidos} entregue(s)",
            ),
            (
                "Avanço Físico Médio",
                _fmt_num(resumo.avanco_medio_ponderado_pct, "%", 1),
                "Ponderado pela área construída dos empreendimentos",
            ),
            (
                "Pendências / Bloqueios",
                f"{resumo.pendencias_abertas_total} abertas",
                f"{resumo.pendencias_criticas_total} crítica(s) em aberto",
            ),
            (
                "Efetivo em Canteiro",
                f"{resumo.efetivo_campo_total} profissionais",
                "Soma do último diário das obras ativas",
            ),
            (
                "Orçamento × Realizado",
                f"R$ {_fmt_num(resumo.custo_realizado_total_rs / 1e6, 'mi', 2)}",
                f"de R$ {_fmt_num(resumo.orcamento_total_rs / 1e6, 'mi', 2)} ({pct_orc:.1f}%)",
            ),
        ]
    )

    emps_filtrados = [
        e
        for e in todos_emps
        if (status_filtro == "Todos" or e.status_empreendimento == status_filtro)
        and (mestre_filtro == "Todos" or (e.mestre_nome or "").strip() == mestre_filtro)
    ]
    if not emps_filtrados:
        nota(
            "Nenhum empreendimento corresponde aos filtros da barra lateral. Exibindo todos abaixo.",
            "warn",
        )
        emps_filtrados = todos_emps

    ids_filtrados = [e.id for e in emps_filtrados]
    foco_salvo = st.session_state.get("obras_emp_foco_id")
    if foco_salvo not in ids_filtrados:
        foco_salvo = ids_filtrados[0]
        st.session_state["obras_emp_foco_id"] = foco_salvo

    _renderizar_carteira_visual(emps_filtrados, resumo.indicadores_por_obra, foco_salvo)

    # -----------------------------------------------------------------------
    # SEÇÃO 2 — Empreendimento Selecionado & Status Rápido
    # -----------------------------------------------------------------------
    titulo_secao(
        "Empreendimento em Foco & Status Rápido",
        "Selecione uma obra para atualizar status, mestre responsável, avanço de prazo e editar a torre.",
    )

    nomes_por_id = {
        e.id: f"{e.nome} ({e.status_empreendimento} · {resumo.indicadores_por_obra[e.id].avanco_fisico_pct:.1f}%)"
        for e in emps_filtrados
    }
    emp_foco_id = st.selectbox(
        "Empreendimento Selecionado",
        options=ids_filtrados,
        index=ids_filtrados.index(foco_salvo),
        format_func=lambda eid: nomes_por_id[eid],
        key="obras_sel_emp_foco",
    )
    if emp_foco_id != st.session_state.get("obras_emp_foco_id"):
        st.session_state["obras_emp_foco_id"] = emp_foco_id
        st.session_state["obras_versao_matriz"] = int(st.session_state.get("obras_versao_matriz", 0)) + 1

    emp = next(e for e in todos_emps if e.id == emp_foco_id)
    ind = resumo.indicadores_por_obra[emp.id]
    saude_cfg = _SAUDE_VISUAL.get(ind.saude, _SAUDE_VISUAL["No Prazo"])

    cabecalho_terreno(
        eyebrow=f"SQL {emp.sqls or 'Não informado'} · Zona {emp.zona or '—'} · {emp.sistema_construtivo}",
        titulo=emp.nome,
        subtitulo=(
            f"{emp.endereco or 'Endereço não informado'} · "
            f"Área construída: {_fmt_num(emp.area_construida_m2, 'm²', 1)} · "
            f"{emp.total_unidades} UH · Mestre: {emp.mestre_nome or 'Não definido'}"
        ),
        badge=f"{saude_cfg['badge']} · Físico {ind.avanco_fisico_pct:.1f}%",
    )

    with st.form(f"form_status_emp_{emp.id}"):
        r1c1, r1c2, r1c3 = st.columns([1.3, 1.1, 1.0])
        idx_st = (
            list(STATUS_EMPREENDIMENTO).index(emp.status_empreendimento)
            if emp.status_empreendimento in STATUS_EMPREENDIMENTO
            else 0
        )
        novo_status_emp = r1c1.selectbox(
            "Status do Empreendimento",
            options=list(STATUS_EMPREENDIMENTO),
            index=idx_st,
        )

        opcoes_mestre_emp = ["Não definido"] + [m.nome for m in mestres]
        if emp.mestre_nome and emp.mestre_nome not in opcoes_mestre_emp:
            opcoes_mestre_emp.append(emp.mestre_nome)
        idx_m_emp = (
            opcoes_mestre_emp.index(emp.mestre_nome)
            if emp.mestre_nome in opcoes_mestre_emp
            else 0
        )
        novo_mestre_nome = r1c2.selectbox(
            "Mestre de Obras Responsável",
            options=opcoes_mestre_emp,
            index=idx_m_emp,
        )
        novo_eng = r1c3.text_input("Engenheiro Residente", value=emp.engenheiro_responsavel)

        r2c1, r2c2, r2c3, r2c4 = st.columns([0.8, 0.8, 1.1, 1.8])
        novo_mes = r2c1.number_input(
            "Mês Atual da Obra",
            min_value=0,
            max_value=72,
            value=int(emp.mes_atual_obra),
            step=1,
        )
        novo_prazo = r2c2.number_input(
            "Prazo Obra (meses)",
            min_value=1,
            max_value=72,
            value=max(1, int(emp.prazo_obra_meses)),
            step=1,
        )
        novo_realizado = r2c3.number_input(
            "Custo Realizado (R$)",
            min_value=0.0,
            value=float(emp.custo_realizado_rs),
            step=50000.0,
        )
        nova_obs = r2c4.text_input("Observações da Obra", value=emp.observacoes)

        salvar_emp = st.form_submit_button("💾 Salvar Status do Empreendimento", type="primary")
        if salvar_emp:
            mestre_obj = next((m for m in mestres if m.nome == novo_mestre_nome), None)
            emp.status_empreendimento = novo_status_emp
            emp.mestre_id = mestre_obj.id if mestre_obj else None
            emp.mestre_nome = "" if novo_mestre_nome == "Não definido" else novo_mestre_nome
            emp.engenheiro_responsavel = novo_eng.strip()
            emp.mes_atual_obra = int(novo_mes)
            emp.prazo_obra_meses = int(novo_prazo)
            emp.custo_realizado_rs = float(novo_realizado)
            emp.observacoes = nova_obs.strip()
            emp.atualizado_em = datetime.now().strftime("%Y-%m-%d %H:%M")
            repo.salvar_empreendimento(emp)
            st.session_state["obras_feedback"] = f"Status de '{emp.nome}' atualizado."
            st.rerun()

    for alerta in ind.alertas:
        eh_critico = any(
            k in alerta
            for k in ("PARALISADO", "Problema", "crítica", "Desvio de prazo")
        )
        nota(alerta, "alert" if eh_critico else "warn")

    # -----------------------------------------------------------------------
    # SEÇÃO 3 — Mapa Visual da Torre por Pavimento (Matriz Pavimento × Serviço)
    # -----------------------------------------------------------------------
    titulo_secao(
        "Mapa Visual da Torre por Pavimento",
        "Cada linha representa um pavimento (do topo até a base) e cada coluna um serviço. "
        "Identifique rapidamente em que andar cada equipe e o mestre estão atuando.",
    )

    pendencias_obra = [p for p in todas_pendencias if p.empreendimento_id == emp.id]

    c_leg, c_filt = st.columns([2.2, 1.2], vertical_alignment="center")
    c_leg.caption(
        "Legenda: "
        + "  ·  ".join(rot for rot, _ in STATUS_CELULA_TORRE.values())
        + "  ·  ⚠️ = Possui pendência aberta"
    )
    modo_andares = c_filt.radio(
        "Exibir andares",
        options=["Todos os andares", "Apenas em atividade / problema"],
        horizontal=True,
        key="obras_filtro_andares",
    )

    _renderizar_elevacao_torre(
        emp=emp,
        ind=ind,
        pendencias_obra=pendencias_obra,
        apenas_ativos=(modo_andares != "Todos os andares"),
    )

    st.markdown("**Atualização Rápida em Lote pelo Mestre**")
    pavs_asc = sorted(emp.pavimentos, key=lambda p: p.ordem)
    if pavs_asc:
        nomes_pav_asc = [p.nome for p in pavs_asc]
        ordens_por_nome = {p.nome: p.ordem for p in pavs_asc}
        bl1, bl2, bl3, bl4, bl5 = st.columns([1.0, 1.0, 1.5, 1.1, 0.9], vertical_alignment="bottom")
        pav_ini_nome = bl1.selectbox(
            "Do pavimento",
            options=nomes_pav_asc,
            index=0,
            key=f"lote_ini_{emp.id}",
        )
        pav_fim_nome = bl2.selectbox(
            "Até o pavimento",
            options=nomes_pav_asc,
            index=len(nomes_pav_asc) - 1,
            key=f"lote_fim_{emp.id}",
        )
        srv_lote = bl3.multiselect(
            "Serviço(s)",
            options=[cod for cod, _, _ in SERVICOS_TORRE],
            default=[SERVICOS_TORRE[0][0]],
            format_func=nome_servico_torre,
            key=f"lote_srv_{emp.id}",
        )
        st_lote_rot = bl4.selectbox(
            "Novo Status",
            options=rotulos_status_celula(),
            index=1,
            key=f"lote_st_{emp.id}",
        )
        if bl5.button("⚡ Aplicar na Torre", type="primary", width="stretch", key=f"btn_lote_{emp.id}"):
            if not srv_lote:
                st.warning("Selecione ao menos um serviço para atualizar em lote.")
            else:
                emp_atualizado = aplicar_status_em_lote(
                    emp=emp,
                    servicos_codigos=srv_lote,
                    ordem_inicial=ordens_por_nome[pav_ini_nome],
                    ordem_final=ordens_por_nome[pav_fim_nome],
                    novo_status=rotulo_para_codigo_celula(st_lote_rot),
                )
                repo.salvar_empreendimento(emp_atualizado)
                st.session_state["obras_versao_matriz"] = (
                    int(st.session_state.get("obras_versao_matriz", 0)) + 1
                )
                st.session_state["obras_feedback"] = "Matriz da torre atualizada em lote."
                st.rerun()

    with st.expander("✏️ Editar células individualmente na tabela", expanded=False):
        st.caption(
            "Altere o status de qualquer célula pavimento × serviço diretamente na grade abaixo. "
            "As alterações são salvas automaticamente."
        )
        matriz_atual = inicializar_matriz_torre(emp.pavimentos, emp.matriz_status)
        pavs_desc = sorted(emp.pavimentos, key=lambda p: p.ordem, reverse=True)
        linhas_df: List[Dict[str, Any]] = []
        for pav in pavs_desc:
            row_df: Dict[str, Any] = {
                "Pavimento": pav.nome,
                "Avanço (%)": ind.avanco_por_pavimento.get(pav.nome, 0.0),
            }
            for cod_srv, rot_srv, _ in SERVICOS_TORRE:
                row_df[rot_srv] = codigo_para_rotulo_celula(
                    matriz_atual.get(pav.nome, {}).get(cod_srv, "PENDENTE")
                )
            linhas_df.append(row_df)

        df_matriz = pd.DataFrame(linhas_df)
        col_cfg: Dict[str, Any] = {
            "Pavimento": st.column_config.TextColumn("Pavimento", disabled=True),
            "Avanço (%)": st.column_config.NumberColumn("Avanço (%)", disabled=True, format="%.1f%%"),
        }
        opcoes_cel = rotulos_status_celula()
        for _, rot_srv, _ in SERVICOS_TORRE:
            col_cfg[rot_srv] = st.column_config.SelectboxColumn(
                rot_srv,
                options=opcoes_cel,
                required=True,
            )

        versao_mat = int(st.session_state.get("obras_versao_matriz", 0))
        df_editado = st.data_editor(
            df_matriz,
            hide_index=True,
            width="stretch",
            column_config=col_cfg,
            key=f"obras_matriz_{emp.id}_{versao_mat}",
        )

        houve_mudanca = False
        nova_matriz = inicializar_matriz_torre(emp.pavimentos, matriz_atual)
        for _, row_ed in df_editado.iterrows():
            pav_nome = str(row_ed["Pavimento"])
            if pav_nome not in nova_matriz:
                continue
            for cod_srv, rot_srv, _ in SERVICOS_TORRE:
                cod_novo = rotulo_para_codigo_celula(str(row_ed[rot_srv]))
                if nova_matriz[pav_nome].get(cod_srv) != cod_novo:
                    nova_matriz[pav_nome][cod_srv] = cod_novo
                    houve_mudanca = True

        if houve_mudanca:
            emp.matriz_status = nova_matriz
            emp.atualizado_em = datetime.now().strftime("%Y-%m-%d %H:%M")
            repo.salvar_empreendimento(emp)
            st.session_state["obras_versao_matriz"] = versao_mat + 1
            st.rerun()

    # -----------------------------------------------------------------------
    # SEÇÃO 4 — Central do Mestre (Tabs)
    # -----------------------------------------------------------------------
    titulo_secao(
        "Central do Mestre de Obras",
        "Controle de pendências por andar, carga das equipes, diário de canteiro e exportação.",
    )

    tab_pend, tab_mestres, tab_export = st.tabs(
        [
            f"🚨 Pendências & Bloqueios ({ind.pendencias_abertas})",
            "👷 Mestres, Equipes & Diário de Canteiro",
            "📥 Exportar Excel / Backup",
        ]
    )

    with tab_pend:
        with st.form(f"form_nova_pend_{emp.id}", clear_on_submit=True):
            st.markdown("**Registrar Nova Pendência / Bloqueio de Campo**")
            pc1, pc2, pc3, pc4 = st.columns([1.0, 1.1, 0.8, 1.1])
            p_pav = pc1.selectbox(
                "Pavimento",
                options=[p.nome for p in pavs_asc] or ["Geral"],
            )
            p_srv = pc2.selectbox(
                "Serviço",
                options=[cod for cod, _, _ in SERVICOS_TORRE],
                format_func=nome_servico_torre,
            )
            p_prio = pc3.selectbox("Prioridade", options=list(PRIORIDADES_PENDENCIA), index=1)
            p_resp = pc4.text_input(
                "Responsável",
                value=emp.mestre_nome or emp.engenheiro_responsavel or "",
            )

            pc5, pc6 = st.columns([1.4, 2.0])
            p_titulo = pc5.text_input(
                "Título da Pendência *",
                placeholder="Ex.: Falta registro de gaveta na prumada",
            )
            p_desc = pc6.text_input(
                "Detalhes / Ação necessária",
                placeholder="Ex.: Cobrar entrega do fornecedor até sexta-feira",
            )
            marcar_prob = st.checkbox(
                "Marcar célula correspondente na torre como 🟥 Problema",
                value=True,
            )

            sub_pend = st.form_submit_button("➕ Registrar Pendência", type="primary")
            if sub_pend:
                if not p_titulo.strip():
                    st.warning("Informe o título da pendência.")
                else:
                    nova_pend = PendenciaCampo(
                        id=f"pend_{uuid4().hex[:8]}",
                        empreendimento_id=emp.id,
                        pavimento_nome=p_pav,
                        servico_codigo=p_srv,
                        titulo=p_titulo.strip(),
                        descricao=p_desc.strip(),
                        prioridade=p_prio,
                        status="Aberta",
                        responsavel=p_resp.strip(),
                        criado_em=datetime.now().strftime("%Y-%m-%d %H:%M"),
                    )
                    repo.salvar_pendencia(nova_pend, bloquear_celula=marcar_prob)
                    st.session_state["obras_versao_matriz"] = (
                        int(st.session_state.get("obras_versao_matriz", 0)) + 1
                    )
                    st.session_state["obras_feedback"] = "Pendência registrada."
                    st.rerun()

        filtro_pend = st.radio(
            "Mostrar pendências",
            options=["Apenas pendentes", "Todas"],
            horizontal=True,
            key=f"filtro_pend_{emp.id}",
        )
        pends_exibir = (
            [p for p in pendencias_obra if p.status != "Resolvida"]
            if filtro_pend == "Apenas pendentes"
            else pendencias_obra
        )
        if not pends_exibir:
            nota("Nenhuma pendência para exibir neste filtro.", "")
        else:
            for pd_item in pends_exibir:
                prio_icon = {"Crítica": "🔴", "Alta": "🟠", "Normal": "🔵"}.get(pd_item.prioridade, "⚪")
                st_icon = {"Aberta": "⏳", "Em Tratativa": "🔧", "Resolvida": "✅"}.get(pd_item.status, "•")
                with st.container(border=True):
                    top_l, top_r = st.columns([2.4, 1.5], vertical_alignment="center")
                    with top_l:
                        st.markdown(
                            f"{prio_icon} **{pd_item.titulo}** · "
                            f"`{pd_item.pavimento_nome}` · `{nome_servico_torre(pd_item.servico_codigo)}`"
                        )
                        if pd_item.descricao:
                            st.caption(pd_item.descricao)
                        st.caption(
                            f"{st_icon} Status: **{pd_item.status}** · Prioridade: **{pd_item.prioridade}** · "
                            f"Resp.: {pd_item.responsavel or 'Não definido'} · Criada em {pd_item.criado_em or '-'}"
                        )
                    with top_r:
                        ac1, ac2, ac3 = st.columns([1.4, 0.9, 0.6])
                        idx_pst = (
                            list(STATUS_PENDENCIA).index(pd_item.status)
                            if pd_item.status in STATUS_PENDENCIA
                            else 0
                        )
                        novo_pst = ac1.selectbox(
                            "Status",
                            options=list(STATUS_PENDENCIA),
                            index=idx_pst,
                            label_visibility="collapsed",
                            key=f"pst_{pd_item.id}",
                        )
                        if novo_pst != pd_item.status:
                            pd_item.status = novo_pst
                            repo.salvar_pendencia(pd_item, bloquear_celula=False)
                            st.session_state["obras_versao_matriz"] = (
                                int(st.session_state.get("obras_versao_matriz", 0)) + 1
                            )
                            st.rerun()
                        if pd_item.status != "Resolvida":
                            if ac2.button("✅ Resolver", key=f"res_{pd_item.id}", width="stretch"):
                                pd_item.status = "Resolvida"
                                repo.salvar_pendencia(pd_item, bloquear_celula=False)
                                st.session_state["obras_versao_matriz"] = (
                                    int(st.session_state.get("obras_versao_matriz", 0)) + 1
                                )
                                st.rerun()
                        if ac3.button("🗑️", key=f"del_pend_{pd_item.id}", width="stretch"):
                            repo.remover_pendencia(pd_item.id)
                            st.rerun()

    with tab_mestres:
        st.markdown("**Carga de Trabalho por Mestre de Obras (Carteira Completa)**")
        if resumo.carga_por_mestre:
            tabela(
                [
                    "Mestre de Obras",
                    "Obras Ativas",
                    "Frentes 🟦 Com Mestre",
                    "Vistorias 🟨",
                    "Bloqueios 🟥",
                    "Pendências Abertas",
                    "Efetivo (Últ. Diário)",
                    "Empreendimentos",
                ],
                [
                    [
                        rm.mestre_nome,
                        str(rm.obras_ativas),
                        str(rm.frentes_com_mestre),
                        str(rm.frentes_aguardando_vistoria),
                        str(rm.frentes_com_problema),
                        str(rm.pendencias_abertas),
                        str(rm.efetivo_ultimo_registro),
                        ", ".join(rm.nomes_obras) or "-",
                    ]
                    for rm in resumo.carga_por_mestre
                ],
            )
        else:
            nota("Nenhum mestre vinculado aos empreendimentos ainda.", "")

        st.write("")
        with st.form(f"form_diario_{emp.id}", clear_on_submit=True):
            st.markdown(f"**📋 Registrar Diário do Mestre — {emp.nome}**")
            dc1, dc2, dc3 = st.columns([0.9, 1.1, 1.0])
            d_data = dc1.date_input("Data", value=date.today())
            op_m_diario = [emp.mestre_nome] if emp.mestre_nome else []
            for m in mestres:
                if m.nome not in op_m_diario:
                    op_m_diario.append(m.nome)
            if not op_m_diario:
                op_m_diario = ["Mestre da Obra"]
            d_mestre = dc2.selectbox("Mestre Responsável", options=op_m_diario)
            d_clima = dc3.selectbox("Clima", options=list(CLIMAS_DIARIO), index=0)

            dc4, dc5, dc6 = st.columns(3)
            d_ped = dc4.number_input("Pedreiros / Oficiais", min_value=0, max_value=300, value=10, step=1)
            d_serv = dc5.number_input("Serventes / Ajudantes", min_value=0, max_value=300, value=8, step=1)
            d_emp = dc6.number_input("Empreiteiros / Instalações", min_value=0, max_value=300, value=6, step=1)

            d_resumo = st.text_area(
                "Resumo das frentes atacadas e ocorrências do dia",
                placeholder="Ex.: Alvenaria 6º pav., prumada elétrica 4º pav., recebimento de argamassa.",
                height=80,
            )
            if st.form_submit_button("📝 Salvar Registro Diário", type="primary"):
                novo_diario = RegistroDiarioMestre(
                    id=f"diario_{uuid4().hex[:8]}",
                    empreendimento_id=emp.id,
                    data_registro=d_data.isoformat(),
                    mestre_nome=d_mestre,
                    clima=d_clima,
                    qtd_pedreiros=int(d_ped),
                    qtd_serventes=int(d_serv),
                    qtd_empreiteiros=int(d_emp),
                    resumo_atividades=d_resumo.strip(),
                )
                repo.salvar_diario(novo_diario)
                st.session_state["obras_feedback"] = "Diário de canteiro registrado."
                st.rerun()

        diarios_obra = [d for d in todos_diarios if d.empreendimento_id == emp.id]
        st.markdown("**Histórico Recente de Diário de Canteiro**")
        if diarios_obra:
            tabela(
                ["Data", "Mestre", "Clima", "Pedreiros", "Serventes", "Empreiteiros", "Total Efetivo", "Resumo"],
                [
                    [
                        d.data_registro,
                        d.mestre_nome,
                        d.clima,
                        str(d.qtd_pedreiros),
                        str(d.qtd_serventes),
                        str(d.qtd_empreiteiros),
                        str(d.qtd_pedreiros + d.qtd_serventes + d.qtd_empreiteiros),
                        d.resumo_atividades or "-",
                    ]
                    for d in diarios_obra[:15]
                ],
            )
        else:
            nota("Ainda não há registros diários para este empreendimento.", "")

    with tab_export:
        abas_xlsx = montar_abas_xlsx_obras(
            empreendimentos=todos_emps,
            mestres=mestres,
            pendencias=todas_pendencias,
            diarios=todos_diarios,
            emp_foco_id=emp.id,
        )
        xlsx_bytes = gerar_xlsx_bytes(abas_xlsx)
        st.download_button(
            "📥 Baixar Relatório Gerencial de Obras (.xlsx — Carteira, Matriz da Torre e Pendências)",
            data=xlsx_bytes,
            file_name=f"GESTAO_OBRAS_{emp.id}.xlsx",
            mime="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
            type="primary",
            width="stretch",
            key="btn_export_obras_xlsx",
        )

        st.write("")
        backup_json = repo.exportar_backup_json()
        st.download_button(
            "💾 Baixar Backup Completo (.json)",
            data=backup_json.encode("utf-8"),
            file_name="backup_gestao_obras.json",
            mime="application/json",
            width="stretch",
            key="btn_export_obras_json",
        )

        st.divider()
        col_imp, col_demo = st.columns([1.4, 1.0], gap="large")
        with col_imp:
            arquivo_up = st.file_uploader(
                "📤 Restaurar Backup (.json)",
                type=["json"],
                key="obras_upload_backup",
            )
            if arquivo_up is not None and st.button(
                "Importar Backup JSON",
                width="stretch",
                key="btn_importar_backup_json",
            ):
                conteudo_str = arquivo_up.getvalue().decode("utf-8", errors="replace")
                qtd_imp, erros_imp = repo.importar_backup_json(conteudo_str)
                if erros_imp:
                    st.warning(f"Importados {qtd_imp} registro(s) com avisos: {'; '.join(erros_imp)}")
                else:
                    st.session_state["obras_feedback"] = f"Backup restaurado: {qtd_imp} registro(s) importado(s)."
                st.session_state["obras_versao_matriz"] = (
                    int(st.session_state.get("obras_versao_matriz", 0)) + 1
                )
                st.rerun()

        with col_demo:
            st.markdown("**Manutenção**")
            if st.button("🔄 Restaurar Obras de Exemplo", width="stretch", key="btn_restaurar_demo"):
                repo.restaurar_exemplos_demo()
                st.session_state["obras_versao_matriz"] = (
                    int(st.session_state.get("obras_versao_matriz", 0)) + 1
                )
                st.session_state["obras_feedback"] = "Exemplos de demonstração restaurados."
                st.rerun()

            confirmar_del = st.checkbox(
                f"Confirmo a exclusão de '{emp.nome}'",
                key=f"chk_del_{emp.id}",
            )
            if st.button(
                "🗑️ Excluir Empreendimento Atual",
                disabled=not confirmar_del,
                width="stretch",
                key=f"btn_del_emp_{emp.id}",
            ):
                repo.remover_empreendimento(emp.id)
                st.session_state.pop("obras_emp_foco_id", None)
                st.session_state["obras_versao_matriz"] = (
                    int(st.session_state.get("obras_versao_matriz", 0)) + 1
                )
                st.session_state["obras_feedback"] = f"Empreendimento '{emp.nome}' removido."
                st.rerun()
