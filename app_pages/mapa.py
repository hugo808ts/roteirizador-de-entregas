import folium
import pandas as pd
import streamlit as st
from streamlit_folium import st_folium

import db
import distancias
from componentes import novo_mapa, tem_posicao

con = db.conectar()
base = db.ler_base(con)
unidades = db.ler_unidades(con)
ativas = unidades[unidades["ativa"]]
com_pos = ativas[[tem_posicao(a, b) for a, b in zip(ativas["lat"], ativas["lon"])]]
cadastro = distancias.pontos_do_cadastro(con)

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

if cadastro and len(com_pos):
    destino = st.selectbox("Ver caminho da empresa até", ["—"] + list(com_pos["nome"]))
    if destino != "—":
        u = com_pos[com_pos["nome"] == destino].iloc[0]
        try:
            caminho = distancias.rota(con, [cadastro[2][0], (u["lat"], u["lon"])])
        except (OSError, ValueError) as erro:
            st.error(f"Não consegui traçar o caminho: {erro}")
        else:
            folium.PolyLine(caminho["linha"], color="#d33", weight=5).add_to(mapa)
            st.caption(f"Ida: {caminho['metros'] / 1000:.1f} km · {caminho['segundos'] / 60:.0f} min")

faltam = len(ativas) - len(com_pos)
st.caption(f"{len(com_pos)} unidades ativas no mapa" + (f" · {faltam} sem posição (vá em **Unidades**)" if faltam else ""))
st_folium(mapa, key="mapa_geral", height=600, use_container_width=True, returned_objects=[])

st.subheader("Distâncias pelas ruas")
if not cadastro or len(cadastro[2]) < 2:
    st.info("Marque a posição da empresa e de pelo menos uma unidade para calcular.")
    st.stop()

_, nomes, pontos = cadastro
guardada = distancias.matriz_guardada(con, pontos)
if guardada is None:
    st.info(f"Ainda não calculadas para as posições atuais ({len(pontos)} pontos). "
            "Precisa de internet; depois fica salvo.")
    if st.button("Calcular distâncias", type="primary", icon=":material/route:"):
        try:
            with st.spinner("Consultando o OSRM..."):
                distancias.matriz(con, pontos)
        except (OSError, ValueError) as erro:
            st.error(f"Não consegui calcular: {erro}")
        else:
            st.rerun()
    st.stop()

st.caption("Saindo da empresa até cada unidade. Compare algumas com o Google Maps.")
st.dataframe(
    pd.DataFrame({
        "Unidade": nomes[1:],
        "Ida (min)": [s / 60 for s in guardada["segundos"][0][1:]],
        "Volta (min)": [linha[0] / 60 for linha in guardada["segundos"][1:]],
        "Ida (km)": [m / 1000 for m in guardada["metros"][0][1:]],
    }),
    hide_index=True,
    alt="Tempo e distância da empresa até cada unidade",
    column_config={
        "Ida (min)": st.column_config.NumberColumn(format="%.0f"),
        "Volta (min)": st.column_config.NumberColumn(format="%.0f"),
        "Ida (km)": st.column_config.NumberColumn(format="%.1f"),
    },
)
