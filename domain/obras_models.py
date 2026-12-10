"""
Modelos de domínio para Gestão de Obras, Matriz Visual da Torre por Pavimento e Central do Mestre.
Sem dependências de Streamlit, UI ou serviços externos.
"""

from dataclasses import dataclass, field
from typing import Dict, List, Optional, Tuple

STATUS_EMPREENDIMENTO: Tuple[str, ...] = (
    "Estudo / Viabilidade",
    "Aprovação & Projetos",
    "Pré-Obra / Canteiro",
    "Em Obra — Infra & Fundação",
    "Em Obra — Superestrutura",
    "Em Obra — Acabamentos",
    "Vistoria & Habite-se",
    "Concluído / Entregue",
    "Paralisado",
)

GRUPOS_FASE_OBRA: Tuple[str, ...] = (
    "Estudo & Pré-Obra",
    "Infra & Estrutura",
    "Acabamentos & Vistoria",
    "Entregues / Paralisadas",
)

# (codigo, rotulo_exibicao, peso_percentual_no_pavimento) — soma = 100.0
SERVICOS_TORRE: List[Tuple[str, str, float]] = [
    ("estrutura", "Estrutura", 26.0),
    ("vedacao", "Vedação", 12.0),
    ("instalacoes", "Elétrica & Hidro", 18.0),
    ("estanqueidade", "Impermeab. & Contrapiso", 10.0),
    ("revestimentos", "Revestim. & Esquadrias", 18.0),
    ("acabamento_final", "Pintura & Louças", 10.0),
    ("vistoria_mestre", "Vistoria Mestre", 6.0),
]

# codigo -> (rotulo_visual, fator_avanco_0_a_1)
STATUS_CELULA_TORRE: Dict[str, Tuple[str, float]] = {
    "PENDENTE": ("⬜ Pendente", 0.0),
    "COM_MESTRE": ("🟦 Com o Mestre", 0.50),
    "VISTORIA": ("🟨 Aguardando Vistoria", 0.85),
    "CONCLUIDO": ("🟩 Concluído", 1.00),
    "PROBLEMA": ("🟥 Problema", 0.25),
}

PRIORIDADES_PENDENCIA: Tuple[str, ...] = ("Crítica", "Alta", "Normal")
STATUS_PENDENCIA: Tuple[str, ...] = ("Aberta", "Em Tratativa", "Resolvida")
CLIMAS_DIARIO: Tuple[str, ...] = ("☀️ Sol", "⛅ Nublado", "🌧️ Chuva Parcial", "⛈️ Chuva Intensa")


def codigo_para_rotulo_celula(codigo: str) -> str:
    """Retorna o rótulo visual de um código de status de célula da torre."""
    return STATUS_CELULA_TORRE.get(codigo, STATUS_CELULA_TORRE["PENDENTE"])[0]


def rotulo_para_codigo_celula(rotulo: str) -> str:
    """Converte um rótulo visual (ou código) de volta para o código canônico."""
    texto = (rotulo or "").strip()
    if texto in STATUS_CELULA_TORRE:
        return texto
    for codigo, (rot, _) in STATUS_CELULA_TORRE.items():
        if texto == rot:
            return codigo
    return "PENDENTE"


def rotulos_status_celula() -> List[str]:
    """Lista ordenada dos rótulos visuais disponíveis para células da torre."""
    return [rot for rot, _ in STATUS_CELULA_TORRE.values()]


def nome_servico_torre(codigo: str) -> str:
    """Retorna o rótulo legível de um serviço da matriz da torre."""
    for cod, rot, _ in SERVICOS_TORRE:
        if cod == codigo:
            return rot
    return codigo


@dataclass
class MestreObra:
    id: str
    nome: str
    telefone: str = ""
    especialidade: str = "Geral / Edificações"
    ativo: bool = True
    observacoes: str = ""


@dataclass
class PavimentoObra:
    ordem: int
    nome: str
    tipo: str = "tipo"
    cota_m: float = 0.0
    area_m2: float = 0.0
    unidades: int = 0


@dataclass
class PendenciaCampo:
    id: str
    empreendimento_id: str
    pavimento_nome: str
    servico_codigo: str
    titulo: str
    descricao: str = ""
    prioridade: str = "Alta"
    status: str = "Aberta"
    responsavel: str = ""
    criado_em: str = ""
    resolvido_em: Optional[str] = None


@dataclass
class RegistroDiarioMestre:
    id: str
    empreendimento_id: str
    data_registro: str
    mestre_nome: str
    clima: str = "☀️ Sol"
    qtd_pedreiros: int = 0
    qtd_serventes: int = 0
    qtd_empreiteiros: int = 0
    resumo_atividades: str = ""


@dataclass
class EmpreendimentoObra:
    id: str
    nome: str
    endereco: str = ""
    sqls: str = ""
    zona: str = ""
    sistema_construtivo: str = "Alvenaria Estrutural"
    status_empreendimento: str = "Em Obra — Superestrutura"
    mestre_id: Optional[str] = None
    mestre_nome: str = ""
    engenheiro_responsavel: str = ""
    area_terreno_m2: float = 0.0
    area_construida_m2: float = 0.0
    total_unidades: int = 0
    orcamento_obra_rs: float = 0.0
    custo_realizado_rs: float = 0.0
    vgv_previsto_rs: float = 0.0
    prazo_obra_meses: int = 24
    mes_atual_obra: int = 0
    pavimentos: List[PavimentoObra] = field(default_factory=list)
    matriz_status: Dict[str, Dict[str, str]] = field(default_factory=dict)
    observacoes: str = ""
    atualizado_em: str = ""


@dataclass
class IndicadoresObra:
    empreendimento_id: str
    avanco_fisico_pct: float
    avanco_previsto_pct: float
    desvio_prazo_pct: float
    avanco_por_pavimento: Dict[str, float]
    avanco_por_servico: Dict[str, float]
    celulas_concluidas: int
    celulas_em_execucao: int
    celulas_vistoria: int
    celulas_problema: int
    total_celulas: int
    pendencias_abertas: int
    pendencias_criticas: int
    saude: str
    pavimento_frente_atual: str
    alertas: List[str] = field(default_factory=list)


@dataclass
class ResumoMestre:
    mestre_id: str
    mestre_nome: str
    obras_ativas: int
    nomes_obras: List[str]
    frentes_com_mestre: int
    frentes_aguardando_vistoria: int
    frentes_com_problema: int
    pendencias_abertas: int
    efetivo_ultimo_registro: int


@dataclass
class ResumoCarteiraObras:
    total_empreendimentos: int
    em_obra: int
    pre_obra_ou_estudo: int
    concluidos: int
    avanco_medio_ponderado_pct: float
    orcamento_total_rs: float
    custo_realizado_total_rs: float
    pendencias_abertas_total: int
    pendencias_criticas_total: int
    efetivo_campo_total: int
    indicadores_por_obra: Dict[str, IndicadoresObra] = field(default_factory=dict)
    carga_por_mestre: List[ResumoMestre] = field(default_factory=list)


@dataclass
class LinhaAndamentoObra:
    empreendimento_id: str
    nome: str
    endereco: str
    sqls: str
    zona: str
    sistema_construtivo: str
    status_empreendimento: str
    grupo_fase: str
    mestre_nome: str
    engenheiro_responsavel: str
    saude: str
    avanco_fisico_pct: float
    avanco_previsto_pct: float
    desvio_prazo_pct: float
    consumo_orcamento_pct: float
    desvio_custo_fisico_pct: float
    mes_atual_obra: int
    prazo_obra_meses: int
    orcamento_obra_rs: float
    custo_realizado_rs: float
    pavimento_frente_atual: str
    total_pavimentos: int
    total_unidades: int
    area_construida_m2: float
    pendencias_abertas: int
    pendencias_criticas: int
    celulas_problema: int
    efetivo_atual: int
    avanco_por_servico: Dict[str, float] = field(default_factory=dict)
    servicos_com_problema: List[str] = field(default_factory=list)
    alertas: List[str] = field(default_factory=list)
