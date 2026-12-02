from datetime import date, time

import folium
import pandas as pd
import streamlit as st
from streamlit_folium import st_folium

import db
import distancias
from componentes import novo_mapa
from otimizador import Parada, Veiculo, avaliar, otimizar

CORES = ["#2563EB", "#059669", "#DC2626", "#D97706", "#7C3AED", "#0891B2", "#DB2777", "#65A30D"]
PRIORIDADES = {"Terminar mais cedo": "cedo", "Rodar menos km": "km"}
NOME_DIA = dict(zip(db.DIAS, ["Segunda", "Terça", "Quarta", "Quinta", "Sexta", "Sábado", "Domingo"]))
SEM_VEICULO = "— sem carro"


def hhmm(minutos: int) -> str:
    return f"{minutos // 60:02d}:{minutos % 60:02d}"


def em_minutos(hora) -> int | None:
    return hora.hour * 60 + hora.minute if isinstance(hora, time) else None


def numero(valor, padrao=None):
    return padrao if pd.isna(valor) else int(valor)


def usar_plano(rotas: dict[int, list[int]], origem: str) -> None:
    """Troca o plano mostrado. rotas = {id do veículo: [ids das unidades na ordem]}."""
    st.session_state.plano = {"rotas": rotas, "origem": origem}
    st.session_state.versao_plano = st.session_state.get("versao_plano", 0) + 1  # zera a tabela de ajuste


def marcar_unidades(uids: list[int], todas: list[int]) -> None:
    for u in todas:
        st.session_state[f"unidade_{u}"] = u in uids


con = db.conectar()
cadastro = distancias.pontos_do_cadastro(con)
if not cadastro:
    st.warning("Falta marcar onde fica a empresa. Vá em **Empresa**, no menu ao lado.")
    st.stop()
ids, nomes, pontos = cadastro
matriz = distancias.matriz_guardada(con, pontos)
if matriz is None:
    st.info("Antes de montar as rotas, o sistema precisa calcular as distâncias entre as unidades. "
            "Isso é feito uma vez só (precisa de internet).")
    if st.button("Calcular distâncias agora", type="primary", icon=":material/route:"):
        try:
            with st.spinner("Calculando..."):
                distancias.matriz(con, pontos)
        except (OSError, ValueError) as erro:
            st.error(f"Não consegui calcular: {erro}")
        else:
            st.rerun()
    st.stop()

unidades = db.ler_unidades(con).set_index("id")
veiculos = db.ler_veiculos(con).set_index("id")
na_matriz = {u: ids.index(u) for u in ids[1:]}  # id da unidade -> posição na matriz


def parada(uid: int, descarga_padrao: int) -> Parada:
    u = unidades.loc[uid]
    ini, fim = em_minutos(u["janela_inicio"]), em_minutos(u["janela_fim"])
    return Parada(
        u["nome"],
        marmitas=numero(u["marmitas"], 0),
        descarga_min=numero(u["atendimento_min"], descarga_padrao),
        janela=(ini or 0, fim or 24 * 60 - 1) if ini is not None or fim is not None else None,
    )


def veiculo(vid: int) -> Veiculo:
    return Veiculo(veiculos.loc[vid, "nome"], numero(veiculos.loc[vid, "capacidade"]))


def submatriz(uids: list[int]):
    sub = [0] + [na_matriz[u] for u in uids]
    return ([[matriz["segundos"][a][b] for b in sub] for a in sub],
            [[matriz["metros"][a][b] for b in sub] for a in sub])


# ---------- passo 1: quando ----------
st.subheader("1. Qual dia?", icon=":material/calendar_today:")
with st.container(horizontal=True, vertical_alignment="bottom"):
    dia = st.segmented_control("Dia da entrega", db.DIAS, default=db.DIAS[date.today().weekday()],
                               format_func=NOME_DIA.get, required=True, key="dia", persist_state="session",
                               label_visibility="collapsed")
    saida = st.time_input("Os carros saem às", time(7, 0), step=300, key="saida", persist_state="session", width=160)

# ---------- passo 2: carros ----------
st.subheader("2. Quais carros saem hoje?", icon=":material/local_shipping:")
frota_ids = []
with st.grid("auto", min_column_width=190, gap="small"):
    for vid, v in veiculos.iterrows():
        disponivel = v["status"] == "disponível"
        with st.container(border=True):
            if st.toggle(f"**{v['nome']}**", value=disponivel, key=f"carro_{vid}", persist_state="session",
                         disabled=not disponivel) and disponivel:
                frota_ids.append(vid)
            cap = f"{int(v['capacidade'])} marmitas" if pd.notna(v["capacidade"]) else "capacidade não informada"
            st.caption(f"{v['modelo'] or ''} · {cap}" if disponivel else f":orange-badge[{v['status']}]")

# ---------- passo 3: unidades ----------
st.subheader("3. Quais unidades recebem hoje?", icon=":material/location_on:")
no_mapa = [i for i in ids[1:] if unidades.loc[i, "ativa"]]
do_dia = [i for i in no_mapa if not unidades.loc[i, "dias"] or dia in unidades.loc[i, "dias"]]
if st.session_state.get("dia_das_unidades") != dia or any(f"unidade_{u}" not in st.session_state for u in no_mapa):
    marcar_unidades(do_dia, no_mapa)  # dia novo (ou primeira vez): marca as que recebem nesse dia
    st.session_state.dia_das_unidades = dia

with st.container(horizontal=True, vertical_alignment="center"):
    st.button("Marcar todas", icon=":material/done_all:", on_click=marcar_unidades, args=(no_mapa, no_mapa))
    st.button("Desmarcar todas", icon=":material/remove_done:", on_click=marcar_unidades, args=([], no_mapa))
    st.button(f"Só as de {NOME_DIA[dia].lower()}", icon=":material/event:", on_click=marcar_unidades,
              args=(do_dia, no_mapa))
with st.grid("auto", min_column_width=240, gap="small", border=True):
    for u in no_mapa:
        st.checkbox(unidades.loc[u, "nome"], key=f"unidade_{u}", persist_state="session")
escolhidas = [u for u in no_mapa if st.session_state.get(f"unidade_{u}")]
st.caption(f"**{len(escolhidas)} de {len(no_mapa)}** unidades marcadas."
           + (" Unidades sem dias cadastrados aparecem em todos os dias." if any(not unidades.loc[i, "dias"] for i in no_mapa) else ""))

with st.expander("Opções avançadas", icon=":material/tune:"):
    prioridade = st.segmented_control("O que é mais importante?", list(PRIORIDADES), default="Terminar mais cedo",
                                      required=True, key="prioridade", persist_state="session")
    with st.container(horizontal=True):
        fator = st.number_input("Fator de trânsito", 1.0, 2.0, 1.0, 0.1, format="%.1f", key="fator",
                                persist_state="session", help="1,2 deixa todos os tempos 20% maiores, para considerar trânsito.")
        descarga = st.number_input("Minutos de descarga (padrão)", 0, 60, 10, key="descarga", persist_state="session",
                                   help="Usado nas unidades que não têm tempo de descarga cadastrado.")

# ---------- botão principal ----------
faltando = [t for t, ok in [("marque pelo menos 1 carro", frota_ids), ("marque pelo menos 1 unidade", escolhidas)] if not ok]
if st.button("Montar as rotas", type="primary", icon=":material/route:", width="stretch", disabled=bool(faltando)):
    seg, met = submatriz(escolhidas)
    with st.spinner("Montando as melhores rotas... (leva uns 5 segundos)"):
        res = otimizar(seg, met, [veiculo(v) for v in frota_ids], [parada(u, descarga) for u in escolhidas],
                       saida_min=em_minutos(saida), fator_tempo=fator, prioridade=PRIORIDADES[prioridade])
    usar_plano({frota_ids[r.veiculo]: [escolhidas[v.parada] for v in r.visitas] for r in res.rotas},
               "Montada pelo sistema")
if faltando:
    st.caption("Para montar as rotas, " + " e ".join(faltando) + ".")

modelos = db.listar_modelos(con)
if modelos:
    with st.container(horizontal=True, vertical_alignment="bottom"):
        modelo = st.selectbox("Ou usar uma rota salva", modelos, index=None, placeholder="Escolha uma rota salva")
        if st.button("Usar esta rota", icon=":material/folder_open:", disabled=modelo is None):
            usar_plano(db.ler_modelo(con, modelo), f"Rota salva: {modelo}")
else:
    modelo = None

plano = st.session_state.get("plano")
if not plano:
    st.stop()

# ---------- monta e avalia o plano atual ----------
avisos = []
rotas = {}
for vid, uids in plano["rotas"].items():
    if vid not in veiculos.index:
        avisos.append(f"Um carro desta rota foi apagado do cadastro; {len(uids)} unidades ficaram sem carro.")
        continue
    validas = [u for u in uids if u in na_matriz]
    if len(validas) < len(uids):
        avisos.append(f"{veiculos.loc[vid, 'nome']}: unidades sem posição ou apagadas foram tiradas da rota.")
    if validas and vid not in frota_ids:
        status = veiculos.loc[vid, "status"]
        motivo = "não vai sair hoje" if status == "disponível" else f"está em {status}"
        avisos.append(f"O {veiculos.loc[vid, 'nome']} {motivo}, mas tem {len(validas)} entrega{'s' if len(validas) > 1 else ''} "
                      "nesta rota. Passe para outro carro na aba **Ajustar** ou clique em **Montar as rotas**.")
    rotas[vid] = validas
frota_plano = list(rotas)
uids_plano = [u for vid in frota_plano for u in rotas[vid]]
sobrando = [u for u in escolhidas if u not in uids_plano]  # marcadas hoje, mas sem carro
uids_todos = uids_plano + sobrando
paradas = [parada(u, descarga) for u in uids_todos]
frota = [veiculo(v) for v in frota_plano]
seg, met = submatriz(uids_todos)
res, avisos_rota = avaliar(seg, met, frota, paradas,
                           [[uids_todos.index(u) for u in rotas[v]] for v in frota_plano],
                           saida_min=em_minutos(saida), fator_tempo=fator)
avisos += avisos_rota
usadas = [r for r in res.rotas if r.visitas]

st.header(f"Rotas de {NOME_DIA[dia].lower()}", icon=":material/assignment:")
st.caption(plano["origem"])
with st.grid(4):
    st.metric("Carros na rua", f"{len(usadas)}", border=True)
    st.metric("Entregas", f"{len(paradas) - len(res.fora)} de {len(paradas)}", border=True)
    st.metric("Km no total", f"{sum(r.metros for r in usadas) / 1000:.0f} km", border=True)
    st.metric("Último carro volta", hhmm(max(r.volta_min for r in usadas)) if usadas else "—", border=True)

if res.fora:
    st.error("Ficaram sem carro: **" + ", ".join(paradas[i].nome for i in res.fora)
             + "**. Coloque num carro na aba **Ajustar** ou monte as rotas de novo.", title="Atenção")
if avisos:
    st.warning("\n".join(f"- {a}" for a in avisos), title="Confira")

aba_mapa, aba_lista, aba_ajuste, aba_salvar = st.tabs([
    ":material/map: Mapa", ":material/format_list_numbered: Lista de cada carro",
    ":material/edit: Ajustar", ":material/save: Comparar e salvar",
])

# ---------- mapa ----------
with aba_mapa:
    mapa = novo_mapa()
    folium.Marker(pontos[0], tooltip=nomes[0], icon=folium.Icon(color="red", icon="home")).add_to(mapa)
    legenda = []
    for r in usadas:
        cor = CORES[veiculos.index.get_loc(frota_plano[r.veiculo]) % len(CORES)]
        legenda.append(f'<span style="color:{cor}">●</span> **{frota[r.veiculo].nome}**')
        n_par = len(r.visitas)
        camada = folium.FeatureGroup(name=f"{frota[r.veiculo].nome} ({n_par} entrega{'s' if n_par > 1 else ''})")
        caminho = [pontos[0]] + [pontos[na_matriz[uids_todos[v.parada]]] for v in r.visitas] + [pontos[0]]
        try:
            linha = distancias.rota(con, caminho)["linha"]
        except (OSError, ValueError):
            linha = caminho  # sem internet: linha reta entre as paradas
        folium.PolyLine(linha, color=cor, weight=5, opacity=0.85).add_to(camada)
        for n, v in enumerate(r.visitas, start=1):
            folium.Marker(
                pontos[na_matriz[uids_todos[v.parada]]],
                tooltip=f"{n}. {paradas[v.parada].nome} — {frota[r.veiculo].nome}, chega {hhmm(v.chegada_min)}",
                icon=folium.DivIcon(
                    html=f'<div style="background:{cor};color:#fff;border:2px solid #fff;border-radius:50%;'
                         f'width:28px;height:28px;display:flex;align-items:center;justify-content:center;'
                         f'font:700 14px sans-serif;box-shadow:0 1px 3px #0006">{n}</div>',
                    icon_size=(28, 28), icon_anchor=(14, 14),
                ),
            ).add_to(camada)
        camada.add_to(mapa)
    for i in res.fora:
        folium.Marker(pontos[na_matriz[uids_todos[i]]], tooltip=f"{paradas[i].nome} — sem carro",
                      icon=folium.Icon(color="gray", icon="question-sign")).add_to(mapa)
    folium.LayerControl(collapsed=False).add_to(mapa)
    st.markdown(" · ".join(legenda), unsafe_allow_html=True)
    st.caption("O número no círculo é a ordem de entrega. Passe o mouse para ver o horário. "
               "No quadro do canto, desmarque um carro para ver só os outros.")
    st_folium(mapa, key="mapa_plano", height=600, use_container_width=True, returned_objects=[])

# ---------- lista de cada carro ----------
with aba_lista:
    with st.grid("auto", min_column_width=420, gap="medium"):
        for r in usadas:
            v = frota[r.veiculo]
            carga = r.visitas[-1].carga
            with st.container(border=True):
                st.markdown(f"#### :material/local_shipping: {v.nome}")
                st.markdown(
                    f"Sai **{hhmm(r.saida_min)}** · volta **{hhmm(r.volta_min)}** · {r.metros / 1000:.0f} km · "
                    f"{carga}{f' de {v.capacidade}' if v.capacidade else ''} marmitas"
                )
                st.dataframe(
                    pd.DataFrame({
                        "Ordem": range(1, len(r.visitas) + 1),
                        "Unidade": [paradas[x.parada].nome for x in r.visitas],
                        "Chega": [hhmm(x.chegada_min) for x in r.visitas],
                        "Marmitas": [paradas[x.parada].marmitas for x in r.visitas],
                    }),
                    hide_index=True,
                    alt=f"Ordem de entrega do {v.nome}",
                )

# ---------- ajuste manual ----------
with aba_ajuste:
    st.markdown("Para trocar uma unidade de carro ou mudar a ordem: **clique duas vezes** na célula, "
                "escolha o novo valor e depois clique em **Aplicar mudanças**.")
    nome_veiculo = {vid: veiculos.loc[vid, "nome"] for vid in veiculos.index}
    linhas_ajuste = [{"uid": u, "Unidade": unidades.loc[u, "nome"], "Carro": nome_veiculo[vid], "Ordem": n}
                     for vid in frota_plano for n, u in enumerate(rotas[vid], start=1)]
    linhas_ajuste += [{"uid": u, "Unidade": unidades.loc[u, "nome"], "Carro": SEM_VEICULO, "Ordem": None}
                      for u in sobrando]
    ajuste = st.data_editor(
        pd.DataFrame(linhas_ajuste),
        key=f"ajuste_{st.session_state.get('versao_plano', 0)}",
        hide_index=True,
        disabled=["Unidade"],
        alt="Carro e ordem de cada unidade na rota",
        column_config={
            "uid": None,
            "Carro": st.column_config.SelectboxColumn(options=list(nome_veiculo.values()) + [SEM_VEICULO], required=True),
            "Ordem": st.column_config.NumberColumn(min_value=1, step=1, help="Posição na rota do carro (1 = primeira entrega)"),
        },
    )
    if st.button("Aplicar mudanças", type="primary", icon=":material/check:"):
        por_nome = {n: vid for vid, n in nome_veiculo.items()}
        novas: dict[int, list[int]] = {}
        for linha in ajuste.sort_values("Ordem", na_position="last", kind="stable").itertuples():
            if linha.Carro != SEM_VEICULO:
                novas.setdefault(por_nome[linha.Carro], []).append(int(linha.uid))
        usar_plano(novas, "Ajustada à mão")
        st.rerun()

# ---------- comparar e salvar ----------
with aba_salvar:
    cenarios = st.session_state.setdefault("cenarios", {})
    st.markdown("**Comparar:** dê um nome a esta rota e guarde. Depois monte outra (ex.: com menos carros) "
                "e guarde também. As duas aparecem lado a lado.")
    with st.container(horizontal=True, vertical_alignment="bottom"):
        nome_cenario = st.text_input("Nome para comparar", placeholder="Ex.: com 4 carros")
        if st.button("Guardar para comparar", icon=":material/compare_arrows:", disabled=not nome_cenario):
            cenarios[nome_cenario] = {
                "rotas": rotas,
                "Carros": len(usadas),
                "Entregas": f"{len(paradas) - len(res.fora)} de {len(paradas)}",
                "Km": round(sum(r.metros for r in usadas) / 1000),
                "Último volta": hhmm(max(r.volta_min for r in usadas)) if usadas else "—",
                "Avisos": len(avisos),
            }
            st.toast(f"Guardado: {nome_cenario}", icon=":material/check:")
    if cenarios:
        st.dataframe(
            pd.DataFrame([{"Nome": n, **{k: v for k, v in c.items() if k != "rotas"}} for n, c in cenarios.items()]),
            hide_index=True,
            alt="Comparação das rotas guardadas",
        )
        with st.container(horizontal=True, vertical_alignment="bottom"):
            abrir = st.selectbox("Voltar para", list(cenarios))
            if st.button("Abrir", icon=":material/open_in_new:"):
                usar_plano(cenarios[abrir]["rotas"], f"Comparação: {abrir}")
                st.rerun()
            if st.button("Limpar comparação", icon=":material/delete:", type="tertiary"):
                cenarios.clear()
                st.rerun()
        st.caption("A comparação some ao fechar o programa. Para guardar de vez, use **Salvar rota** abaixo.")

    st.markdown("**Salvar rota:** guarda esta rota para usar em outros dias (ex.: *Rota padrão segunda*).")
    with st.container(horizontal=True, vertical_alignment="bottom"):
        nome_modelo = st.text_input("Nome da rota", placeholder="Ex.: Rota padrão segunda")
        if st.button("Salvar rota", type="primary", icon=":material/save:", disabled=not nome_modelo):
            db.salvar_modelo(con, nome_modelo, rotas)
            st.toast(f"Rota salva: {nome_modelo}", icon=":material/check:")
            st.rerun()
    if modelos:
        with st.container(horizontal=True, vertical_alignment="bottom"):
            apagar = st.selectbox("Apagar uma rota salva", modelos, index=None, placeholder="Escolha")
            if st.button("Apagar", icon=":material/delete_forever:", disabled=apagar is None):
                db.apagar_modelo(con, apagar)
                st.toast(f"Rota apagada: {apagar}", icon=":material/check:")
                st.rerun()
