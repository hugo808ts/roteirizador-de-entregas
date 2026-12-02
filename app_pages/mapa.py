import folium
import streamlit as st
from streamlit_folium import st_folium

import db
from componentes import novo_mapa, tem_posicao

con = db.conectar()
base = db.ler_base(con)
unidades = db.ler_unidades(con)
ativas = unidades[unidades["ativa"]]
com_pos = ativas[[tem_posicao(a, b) for a, b in zip(ativas["lat"], ativas["lon"])]]

mapa = novo_mapa()
if tem_posicao(base["lat"], base["lon"]):
    folium.Marker(
        (base["lat"], base["lon"]),
        tooltip=base["nome"] or "Empresa",
        icon=folium.Icon(color="red", icon="home"),
    ).add_to(mapa)
else:
    st.warning("A posição da empresa ainda não foi marcada. Vá em **Empresa**.")

for _, u in com_pos.iterrows():
    folium.Marker((u["lat"], u["lon"]), tooltip=u["nome"], icon=folium.Icon(color="blue")).add_to(mapa)

faltam = len(ativas) - len(com_pos)
st.caption(f"{len(com_pos)} unidades ativas no mapa" + (f" · {faltam} sem posição (vá em **Unidades**)" if faltam else ""))
st_folium(mapa, key="mapa_geral", height=600, use_container_width=True, returned_objects=[])
