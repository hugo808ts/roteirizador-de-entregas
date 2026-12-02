import streamlit as st

st.set_page_config(layout="wide")

pagina = st.navigation(
    [
        st.Page("app_pages/planejar.py", title="Planejar o dia", icon=":material/route:", default=True,
                help="Escolha dia, veículos e unidades e gere as rotas otimizadas no mapa."),
        st.Page("app_pages/mapa.py", title="Mapa", icon=":material/map:",
                help="Empresa e unidades ativas no mapa de Uberlândia."),
        st.Page("app_pages/unidades.py", title="Unidades", icon=":material/location_on:",
                help="Cadastro das unidades: endereço, dias, horários, marmitas e posição no mapa."),
        st.Page("app_pages/veiculos.py", title="Veículos", icon=":material/local_shipping:",
                help="Cadastro da frota: capacidade e situação de cada veículo."),
        st.Page("app_pages/empresa.py", title="Empresa", icon=":material/warehouse:",
                help="Endereço e posição da empresa, de onde os veículos saem."),
    ],
    position="top",
)
st.title(pagina.title, icon=pagina.icon)
pagina.run()
