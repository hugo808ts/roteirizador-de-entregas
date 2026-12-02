"""Peças de tela usadas em mais de uma página."""

import math

import folium
import streamlit as st
from streamlit_folium import st_folium

import geo

UBERLANDIA = (-18.9186, -48.2772)


def tem_posicao(lat, lon) -> bool:
    return lat is not None and lon is not None and not (math.isnan(lat) or math.isnan(lon))


def tema_escuro() -> bool:
    try:
        return st.context.theme.type == "dark"
    except Exception:  # fora de uma sessão (testes) não há tema
        return False


def novo_mapa(centro=None) -> folium.Map:
    """Mapa de Uberlândia (OpenStreetMap). No tema escuro, inverte as cores do fundo.

    Os fundos escuros prontos (CARTO, Stadia) passaram a pedir chave; inverter o OSM é grátis.
    """
    mapa = folium.Map(location=centro or UBERLANDIA, zoom_start=16 if centro else 12, tiles=None)
    folium.TileLayer("OpenStreetMap", control=False).add_to(mapa)
    if tema_escuro():
        mapa.get_root().header.add_child(folium.Element(
            "<style>.leaflet-tile-pane{filter:invert(1) hue-rotate(180deg) brightness(.9) contrast(.9)}"
            ".leaflet-container{background:#0F172A}</style>"
        ))
    return mapa


def escolher_posicao(endereco, lat, lon, chave: str) -> tuple[float, float] | None:
    """Mapa para achar o ponto pelo endereço ou corrigir com um clique.

    Devolve (lat, lon) quando o usuário clica em "Salvar posição".
    Arrastar o pino não é possível: o streamlit-folium não devolve a nova posição.
    """
    k = f"pos_{chave}"
    salva = (lat, lon) if tem_posicao(lat, lon) else None
    if k not in st.session_state or st.session_state.get(f"{k}_salva") != salva:
        st.session_state[k] = salva  # banco mudou (ex.: busca em lote): recomeça dele
        st.session_state[f"{k}_salva"] = salva

    with st.container(horizontal=True, vertical_alignment="center"):
        if st.button("Buscar pelo endereço", icon=":material/search:", key=f"{k}_buscar", disabled=not endereco):
            try:
                achou = geo.buscar(endereco)
            except (OSError, ValueError) as erro:
                st.error(f"O serviço de endereços não respondeu: {erro}")
            else:
                if achou:
                    st.session_state[k] = achou
                else:
                    st.warning("Endereço não encontrado. Clique no mapa para marcar o ponto.")
        st.caption("Clique no mapa para marcar o ponto certo.")

    pos = st.session_state[k]
    mapa = novo_mapa(pos)
    if pos:
        folium.Marker(pos, tooltip="Posição escolhida", icon=folium.Icon(color="red")).add_to(mapa)
    retorno = st_folium(mapa, key=f"{k}_mapa", height=420, use_container_width=True, returned_objects=["last_clicked"])

    # last_clicked continua igual nas próximas execuções; só aplica clique novo.
    clique = (retorno or {}).get("last_clicked")
    if clique and clique != st.session_state.get(f"{k}_ultimo_clique"):
        st.session_state[f"{k}_ultimo_clique"] = clique
        st.session_state[k] = (clique["lat"], clique["lng"])
        st.rerun()

    if pos:
        st.caption(f"Ponto: {pos[0]:.5f}, {pos[1]:.5f}")
    if st.button("Salvar posição", type="primary", icon=":material/save:", key=f"{k}_salvar", disabled=pos is None):
        return pos
    return None
