"""
Interface Streamlit da Gestão de Obras e Mestre:
- Seleção rápida de obra com modais diretos para Editar, Apagar e Criar Nova Obra
- 4 indicadores principais da obra em foco
- Mapa Visual da Torre por Pavimento (Matriz Pavimento × Serviço) + atualização em lote
- Central do Mestre (Pendências por andar, diário de canteiro e exportação .xlsx/JSON)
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
    grade_cards,
    nota,
    preservar_campos,
    tabela,
    titulo_secao,
)

_dialog = getattr(st, "dialog", None) or getattr(st, "experimental_dialog")

_ESTILO_CELULA_TORRE: Dict[str, Dict[str, str]] = {
    "PENDENTE": {"bg": "#f8fafc", "border": "#e2e8f0", "text": "#94a3b8", "curto": "—"},
    "COM_MESTRE": {"bg": "rgba(37, 99, 235, 0.10)", "border": "rgba(37, 99, 235, 0.26)", "text": "#1d4ed8", "curto": "● Mestre"},
    "VISTORIA": {"bg": "rgba(245, 158, 11, 0.13)", "border": "rgba(245, 158, 11, 0.30)", "text": "#92400e", "curto": "● Vistoria"},
    "CONCLUIDO": {"bg": "rgba(16, 185, 129, 0.12)", "border": "rgba(16, 185, 129, 0.28)", "text": "#065f46", "curto": "● Concluído"},
    "PROBLEMA": {"bg": "rgba(239, 68, 68, 0.12)", "border": "rgba(239, 68, 68, 0.28)", "text": "#991b1b", "curto": "● Bloqueado"},
}

_SAUDE_VISUAL: Dict[str, Dict[str, str]] = {
    "No Prazo": {"badge": "No Prazo", "bg": "#dcfce7", "fg": "#166534", "border": "#86efac"},
    "Atenção": {"badge": "Atenção", "bg": "#fef3c7", "fg": "#92400e", "border": "#fcd34d"},
    "Atrasado / Bloqueado": {"badge": "Alerta", "bg": "#fee2e2", "fg": "#991b1b", "border": "#fca5a5"},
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


@_dialog("✏️ Editar Obra")
def abrir_modal_editar_obra(emp_id: str) -> None:
    """Modal enxuto para editar dados principais, prazo e orçamento de uma obra."""
    repo = ObrasRepository()
    emp = repo.obter_empreendimento(emp_id)
    if emp is None:
        st.warning("Obra não encontrada.")
        return

    mestres = repo.listar_mestres()
    nome_in = st.text_input("Nome da Obra *", value=emp.nome, key="dlg_ed_nome")

    c1, c2 = st.columns(2)
    idx_st = (
        list(STATUS_EMPREENDIMENTO).index(emp.status_empreendimento)
        if emp.status_empreendimento in STATUS_EMPREENDIMENTO
        else 0
    )
    status_in = c1.selectbox(
        "Status",
        options=list(STATUS_EMPREENDIMENTO),
        index=idx_st,
        key="dlg_ed_status",
    )

    opcoes_m = ["Não definido"] + [m.nome for m in mestres]
    if emp.mestre_nome and emp.mestre_nome not in opcoes_m:
        opcoes_m.append(emp.mestre_nome)
    idx_m = opcoes_m.index(emp.mestre_nome) if emp.mestre_nome in opcoes_m else 0
    mestre_in = c2.selectbox(
        "Mestre Responsável",
        options=opcoes_m,
        index=idx_m,
        key="dlg_ed_mestre",
    )

    c3, c4 = st.columns(2)
    mes_in = c3.number_input(
        "Mês Atual",
        min_value=0,
        max_value=72,
        value=int(emp.mes_atual_obra),
        step=1,
        key="dlg_ed_mes",
    )
    prazo_in = c4.number_input(
        "Prazo (meses)",
        min_value=1,
        max_value=72,
        value=max(1, int(emp.prazo_obra_meses)),
        step=1,
        key="dlg_ed_prazo",
    )

    c5, c6 = st.columns(2)
    orc_in = c5.number_input(
        "Orçamento Previsto (R$)",
        min_value=0.0,
        value=float(emp.orcamento_obra_rs),
        step=100000.0,
        key="dlg_ed_orc",
    )
    real_in = c6.number_input(
        "Custo Realizado (R$)",
        min_value=0.0,
        value=float(emp.custo_realizado_rs),
        step=50000.0,
        key="dlg_ed_real",
    )

    with st.expander("Mais detalhes (endereço, SQL, engenheiro e notas)", expanded=False):
        end_in = st.text_input("Endereço", value=emp.endereco, key="dlg_ed_end")
        sql_in = st.text_input("SQL", value=emp.sqls, key="dlg_ed_sql")
        eng_in = st.text_input("Engenheiro Responsável", value=emp.engenheiro_responsavel, key="dlg_ed_eng")
        obs_in = st.text_area("Notas da Obra", value=emp.observacoes, height=70, key="dlg_ed_obs")

    if st.button("💾 Salvar Alterações", type="primary", width="stretch", key="dlg_ed_salvar"):
        if not nome_in.strip():
            st.warning("Informe o nome da obra.")
            return
        mestre_obj = next((m for m in mestres if m.nome == mestre_in), None)
        emp.nome = nome_in.strip()
        emp.status_empreendimento = status_in
        emp.mestre_id = mestre_obj.id if mestre_obj else None
        emp.mestre_nome = "" if mestre_in == "Não definido" else mestre_in
        emp.mes_atual_obra = int(mes_in)
        emp.prazo_obra_meses = max(1, int(prazo_in))
        emp.orcamento_obra_rs = float(orc_in)
        emp.custo_realizado_rs = float(real_in)
        emp.endereco = end_in.strip()
        emp.sqls = sql_in.strip()
        emp.engenheiro_responsavel = eng_in.strip()
        emp.observacoes = obs_in.strip()
        emp.atualizado_em = datetime.now().strftime("%Y-%m-%d %H:%M")
        repo.salvar_empreendimento(emp)
        st.session_state["obras_versao_matriz"] = int(st.session_state.get("obras_versao_matriz", 0)) + 1
        st.session_state["painel_versao_editor"] = int(st.session_state.get("painel_versao_editor", 0)) + 1
        st.session_state["obras_modal_feedback"] = f"Obra '{emp.nome}' atualizada."
        st.rerun()


@_dialog("🗑️ Apagar Obra")
def abrir_modal_apagar_obra(emp_id: str) -> None:
    """Modal de confirmação rápida para apagar uma obra e seus registros."""
    repo = ObrasRepository()
    emp = repo.obter_empreendimento(emp_id)
    if emp is None:
        st.warning("Obra não encontrada.")
        return

    st.markdown(f"Tem certeza que deseja apagar **{emp.nome}**?")
    st.caption("Esta ação remove a obra, suas pendências e os registros diários vinculados.")

    c1, c2 = st.columns(2)
    if c1.button("🗑️ Sim, apagar", type="primary", width="stretch", key="dlg_del_confirmar"):
        nome_removido = emp.nome
        repo.remover_empreendimento(emp.id)
        if st.session_state.get("obras_emp_foco_id") == emp.id:
            st.session_state.pop("obras_emp_foco_id", None)
        st.session_state["obras_versao_matriz"] = int(st.session_state.get("obras_versao_matriz", 0)) + 1
        st.session_state["painel_versao_editor"] = int(st.session_state.get("painel_versao_editor", 0)) + 1
        st.session_state["obras_modal_feedback"] = f"Obra '{nome_removido}' removida."
        st.rerun()

    if c2.button("Cancelar", width="stretch", key="dlg_del_cancelar"):
        st.rerun()


@_dialog("➕ Nova Obra")
def abrir_modal_nova_obra() -> None:
    """Modal enxuto para cadastrar uma nova obra manualmente."""
    repo = ObrasRepository()
    mestres = repo.listar_mestres()

    nome_in = st.text_input("Nome da Obra *", placeholder="Ex.: Residencial Moema", key="dlg_nova_nome")
    c1, c2 = st.columns(2)
    status_in = c1.selectbox(
        "Status Inicial",
        options=list(STATUS_EMPREENDIMENTO),
        index=2,
        key="dlg_nova_status",
    )
    opcoes_m = ["Não definido"] + [m.nome for m in mestres]
    mestre_in = c2.selectbox("Mestre Responsável", options=opcoes_m, index=0, key="dlg_nova_mestre")

    c3, c4, c5 = st.columns(3)
    tipo_in = c3.number_input("Pavimentos-Tipo", min_value=1, max_value=40, value=8, step=1, key="dlg_nova_tipo")
    sub_in = c4.number_input("Subsolos", min_value=0, max_value=5, value=1, step=1, key="dlg_nova_sub")
    prazo_in = c5.number_input("Prazo (meses)", min_value=1, max_value=60, value=24, step=1, key="dlg_nova_prazo")

    orc_in = st.number_input(
        "Orçamento Previsto (R$)",
        min_value=0.0,
        value=8000000.0,
        step=100000.0,
        key="dlg_nova_orc",
    )

    with st.expander("Endereço e SQL (opcional)", expanded=False):
        end_in = st.text_input("Endereço", placeholder="Rua / Av., Bairro — SP", key="dlg_nova_end")
        sql_in = st.text_input("SQL", placeholder="000.000.0000", key="dlg_nova_sql")

    if st.button("➕ Criar Obra", type="primary", width="stretch", key="dlg_nova_salvar"):
        if not nome_in.strip():
            st.warning("Informe o nome da obra.")
            return
        pavs = gerar_pavimentos_padrao_obra(
            num_subsolos=int(sub_in),
            incluir_terreo=True,
            num_pav_tipo=int(tipo_in),
            incluir_atico=True,
            area_laje_m2=320.0,
            uh_por_tipo=6,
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
            area_construida_m2=round(sum(p.area_m2 for p in pavs), 2),
            total_unidades=sum(p.unidades for p in pavs),
            orcamento_obra_rs=float(orc_in),
            prazo_obra_meses=int(prazo_in),
            pavimentos=pavs,
            matriz_status=inicializar_matriz_torre(pavs),
        )
        repo.salvar_empreendimento(nova)
        st.session_state["obras_emp_foco_id"] = nova.id
        st.session_state["obras_versao_matriz"] = int(st.session_state.get("obras_versao_matriz", 0)) + 1
        st.session_state["painel_versao_editor"] = int(st.session_state.get("painel_versao_editor", 0)) + 1
        st.session_state["obras_modal_feedback"] = f"Obra '{nova.nome}' criada."
        st.rerun()


def _renderizar_barra_lateral(
    repo: ObrasRepository,
    mestres: List[MestreObra],
    todos_emps: List[EmpreendimentoObra],
) -> tuple[str, str]:
    with st.sidebar:
        st.markdown("### Filtros")
        status_filtro = st.selectbox(
            "Status",
            options=["Todos"] + list(STATUS_EMPREENDIMENTO),
            index=0,
            key="obras_filtro_status",
        )

        nomes_mestres = sorted(
            {m.nome for m in mestres if m.nome.strip()}
            | {e.mestre_nome for e in todos_emps if (e.mestre_nome or "").strip()}
        )
        mestre_filtro = st.selectbox(
            "Mestre",
            options=["Todos"] + nomes_mestres,
            index=0,
            key="obras_filtro_mestre",
        )

        if st.session_state.get("estudo_viabilidade_atual") or st.session_state.get("resultado_terreno"):
            st.divider()
            if st.button(
                "📥 Importar Estudo Atual",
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
                        f"Obra '{emp_imp.nome}' importada ({len(emp_imp.pavimentos)} pavimentos)."
                    )
                    st.rerun()

        st.divider()
        with st.expander("👷 Novo Mestre de Obras", expanded=False):
            with st.form("form_novo_mestre", clear_on_submit=True):
                m_nome = st.text_input("Nome *", placeholder="Ex.: Mestre Carlos Eduardo")
                m_tel = st.text_input("Telefone", placeholder="(11) 99999-0000")
                m_esp = st.text_input("Especialidade", value="Geral / Edificações")
                if st.form_submit_button("Cadastrar Mestre", width="stretch"):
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
            tem_pend = any((pav.nome, cod) in pends_abertas_map for cod, _, _ in SERVICOS_TORRE)
            if tem_ativo or tem_pend:
                filtrados.append(pav)
        if filtrados:
            pavs_desc = filtrados

    ths_srv = "".join(
        f'<th style="padding:8px 6px;text-align:center;font-size:12px;background:#f8fafc;color:#1f2937;'
        f'border-bottom:2px solid #cbd5e1;min-width:102px;">{escape(rot)}</th>'
        for _, rot, _ in SERVICOS_TORRE
    )

    linhas_html: List[str] = []
    for pav in pavs_desc:
        linha = matriz.get(pav.nome, {})
        av_pav = ind.avanco_por_pavimento.get(pav.nome, 0.0)
        uh_txt = f" · {pav.unidades} UH" if pav.unidades > 0 else ""
        tooltip_pav = f"{pav.nome} · Cota {pav.cota_m:+.2f} m · {pav.area_m2:,.0f} m²{uh_txt}"

        tds_srv: List[str] = []
        for cod_srv, rot_srv, _ in SERVICOS_TORRE:
            st_cod = linha.get(cod_srv, "PENDENTE")
            st_css = _ESTILO_CELULA_TORRE.get(st_cod, _ESTILO_CELULA_TORRE["PENDENTE"])
            pends_cel = pends_abertas_map.get((pav.nome, cod_srv), [])
            badge_pend = f' ⚠️{len(pends_cel)}' if pends_cel else ""
            rot_completo = codigo_para_rotulo_celula(st_cod)
            titulos_pends = " | ".join(p.titulo for p in pends_cel[:2])
            tooltip = f"{pav.nome} · {rot_srv}: {rot_completo}"
            if titulos_pends:
                tooltip += f" — Pendências: {titulos_pends}"

            tds_srv.append(
                f'<td title="{escape(tooltip)}" style="padding:5px 4px;border-bottom:1px solid #f1f5f9;">'
                f'<div style="background:{st_css["bg"]};border:1px solid {st_css["border"]};'
                f'color:{st_css["text"]};border-radius:999px;padding:5px 8px;font-size:11.5px;'
                f'font-weight:600;text-align:center;white-space:nowrap;">'
                f'{escape(st_css["curto"])}{escape(badge_pend)}</div></td>'
            )

        linhas_html.append(
            f'<tr>'
            f'<td title="{escape(tooltip_pav)}" style="padding:7px 10px;border-bottom:1px solid #f1f5f9;background:#ffffff;min-width:140px;">'
            f'<div style="font-weight:650;font-size:13px;color:#0f172a;">{escape(pav.nome)}</div>'
            f'</td>'
            f'<td style="padding:6px 8px;border-bottom:1px solid #f1f5f9;min-width:82px;text-align:right;">'
            f'<div style="font-weight:650;font-size:12.5px;color:#0f172a;font-variant-numeric:tabular-nums;">{av_pav:.0f}%</div>'
            f'<div style="height:6px;background:#e2e8f0;border-radius:999px;overflow:hidden;margin-top:3px;">'
            f'<div style="width:{min(100.0, av_pav):.1f}%;height:100%;background:#10b981;border-radius:999px;"></div>'
            f'</div></td>'
            + "".join(tds_srv)
            + '</tr>'
        )

    tds_rodape = "".join(
        f'<td style="padding:8px 6px;text-align:center;font-weight:700;font-size:12px;'
        f'background:#fffbeb;color:#78350f;border-top:2px solid #f59e0b;font-variant-numeric:tabular-nums;">'
        f'{ind.avanco_por_servico.get(cod, 0.0):.0f}%</td>'
        for cod, _, _ in SERVICOS_TORRE
    )

    tabela_html = (
        '<div class="vb-table-wrap" style="margin-top:8px;">'
        '<table style="width:100%;border-collapse:collapse;">'
        '<thead><tr>'
        '<th style="padding:9px 10px;text-align:left;font-size:12px;background:#f8fafc;color:#334155;border-bottom:2px solid #e2e8f0;">Pavimento</th>'
        '<th style="padding:9px 8px;text-align:right;font-size:12px;background:#f8fafc;color:#334155;border-bottom:2px solid #e2e8f0;">Avanço</th>'
        f'{ths_srv}'
        '</tr></thead>'
        f'<tbody>{"".join(linhas_html)}'
        '<tr>'
        '<td style="padding:8px 10px;font-weight:700;font-size:12.5px;background:#fffbeb;color:#78350f;border-top:2px solid #f59e0b;">TOTAL</td>'
        f'<td style="padding:8px 8px;text-align:right;font-weight:700;font-size:12.5px;background:#fffbeb;color:#78350f;border-top:2px solid #f59e0b;font-variant-numeric:tabular-nums;">{ind.avanco_fisico_pct:.0f}%</td>'
        f'{tds_rodape}'
        '</tr></tbody></table></div>'
    )
    st.markdown(tabela_html, unsafe_allow_html=True)


def renderizar_pagina_gestao_obras() -> None:
    """Renderiza a página enxuta de Gestão de Obras, Torre por Pavimento e Central do Mestre."""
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

    col_tit, col_lnk = st.columns([2.4, 1.0], vertical_alignment="center")
    with col_tit:
        st.markdown("## Gestão de Obras e Mestre")
    with col_lnk:
        _page_link_seguro(
            "pages/4_Gerenciamento_Obras.py",
            label="Todas as Obras →",
            icon="📊",
        )

    for chave_fb in ("obras_feedback", "obras_modal_feedback"):
        feedback = st.session_state.pop(chave_fb, None)
        if feedback:
            st.success(feedback)

    status_filtro, mestre_filtro = _renderizar_barra_lateral(repo, mestres, todos_emps)

    if not todos_emps:
        nota(
            "Nenhuma obra cadastrada. Cadastre uma nova obra ou restaure os exemplos abaixo.",
            "warn",
        )
        c_v1, c_v2 = st.columns(2)
        if c_v1.button("+ Nova Obra", type="primary", width="stretch", key="obras_btn_nova_vazio"):
            abrir_modal_nova_obra()
        if c_v2.button("Restaurar Exemplos", width="stretch", key="btn_restaurar_vazio"):
            repo.restaurar_exemplos_demo()
            st.rerun()
        return

    resumo = calcular_resumo_carteira(todos_emps, mestres, todas_pendencias, todos_diarios)

    emps_filtrados = [
        e
        for e in todos_emps
        if (status_filtro == "Todos" or e.status_empreendimento == status_filtro)
        and (mestre_filtro == "Todos" or (e.mestre_nome or "").strip() == mestre_filtro)
    ]
    if not emps_filtrados:
        nota("Nenhuma obra corresponde aos filtros. Exibindo todas.", "warn")
        emps_filtrados = todos_emps

    ids_filtrados = [e.id for e in emps_filtrados]
    foco_salvo = st.session_state.get("obras_emp_foco_id")
    if foco_salvo not in ids_filtrados:
        foco_salvo = ids_filtrados[0]
        st.session_state["obras_emp_foco_id"] = foco_salvo

    # -----------------------------------------------------------------------
    # Barra de Seleção e Ações Diretas (Editar / Apagar / Nova Obra)
    # -----------------------------------------------------------------------
    nomes_por_id = {
        e.id: f"{e.nome} ({resumo.indicadores_por_obra[e.id].avanco_fisico_pct:.0f}%)"
        for e in emps_filtrados
    }
    bsel, bedit, bdel, bnova = st.columns([2.2, 0.75, 0.75, 0.85], vertical_alignment="bottom")
    emp_foco_id = bsel.selectbox(
        "Obra selecionada",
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

    if bedit.button("Editar", width="stretch", key=f"obras_btn_editar_{emp.id}"):
        abrir_modal_editar_obra(emp.id)
    if bdel.button("Apagar", width="stretch", key=f"obras_btn_apagar_{emp.id}"):
        abrir_modal_apagar_obra(emp.id)
    if bnova.button("+ Nova Obra", width="stretch", key="obras_btn_nova_obra"):
        abrir_modal_nova_obra()

    # -----------------------------------------------------------------------
    # 4 Indicadores Principais da Obra em Foco
    # -----------------------------------------------------------------------
    grade_cards(
        [
            (
                "Avanço Físico",
                f"{ind.avanco_fisico_pct:.0f}%",
                f"Previsto {ind.avanco_previsto_pct:.0f}% · Mês {emp.mes_atual_obra}/{emp.prazo_obra_meses}",
            ),
            (
                "Status",
                saude_cfg["badge"],
                emp.status_empreendimento,
            ),
            (
                "Mestre",
                emp.mestre_nome or "Não definido",
                f"Frente: {ind.pavimento_frente_atual}",
            ),
            (
                "Pendências",
                f"{ind.pendencias_abertas} aberta(s)",
                f"{ind.celulas_problema} bloqueio(s) na torre",
            ),
        ]
    )

    if ind.alertas:
        alerta_principal = ind.alertas[0]
        eh_critico = any(
            k in alerta_principal for k in ("PARALISADO", "Problema", "crítica", "Desvio de prazo")
        )
        nota(alerta_principal, "alert" if eh_critico else "warn")
        if len(ind.alertas) > 1:
            with st.expander(f"Ver mais {len(ind.alertas) - 1} alerta(s) da obra", expanded=False):
                for al_extra in ind.alertas[1:]:
                    nota(al_extra, "warn")

    # -----------------------------------------------------------------------
    # Mapa Visual da Torre por Pavimento
    # -----------------------------------------------------------------------
    titulo_secao("Torre por Pavimento")
    pendencias_obra = [p for p in todas_pendencias if p.empreendimento_id == emp.id]

    c_leg, c_filt = st.columns([2.0, 1.2], vertical_alignment="center")
    c_leg.markdown(
        '<div style="display:flex;flex-wrap:wrap;gap:10px;font-size:12px;color:#64748b;font-weight:500;">'
        '<span>— Pendente</span>'
        '<span style="color:#1d4ed8;">● Mestre</span>'
        '<span style="color:#92400e;">● Vistoria</span>'
        '<span style="color:#065f46;">● Concluído</span>'
        '<span style="color:#991b1b;">● Bloqueado</span>'
        '</div>',
        unsafe_allow_html=True,
    )
    modo_andares = c_filt.radio(
        "Andares",
        options=["Todos", "Em atividade / problema"],
        horizontal=True,
        label_visibility="collapsed",
        key="obras_filtro_andares",
    )

    _renderizar_elevacao_torre(
        emp=emp,
        ind=ind,
        pendencias_obra=pendencias_obra,
        apenas_ativos=(modo_andares != "Todos"),
    )

    st.write("")
    pavs_asc = sorted(emp.pavimentos, key=lambda p: p.ordem)
    if pavs_asc:
        nomes_pav_asc = [p.nome for p in pavs_asc]
        ordens_por_nome = {p.nome: p.ordem for p in pavs_asc}
        bl1, bl2, bl3, bl4, bl5 = st.columns([1.0, 1.0, 1.5, 1.1, 0.9], vertical_alignment="bottom")
        pav_ini_nome = bl1.selectbox("Do pavimento", options=nomes_pav_asc, index=0, key=f"lote_ini_{emp.id}")
        pav_fim_nome = bl2.selectbox(
            "Até o pavimento", options=nomes_pav_asc, index=len(nomes_pav_asc) - 1, key=f"lote_fim_{emp.id}"
        )
        srv_lote = bl3.multiselect(
            "Serviço(s)",
            options=[cod for cod, _, _ in SERVICOS_TORRE],
            default=[SERVICOS_TORRE[0][0]],
            format_func=nome_servico_torre,
            key=f"lote_srv_{emp.id}",
        )
        st_lote_rot = bl4.selectbox(
            "Novo Status", options=rotulos_status_celula(), index=1, key=f"lote_st_{emp.id}"
        )
        if bl5.button("⚡ Aplicar na Torre", type="primary", width="stretch", key=f"btn_lote_{emp.id}"):
            if not srv_lote:
                st.warning("Selecione ao menos um serviço.")
            else:
                emp_atualizado = aplicar_status_em_lote(
                    emp=emp,
                    servicos_codigos=srv_lote,
                    ordem_inicial=ordens_por_nome[pav_ini_nome],
                    ordem_final=ordens_por_nome[pav_fim_nome],
                    novo_status=rotulo_para_codigo_celula(st_lote_rot),
                )
                repo.salvar_empreendimento(emp_atualizado)
                st.session_state["obras_versao_matriz"] = int(st.session_state.get("obras_versao_matriz", 0)) + 1
                st.session_state["obras_feedback"] = "Torre atualizada."
                st.rerun()

    with st.expander("✏️ Editar células individualmente na tabela", expanded=False):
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
            "Avanço (%)": st.column_config.NumberColumn("Avanço (%)", disabled=True, format="%.0f%%"),
        }
        opcoes_cel = rotulos_status_celula()
        for _, rot_srv, _ in SERVICOS_TORRE:
            col_cfg[rot_srv] = st.column_config.SelectboxColumn(rot_srv, options=opcoes_cel, required=True)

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
    # Central do Mestre (Enxuta)
    # -----------------------------------------------------------------------
    titulo_secao("Central do Mestre")
    tab_pend, tab_mestres, tab_export = st.tabs(
        [
            f"🚨 Pendências ({ind.pendencias_abertas})",
            "👷 Mestre & Diário",
            "📥 Exportar / Backup",
        ]
    )

    with tab_pend:
        with st.expander("➕ Nova Pendência", expanded=False):
            with st.form(f"form_nova_pend_{emp.id}", clear_on_submit=True):
                pc1, pc2, pc3, pc4 = st.columns([1.0, 1.1, 0.8, 1.1])
                p_pav = pc1.selectbox("Pavimento", options=[p.nome for p in pavs_asc] or ["Geral"])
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
                p_titulo = pc5.text_input("Título *", placeholder="Ex.: Falta registro na prumada")
                p_desc = pc6.text_input("Detalhes", placeholder="Ação necessária")
                marcar_prob = st.checkbox("Marcar célula na torre como 🟥 Problema", value=True)

                if st.form_submit_button("➕ Registrar Pendência", type="primary"):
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
            label_visibility="collapsed",
            key=f"filtro_pend_{emp.id}",
        )
        pends_exibir = (
            [p for p in pendencias_obra if p.status != "Resolvida"]
            if filtro_pend == "Apenas pendentes"
            else pendencias_obra
        )
        if not pends_exibir:
            nota("Nenhuma pendência neste filtro.", "")
        else:
            for pd_item in pends_exibir:
                prio_icon = {"Crítica": "🔴", "Alta": "🟠", "Normal": "🔵"}.get(pd_item.prioridade, "⚪")
                with st.container(border=True):
                    top_l, top_r = st.columns([2.4, 1.5], vertical_alignment="center")
                    with top_l:
                        st.markdown(
                            f"{prio_icon} **{pd_item.titulo}** · "
                            f"`{pd_item.pavimento_nome}` · `{nome_servico_torre(pd_item.servico_codigo)}`"
                        )
                        if pd_item.descricao:
                            st.caption(pd_item.descricao)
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
        with st.expander("➕ Registrar Diário de Hoje", expanded=False):
            with st.form(f"form_diario_{emp.id}", clear_on_submit=True):
                dc1, dc2, dc3 = st.columns([0.9, 1.1, 1.0])
                d_data = dc1.date_input("Data", value=date.today())
                op_m_diario = [emp.mestre_nome] if emp.mestre_nome else []
                for m in mestres:
                    if m.nome not in op_m_diario:
                        op_m_diario.append(m.nome)
                if not op_m_diario:
                    op_m_diario = ["Mestre da Obra"]
                d_mestre = dc2.selectbox("Mestre", options=op_m_diario)
                d_clima = dc3.selectbox("Clima", options=list(CLIMAS_DIARIO), index=0)

                dc4, dc5, dc6 = st.columns(3)
                d_ped = dc4.number_input("Pedreiros", min_value=0, max_value=300, value=10, step=1)
                d_serv = dc5.number_input("Serventes", min_value=0, max_value=300, value=8, step=1)
                d_emp = dc6.number_input("Empreiteiros", min_value=0, max_value=300, value=6, step=1)
                d_resumo = st.text_area("Resumo do dia", height=70)
                if st.form_submit_button("📝 Salvar Diário", type="primary"):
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
                    st.session_state["obras_feedback"] = "Diário registrado."
                    st.rerun()

        if resumo.carga_por_mestre:
            tabela(
                ["Mestre", "Obras Ativas", "🟦 Com Mestre", "🟨 Vistoria", "🟥 Bloq.", "Efetivo"],
                [
                    [
                        rm.mestre_nome,
                        str(rm.obras_ativas),
                        str(rm.frentes_com_mestre),
                        str(rm.frentes_aguardando_vistoria),
                        str(rm.frentes_com_problema),
                        str(rm.efetivo_ultimo_registro),
                    ]
                    for rm in resumo.carga_por_mestre
                ],
            )

        diarios_obra = [d for d in todos_diarios if d.empreendimento_id == emp.id]
        if diarios_obra:
            st.write("")
            tabela(
                ["Data", "Mestre", "Clima", "Efetivo Total", "Resumo"],
                [
                    [
                        d.data_registro,
                        d.mestre_nome,
                        d.clima,
                        str(d.qtd_pedreiros + d.qtd_serventes + d.qtd_empreiteiros),
                        d.resumo_atividades or "-",
                    ]
                    for d in diarios_obra[:10]
                ],
            )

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
            "📥 Baixar Planilha (.xlsx)",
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
            "💾 Baixar Backup (.json)",
            data=backup_json.encode("utf-8"),
            file_name="backup_gestao_obras.json",
            mime="application/json",
            width="stretch",
            key="btn_export_obras_json",
        )

        st.divider()
        col_imp, col_demo = st.columns([1.4, 1.0], gap="large")
        with col_imp:
            arquivo_up = st.file_uploader("📤 Restaurar Backup (.json)", type=["json"], key="obras_upload_backup")
            if arquivo_up is not None and st.button(
                "Importar Backup JSON", width="stretch", key="btn_importar_backup_json"
            ):
                conteudo_str = arquivo_up.getvalue().decode("utf-8", errors="replace")
                qtd_imp, erros_imp = repo.importar_backup_json(conteudo_str)
                if erros_imp:
                    st.warning(f"Importados {qtd_imp} registro(s) com avisos: {'; '.join(erros_imp)}")
                else:
                    st.session_state["obras_feedback"] = f"Backup restaurado: {qtd_imp} registro(s)."
                st.session_state["obras_versao_matriz"] = int(st.session_state.get("obras_versao_matriz", 0)) + 1
                st.rerun()
        with col_demo:
            if st.button("🔄 Restaurar Obras de Exemplo", width="stretch", key="btn_restaurar_demo"):
                repo.restaurar_exemplos_demo()
                st.session_state["obras_versao_matriz"] = int(st.session_state.get("obras_versao_matriz", 0)) + 1
                st.session_state["obras_feedback"] = "Exemplos restaurados."
                st.rerun()
