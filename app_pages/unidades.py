import streamlit as st

import db
import geo
from componentes import escolher_posicao, tem_posicao

con = db.conectar()
st.session_state.setdefault("versao_unidades", 0)

st.caption("Edite direto na tabela (dá para colar do Excel) e clique em **Salvar**. "
           "A posição no mapa é marcada mais abaixo.")

editado = st.data_editor(
    db.ler_unidades(con),
    key=f"editor_unidades_{st.session_state.versao_unidades}",
    num_rows="dynamic",
    hide_index=True,
    alt="Cadastro das unidades atendidas",
    column_config={
        "id": None,
        "nome": st.column_config.TextColumn("Unidade", required=True),
        "endereco": st.column_config.TextColumn("Endereço", width="large"),
        "lat": st.column_config.NumberColumn("Lat", format="%.5f", disabled=True),
        "lon": st.column_config.NumberColumn("Lon", format="%.5f", disabled=True),
        "dias": st.column_config.MultiselectColumn("Dias de entrega", options=db.DIAS),
        "janela_inicio": st.column_config.TimeColumn("Recebe de", format="HH:mm", step=300),
        "janela_fim": st.column_config.TimeColumn("Recebe até", format="HH:mm", step=300),
        "marmitas": st.column_config.NumberColumn("Marmitas", min_value=0, step=1),
        "atendimento_min": st.column_config.NumberColumn("Descarga (min)", min_value=0, step=1),
        "ativa": st.column_config.CheckboxColumn("Ativa", default=True),
        "obs": st.column_config.TextColumn("Observações"),
    },
)

if st.button("Salvar", type="primary", icon=":material/save:"):
    db.salvar_unidades(con, editado)
    st.session_state.versao_unidades += 1  # tabela nova, sem edições pendentes duplicadas
    st.toast("Unidades salvas.", icon=":material/check:")
    st.rerun()

st.subheader("Posição no mapa")
unidades = db.ler_unidades(con)
if unidades.empty:
    st.info("Cadastre e salve as unidades primeiro.")
    st.stop()

sem_pos = unidades[[not tem_posicao(a, b) and bool(e) for a, b, e in zip(unidades["lat"], unidades["lon"], unidades["endereco"])]]
if len(sem_pos) and st.button(f"Buscar as {len(sem_pos)} unidades sem posição", icon=":material/travel_explore:"):
    nao_achou = []
    with st.status("Buscando endereços (1 por segundo)...") as status:
        for _, u in sem_pos.iterrows():
            try:
                achou = geo.buscar(u["endereco"])
            except (OSError, ValueError) as erro:
                st.error(f"O serviço de endereços não respondeu: {erro}")
                break
            if achou:
                db.salvar_posicao_unidade(con, int(u["id"]), *achou)
            else:
                nao_achou.append(u["nome"])
        status.update(label="Busca terminada.", state="complete")
    if nao_achou:
        st.warning("Não encontradas, marque no mapa: " + ", ".join(nao_achou))
    st.caption("Confira cada ponto abaixo: o endereço pode cair no lugar errado.")

nomes = dict(zip(unidades["nome"], unidades["id"]))
escolhida = st.selectbox("Unidade", list(nomes))
u = unidades[unidades["id"] == nomes[escolhida]].iloc[0]
nova = escolher_posicao(u["endereco"], u["lat"], u["lon"], chave=f"unidade_{u['id']}")
if nova:
    db.salvar_posicao_unidade(con, int(u["id"]), *nova)
    st.session_state.versao_unidades += 1
    st.toast(f"Posição de {escolhida} salva.", icon=":material/check:")
    st.rerun()
