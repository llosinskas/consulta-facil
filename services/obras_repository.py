"""
Repositório SQLite local para persistência da Gestão de Obras e Central do Mestre,
com carga inicial de exemplos de demonstração e exportação/importação JSON.
Sem dependências de Streamlit ou UI.
"""

import json
import sqlite3
from dataclasses import asdict, fields
from datetime import datetime
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple, Type, TypeVar

from domain.obras_models import (
    EmpreendimentoObra,
    MestreObra,
    PavimentoObra,
    PendenciaCampo,
    RegistroDiarioMestre,
)
from services.obras_engine import (
    gerar_pavimentos_padrao_obra,
    inicializar_matriz_torre,
)

T = TypeVar("T")

DEFAULT_DB_PATH = Path(__file__).resolve().parent.parent / "data" / "gestao_obras.db"


def _filtrar_kwargs(cls: Type[T], data: Dict[str, Any]) -> Dict[str, Any]:
    validos = {f.name for f in fields(cls)}
    return {k: v for k, v in data.items() if k in validos}


def _dict_para_mestre(data: Dict[str, Any]) -> MestreObra:
    return MestreObra(**_filtrar_kwargs(MestreObra, data))


def _dict_para_pendencia(data: Dict[str, Any]) -> PendenciaCampo:
    return PendenciaCampo(**_filtrar_kwargs(PendenciaCampo, data))


def _dict_para_diario(data: Dict[str, Any]) -> RegistroDiarioMestre:
    return RegistroDiarioMestre(**_filtrar_kwargs(RegistroDiarioMestre, data))


def _dict_para_empreendimento(data: Dict[str, Any]) -> EmpreendimentoObra:
    bruto = dict(data)
    pavs_raw = bruto.pop("pavimentos", []) or []
    pavs = [
        PavimentoObra(**_filtrar_kwargs(PavimentoObra, p))
        for p in pavs_raw
        if isinstance(p, dict)
    ]
    kwargs = _filtrar_kwargs(EmpreendimentoObra, bruto)
    emp = EmpreendimentoObra(**kwargs, pavimentos=pavs)
    emp.matriz_status = inicializar_matriz_torre(emp.pavimentos, emp.matriz_status)
    return emp


class ObrasRepository:
    """Persistência local em SQLite para Empreendimentos, Mestres, Pendências e Diários."""

    def __init__(self, db_path: Optional[Path] = None) -> None:
        self.db_path = Path(db_path) if db_path is not None else DEFAULT_DB_PATH
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        self._inicializar_esquema()

    def _conectar(self) -> sqlite3.Connection:
        conn = sqlite3.connect(str(self.db_path), timeout=10.0)
        conn.row_factory = sqlite3.Row
        return conn

    def _inicializar_esquema(self) -> None:
        with self._conectar() as conn:
            conn.executescript(
                """
                CREATE TABLE IF NOT EXISTS meta (
                    chave TEXT PRIMARY KEY,
                    valor TEXT NOT NULL
                );
                CREATE TABLE IF NOT EXISTS mestres (
                    id TEXT PRIMARY KEY,
                    dados_json TEXT NOT NULL
                );
                CREATE TABLE IF NOT EXISTS empreendimentos (
                    id TEXT PRIMARY KEY,
                    ordem_exibicao INTEGER DEFAULT 0,
                    dados_json TEXT NOT NULL
                );
                CREATE TABLE IF NOT EXISTS pendencias (
                    id TEXT PRIMARY KEY,
                    empreendimento_id TEXT NOT NULL,
                    dados_json TEXT NOT NULL
                );
                CREATE TABLE IF NOT EXISTS diarios (
                    id TEXT PRIMARY KEY,
                    empreendimento_id TEXT NOT NULL,
                    data_registro TEXT NOT NULL,
                    dados_json TEXT NOT NULL
                );
                """
            )

    # ------------------------------------------------------------------
    # Mestres de Obras
    # ------------------------------------------------------------------

    def listar_mestres(self) -> List[MestreObra]:
        with self._conectar() as conn:
            rows = conn.execute("SELECT dados_json FROM mestres ORDER BY rowid").fetchall()
        mestres = [_dict_para_mestre(json.loads(r["dados_json"])) for r in rows]
        mestres.sort(key=lambda m: m.nome.lower())
        return mestres

    def salvar_mestre(self, mestre: MestreObra) -> None:
        payload = json.dumps(asdict(mestre), ensure_ascii=False)
        with self._conectar() as conn:
            conn.execute(
                """
                INSERT INTO mestres (id, dados_json) VALUES (?, ?)
                ON CONFLICT(id) DO UPDATE SET dados_json = excluded.dados_json
                """,
                (mestre.id, payload),
            )

    def remover_mestre(self, mestre_id: str) -> None:
        with self._conectar() as conn:
            conn.execute("DELETE FROM mestres WHERE id = ?", (mestre_id,))

    # ------------------------------------------------------------------
    # Empreendimentos
    # ------------------------------------------------------------------

    def listar_empreendimentos(self) -> List[EmpreendimentoObra]:
        with self._conectar() as conn:
            rows = conn.execute(
                "SELECT dados_json FROM empreendimentos ORDER BY ordem_exibicao ASC, rowid ASC"
            ).fetchall()
        return [_dict_para_empreendimento(json.loads(r["dados_json"])) for r in rows]

    def obter_empreendimento(self, emp_id: str) -> Optional[EmpreendimentoObra]:
        with self._conectar() as conn:
            row = conn.execute(
                "SELECT dados_json FROM empreendimentos WHERE id = ?", (emp_id,)
            ).fetchone()
        if row is None:
            return None
        return _dict_para_empreendimento(json.loads(row["dados_json"]))

    def salvar_empreendimento(self, emp: EmpreendimentoObra, ordem_exibicao: int = 0) -> None:
        emp.matriz_status = inicializar_matriz_torre(emp.pavimentos, emp.matriz_status)
        if not emp.atualizado_em:
            emp.atualizado_em = datetime.now().strftime("%Y-%m-%d %H:%M")
        payload = json.dumps(asdict(emp), ensure_ascii=False)
        with self._conectar() as conn:
            conn.execute(
                """
                INSERT INTO empreendimentos (id, ordem_exibicao, dados_json) VALUES (?, ?, ?)
                ON CONFLICT(id) DO UPDATE SET
                    dados_json = excluded.dados_json,
                    ordem_exibicao = CASE
                        WHEN empreendimentos.ordem_exibicao != 0 THEN empreendimentos.ordem_exibicao
                        ELSE excluded.ordem_exibicao
                    END
                """,
                (emp.id, ordem_exibicao, payload),
            )

    def buscar_por_sql_ou_nome(
        self, sqls: Optional[str] = None, nome: Optional[str] = None
    ) -> Optional[EmpreendimentoObra]:
        sql_norm = (sqls or "").strip().lower()
        nome_norm = (nome or "").strip().lower()
        todos = self.listar_empreendimentos()
        if sql_norm:
            for e in todos:
                if (e.sqls or "").strip().lower() == sql_norm:
                    return e
        if nome_norm:
            for e in todos:
                if (e.nome or "").strip().lower() == nome_norm:
                    return e
        return None

    def remover_empreendimento(self, emp_id: str) -> None:
        with self._conectar() as conn:
            conn.execute("DELETE FROM pendencias WHERE empreendimento_id = ?", (emp_id,))
            conn.execute("DELETE FROM diarios WHERE empreendimento_id = ?", (emp_id,))
            conn.execute("DELETE FROM empreendimentos WHERE id = ?", (emp_id,))

    # ------------------------------------------------------------------
    # Pendências de Campo
    # ------------------------------------------------------------------

    def listar_pendencias(self, empreendimento_id: Optional[str] = None) -> List[PendenciaCampo]:
        with self._conectar() as conn:
            if empreendimento_id:
                rows = conn.execute(
                    "SELECT dados_json FROM pendencias WHERE empreendimento_id = ? ORDER BY rowid DESC",
                    (empreendimento_id,),
                ).fetchall()
            else:
                rows = conn.execute("SELECT dados_json FROM pendencias ORDER BY rowid DESC").fetchall()
        return [_dict_para_pendencia(json.loads(r["dados_json"])) for r in rows]

    def salvar_pendencia(self, pend: PendenciaCampo, bloquear_celula: bool = False) -> None:
        if not pend.criado_em:
            pend.criado_em = datetime.now().strftime("%Y-%m-%d %H:%M")
        if pend.status == "Resolvida" and not pend.resolvido_em:
            pend.resolvido_em = datetime.now().strftime("%Y-%m-%d %H:%M")
        elif pend.status != "Resolvida":
            pend.resolvido_em = None

        payload = json.dumps(asdict(pend), ensure_ascii=False)
        with self._conectar() as conn:
            conn.execute(
                """
                INSERT INTO pendencias (id, empreendimento_id, dados_json) VALUES (?, ?, ?)
                ON CONFLICT(id) DO UPDATE SET
                    empreendimento_id = excluded.empreendimento_id,
                    dados_json = excluded.dados_json
                """,
                (pend.id, pend.empreendimento_id, payload),
            )

        emp = self.obter_empreendimento(pend.empreendimento_id)
        if emp is None:
            return
        linha = emp.matriz_status.get(pend.pavimento_nome)
        if not linha or pend.servico_codigo not in linha:
            return

        if bloquear_celula and pend.status != "Resolvida":
            if linha.get(pend.servico_codigo) != "PROBLEMA":
                linha[pend.servico_codigo] = "PROBLEMA"
                emp.atualizado_em = datetime.now().strftime("%Y-%m-%d %H:%M")
                self.salvar_empreendimento(emp)
        elif pend.status == "Resolvida" and linha.get(pend.servico_codigo) == "PROBLEMA":
            outras_abertas = [
                p
                for p in self.listar_pendencias(pend.empreendimento_id)
                if p.id != pend.id
                and p.status != "Resolvida"
                and p.pavimento_nome == pend.pavimento_nome
                and p.servico_codigo == pend.servico_codigo
            ]
            if not outras_abertas:
                linha[pend.servico_codigo] = "COM_MESTRE"
                emp.atualizado_em = datetime.now().strftime("%Y-%m-%d %H:%M")
                self.salvar_empreendimento(emp)

    def remover_pendencia(self, pend_id: str) -> None:
        with self._conectar() as conn:
            conn.execute("DELETE FROM pendencias WHERE id = ?", (pend_id,))

    # ------------------------------------------------------------------
    # Diário de Canteiro do Mestre
    # ------------------------------------------------------------------

    def listar_diarios(self, empreendimento_id: Optional[str] = None) -> List[RegistroDiarioMestre]:
        with self._conectar() as conn:
            if empreendimento_id:
                rows = conn.execute(
                    "SELECT dados_json FROM diarios WHERE empreendimento_id = ? ORDER BY data_registro DESC, rowid DESC",
                    (empreendimento_id,),
                ).fetchall()
            else:
                rows = conn.execute(
                    "SELECT dados_json FROM diarios ORDER BY data_registro DESC, rowid DESC"
                ).fetchall()
        return [_dict_para_diario(json.loads(r["dados_json"])) for r in rows]

    def salvar_diario(self, diario: RegistroDiarioMestre) -> None:
        payload = json.dumps(asdict(diario), ensure_ascii=False)
        with self._conectar() as conn:
            conn.execute(
                """
                INSERT INTO diarios (id, empreendimento_id, data_registro, dados_json) VALUES (?, ?, ?, ?)
                ON CONFLICT(id) DO UPDATE SET
                    empreendimento_id = excluded.empreendimento_id,
                    data_registro = excluded.data_registro,
                    dados_json = excluded.dados_json
                """,
                (diario.id, diario.empreendimento_id, diario.data_registro, payload),
            )

    def remover_diario(self, diario_id: str) -> None:
        with self._conectar() as conn:
            conn.execute("DELETE FROM diarios WHERE id = ?", (diario_id,))

    # ------------------------------------------------------------------
    # Carga inicial de exemplos e Backup JSON
    # ------------------------------------------------------------------

    def garantir_dados_exemplo(self) -> bool:
        """
        Popula 2 mestres, 2 empreendimentos verticais em SP, pendências e diários iniciais
        apenas na primeira inicialização (controlado por `meta['seed_inicial']`).
        """
        with self._conectar() as conn:
            flag = conn.execute(
                "SELECT valor FROM meta WHERE chave = 'seed_inicial'"
            ).fetchone()
            qtd = conn.execute("SELECT COUNT(*) AS c FROM empreendimentos").fetchone()["c"]
        if flag is not None or qtd > 0:
            return False

        self._inserir_exemplos_demo()
        with self._conectar() as conn:
            conn.execute(
                "INSERT OR REPLACE INTO meta (chave, valor) VALUES ('seed_inicial', '1')"
            )
        return True

    def restaurar_exemplos_demo(self) -> None:
        """Restaura os dados de demonstração padrão preservando outras obras cadastradas."""
        self._inserir_exemplos_demo()
        with self._conectar() as conn:
            conn.execute(
                "INSERT OR REPLACE INTO meta (chave, valor) VALUES ('seed_inicial', '1')"
            )

    def _inserir_exemplos_demo(self) -> None:
        m_joao = MestreObra(
            id="mestre_joao",
            nome="Mestre João Carlos",
            telefone="(11) 98412-3310",
            especialidade="Torre / Alvenaria Estrutural e Acabamentos",
            observacoes="Líder de frente na Zona Sul.",
        )
        m_roberto = MestreObra(
            id="mestre_roberto",
            nome="Mestre Roberto Silva",
            telefone="(11) 97220-8841",
            especialidade="Fundação, Contenção e Estrutura",
            observacoes="Especialista em subsolos e concreto armado.",
        )
        m_marcos = MestreObra(
            id="mestre_marcos",
            nome="Mestre Marcos Oliveira",
            telefone="(11) 99155-4420",
            especialidade="Acabamentos, Fachada e Entrega",
            observacoes="Coordena frentes de revestimento, pintura e vistoria.",
        )
        self.salvar_mestre(m_joao)
        self.salvar_mestre(m_roberto)
        self.salvar_mestre(m_marcos)

        # Obra 1: Residencial Vila Mariana — Torre A (~50% físico, ritmo escalonado)
        pavs_vm = gerar_pavimentos_padrao_obra(
            num_subsolos=1,
            incluir_terreo=True,
            num_pav_tipo=8,
            incluir_atico=True,
            area_laje_m2=410.0,
            uh_por_tipo=6,
        )
        matriz_vm = inicializar_matriz_torre(pavs_vm)
        matriz_vm["1º Subsolo"].update(
            {
                "estrutura": "CONCLUIDO",
                "vedacao": "CONCLUIDO",
                "instalacoes": "CONCLUIDO",
                "estanqueidade": "CONCLUIDO",
                "revestimentos": "CONCLUIDO",
                "acabamento_final": "VISTORIA",
                "vistoria_mestre": "COM_MESTRE",
            }
        )
        matriz_vm["Térreo"].update(
            {
                "estrutura": "CONCLUIDO",
                "vedacao": "CONCLUIDO",
                "instalacoes": "CONCLUIDO",
                "estanqueidade": "CONCLUIDO",
                "revestimentos": "VISTORIA",
                "acabamento_final": "COM_MESTRE",
            }
        )
        matriz_vm["1º Pav. Tipo"].update(
            {
                "estrutura": "CONCLUIDO",
                "vedacao": "CONCLUIDO",
                "instalacoes": "CONCLUIDO",
                "estanqueidade": "VISTORIA",
                "revestimentos": "COM_MESTRE",
            }
        )
        matriz_vm["2º Pav. Tipo"].update(
            {
                "estrutura": "CONCLUIDO",
                "vedacao": "CONCLUIDO",
                "instalacoes": "CONCLUIDO",
                "estanqueidade": "COM_MESTRE",
                "revestimentos": "COM_MESTRE",
            }
        )
        matriz_vm["3º Pav. Tipo"].update(
            {
                "estrutura": "CONCLUIDO",
                "vedacao": "CONCLUIDO",
                "instalacoes": "PROBLEMA",
            }
        )
        matriz_vm["4º Pav. Tipo"].update(
            {
                "estrutura": "CONCLUIDO",
                "vedacao": "VISTORIA",
                "instalacoes": "COM_MESTRE",
            }
        )
        matriz_vm["5º Pav. Tipo"].update(
            {
                "estrutura": "CONCLUIDO",
                "vedacao": "COM_MESTRE",
                "instalacoes": "COM_MESTRE",
            }
        )
        matriz_vm["6º Pav. Tipo"].update(
            {
                "estrutura": "CONCLUIDO",
                "vedacao": "COM_MESTRE",
            }
        )
        matriz_vm["7º Pav. Tipo"].update({"estrutura": "VISTORIA"})
        matriz_vm["8º Pav. Tipo"].update({"estrutura": "COM_MESTRE"})

        emp_vm = EmpreendimentoObra(
            id="emp_demo_vila_mariana",
            nome="Residencial Vila Mariana — Torre A",
            endereco="Rua Vergueiro, 2850 — Vila Mariana, São Paulo/SP",
            sqls="041.088.0124",
            zona="ZEU",
            sistema_construtivo="Alvenaria Estrutural",
            status_empreendimento="Em Obra — Superestrutura",
            mestre_id=m_joao.id,
            mestre_nome=m_joao.nome,
            engenheiro_responsavel="Eng. Camila Ferreira",
            area_terreno_m2=840.0,
            area_construida_m2=4284.5,
            total_unidades=48,
            orcamento_obra_rs=12550000.0,
            custo_realizado_rs=6420000.0,
            vgv_previsto_rs=26800000.0,
            prazo_obra_meses=24,
            mes_atual_obra=11,
            pavimentos=pavs_vm,
            matriz_status=matriz_vm,
            observacoes="Subida de torre em ritmo semanal; atenção à prumada hidráulica do 3º pavimento.",
            atualizado_em="2026-12-09 17:30",
        )

        # Obra 2: Edifício Pinheiros Studios (~20% físico, Infra / Início de Estrutura)
        pavs_pin = gerar_pavimentos_padrao_obra(
            num_subsolos=1,
            incluir_terreo=True,
            num_pav_tipo=6,
            incluir_atico=True,
            area_laje_m2=310.0,
            uh_por_tipo=8,
        )
        matriz_pin = inicializar_matriz_torre(pavs_pin)
        matriz_pin["1º Subsolo"].update(
            {
                "estrutura": "CONCLUIDO",
                "vedacao": "VISTORIA",
                "instalacoes": "COM_MESTRE",
                "estanqueidade": "COM_MESTRE",
            }
        )
        matriz_pin["Térreo"].update(
            {
                "estrutura": "CONCLUIDO",
                "vedacao": "COM_MESTRE",
            }
        )
        matriz_pin["1º Pav. Tipo"].update(
            {
                "estrutura": "CONCLUIDO",
                "vedacao": "COM_MESTRE",
            }
        )
        matriz_pin["2º Pav. Tipo"].update({"estrutura": "VISTORIA"})
        matriz_pin["3º Pav. Tipo"].update({"estrutura": "COM_MESTRE"})

        emp_pin = EmpreendimentoObra(
            id="emp_demo_pinheiros",
            nome="Edifício Pinheiros Studios",
            endereco="Rua dos Pinheiros, 940 — Pinheiros, São Paulo/SP",
            sqls="014.052.0018",
            zona="ZEU",
            sistema_construtivo="Concreto Moldado in Loco",
            status_empreendimento="Em Obra — Infra & Fundação",
            mestre_id=m_roberto.id,
            mestre_nome=m_roberto.nome,
            engenheiro_responsavel="Eng. Rafael Andrade",
            area_terreno_m2=610.0,
            area_construida_m2=2619.5,
            total_unidades=48,
            orcamento_obra_rs=8250000.0,
            custo_realizado_rs=1890000.0,
            vgv_previsto_rs=19400000.0,
            prazo_obra_meses=20,
            mes_atual_obra=4,
            pavimentos=pavs_pin,
            matriz_status=matriz_pin,
            observacoes="Subsolo liberado para bombas; montagem de fôrma do 3º pavimento em curso.",
            atualizado_em="2026-12-09 16:45",
        )

        # Obra 3: Horizonte Perdizes Residence (~86% físico, Acabamentos)
        pavs_per = gerar_pavimentos_padrao_obra(
            num_subsolos=1,
            incluir_terreo=True,
            num_pav_tipo=6,
            incluir_atico=True,
            area_laje_m2=360.0,
            uh_por_tipo=4,
        )
        matriz_per = inicializar_matriz_torre(pavs_per)
        for pav_concl in ("1º Subsolo", "Térreo", "1º Pav. Tipo", "2º Pav. Tipo"):
            matriz_per[pav_concl].update({cod: "CONCLUIDO" for cod in matriz_per[pav_concl]})
        matriz_per["3º Pav. Tipo"].update(
            {
                "estrutura": "CONCLUIDO",
                "vedacao": "CONCLUIDO",
                "instalacoes": "CONCLUIDO",
                "estanqueidade": "CONCLUIDO",
                "revestimentos": "CONCLUIDO",
                "acabamento_final": "COM_MESTRE",
                "vistoria_mestre": "PENDENTE",
            }
        )
        matriz_per["4º Pav. Tipo"].update(
            {
                "estrutura": "CONCLUIDO",
                "vedacao": "CONCLUIDO",
                "instalacoes": "CONCLUIDO",
                "estanqueidade": "CONCLUIDO",
                "revestimentos": "VISTORIA",
            }
        )
        matriz_per["5º Pav. Tipo"].update(
            {
                "estrutura": "CONCLUIDO",
                "vedacao": "CONCLUIDO",
                "instalacoes": "CONCLUIDO",
                "estanqueidade": "CONCLUIDO",
                "revestimentos": "COM_MESTRE",
            }
        )
        matriz_per["6º Pav. Tipo"].update(
            {
                "estrutura": "CONCLUIDO",
                "vedacao": "CONCLUIDO",
                "instalacoes": "CONCLUIDO",
                "estanqueidade": "COM_MESTRE",
            }
        )
        matriz_per["Ático / Cobertura"].update(
            {
                "estrutura": "CONCLUIDO",
                "vedacao": "CONCLUIDO",
                "instalacoes": "COM_MESTRE",
            }
        )

        emp_per = EmpreendimentoObra(
            id="emp_demo_perdizes",
            nome="Horizonte Perdizes Residence",
            endereco="Rua Cardoso de Almeida, 1120 — Perdizes, São Paulo/SP",
            sqls="022.041.0033",
            zona="ZM",
            sistema_construtivo="Alvenaria Estrutural",
            status_empreendimento="Em Obra — Acabamentos",
            mestre_id=m_marcos.id,
            mestre_nome=m_marcos.nome,
            engenheiro_responsavel="Eng. Camila Ferreira",
            area_terreno_m2=720.0,
            area_construida_m2=3042.0,
            total_unidades=24,
            orcamento_obra_rs=9800000.0,
            custo_realizado_rs=8150000.0,
            vgv_previsto_rs=24500000.0,
            prazo_obra_meses=22,
            mes_atual_obra=19,
            pavimentos=pavs_per,
            matriz_status=matriz_per,
            observacoes="Pintura e vistoria em andamento nos pavimentos inferiores; preparação para Habite-se.",
            atualizado_em="2026-12-09 18:00",
        )

        # Obra 4: Vila Madalena Boutique Lofts (~4% físico, Pré-Obra / Canteiro)
        pavs_mad = gerar_pavimentos_padrao_obra(
            num_subsolos=1,
            incluir_terreo=True,
            num_pav_tipo=4,
            incluir_atico=True,
            area_laje_m2=280.0,
            uh_por_tipo=4,
        )
        matriz_mad = inicializar_matriz_torre(pavs_mad)
        matriz_mad["1º Subsolo"].update({"estrutura": "COM_MESTRE"})
        matriz_mad["Térreo"].update({"estrutura": "COM_MESTRE"})

        emp_mad = EmpreendimentoObra(
            id="emp_demo_madalena",
            nome="Vila Madalena Boutique Lofts",
            endereco="Rua Girassol, 610 — Vila Madalena, São Paulo/SP",
            sqls="045.019.0009",
            zona="ZEU",
            sistema_construtivo="Concreto Moldado in Loco",
            status_empreendimento="Pré-Obra / Canteiro",
            mestre_id=m_roberto.id,
            mestre_nome=m_roberto.nome,
            engenheiro_responsavel="Eng. Rafael Andrade",
            area_terreno_m2=520.0,
            area_construida_m2=1806.0,
            total_unidades=16,
            orcamento_obra_rs=6400000.0,
            custo_realizado_rs=380000.0,
            vgv_previsto_rs=16900000.0,
            prazo_obra_meses=18,
            mes_atual_obra=1,
            pavimentos=pavs_mad,
            matriz_status=matriz_mad,
            observacoes="Instalação de canteiro, tapume e início da contenção periférica.",
            atualizado_em="2026-12-09 15:10",
        )

        self.salvar_empreendimento(emp_vm, ordem_exibicao=1)
        self.salvar_empreendimento(emp_pin, ordem_exibicao=2)
        self.salvar_empreendimento(emp_per, ordem_exibicao=3)
        self.salvar_empreendimento(emp_mad, ordem_exibicao=4)

        pendencias_demo = [
            PendenciaCampo(
                id="pend_demo_1",
                empreendimento_id=emp_vm.id,
                pavimento_nome="3º Pav. Tipo",
                servico_codigo="instalacoes",
                titulo="Falta shaft/kit de prumada hidráulica (PEX e registros)",
                descricao="Entrega do fornecedor atrasada; trava fechamento do shaft e estanqueidade no 3º ao 5º pav.",
                prioridade="Crítica",
                status="Aberta",
                responsavel=m_joao.nome,
                criado_em="2026-12-08 09:15",
            ),
            PendenciaCampo(
                id="pend_demo_2",
                empreendimento_id=emp_vm.id,
                pavimento_nome="1º Pav. Tipo",
                servico_codigo="estanqueidade",
                titulo="Realizar teste de lâmina d'água de 72h nos boxes e terraços",
                descricao="Vistoria agendada pelo mestre antes de liberar contrapiso e revestimento cerâmico.",
                prioridade="Alta",
                status="Em Tratativa",
                responsavel=m_joao.nome,
                criado_em="2026-12-09 11:00",
            ),
            PendenciaCampo(
                id="pend_demo_3",
                empreendimento_id=emp_vm.id,
                pavimento_nome="7º Pav. Tipo",
                servico_codigo="estrutura",
                titulo="Conferência de prumo e grauteamento antes da concretagem da laje",
                descricao="Aguardando assinatura do checklist de armadura e escoramento.",
                prioridade="Normal",
                status="Aberta",
                responsavel="Eng. Camila Ferreira",
                criado_em="2026-12-09 15:20",
            ),
            PendenciaCampo(
                id="pend_demo_4",
                empreendimento_id=emp_pin.id,
                pavimento_nome="2º Pav. Tipo",
                servico_codigo="estrutura",
                titulo="Liberar escoramento remanescente da laje do 2º pavimento",
                descricao="Aguardar resultado de rompimento de corpo de prova aos 14 dias.",
                prioridade="Alta",
                status="Em Tratativa",
                responsavel=m_roberto.nome,
                criado_em="2026-12-09 14:10",
            ),
        ]
        for pd in pendencias_demo:
            self.salvar_pendencia(pd, bloquear_celula=(pd.id == "pend_demo_1"))

        diarios_demo = [
            RegistroDiarioMestre(
                id="diario_demo_1",
                empreendimento_id=emp_vm.id,
                data_registro="2026-12-09",
                mestre_nome=m_joao.nome,
                clima="☀️ Sol",
                qtd_pedreiros=14,
                qtd_serventes=10,
                qtd_empreiteiros=8,
                resumo_atividades="Elevação de alvenaria no 6º pav., chapisco/reboco no 2º pav. e pintura fundo no Térreo.",
            ),
            RegistroDiarioMestre(
                id="diario_demo_2",
                empreendimento_id=emp_pin.id,
                data_registro="2026-12-09",
                mestre_nome=m_roberto.nome,
                clima="⛅ Nublado",
                qtd_pedreiros=8,
                qtd_serventes=7,
                qtd_empreiteiros=6,
                resumo_atividades="Armação e fôrma da laje do 3º pav., impermeabilização de poço no 1º Subsolo.",
            ),
            RegistroDiarioMestre(
                id="diario_demo_3",
                empreendimento_id=emp_per.id,
                data_registro="2026-12-09",
                mestre_nome=m_marcos.nome,
                clima="☀️ Sol",
                qtd_pedreiros=10,
                qtd_serventes=6,
                qtd_empreiteiros=12,
                resumo_atividades="Assentamento de porcelanato no 5º pav., pintura acrílica no 3º pav. e comissionamento.",
            ),
            RegistroDiarioMestre(
                id="diario_demo_4",
                empreendimento_id=emp_mad.id,
                data_registro="2026-12-09",
                mestre_nome=m_roberto.nome,
                clima="⛅ Nublado",
                qtd_pedreiros=4,
                qtd_serventes=5,
                qtd_empreiteiros=3,
                resumo_atividades="Montagem de canteiro, locação de gabarito e perfuração das estacas iniciais.",
            ),
        ]
        for d in diarios_demo:
            self.salvar_diario(d)

    def exportar_backup_json(self) -> str:
        dados = {
            "versao": 1,
            "exportado_em": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
            "mestres": [asdict(m) for m in self.listar_mestres()],
            "empreendimentos": [asdict(e) for e in self.listar_empreendimentos()],
            "pendencias": [asdict(p) for p in self.listar_pendencias()],
            "diarios": [asdict(d) for d in self.listar_diarios()],
        }
        return json.dumps(dados, ensure_ascii=False, indent=2)

    def importar_backup_json(self, conteudo: str) -> Tuple[int, List[str]]:
        erros: List[str] = []
        try:
            dados = json.loads(conteudo)
        except Exception as exc:
            return 0, [f"JSON inválido: {exc}"]

        if not isinstance(dados, dict):
            return 0, ["Formato de backup inválido: objeto JSON esperado."]

        importados = 0
        for idx, item in enumerate(dados.get("mestres", []) or []):
            try:
                m = _dict_para_mestre(item)
                self.salvar_mestre(m)
                importados += 1
            except Exception as exc:
                erros.append(f"Mestre #{idx + 1}: {exc}")

        for idx, item in enumerate(dados.get("empreendimentos", []) or []):
            try:
                e = _dict_para_empreendimento(item)
                self.salvar_empreendimento(e)
                importados += 1
            except Exception as exc:
                erros.append(f"Empreendimento #{idx + 1}: {exc}")

        for idx, item in enumerate(dados.get("pendencias", []) or []):
            try:
                p = _dict_para_pendencia(item)
                self.salvar_pendencia(p, bloquear_celula=False)
                importados += 1
            except Exception as exc:
                erros.append(f"Pendência #{idx + 1}: {exc}")

        for idx, item in enumerate(dados.get("diarios", []) or []):
            try:
                d = _dict_para_diario(item)
                self.salvar_diario(d)
                importados += 1
            except Exception as exc:
                erros.append(f"Diário #{idx + 1}: {exc}")

        with self._conectar() as conn:
            conn.execute(
                "INSERT OR REPLACE INTO meta (chave, valor) VALUES ('seed_inicial', '1')"
            )

        return importados, erros
