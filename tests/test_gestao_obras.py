"""
Testes completos da Ideia 3 — Gestão de Obras, Matriz Visual da Torre por Pavimento e Central do Mestre.
"""

import io
import pathlib
import tempfile
import unittest
import zipfile
from unittest.mock import patch

from streamlit.testing.v1 import AppTest

from domain.lotes_exemplo import LOTES_EXEMPLO_SP
from domain.obras_models import (
    SERVICOS_TORRE,
    EmpreendimentoObra,
    MestreObra,
    PendenciaCampo,
    RegistroDiarioMestre,
    codigo_para_rotulo_celula,
    rotulo_para_codigo_celula,
)
from services.excel_exporter import gerar_xlsx_bytes
from services.financeiro_cronograma_engine import calcular_retorno_financeiro_e_cronograma
from services.obras_engine import (
    aplicar_status_em_lote,
    calcular_indicadores_obra,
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
from services.spatial_analyzer import processar_terreno_completo
from services.viabilidade_bridge import calcular_indices_legais, extrair_entrada_geo


class TestObrasEngine(unittest.TestCase):
    def test_gerar_pavimentos_e_inicializar_matriz_preservando_dados(self) -> None:
        pavs = gerar_pavimentos_padrao_obra(
            num_subsolos=2,
            incluir_terreo=True,
            num_pav_tipo=3,
            incluir_atico=True,
            area_laje_m2=300.0,
            uh_por_tipo=4,
        )
        nomes = [p.nome for p in pavs]
        self.assertEqual(
            nomes,
            ["2º Subsolo", "1º Subsolo", "Térreo", "1º Pav. Tipo", "2º Pav. Tipo", "3º Pav. Tipo", "Ático / Cobertura"],
        )
        self.assertEqual(pavs[0].cota_m, -6.0)
        self.assertEqual(pavs[2].cota_m, 0.0)
        self.assertEqual(sum(p.unidades for p in pavs), 12)

        matriz_ant = {"1º Pav. Tipo": {"estrutura": "CONCLUIDO", "vedacao": "🟦 Com o Mestre"}}
        matriz = inicializar_matriz_torre(pavs, matriz_ant)
        self.assertEqual(matriz["1º Pav. Tipo"]["estrutura"], "CONCLUIDO")
        self.assertEqual(matriz["1º Pav. Tipo"]["vedacao"], "COM_MESTRE")
        self.assertEqual(len(matriz["Térreo"]), len(SERVICOS_TORRE))
        self.assertEqual(matriz["Ático / Cobertura"]["vistoria_mestre"], "PENDENTE")

        self.assertEqual(rotulo_para_codigo_celula(codigo_para_rotulo_celula("VISTORIA")), "VISTORIA")

    def test_criar_empreendimento_de_viabilidade_real(self) -> None:
        dados = next(iter(LOTES_EXEMPLO_SP.values()))
        resultado = processar_terreno_completo(
            features_lotes=dados["features_utm"],
            client=None,
            endereco_referencia=dados["endereco"],
            zona_forcada=dados["zona"],
            cota_min_forcada=dados["cota_min"],
            cota_max_forcada=dados["cota_max"],
        )
        entrada = extrair_entrada_geo(resultado)
        indices = calcular_indices_legais(entrada, "EHIS_COTA")
        cota_ref = float(entrada.cota_terreno_m or 784.4)
        pavs = distribuir_areas_automaticas_por_terreno(indices, cota_terreno_m=cota_ref, qtd_pav_tipo=6)
        quadro = calcular_quadro_areas(pavs, indices, cota_terreno_m=cota_ref)
        fin = calcular_retorno_financeiro_e_cronograma(entrada, indices, quadro, "Alvenaria Estrutural")

        emp = criar_empreendimento_de_viabilidade(
            nome="Residencial Teste GeoSampa",
            entrada=entrada,
            indices=indices,
            quadro=quadro,
            fin_cron=fin,
            sistema_construtivo="Alvenaria Estrutural",
            mestre_nome="Mestre João",
        )
        self.assertEqual(emp.nome, "Residencial Teste GeoSampa")
        self.assertEqual(emp.zona, indices.zona)
        self.assertEqual(len(emp.pavimentos), len(quadro.pavimentos))
        self.assertGreater(emp.area_construida_m2, 0.0)
        self.assertGreater(emp.orcamento_obra_rs, 0.0)
        self.assertEqual(emp.mestre_nome, "Mestre João")

        # Atualiza preservando status da matriz já apontado
        emp.matriz_status["Térreo"]["estrutura"] = "CONCLUIDO"
        emp_reimp = criar_empreendimento_de_viabilidade(
            nome="Residencial Teste GeoSampa",
            entrada=entrada,
            indices=indices,
            quadro=quadro,
            fin_cron=fin,
            emp_existente=emp,
        )
        self.assertEqual(emp_reimp.id, emp.id)
        self.assertEqual(emp_reimp.matriz_status["Térreo"]["estrutura"], "CONCLUIDO")

    def test_aplicar_status_em_lote_e_indicadores_lean(self) -> None:
        pavs = gerar_pavimentos_padrao_obra(
            num_subsolos=0,
            incluir_terreo=True,
            num_pav_tipo=3,
            incluir_atico=False,
            area_laje_m2=200.0,
            uh_por_tipo=4,
        )
        emp = EmpreendimentoObra(
            id="emp_1",
            nome="Torre Teste",
            status_empreendimento="Em Obra — Superestrutura",
            prazo_obra_meses=10,
            mes_atual_obra=5,
            orcamento_obra_rs=1000000.0,
            custo_realizado_rs=450000.0,
            pavimentos=pavs,
            matriz_status=inicializar_matriz_torre(pavs),
        )

        # Marca toda estrutura do Térreo ao 2º Pavimento como CONCLUIDO
        emp = aplicar_status_em_lote(emp, ["estrutura"], 0, 2, "CONCLUIDO")
        self.assertEqual(emp.matriz_status["Térreo"]["estrutura"], "CONCLUIDO")
        self.assertEqual(emp.matriz_status["2º Pav. Tipo"]["estrutura"], "CONCLUIDO")
        self.assertEqual(emp.matriz_status["3º Pav. Tipo"]["estrutura"], "PENDENTE")

        ind = calcular_indicadores_obra(emp, [])
        # 3 de 4 pavimentos com estrutura (peso 26%) = 19.5%
        self.assertAlmostEqual(ind.avanco_fisico_pct, 19.5, places=1)
        self.assertEqual(ind.avanco_previsto_pct, 50.0)
        self.assertEqual(ind.saude, "Atrasado / Bloqueado")

        # Testa detecção de conflito (>= 3 serviços COM_MESTRE no mesmo andar) e inversão de sequência
        emp.matriz_status["3º Pav. Tipo"]["vedacao"] = "COM_MESTRE"
        emp.matriz_status["3º Pav. Tipo"]["instalacoes"] = "COM_MESTRE"
        emp.matriz_status["3º Pav. Tipo"]["revestimentos"] = "COM_MESTRE"
        emp.mes_atual_obra = 2  # previsto 20%
        ind2 = calcular_indicadores_obra(emp, [])
        texto_alertas = " ".join(ind2.alertas)
        self.assertIn("Conflito potencial", texto_alertas)
        self.assertIn("Inversão de sequência", texto_alertas)
        self.assertEqual(ind2.saude, "Atenção")

    def test_resumo_carteira_e_carga_por_mestre(self) -> None:
        pavs = gerar_pavimentos_padrao_obra(0, True, 2, False, area_laje_m2=100.0, uh_por_tipo=2)
        m1 = MestreObra(id="m1", nome="Mestre Carlos")
        emp1 = EmpreendimentoObra(
            id="e1",
            nome="Obra Alfa",
            status_empreendimento="Em Obra — Superestrutura",
            mestre_id="m1",
            mestre_nome="Mestre Carlos",
            area_construida_m2=300.0,
            orcamento_obra_rs=1000000.0,
            custo_realizado_rs=400000.0,
            pavimentos=pavs,
            matriz_status=inicializar_matriz_torre(pavs),
        )
        emp1 = aplicar_status_em_lote(emp1, ["estrutura"], 0, 2, "CONCLUIDO")
        emp1.matriz_status["1º Pav. Tipo"]["vedacao"] = "COM_MESTRE"

        pend = PendenciaCampo(
            id="p1",
            empreendimento_id="e1",
            pavimento_nome="1º Pav. Tipo",
            servico_codigo="vedacao",
            titulo="Falta bloco estrutural",
            prioridade="Crítica",
            status="Aberta",
            responsavel="Mestre Carlos",
        )
        diario = RegistroDiarioMestre(
            id="d1",
            empreendimento_id="e1",
            data_registro="2026-12-09",
            mestre_nome="Mestre Carlos",
            qtd_pedreiros=6,
            qtd_serventes=4,
            qtd_empreiteiros=2,
        )

        resumo = calcular_resumo_carteira([emp1], [m1], [pend], [diario])
        self.assertEqual(resumo.total_empreendimentos, 1)
        self.assertEqual(resumo.em_obra, 1)
        self.assertEqual(resumo.pendencias_abertas_total, 1)
        self.assertEqual(resumo.pendencias_criticas_total, 1)
        self.assertEqual(resumo.efetivo_campo_total, 12)
        self.assertEqual(len(resumo.carga_por_mestre), 1)
        self.assertEqual(resumo.carga_por_mestre[0].frentes_com_mestre, 1)
        self.assertEqual(resumo.carga_por_mestre[0].efetivo_ultimo_registro, 12)


class TestObrasRepositoryEExportacao(unittest.TestCase):
    def test_crud_bloqueio_celula_seed_e_backup_json(self) -> None:
        with tempfile.TemporaryDirectory() as tmpdir:
            db_file = pathlib.Path(tmpdir) / "obras_teste.db"
            repo = ObrasRepository(db_path=db_file)

            # Seed inicial ocorre uma única vez
            self.assertTrue(repo.garantir_dados_exemplo())
            self.assertFalse(repo.garantir_dados_exemplo())

            emps = repo.listar_empreendimentos()
            self.assertEqual(len(emps), 2)
            emp_vm = repo.obter_empreendimento("emp_demo_vila_mariana")
            self.assertIsNotNone(emp_vm)
            assert emp_vm is not None
            self.assertEqual(emp_vm.matriz_status["3º Pav. Tipo"]["instalacoes"], "PROBLEMA")

            # Resolver a pendência desbloqueia automaticamente a célula para COM_MESTRE
            pends = repo.listar_pendencias(emp_vm.id)
            pend_bloqueio = next(p for p in pends if p.id == "pend_demo_1")
            pend_bloqueio.status = "Resolvida"
            repo.salvar_pendencia(pend_bloqueio, bloquear_celula=False)

            emp_atual = repo.obter_empreendimento(emp_vm.id)
            assert emp_atual is not None
            self.assertEqual(emp_atual.matriz_status["3º Pav. Tipo"]["instalacoes"], "COM_MESTRE")

            # Abrir nova pendência com bloquear_celula=True marca como PROBLEMA
            nova_pend = PendenciaCampo(
                id="pend_nova",
                empreendimento_id=emp_vm.id,
                pavimento_nome="4º Pav. Tipo",
                servico_codigo="vedacao",
                titulo="Atraso de argamassa",
                prioridade="Alta",
                status="Aberta",
            )
            repo.salvar_pendencia(nova_pend, bloquear_celula=True)
            emp_apos = repo.obter_empreendimento(emp_vm.id)
            assert emp_apos is not None
            self.assertEqual(emp_apos.matriz_status["4º Pav. Tipo"]["vedacao"], "PROBLEMA")

            # Exportação Excel válida
            abas = montar_abas_xlsx_obras(
                repo.listar_empreendimentos(),
                repo.listar_mestres(),
                repo.listar_pendencias(),
                repo.listar_diarios(),
                emp_foco_id=emp_vm.id,
            )
            xlsx_bytes = gerar_xlsx_bytes(abas)
            with zipfile.ZipFile(io.BytesIO(xlsx_bytes), "r") as zf:
                nomes_zip = zf.namelist()
                self.assertIn("xl/workbook.xml", nomes_zip)
                wb_xml = zf.read("xl/workbook.xml").decode("utf-8")
                self.assertIn("CARTEIRA OBRAS", wb_xml)
                self.assertIn("MATRIZ TORRE", wb_xml)
                self.assertIn("PENDÊNCIAS MESTRE", wb_xml)

            # Backup JSON round-trip em outro banco
            backup_txt = repo.exportar_backup_json()
            repo2 = ObrasRepository(db_path=pathlib.Path(tmpdir) / "obras_restore.db")
            qtd, erros = repo2.importar_backup_json(backup_txt)
            self.assertEqual(erros, [])
            self.assertGreaterEqual(qtd, 6)
            self.assertEqual(len(repo2.listar_empreendimentos()), 2)
            self.assertEqual(len(repo2.listar_mestres()), 2)

            # Remoção em cascata de pendências e diários
            repo2.remover_empreendimento("emp_demo_pinheiros")
            self.assertEqual(len(repo2.listar_empreendimentos()), 1)
            self.assertEqual(repo2.listar_pendencias("emp_demo_pinheiros"), [])
            self.assertEqual(repo2.listar_diarios("emp_demo_pinheiros"), [])


class TestPaginaGestaoObrasAppTest(unittest.TestCase):
    def test_renderizacao_pagina_sem_excecao_e_lote(self) -> None:
        raiz = pathlib.Path(__file__).resolve().parent.parent
        pagina_path = raiz / "pages" / "3_Gestao_Obras.py"
        with tempfile.TemporaryDirectory() as tmpdir:
            db_tmp = pathlib.Path(tmpdir) / "apptest_obras.db"
            with patch("services.obras_repository.DEFAULT_DB_PATH", db_tmp):
                at = AppTest.from_file(str(pagina_path)).run(timeout=20)
                self.assertEqual(list(at.exception), [])
                titulos = [m.value for m in at.markdown]
                self.assertTrue(any("Gestão de Obras e Mestre" in t for t in titulos))

                # Dispara atualização rápida em lote na obra em foco
                at.button(key="btn_lote_emp_demo_vila_mariana").click().run(timeout=20)
                self.assertEqual(list(at.exception), [])
                repo = ObrasRepository(db_path=db_tmp)
                emp = repo.obter_empreendimento("emp_demo_vila_mariana")
                assert emp is not None
                self.assertEqual(emp.matriz_status["Ático / Cobertura"]["estrutura"], "COM_MESTRE")

    def test_integracao_app_enviar_estudo_para_obras(self) -> None:
        raiz = pathlib.Path(__file__).resolve().parent.parent
        app_path = raiz / "app.py"
        with tempfile.TemporaryDirectory() as tmpdir:
            db_tmp = pathlib.Path(tmpdir) / "apptest_integracao.db"
            with patch("services.obras_repository.DEFAULT_DB_PATH", db_tmp):
                at = AppTest.from_file(str(app_path)).run(timeout=25)
                self.assertEqual(list(at.exception), [])
                self.assertIn("estudo_viabilidade_atual", at.session_state)

                at.button(key="btn_enviar_gestao_obras").click().run(timeout=25)
                self.assertEqual(list(at.exception), [])
                self.assertTrue(any("salvo na Gestão de Obras" in s.value for s in at.success))
                repo = ObrasRepository(db_path=db_tmp)
                emps = repo.listar_empreendimentos()
                self.assertTrue(any("039.079.0071" in (e.sqls or "") for e in emps))


if __name__ == "__main__":
    unittest.main()
