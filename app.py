import folium
import streamlit as st
from streamlit_folium import st_folium

UBERLANDIA = (-18.9186, -48.2772)

st.set_page_config(page_title="Rotas LCP", layout="wide")
st.title("Rotas de entrega — LCP")

mapa = folium.Map(location=UBERLANDIA, zoom_start=12)
st_folium(mapa, height=600, use_container_width=True, returned_objects=[])
