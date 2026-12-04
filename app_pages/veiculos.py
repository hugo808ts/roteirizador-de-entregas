import streamlit as st

import db

con = db.conectar()
st.session_state.setdefault("versao_veiculos", 0)

st.caption("**Máx. de unidades:** quantas unidades o carro atende numa viagem. "
           "**Capacidade em marmitas** é opcional (deixe em branco se não usar). "
           "**Sai no almoço / jantar:** horário de costume de cada carro (vazio = 10:30 no almoço, 16:30 no jantar). "
           "Carro em manutenção ou indisponível fica fora do planejamento.")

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
        "max_unidades": st.column_config.NumberColumn("Máx. de unidades", min_value=1, step=1,
                                                      help="Quantas unidades atende numa viagem. Vazio = sem limite."),
        "capacidade": st.column_config.NumberColumn("Capacidade (marmitas)", min_value=0, step=1,
                                                    help="Opcional. Vazio = sem limite."),
        "saida_almoco": st.column_config.TimeColumn("Sai no almoço", format="HH:mm", step=300,
                                                    help="Horário de costume. Dá para mudar no dia."),
        "saida_jantar": st.column_config.TimeColumn("Sai no jantar", format="HH:mm", step=300,
                                                    help="Horário de costume. Dá para mudar no dia."),
        "status": st.column_config.SelectboxColumn("Situação", options=db.STATUS, default="disponível", required=True),
    },
)

if st.button("Salvar", type="primary", icon=":material/save:"):
    db.salvar_veiculos(con, editado)
    st.session_state.versao_veiculos += 1
    st.toast("Veículos salvos.", icon=":material/check:")
    st.rerun()
