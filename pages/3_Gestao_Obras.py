"""Terceira página do app: gerenciamento de obras, matriz por pavimento e central do mestre."""

import streamlit as st

from ui.gestao_obras_ui import renderizar_pagina_gestao_obras

st.set_page_config(page_title="Gestão de Obras · Estudo de Viabilidade", page_icon="🏗️", layout="wide")
renderizar_pagina_gestao_obras()
