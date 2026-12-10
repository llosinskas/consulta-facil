"""Sessão aberta antes de um deploy: objetos da versão anterior não podem quebrar o app."""

import importlib
import sys
import types
import unittest
from dataclasses import dataclass, field
from typing import Any, Dict, List

import domain.models as modelos
import hot_deploy
from domain.models import completar_campos_novos


def _classe_antiga():
    # Simula o ResultadoTerreno de uma versão anterior (sem confirmacao_zona e outros campos novos)
    @dataclass
    class ResultadoTerreno:
        lotes: List[Any]
        area_total_m2: float
        avisos: List[str] = field(default_factory=list)

    @dataclass
    class LoteIndividual:
        setor: str
        atributos_brutos: Dict[str, Any] = field(default_factory=dict)

    return ResultadoTerreno, LoteIndividual


class TestMigracaoDeSessao(unittest.TestCase):
    def test_completa_campos_novos_pela_classe_atual(self):
        Antigo, LoteAntigo = _classe_antiga()
        antigo = Antigo(lotes=[LoteAntigo("039")], area_total_m2=419.0)
        self.assertFalse(hasattr(antigo, "confirmacao_zona"))

        completar_campos_novos(antigo)

        self.assertIsNone(antigo.confirmacao_zona)          # campo novo com default None
        self.assertEqual(antigo.zonas_detectadas, [])        # default_factory
        self.assertEqual(antigo.area_total_m2, 419.0)        # valores existentes preservados
        self.assertEqual(antigo.lotes[0].zona_incidente, None)  # dataclass aninhado também
        self.assertEqual(antigo.lotes[0].setor, "039")

    def test_objeto_atual_e_outros_tipos_ficam_intactos(self):
        self.assertIsNone(completar_campos_novos(None))
        self.assertEqual(completar_campos_novos({"a": 1}), {"a": 1})
        self.assertIsNotNone(modelos.ResultadoTerreno)


class TestHotDeploy(unittest.TestCase):
    def _snapshot_modulos(self) -> Dict[str, Any]:
        alvos = ("config", "domain", "services", "ui")
        prefixos = ("domain.", "services.", "ui.")
        return {
            k: v
            for k, v in sys.modules.items()
            if k in alvos or k.startswith(prefixos)
        }

    def _restaurar_modulos(self, snapshot: Dict[str, Any], assinaturas_ant: Any) -> None:
        alvos = ("config", "domain", "services", "ui")
        prefixos = ("domain.", "services.", "ui.")
        for k in list(sys.modules.keys()):
            if k in alvos or k.startswith(prefixos):
                sys.modules.pop(k, None)
        sys.modules.update(snapshot)
        hot_deploy._ASSINATURAS = assinaturas_ant

    def test_detecta_modulos_defasados_pos_deploy_e_evita_import_error(self):
        snapshot = self._snapshot_modulos()
        assinaturas_ant = hot_deploy._ASSINATURAS
        try:
            # Simula módulos antigos em memória no Streamlit Cloud (sem __init__.py e sem novos símbolos)
            ns_domain = types.ModuleType("domain")
            ns_domain.__path__ = []  # namespace package sem __file__
            mod_obras_antigo = types.ModuleType("domain.obras_models")
            mod_obras_antigo.SERVICOS_TORRE = []  # falta GRUPOS_FASE_OBRA e LinhaAndamentoObra

            mod_engine_antigo = types.ModuleType("services.obras_engine")
            mod_engine_antigo.calcular_resumo_carteira = lambda *a, **k: None  # falta listar_andamento_todas_obras

            sys.modules["domain"] = ns_domain
            sys.modules["domain.obras_models"] = mod_obras_antigo
            sys.modules["services.obras_engine"] = mod_engine_antigo
            sys.modules.pop("ui.painel_obras_ui", None)
            hot_deploy._ASSINATURAS = None

            limpou = hot_deploy.garantir_modulos_atualizados()
            self.assertTrue(limpou)
            self.assertNotIn("domain.obras_models", sys.modules)
            self.assertNotIn("services.obras_engine", sys.modules)

            painel = importlib.import_module("ui.painel_obras_ui")
            self.assertTrue(hasattr(painel, "renderizar_pagina_gerenciamento_obras"))

            # Segunda chamada consecutiva sem mudança em disco não limpa e preserva identidade
            mod_antes = sys.modules["domain.obras_models"]
            self.assertFalse(hot_deploy.garantir_modulos_atualizados())
            self.assertIs(sys.modules["domain.obras_models"], mod_antes)

            # Alteração de assinatura em disco dispara limpeza uma única vez
            hot_deploy._ASSINATURAS["domain.obras_models"] = (0, 0)
            self.assertTrue(hot_deploy.garantir_modulos_atualizados())
            self.assertFalse(hot_deploy.garantir_modulos_atualizados())
        finally:
            self._restaurar_modulos(snapshot, assinaturas_ant)


if __name__ == "__main__":
    unittest.main()
