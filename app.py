from pathlib import Path

import streamlit as st

st.set_page_config(layout="wide", initial_sidebar_state="expanded")
st.logo(str(Path(__file__).parent / "assets" / "logo.svg"), size="large")

pagina = st.navigation(
    {
        "Dia a dia": [
            st.Page("app_pages/planejar.py", title="Planejar entregas", icon=":material/route:", default=True,
                    help="Escolha o dia, os carros e as unidades e monte as rotas."),
        ],
        "Cadastros": [
            st.Page("app_pages/unidades.py", title="Unidades", icon=":material/location_on:",
                    help="Endereço, dias, horários e marmitas de cada unidade."),
            st.Page("app_pages/veiculos.py", title="Veículos", icon=":material/local_shipping:",
                    help="Capacidade e situação de cada carro."),
            st.Page("app_pages/empresa.py", title="Empresa", icon=":material/warehouse:",
                    help="Endereço da Picante, de onde os carros saem."),
            st.Page("app_pages/mapa.py", title="Ver no mapa", icon=":material/map:",
                    help="Todas as unidades no mapa e distâncias até a empresa."),
        ],
    },
    position="sidebar",
)
st.title(pagina.title, icon=pagina.icon)
pagina.run()
