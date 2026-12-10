"""Segunda página do app: fluxo de caixa e gráficos de payback."""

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

from ui.payback_ui import renderizar_pagina_payback

st.set_page_config(page_title="Payback · Estudo de Viabilidade", page_icon="📈", layout="wide")
renderizar_pagina_payback()
