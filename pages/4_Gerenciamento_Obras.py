"""Quarta página do app: visão geral de todas as obras e acompanhamento do andamento."""

import streamlit as st

from ui.painel_obras_ui import renderizar_pagina_gerenciamento_obras

st.set_page_config(
    page_title="Gerenciamento de Obras · Todas as Obras",
    page_icon="📊",
    layout="wide",
)
renderizar_pagina_gerenciamento_obras()
