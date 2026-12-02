import streamlit as st

import db
from componentes import escolher_posicao

con = db.conectar()
base = db.ler_base(con)

with st.form("empresa"):
    nome = st.text_input("Nome", value=base["nome"] or "LCP")
    endereco = st.text_input("Endereço", value=base["endereco"] or "", placeholder="Rua, número, bairro")
    if st.form_submit_button("Salvar", type="primary", icon=":material/save:"):
        db.salvar_base(con, nome, endereco, base["lat"], base["lon"])
        st.toast("Empresa salva.", icon=":material/check:")
        st.rerun()

st.subheader("Posição no mapa")
nova = escolher_posicao(base["endereco"], base["lat"], base["lon"], chave="base")
if nova:
    db.salvar_base(con, base["nome"] or nome, base["endereco"] or endereco, *nova)
    st.toast("Posição da empresa salva.", icon=":material/check:")
    st.rerun()
