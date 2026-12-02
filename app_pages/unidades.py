import streamlit as st

import db
import geo
from componentes import escolher_posicao, tem_posicao

NOME_DIA = {db.TODOS_OS_DIAS: "Todos os dias", "seg": "Segunda", "ter": "Terça", "qua": "Quarta", "qui": "Quinta",
            "sex": "Sexta", "sab": "Sábado", "dom": "Domingo"}

con = db.conectar()
st.session_state.setdefault("versao_unidades", 0)

st.caption("Edite direto na tabela (dá para colar do Excel) e clique em **Salvar**. "
           "Horários de recebimento e posição no mapa ficam mais abaixo, unidade por unidade.")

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
        "lat": None,
        "lon": None,
        "dias": st.column_config.MultiselectColumn("Dias de entrega", options=db.DIAS, format_func=NOME_DIA.get,
                                                   help="Vazio = todos os dias"),
        "turnos": st.column_config.MultiselectColumn("Recebe", options=list(db.TURNOS), format_func=db.TURNOS.get,
                                                     help="Almoço, jantar ou os dois"),
        "marmitas": st.column_config.NumberColumn("Marmitas", min_value=0, step=1),
        "atendimento_min": st.column_config.NumberColumn("Descarga (min)", min_value=0, step=1),
        "ativa": st.column_config.CheckboxColumn("Ativa", default=True),
        "obs": st.column_config.TextColumn("Observações para o motorista", width="large"),
    },
)

if st.button("Salvar", type="primary", icon=":material/save:"):
    db.salvar_unidades(con, editado)
    st.session_state.versao_unidades += 1  # tabela nova, sem edições pendentes duplicadas
    st.toast("Unidades salvas.", icon=":material/check:")
    st.rerun()

unidades = db.ler_unidades(con)
if unidades.empty:
    st.info("Cadastre e salve as unidades primeiro.")
    st.stop()

st.subheader("Detalhes de uma unidade", icon=":material/tune:")
nomes = dict(zip(unidades["nome"], unidades["id"]))
escolhida = st.selectbox("Unidade", list(nomes))
u = unidades[unidades["id"] == nomes[escolhida]].iloc[0]
uid = int(u["id"])
aba_horario, aba_posicao = st.tabs([":material/schedule: Horários de recebimento", ":material/location_on: Posição no mapa"])

with aba_horario:
    st.markdown(
        "Deixe **sem nenhuma linha** se a unidade recebe a qualquer hora. Uma linha com **Todos os dias** vale "
        "para a semana inteira; uma linha com um dia específico (ex.: Sábado) vale só nesse dia e tem prioridade. "
        "Pode deixar **De** ou **Até** em branco."
    )
    horarios = st.data_editor(
        db.ler_horarios(con, uid),
        key=f"horarios_{uid}_{st.session_state.versao_unidades}",
        num_rows="dynamic",
        hide_index=True,
        alt=f"Horários de recebimento de {escolhida}",
        column_config={
            "turno": st.column_config.SelectboxColumn("Turno", options=list(db.TURNOS), format_func=db.TURNOS.get,
                                                      required=True, default="almoco"),
            "dia": st.column_config.SelectboxColumn("Dia", options=list(NOME_DIA), format_func=NOME_DIA.get,
                                                    required=True, default=db.TODOS_OS_DIAS),
            "inicio": st.column_config.TimeColumn("Recebe de", format="HH:mm", step=300),
            "fim": st.column_config.TimeColumn("Recebe até", format="HH:mm", step=300),
        },
    )
    if st.button("Salvar horários", type="primary", icon=":material/save:"):
        db.salvar_horarios(con, uid, horarios)
        st.session_state.versao_unidades += 1
        st.toast(f"Horários de {escolhida} salvos.", icon=":material/check:")
        st.rerun()

with aba_posicao:
    sem_pos = unidades[[not tem_posicao(a, b) and bool(e)
                        for a, b, e in zip(unidades["lat"], unidades["lon"], unidades["endereco"])]]
    if len(sem_pos) and st.button(f"Buscar as {len(sem_pos)} unidades sem posição", icon=":material/travel_explore:"):
        nao_achou = []
        with st.status("Buscando endereços (1 por segundo)...") as status:
            for _, s in sem_pos.iterrows():
                try:
                    achou = geo.buscar(s["endereco"])
                except (OSError, ValueError) as erro:
                    st.error(f"O serviço de endereços não respondeu: {erro}")
                    break
                if achou:
                    db.salvar_posicao_unidade(con, int(s["id"]), *achou)
                else:
                    nao_achou.append(s["nome"])
            status.update(label="Busca terminada.", state="complete")
        if nao_achou:
            st.warning("Não encontradas, marque no mapa: " + ", ".join(nao_achou))
        st.caption("Confira cada ponto: o endereço pode cair no lugar errado.")

    nova = escolher_posicao(u["endereco"], u["lat"], u["lon"], chave=f"unidade_{uid}")
    if nova:
        db.salvar_posicao_unidade(con, uid, *nova)
        st.session_state.versao_unidades += 1
        st.toast(f"Posição de {escolhida} salva.", icon=":material/check:")
        st.rerun()
