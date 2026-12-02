import streamlit as st

import db

con = db.conectar()
st.session_state.setdefault("versao_veiculos", 0)

st.caption("Use a mesma medida de capacidade para todos (ex.: marmitas). "
           "Veículo em manutenção ou indisponível fica fora do planejamento.")

editado = st.data_editor(
    db.ler_veiculos(con),
    key=f"editor_veiculos_{st.session_state.versao_veiculos}",
    num_rows="dynamic",
    hide_index=True,
    alt="Cadastro da frota",
    column_config={
        "id": None,
        "nome": st.column_config.TextColumn("Veículo", required=True),
        "modelo": st.column_config.TextColumn("Modelo"),
        "tipo": st.column_config.TextColumn("Tipo"),
        "capacidade": st.column_config.NumberColumn("Capacidade (marmitas)", min_value=0, step=1),
        "status": st.column_config.SelectboxColumn("Situação", options=db.STATUS, default="disponível", required=True),
    },
)

if st.button("Salvar", type="primary", icon=":material/save:"):
    db.salvar_veiculos(con, editado)
    st.session_state.versao_veiculos += 1
    st.toast("Veículos salvos.", icon=":material/check:")
    st.rerun()
