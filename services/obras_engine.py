"""
Motor de Gestão de Obras, Matriz Visual da Torre por Pavimento e Indicadores do Mestre.
Regras puras de negócio (Lean Construction, sequência construtiva e consolidação da carteira),
sem dependências de Streamlit ou UI.
"""

from dataclasses import replace
from datetime import datetime
from typing import Any, Dict, List, Optional, Tuple
from uuid import uuid4

from domain.obras_models import (
    GRUPOS_FASE_OBRA,
    SERVICOS_TORRE,
    STATUS_CELULA_TORRE,
    EmpreendimentoObra,
    IndicadoresObra,
    LinhaAndamentoObra,
    MestreObra,
    PavimentoObra,
    PendenciaCampo,
    RegistroDiarioMestre,
    ResumoCarteiraObras,
    ResumoMestre,
    codigo_para_rotulo_celula,
    nome_servico_torre,
    rotulo_para_codigo_celula,
)
from domain.viabilidade_models import (
    EntradaGeo,
    IndicesLegais,
    QuadroAreas,
    ResultadoFinanceiroCronograma,
)


def _agora_str() -> str:
    return datetime.now().strftime("%Y-%m-%d %H:%M")


def gerar_pavimentos_padrao_obra(
    num_subsolos: int = 1,
    incluir_terreo: bool = True,
    num_pav_tipo: int = 8,
    incluir_atico: bool = True,
    area_laje_m2: float = 320.0,
    uh_por_tipo: int = 6,
) -> List[PavimentoObra]:
    """
    Gera a lista ordenada de pavimentos da base (ordem=0) até o topo do edifício.
    """
    pavs: List[PavimentoObra] = []
    ordem = 0
    area_base = round(max(0.0, float(area_laje_m2)), 2)
    n_sub = max(0, int(num_subsolos))
    n_tipo = max(0, int(num_pav_tipo))
    uh_tipo = max(0, int(uh_por_tipo))

    for s in range(n_sub, 0, -1):
        pavs.append(
            PavimentoObra(
                ordem=ordem,
                nome=f"{s}º Subsolo",
                tipo="inferior",
                cota_m=round(-3.0 * s, 2),
                area_m2=area_base,
                unidades=0,
            )
        )
        ordem += 1

    if incluir_terreo:
        pavs.append(
            PavimentoObra(
                ordem=ordem,
                nome="Térreo",
                tipo="terreo",
                cota_m=0.0,
                area_m2=area_base,
                unidades=0,
            )
        )
        ordem += 1

    for i in range(1, n_tipo + 1):
        cota = round((i if incluir_terreo else (i - 1)) * 2.85, 2)
        pavs.append(
            PavimentoObra(
                ordem=ordem,
                nome=f"{i}º Pav. Tipo",
                tipo="tipo",
                cota_m=cota,
                area_m2=area_base,
                unidades=uh_tipo,
            )
        )
        ordem += 1

    if incluir_atico:
        topo_idx = (n_tipo + 1) if incluir_terreo else max(1, n_tipo)
        pavs.append(
            PavimentoObra(
                ordem=ordem,
                nome="Ático / Cobertura",
                tipo="atico",
                cota_m=round(topo_idx * 2.85, 2),
                area_m2=round(area_base * 0.45, 2),
                unidades=0,
            )
        )

    return pavs


def inicializar_matriz_torre(
    pavimentos: List[PavimentoObra],
    matriz_existente: Optional[Dict[str, Dict[str, str]]] = None,
    status_inicial: str = "PENDENTE",
) -> Dict[str, Dict[str, str]]:
    """
    Garante que todo pavimento possua todos os serviços de `SERVICOS_TORRE` com código válido,
    preservando apontamentos anteriores presentes em `matriz_existente`.
    """
    padrao = status_inicial if status_inicial in STATUS_CELULA_TORRE else "PENDENTE"
    existente = matriz_existente or {}
    nova_matriz: Dict[str, Dict[str, str]] = {}

    for pav in pavimentos:
        linha_ant = existente.get(pav.nome, {}) or {}
        linha_nova: Dict[str, str] = {}
        for cod_srv, _, _ in SERVICOS_TORRE:
            val_bruto = linha_ant.get(cod_srv)
            if isinstance(val_bruto, str) and val_bruto.strip():
                if val_bruto in STATUS_CELULA_TORRE:
                    linha_nova[cod_srv] = val_bruto
                else:
                    cod_conv = rotulo_para_codigo_celula(val_bruto)
                    # Só aceita conversão se realmente veio de um rótulo conhecido
                    if val_bruto.strip() == codigo_para_rotulo_celula(cod_conv):
                        linha_nova[cod_srv] = cod_conv
                    else:
                        linha_nova[cod_srv] = padrao
            else:
                linha_nova[cod_srv] = padrao
        nova_matriz[pav.nome] = linha_nova

    return nova_matriz


def criar_empreendimento_de_viabilidade(
    nome: str,
    entrada: EntradaGeo,
    indices: IndicesLegais,
    quadro: QuadroAreas,
    fin_cron: Optional[ResultadoFinanceiroCronograma] = None,
    sistema_construtivo: str = "Alvenaria Estrutural",
    mestre_nome: str = "",
    engenheiro_responsavel: str = "",
    emp_existente: Optional[EmpreendimentoObra] = None,
) -> EmpreendimentoObra:
    """
    Converte os dados reais do Estudo de Viabilidade (GeoSampa + Quadro de Áreas + Financeiro)
    em um `EmpreendimentoObra` pronto para o acompanhamento na torre.
    """
    pavs_obra: List[PavimentoObra] = []
    totais_pav = quadro.total_por_pavimento or []
    cota_base = float(quadro.pavimentos[0].cota_m) if quadro.pavimentos else 0.0

    for idx, pav in enumerate(quadro.pavimentos):
        area_pav = float(totais_pav[idx]) if idx < len(totais_pav) else float(sum(pav.areas.values()))
        uh_pav = int(round(sum(float(v) for v in pav.unidades.values())))
        pavs_obra.append(
            PavimentoObra(
                ordem=idx,
                nome=pav.nome,
                tipo=pav.tipo,
                cota_m=round(float(pav.cota_m) - cota_base, 2),
                area_m2=round(area_pav, 2),
                unidades=uh_pav,
            )
        )

    sqls_txt = " + ".join(entrada.sqls) if entrada.sqls else ""
    nome_final = (nome or "").strip() or (f"Empreendimento {sqls_txt}" if sqls_txt else "Novo Empreendimento")
    matriz_preservada = emp_existente.matriz_status if emp_existente else None
    matriz = inicializar_matriz_torre(pavs_obra, matriz_preservada)

    orcamento = (
        round(float(fin_cron.custo_obra_direto_rs), 2)
        if fin_cron is not None
        else (emp_existente.orcamento_obra_rs if emp_existente else 0.0)
    )
    vgv = (
        round(float(fin_cron.vgv_bruto_rs), 2)
        if fin_cron is not None
        else (emp_existente.vgv_previsto_rs if emp_existente else 0.0)
    )
    prazo = (
        max(1, int(fin_cron.prazo_obra_meses))
        if fin_cron is not None and fin_cron.prazo_obra_meses
        else (emp_existente.prazo_obra_meses if emp_existente else 24)
    )

    return EmpreendimentoObra(
        id=emp_existente.id if emp_existente else f"emp_{uuid4().hex[:8]}",
        nome=nome_final,
        endereco=entrada.endereco or (emp_existente.endereco if emp_existente else ""),
        sqls=sqls_txt,
        zona=indices.zona or entrada.zona or "",
        sistema_construtivo=sistema_construtivo or "Alvenaria Estrutural",
        status_empreendimento=(
            emp_existente.status_empreendimento if emp_existente else "Estudo / Viabilidade"
        ),
        mestre_id=emp_existente.mestre_id if emp_existente else None,
        mestre_nome=(emp_existente.mestre_nome if emp_existente and emp_existente.mestre_nome else mestre_nome) or "",
        engenheiro_responsavel=(
            emp_existente.engenheiro_responsavel
            if emp_existente and emp_existente.engenheiro_responsavel
            else engenheiro_responsavel
        ) or "",
        area_terreno_m2=round(float(entrada.area_terreno_m2 or 0.0), 2),
        area_construida_m2=round(float(quadro.area_construida_m2 or 0.0), 2),
        total_unidades=int(round(float(quadro.total_unidades or 0.0))),
        orcamento_obra_rs=orcamento,
        custo_realizado_rs=emp_existente.custo_realizado_rs if emp_existente else 0.0,
        vgv_previsto_rs=vgv,
        prazo_obra_meses=prazo,
        mes_atual_obra=emp_existente.mes_atual_obra if emp_existente else 0,
        pavimentos=pavs_obra,
        matriz_status=matriz,
        observacoes=emp_existente.observacoes if emp_existente else "",
        atualizado_em=_agora_str(),
    )


def aplicar_status_em_lote(
    emp: EmpreendimentoObra,
    servicos_codigos: List[str],
    ordem_inicial: int,
    ordem_final: int,
    novo_status: str,
) -> EmpreendimentoObra:
    """
    Aplica `novo_status` na matriz da torre para todos os pavimentos entre
    `ordem_inicial` e `ordem_final` (inclusive) nos serviços selecionados.
    """
    status_cod = novo_status if novo_status in STATUS_CELULA_TORRE else rotulo_para_codigo_celula(novo_status)
    codigos_validos = {cod for cod, _, _ in SERVICOS_TORRE}
    alvos_srv = [s for s in servicos_codigos if s in codigos_validos]

    matriz = inicializar_matriz_torre(emp.pavimentos, emp.matriz_status)
    lo = min(int(ordem_inicial), int(ordem_final))
    hi = max(int(ordem_inicial), int(ordem_final))

    for pav in emp.pavimentos:
        if lo <= pav.ordem <= hi:
            linha = matriz.setdefault(pav.nome, {})
            for cod_srv in alvos_srv:
                linha[cod_srv] = status_cod

    return replace(emp, matriz_status=matriz, atualizado_em=_agora_str())


def calcular_indicadores_obra(
    emp: EmpreendimentoObra,
    pendencias: List[PendenciaCampo],
) -> IndicadoresObra:
    """
    Calcula avanço físico ponderado (por peso de serviço e área de pavimento),
    desvio de prazo, saúde do empreendimento e alertas de Lean Construction.
    """
    pavimentos = emp.pavimentos or []
    matriz = inicializar_matriz_torre(pavimentos, emp.matriz_status)
    pesos = {cod: peso for cod, _, peso in SERVICOS_TORRE}
    soma_pesos = sum(pesos.values()) or 100.0

    avanco_por_pavimento: Dict[str, float] = {}
    celulas_concluidas = 0
    celulas_em_execucao = 0
    celulas_vistoria = 0
    celulas_problema = 0
    frentes_problema_desc: List[str] = []
    alertas: List[str] = []

    tem_conflito = False
    tem_inversao = False
    tem_custo_excedido = False

    if emp.status_empreendimento == "Paralisado":
        alertas.append("Empreendimento marcado como PARALISADO.")

    servicos_pos_estrutura = (
        "instalacoes",
        "estanqueidade",
        "revestimentos",
        "acabamento_final",
        "vistoria_mestre",
    )
    status_ativos_ou_concluidos = ("COM_MESTRE", "VISTORIA", "CONCLUIDO")

    for pav in pavimentos:
        linha = matriz.get(pav.nome, {})
        av_pav = 0.0
        qtd_com_mestre_andar = 0

        for cod_srv, rot_srv, peso in SERVICOS_TORRE:
            st_cod = linha.get(cod_srv, "PENDENTE")
            fator = STATUS_CELULA_TORRE.get(st_cod, ("", 0.0))[1]
            av_pav += (peso / soma_pesos) * 100.0 * fator

            if st_cod == "CONCLUIDO":
                celulas_concluidas += 1
            elif st_cod == "COM_MESTRE":
                celulas_em_execucao += 1
                qtd_com_mestre_andar += 1
            elif st_cod == "VISTORIA":
                celulas_vistoria += 1
            elif st_cod == "PROBLEMA":
                celulas_problema += 1
                if len(frentes_problema_desc) < 4:
                    frentes_problema_desc.append(f"{pav.nome} · {rot_srv}")

        avanco_por_pavimento[pav.nome] = round(av_pav, 1)

        if qtd_com_mestre_andar >= 3:
            tem_conflito = True
            alertas.append(
                f"Conflito potencial no {pav.nome}: {qtd_com_mestre_andar} frentes simultâneas 'Com o Mestre'."
            )

        st_est = linha.get("estrutura", "PENDENTE")
        st_ved = linha.get("vedacao", "PENDENTE")
        st_inst = linha.get("instalacoes", "PENDENTE")
        if st_est == "PENDENTE" and any(
            linha.get(s) in status_ativos_ou_concluidos for s in servicos_pos_estrutura
        ):
            tem_inversao = True
            alertas.append(
                f"Inversão de sequência no {pav.nome}: serviço posterior iniciado com Estrutura ainda Pendente."
            )
        elif linha.get("acabamento_final") in status_ativos_ou_concluidos and (
            st_ved == "PENDENTE" or st_inst == "PENDENTE"
        ):
            tem_inversao = True
            alertas.append(
                f"Inversão de sequência no {pav.nome}: Pintura & Louças iniciada antes de Vedação/Elétrica & Hidro."
            )

    soma_areas = sum(max(0.0, p.area_m2) for p in pavimentos)
    avanco_por_servico: Dict[str, float] = {}
    for cod_srv, _, _ in SERVICOS_TORRE:
        if not pavimentos:
            avanco_por_servico[cod_srv] = 0.0
            continue
        if soma_areas > 0:
            val_srv = sum(
                max(0.0, p.area_m2) * STATUS_CELULA_TORRE.get(matriz[p.nome][cod_srv], ("", 0.0))[1] * 100.0
                for p in pavimentos
            ) / soma_areas
        else:
            val_srv = sum(
                STATUS_CELULA_TORRE.get(matriz[p.nome][cod_srv], ("", 0.0))[1] * 100.0
                for p in pavimentos
            ) / len(pavimentos)
        avanco_por_servico[cod_srv] = round(val_srv, 1)

    if not pavimentos:
        avanco_fisico_pct = 0.0
    elif soma_areas > 0:
        avanco_fisico_pct = round(
            sum(max(0.0, p.area_m2) * avanco_por_pavimento[p.nome] for p in pavimentos) / soma_areas,
            1,
        )
    else:
        avanco_fisico_pct = round(
            sum(avanco_por_pavimento[p.nome] for p in pavimentos) / len(pavimentos),
            1,
        )

    if emp.status_empreendimento in ("Estudo / Viabilidade", "Aprovação & Projetos"):
        avanco_previsto_pct = 0.0
    elif emp.status_empreendimento == "Concluído / Entregue":
        avanco_previsto_pct = 100.0
    else:
        avanco_previsto_pct = min(
            100.0,
            round((max(0, int(emp.mes_atual_obra)) / max(1, int(emp.prazo_obra_meses))) * 100.0, 1),
        )

    desvio_prazo_pct = round(avanco_fisico_pct - avanco_previsto_pct, 1)

    pends_abertas = [
        pd for pd in pendencias if pd.empreendimento_id == emp.id and pd.status != "Resolvida"
    ]
    pendencias_abertas = len(pends_abertas)
    pendencias_criticas = sum(1 for pd in pends_abertas if pd.prioridade == "Crítica")

    if celulas_problema > 0:
        detalhe = ", ".join(frentes_problema_desc)
        sufixo = "…" if celulas_problema > len(frentes_problema_desc) else ""
        alertas.insert(0, f"Há {celulas_problema} frente(s) com 🟥 Problema na torre ({detalhe}{sufixo}).")

    if pendencias_criticas > 0:
        alertas.append(f"{pendencias_criticas} pendência(s) crítica(s) em aberto aguardando solução.")

    if desvio_prazo_pct < -10.0:
        alertas.append(
            f"Desvio de prazo de {desvio_prazo_pct:+.1f} p.p. "
            f"({avanco_fisico_pct:.1f}% real × {avanco_previsto_pct:.1f}% previsto)."
        )

    if emp.orcamento_obra_rs > 0 and emp.custo_realizado_rs > emp.orcamento_obra_rs * 1.05:
        tem_custo_excedido = True
        excesso_pct = ((emp.custo_realizado_rs / emp.orcamento_obra_rs) - 1.0) * 100.0
        alertas.append(
            f"Custo realizado excede o orçamento previsto em {excesso_pct:.1f}%."
        )

    if (
        emp.status_empreendimento == "Paralisado"
        or celulas_problema > 0
        or pendencias_criticas > 0
        or desvio_prazo_pct < -15.0
    ):
        saude = "Atrasado / Bloqueado"
    elif (
        pendencias_abertas > 0
        or desvio_prazo_pct < -5.0
        or tem_conflito
        or tem_inversao
        or tem_custo_excedido
    ):
        saude = "Atenção"
    else:
        saude = "No Prazo"

    pavimento_frente_atual = "Aguardando início"
    for pav in sorted(pavimentos, key=lambda p: p.ordem, reverse=True):
        linha = matriz.get(pav.nome, {})
        if any(st in ("COM_MESTRE", "VISTORIA", "PROBLEMA") for st in linha.values()):
            pavimento_frente_atual = pav.nome
            break
    if pavimento_frente_atual == "Aguardando início" and pavimentos and avanco_fisico_pct >= 99.9:
        pavimento_frente_atual = "Concluído"

    return IndicadoresObra(
        empreendimento_id=emp.id,
        avanco_fisico_pct=avanco_fisico_pct,
        avanco_previsto_pct=avanco_previsto_pct,
        desvio_prazo_pct=desvio_prazo_pct,
        avanco_por_pavimento=avanco_por_pavimento,
        avanco_por_servico=avanco_por_servico,
        celulas_concluidas=celulas_concluidas,
        celulas_em_execucao=celulas_em_execucao,
        celulas_vistoria=celulas_vistoria,
        celulas_problema=celulas_problema,
        total_celulas=len(pavimentos) * len(SERVICOS_TORRE),
        pendencias_abertas=pendencias_abertas,
        pendencias_criticas=pendencias_criticas,
        saude=saude,
        pavimento_frente_atual=pavimento_frente_atual,
        alertas=alertas,
    )


def calcular_resumo_carteira(
    empreendimentos: List[EmpreendimentoObra],
    mestres: List[MestreObra],
    pendencias: List[PendenciaCampo],
    diarios: List[RegistroDiarioMestre],
) -> ResumoCarteiraObras:
    """
    Consolida os indicadores de toda a carteira de empreendimentos e a carga por Mestre de Obras.
    """
    indicadores_por_obra: Dict[str, IndicadoresObra] = {
        emp.id: calcular_indicadores_obra(emp, pendencias) for emp in empreendimentos
    }

    status_pre = ("Estudo / Viabilidade", "Aprovação & Projetos", "Pré-Obra / Canteiro")
    status_em_obra = (
        "Em Obra — Infra & Fundação",
        "Em Obra — Superestrutura",
        "Em Obra — Acabamentos",
        "Vistoria & Habite-se",
    )

    em_obra = sum(1 for e in empreendimentos if e.status_empreendimento in status_em_obra)
    pre_obra_ou_estudo = sum(1 for e in empreendimentos if e.status_empreendimento in status_pre)
    concluidos = sum(1 for e in empreendimentos if e.status_empreendimento == "Concluído / Entregue")

    soma_area = sum(max(0.0, e.area_construida_m2) for e in empreendimentos)
    soma_orc = sum(max(0.0, e.orcamento_obra_rs) for e in empreendimentos)
    if not empreendimentos:
        avanco_medio = 0.0
    elif soma_area > 0:
        avanco_medio = round(
            sum(
                max(0.0, e.area_construida_m2) * indicadores_por_obra[e.id].avanco_fisico_pct
                for e in empreendimentos
            ) / soma_area,
            1,
        )
    elif soma_orc > 0:
        avanco_medio = round(
            sum(
                max(0.0, e.orcamento_obra_rs) * indicadores_por_obra[e.id].avanco_fisico_pct
                for e in empreendimentos
            ) / soma_orc,
            1,
        )
    else:
        avanco_medio = round(
            sum(indicadores_por_obra[e.id].avanco_fisico_pct for e in empreendimentos) / len(empreendimentos),
            1,
        )

    orcamento_total_rs = round(sum(max(0.0, e.orcamento_obra_rs) for e in empreendimentos), 2)
    custo_realizado_total_rs = round(sum(max(0.0, e.custo_realizado_rs) for e in empreendimentos), 2)

    pends_abertas = [pd for pd in pendencias if pd.status != "Resolvida"]
    pendencias_abertas_total = len(pends_abertas)
    pendencias_criticas_total = sum(1 for pd in pends_abertas if pd.prioridade == "Crítica")

    # Último registro diário por empreendimento
    ultimo_diario_por_emp: Dict[str, RegistroDiarioMestre] = {}
    for d in diarios:
        ant = ultimo_diario_por_emp.get(d.empreendimento_id)
        if ant is None or d.data_registro >= ant.data_registro:
            ultimo_diario_por_emp[d.empreendimento_id] = d

    efetivo_por_emp: Dict[str, int] = {
        emp_id: max(0, d.qtd_pedreiros) + max(0, d.qtd_serventes) + max(0, d.qtd_empreiteiros)
        for emp_id, d in ultimo_diario_por_emp.items()
    }
    ids_nao_concluidos = {
        e.id for e in empreendimentos if e.status_empreendimento not in ("Concluído / Entregue", "Paralisado")
    }
    efetivo_campo_total = sum(
        ef for emp_id, ef in efetivo_por_emp.items() if emp_id in ids_nao_concluidos
    )

    # Carga por Mestre (cadastrados + eventuais mestres citados apenas por nome nas obras)
    mestres_map: Dict[str, MestreObra] = {m.id: m for m in mestres}
    nome_para_mestre_id: Dict[str, str] = {m.nome.strip().lower(): m.id for m in mestres if m.nome.strip()}

    for e in empreendimentos:
        nome_m = (e.mestre_nome or "").strip()
        if not nome_m:
            continue
        if e.mestre_id and e.mestre_id in mestres_map:
            continue
        chave_nome = nome_m.lower()
        if chave_nome not in nome_para_mestre_id:
            mid = e.mestre_id or f"m_nome_{chave_nome}"
            mestres_map[mid] = MestreObra(id=mid, nome=nome_m)
            nome_para_mestre_id[chave_nome] = mid

    carga_por_mestre: List[ResumoMestre] = []
    for mid, mestre in mestres_map.items():
        obras_m = []
        for e in empreendimentos:
            if e.mestre_id == mid or (
                (e.mestre_nome or "").strip().lower() == mestre.nome.strip().lower()
                and mestre.nome.strip()
            ):
                obras_m.append(e)

        obras_ativas = [e for e in obras_m if e.status_empreendimento != "Concluído / Entregue"]
        f_mestre = sum(indicadores_por_obra[e.id].celulas_em_execucao for e in obras_ativas)
        f_vist = sum(indicadores_por_obra[e.id].celulas_vistoria for e in obras_ativas)
        f_prob = sum(indicadores_por_obra[e.id].celulas_problema for e in obras_ativas)
        ids_obras_m = {e.id for e in obras_m}
        pends_m = sum(
            1
            for pd in pends_abertas
            if pd.empreendimento_id in ids_obras_m
            or (pd.responsavel or "").strip().lower() == mestre.nome.strip().lower()
        )
        ef_m = sum(efetivo_por_emp.get(e.id, 0) for e in obras_ativas)

        carga_por_mestre.append(
            ResumoMestre(
                mestre_id=mid,
                mestre_nome=mestre.nome,
                obras_ativas=len(obras_ativas),
                nomes_obras=[e.nome for e in obras_ativas],
                frentes_com_mestre=f_mestre,
                frentes_aguardando_vistoria=f_vist,
                frentes_com_problema=f_prob,
                pendencias_abertas=pends_m,
                efetivo_ultimo_registro=ef_m,
            )
        )

    return ResumoCarteiraObras(
        total_empreendimentos=len(empreendimentos),
        em_obra=em_obra,
        pre_obra_ou_estudo=pre_obra_ou_estudo,
        concluidos=concluidos,
        avanco_medio_ponderado_pct=avanco_medio,
        orcamento_total_rs=orcamento_total_rs,
        custo_realizado_total_rs=custo_realizado_total_rs,
        pendencias_abertas_total=pendencias_abertas_total,
        pendencias_criticas_total=pendencias_criticas_total,
        efetivo_campo_total=efetivo_campo_total,
        indicadores_por_obra=indicadores_por_obra,
        carga_por_mestre=carga_por_mestre,
    )


def montar_abas_xlsx_obras(
    empreendimentos: List[EmpreendimentoObra],
    mestres: List[MestreObra],
    pendencias: List[PendenciaCampo],
    diarios: List[RegistroDiarioMestre],
    emp_foco_id: Optional[str] = None,
) -> List[Tuple[str, List[List[Any]]]]:
    """
    Gera as 3 abas (`CARTEIRA OBRAS`, `MATRIZ TORRE`, `PENDÊNCIAS MESTRE`) prontas para
    exportação via `services.excel_exporter.gerar_xlsx_bytes`.
    """
    resumo = calcular_resumo_carteira(empreendimentos, mestres, pendencias, diarios)

    # 1. Aba CARTEIRA OBRAS
    linhas_carteira: List[List[Any]] = [
        ["CARTEIRA DE EMPREENDIMENTOS — GESTÃO DE OBRAS & MESTRE"],
        ["Total de Empreendimentos", resumo.total_empreendimentos, "", "Em Obra Ativa", resumo.em_obra],
        ["Avanço Físico Médio (%)", resumo.avanco_medio_ponderado_pct, "", "Pendências Abertas", resumo.pendencias_abertas_total],
        ["Orçamento Total Obras (R$)", resumo.orcamento_total_rs, "", "Custo Realizado (R$)", resumo.custo_realizado_total_rs],
        [],
        [
            "OBRA / EMPREENDIMENTO",
            "SQL(s)",
            "Zona",
            "Status",
            "Mestre",
            "Frente Atual",
            "Avanço Físico (%)",
            "Previsto (%)",
            "Desvio (p.p.)",
            "Saúde",
            "Orçamento (R$)",
            "Realizado (R$)",
            "Pendências",
        ],
    ]
    for emp in empreendimentos:
        ind = resumo.indicadores_por_obra[emp.id]
        linhas_carteira.append(
            [
                emp.nome,
                emp.sqls or "-",
                emp.zona or "-",
                emp.status_empreendimento,
                emp.mestre_nome or "Não definido",
                ind.pavimento_frente_atual,
                ind.avanco_fisico_pct,
                ind.avanco_previsto_pct,
                ind.desvio_prazo_pct,
                ind.saude,
                emp.orcamento_obra_rs,
                emp.custo_realizado_rs,
                ind.pendencias_abertas,
            ]
        )

    linhas_carteira.append([])
    linhas_carteira.append(["CARGA DE TRABALHO POR MESTRE DE OBRAS"])
    linhas_carteira.append(
        [
            "MESTRE DE OBRAS",
            "Obras Ativas",
            "Frentes Com Mestre",
            "Aguardando Vistoria",
            "Frentes com Problema",
            "Pendências Abertas",
            "Efetivo Campo",
            "Empreendimentos",
        ]
    )
    for rm in resumo.carga_por_mestre:
        linhas_carteira.append(
            [
                rm.mestre_nome,
                rm.obras_ativas,
                rm.frentes_com_mestre,
                rm.frentes_aguardando_vistoria,
                rm.frentes_com_problema,
                rm.pendencias_abertas,
                rm.efetivo_ultimo_registro,
                ", ".join(rm.nomes_obras) or "-",
            ]
        )

    # 2. Aba MATRIZ TORRE
    emp_foco = next((e for e in empreendimentos if e.id == emp_foco_id), None)
    if emp_foco is None and empreendimentos:
        emp_foco = empreendimentos[0]

    linhas_matriz: List[List[Any]] = [
        [f"MATRIZ VISUAL DA TORRE — {emp_foco.nome.upper()}" if emp_foco else "MATRIZ VISUAL DA TORRE"],
    ]
    if emp_foco is not None:
        ind_foco = resumo.indicadores_por_obra[emp_foco.id]
        matriz = inicializar_matriz_torre(emp_foco.pavimentos, emp_foco.matriz_status)
        linhas_matriz.append(
            ["Empreendimento", emp_foco.nome, "", "Mestre", emp_foco.mestre_nome or "-"]
        )
        linhas_matriz.append(
            ["Status", emp_foco.status_empreendimento, "", "Avanço Físico (%)", ind_foco.avanco_fisico_pct]
        )
        linhas_matriz.append([])
        cab_matriz = (
            ["PAVIMENTO", "Cota (m)", "Área (m²)", "UH", "Avanço (%)"]
            + [rot for _, rot, _ in SERVICOS_TORRE]
        )
        linhas_matriz.append(cab_matriz)

        for pav in sorted(emp_foco.pavimentos, key=lambda p: p.ordem, reverse=True):
            linha_st = matriz.get(pav.nome, {})
            linhas_matriz.append(
                [
                    pav.nome,
                    pav.cota_m,
                    pav.area_m2,
                    pav.unidades,
                    ind_foco.avanco_por_pavimento.get(pav.nome, 0.0),
                ]
                + [codigo_para_rotulo_celula(linha_st.get(cod, "PENDENTE")) for cod, _, _ in SERVICOS_TORRE]
            )

        linhas_matriz.append(
            [
                "TOTAL / MÉDIA TORRE",
                "",
                round(sum(p.area_m2 for p in emp_foco.pavimentos), 2),
                sum(p.unidades for p in emp_foco.pavimentos),
                ind_foco.avanco_fisico_pct,
            ]
            + [ind_foco.avanco_por_servico.get(cod, 0.0) for cod, _, _ in SERVICOS_TORRE]
        )

    # 3. Aba PENDÊNCIAS MESTRE
    nomes_emp = {e.id: e.nome for e in empreendimentos}
    linhas_pend: List[List[Any]] = [
        ["CENTRAL DO MESTRE — PENDÊNCIAS DE CAMPO & DIÁRIO DE CANTEIRO"],
        [
            "OBRA / EMPREENDIMENTO",
            "Pavimento",
            "Serviço",
            "Pendência",
            "Prioridade",
            "Status",
            "Responsável",
            "Criado em",
            "Observação",
        ],
    ]
    for pd in pendencias:
        linhas_pend.append(
            [
                nomes_emp.get(pd.empreendimento_id, pd.empreendimento_id),
                pd.pavimento_nome,
                nome_servico_torre(pd.servico_codigo),
                pd.titulo,
                pd.prioridade,
                pd.status,
                pd.responsavel or "-",
                pd.criado_em or "-",
                pd.descricao or "-",
            ]
        )

    linhas_pend.append([])
    linhas_pend.append(["DIÁRIO DE CANTEIRO — EFETIVO E CLIMA"])
    linhas_pend.append(
        [
            "DATA REGISTRO",
            "Empreendimento",
            "Mestre",
            "Clima",
            "Pedreiros",
            "Serventes",
            "Empreiteiros",
            "Total Efetivo",
            "Resumo das Atividades",
        ]
    )
    for d in sorted(diarios, key=lambda x: x.data_registro, reverse=True):
        total_ef = max(0, d.qtd_pedreiros) + max(0, d.qtd_serventes) + max(0, d.qtd_empreiteiros)
        linhas_pend.append(
            [
                d.data_registro,
                nomes_emp.get(d.empreendimento_id, d.empreendimento_id),
                d.mestre_nome,
                d.clima,
                d.qtd_pedreiros,
                d.qtd_serventes,
                d.qtd_empreiteiros,
                total_ef,
                d.resumo_atividades or "-",
            ]
        )

    return [
        ("CARTEIRA OBRAS", linhas_carteira),
        ("MATRIZ TORRE", linhas_matriz),
        ("PENDÊNCIAS MESTRE", linhas_pend),
    ]


def classificar_grupo_fase(status_empreendimento: str) -> str:
    """Agrupa o status detalhado do empreendimento nas 4 macro-fases do painel panorâmico."""
    st = (status_empreendimento or "").strip()
    if st in ("Estudo / Viabilidade", "Aprovação & Projetos", "Pré-Obra / Canteiro"):
        return GRUPOS_FASE_OBRA[0]
    if st in ("Em Obra — Infra & Fundação", "Em Obra — Superestrutura"):
        return GRUPOS_FASE_OBRA[1]
    if st in ("Em Obra — Acabamentos", "Vistoria & Habite-se"):
        return GRUPOS_FASE_OBRA[2]
    return GRUPOS_FASE_OBRA[3]


def listar_andamento_todas_obras(
    empreendimentos: List[EmpreendimentoObra],
    mestres: List[MestreObra],
    pendencias: List[PendenciaCampo],
    diarios: List[RegistroDiarioMestre],
    filtro_texto: str = "",
    filtro_grupo_fase: str = "Todos",
    filtro_saude: str = "Todas",
    filtro_mestre: str = "Todos",
    ordenacao: str = "criticas",
) -> List[LinhaAndamentoObra]:
    """
    Constrói a visão consolidada e filtrada do andamento físico, por disciplina e financeiro
    de todas as obras da carteira.
    """
    mestres_por_id = {m.id: m.nome for m in mestres}

    ultimo_diario_por_emp: Dict[str, RegistroDiarioMestre] = {}
    for d in diarios:
        ant = ultimo_diario_por_emp.get(d.empreendimento_id)
        if ant is None or d.data_registro >= ant.data_registro:
            ultimo_diario_por_emp[d.empreendimento_id] = d

    texto_q = (filtro_texto or "").strip().lower()
    grupo_q = (filtro_grupo_fase or "Todos").strip()
    saude_q = (filtro_saude or "Todas").strip()
    mestre_q = (filtro_mestre or "Todos").strip()

    linhas: List[LinhaAndamentoObra] = []
    for emp in empreendimentos:
        ind = calcular_indicadores_obra(emp, pendencias)
        grupo_fase = classificar_grupo_fase(emp.status_empreendimento)
        mestre_nome = (emp.mestre_nome or "").strip() or mestres_por_id.get(emp.mestre_id or "", "")

        if grupo_q and grupo_q != "Todos" and grupo_fase != grupo_q:
            continue
        if saude_q and saude_q not in ("Todas", "Todos") and ind.saude != saude_q:
            continue
        if mestre_q and mestre_q != "Todos" and mestre_nome.lower() != mestre_q.lower():
            continue
        if texto_q:
            campos_busca = " ".join(
                [
                    emp.nome or "",
                    emp.endereco or "",
                    emp.sqls or "",
                    emp.zona or "",
                    mestre_nome,
                    emp.engenheiro_responsavel or "",
                    emp.status_empreendimento or "",
                ]
            ).lower()
            if texto_q not in campos_busca:
                continue

        diario_recente = ultimo_diario_por_emp.get(emp.id)
        efetivo_atual = (
            max(0, diario_recente.qtd_pedreiros)
            + max(0, diario_recente.qtd_serventes)
            + max(0, diario_recente.qtd_empreiteiros)
            if diario_recente is not None
            else 0
        )

        consumo_orc = (
            round((max(0.0, emp.custo_realizado_rs) / emp.orcamento_obra_rs) * 100.0, 1)
            if emp.orcamento_obra_rs > 0
            else 0.0
        )
        desvio_custo_fisico = round(consumo_orc - ind.avanco_fisico_pct, 1)

        matriz = inicializar_matriz_torre(emp.pavimentos, emp.matriz_status)
        servicos_prob: List[str] = []
        for cod_srv, _, _ in SERVICOS_TORRE:
            if any(linha.get(cod_srv) == "PROBLEMA" for linha in matriz.values()):
                servicos_prob.append(cod_srv)

        linhas.append(
            LinhaAndamentoObra(
                empreendimento_id=emp.id,
                nome=emp.nome,
                endereco=emp.endereco,
                sqls=emp.sqls,
                zona=emp.zona,
                sistema_construtivo=emp.sistema_construtivo,
                status_empreendimento=emp.status_empreendimento,
                grupo_fase=grupo_fase,
                mestre_nome=mestre_nome,
                engenheiro_responsavel=emp.engenheiro_responsavel,
                saude=ind.saude,
                avanco_fisico_pct=ind.avanco_fisico_pct,
                avanco_previsto_pct=ind.avanco_previsto_pct,
                desvio_prazo_pct=ind.desvio_prazo_pct,
                consumo_orcamento_pct=consumo_orc,
                desvio_custo_fisico_pct=desvio_custo_fisico,
                mes_atual_obra=int(emp.mes_atual_obra),
                prazo_obra_meses=max(1, int(emp.prazo_obra_meses)),
                orcamento_obra_rs=float(emp.orcamento_obra_rs),
                custo_realizado_rs=float(emp.custo_realizado_rs),
                pavimento_frente_atual=ind.pavimento_frente_atual,
                total_pavimentos=len(emp.pavimentos),
                total_unidades=int(emp.total_unidades),
                area_construida_m2=float(emp.area_construida_m2),
                pendencias_abertas=ind.pendencias_abertas,
                pendencias_criticas=ind.pendencias_criticas,
                celulas_problema=ind.celulas_problema,
                efetivo_atual=efetivo_atual,
                avanco_por_servico=dict(ind.avanco_por_servico),
                servicos_com_problema=servicos_prob,
                alertas=list(ind.alertas),
            )
        )

    ord_key = (ordenacao or "criticas").strip()
    if ord_key == "maior_avanco":
        linhas.sort(key=lambda x: (-x.avanco_fisico_pct, x.nome.lower()))
    elif ord_key == "menor_avanco":
        linhas.sort(key=lambda x: (x.avanco_fisico_pct, x.nome.lower()))
    elif ord_key == "maior_orcamento":
        linhas.sort(key=lambda x: (-x.orcamento_obra_rs, x.nome.lower()))
    elif ord_key == "nome":
        linhas.sort(key=lambda x: x.nome.lower())
    else:
        prioridade_saude = {"Atrasado / Bloqueado": 0, "Atenção": 1, "No Prazo": 2}
        linhas.sort(key=lambda x: (prioridade_saude.get(x.saude, 3), x.desvio_prazo_pct, x.nome.lower()))

    return linhas
