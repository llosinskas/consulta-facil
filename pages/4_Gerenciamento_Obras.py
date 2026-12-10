"""Quarta página do app: visão geral de todas as obras e acompanhamento do andamento."""

import importlib
import pathlib
import sys

import streamlit as st

_RAIZ = pathlib.Path(__file__).resolve().parent.parent
if str(_RAIZ) not in sys.path:
    sys.path.insert(0, str(_RAIZ))
importlib.invalidate_caches()

import hot_deploy

hot_deploy.garantir_modulos_atualizados()

from ui.painel_obras_ui import renderizar_pagina_gerenciamento_obras

st.set_page_config(
    page_title="Gerenciamento de Obras · Todas as Obras",
    page_icon="📊",
    layout="wide",
)
renderizar_pagina_gerenciamento_obras()
