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
PRIORIDADES = {"Terminar mais cedo": "cedo", "Menos km": "km"}
SEM_VEICULO = "— sem veículo"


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


con = db.conectar()
cadastro = distancias.pontos_do_cadastro(con)
if not cadastro:
    st.warning("Marque a posição da empresa primeiro, na página **Empresa**.")
    st.stop()
ids, nomes, pontos = cadastro
matriz = distancias.matriz_guardada(con, pontos)
if matriz is None:
    st.info("As distâncias ainda não foram calculadas para as posições atuais.")
    if st.button("Calcular distâncias", type="primary", icon=":material/route:"):
        try:
            with st.spinner("Consultando o OSRM..."):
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


# ---------- opções do dia ----------
with st.container(border=True):
    with st.container(horizontal=True, vertical_alignment="bottom"):
        dia = st.segmented_control("Dia", db.DIAS, default=db.DIAS[date.today().weekday()], key="dia")
        saida = st.time_input("Saída da empresa", time(7, 0), step=300)
        prioridade = st.segmented_control("Prioridade", list(PRIORIDADES), default="Terminar mais cedo")
        fator = st.number_input("Fator de trânsito", 1.0, 2.0, 1.0, 0.1, format="%.1f",
                                help="1,2 deixa todos os tempos 20% maiores que o mapa sem trânsito.")
        descarga = st.number_input("Descarga padrão (min)", 0, 60, 10,
                                   help="Usada nas unidades sem tempo de descarga cadastrado.")

    disponiveis = veiculos[veiculos["status"] == "disponível"]
    frota_ids = st.pills("Veículos", list(disponiveis.index), selection_mode="multi",
                         default=list(disponiveis.index), format_func=lambda i: veiculos.loc[i, "nome"])
    parados = veiculos[veiculos["status"] != "disponível"]
    if len(parados):
        st.caption("Fora hoje: " + ", ".join(f"{r.nome} ({r.status})" for r in parados.itertuples()))

    no_mapa = [i for i in ids[1:] if unidades.loc[i, "ativa"]]
    sem_dias = [i for i in no_mapa if not unidades.loc[i, "dias"]]
    do_dia = [i for i in no_mapa if dia in unidades.loc[i, "dias"] or i in sem_dias]
    escolhidas = st.multiselect("Unidades do dia", no_mapa, default=do_dia,
                                format_func=lambda i: unidades.loc[i, "nome"])
    if sem_dias:
        st.caption(f"{len(sem_dias)} unidades sem dias cadastrados entram em todos os dias.")

    with st.container(horizontal=True, vertical_alignment="bottom"):
        if st.button("Otimizar", type="primary", icon=":material/route:",
                     disabled=not (dia and prioridade and frota_ids and escolhidas)):
            seg, met = submatriz(escolhidas)
            with st.spinner("Calculando as rotas..."):
                res = otimizar(seg, met, [veiculo(v) for v in frota_ids], [parada(u, descarga) for u in escolhidas],
                               saida_min=em_minutos(saida), fator_tempo=fator, prioridade=PRIORIDADES[prioridade])
            usar_plano({frota_ids[r.veiculo]: [escolhidas[v.parada] for v in r.visitas] for r in res.rotas},
                       f"Otimizada ({prioridade.lower()})")
        modelos = db.listar_modelos(con)
        modelo = st.selectbox("Modelo salvo", modelos, index=None, placeholder="Nenhum modelo salvo" if not modelos else "Escolha")
        if st.button("Carregar modelo", icon=":material/folder_open:", disabled=modelo is None):
            usar_plano(db.ler_modelo(con, modelo), f"Modelo {modelo}")

plano = st.session_state.get("plano")
if not plano:
    st.info("Clique em **Otimizar** ou carregue um modelo salvo.")
    st.stop()

# ---------- monta e avalia o plano atual ----------
avisos = []
rotas = {}
for vid, uids in plano["rotas"].items():
    if vid not in veiculos.index:
        avisos.append(f"Um veículo do plano foi apagado do cadastro; {len(uids)} unidades ficaram sem veículo.")
        continue
    validas = [u for u in uids if u in na_matriz]
    if len(validas) < len(uids):
        avisos.append(f"{veiculos.loc[vid, 'nome']}: unidades sem posição ou apagadas foram tiradas da rota.")
    if validas and vid not in frota_ids:
        status = veiculos.loc[vid, "status"]
        motivo = "foi desmarcado hoje" if status == "disponível" else f"está em {status}"
        avisos.append(f"{veiculos.loc[vid, 'nome']} {motivo}, mas tem {len(validas)} parada{'s' if len(validas) > 1 else ''} no plano. "
                      "Passe para outro veículo no ajuste abaixo ou otimize de novo.")
    rotas[vid] = validas
frota_plano = list(rotas)
uids_plano = [u for vid in frota_plano for u in rotas[vid]]
sobrando = [u for u in escolhidas if u not in uids_plano]  # do dia, mas sem veículo
uids_todos = uids_plano + sobrando
paradas = [parada(u, descarga) for u in uids_todos]
frota = [veiculo(v) for v in frota_plano]
seg, met = submatriz(uids_todos)
res, avisos_rota = avaliar(seg, met, frota, paradas,
                           [[uids_todos.index(u) for u in rotas[v]] for v in frota_plano],
                           saida_min=em_minutos(saida), fator_tempo=fator)
avisos += avisos_rota
usadas = [r for r in res.rotas if r.visitas]

st.subheader(f"Plano: {plano['origem']}")
with st.container(horizontal=True):
    st.metric("Total rodado", f"{sum(r.metros for r in usadas) / 1000:.1f} km", border=True)
    st.metric("Veículos usados", f"{len(usadas)}", border=True)
    st.metric("Último volta às", hhmm(max(r.volta_min for r in usadas)) if usadas else "—", border=True)
    st.metric("Unidades atendidas", f"{len(paradas) - len(res.fora)} de {len(paradas)}", border=True)

if res.fora:
    st.error("Sem veículo: " + ", ".join(paradas[i].nome for i in res.fora)
             + ". Coloque num veículo no ajuste abaixo ou otimize de novo.", title="Unidades sem rota")
if avisos:
    st.warning("\n".join(f"- {a}" for a in avisos), title="Atenção")

# ---------- mapa ----------
mapa = novo_mapa()
folium.Marker(pontos[0], tooltip=nomes[0], icon=folium.Icon(color="red", icon="home")).add_to(mapa)
for r in usadas:
    cor = CORES[veiculos.index.get_loc(frota_plano[r.veiculo]) % len(CORES)]
    n_par = len(r.visitas)
    camada = folium.FeatureGroup(name=f"{frota[r.veiculo].nome} ({n_par} parada{'s' if n_par > 1 else ''})")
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
                     f'width:26px;height:26px;display:flex;align-items:center;justify-content:center;'
                     f'font:700 13px sans-serif;box-shadow:0 1px 3px #0006">{n}</div>',
                icon_size=(26, 26), icon_anchor=(13, 13),
            ),
        ).add_to(camada)
    camada.add_to(mapa)
for i in res.fora:
    folium.Marker(pontos[na_matriz[uids_todos[i]]], tooltip=f"{paradas[i].nome} — sem veículo",
                  icon=folium.Icon(color="gray", icon="question-sign")).add_to(mapa)
folium.LayerControl(collapsed=False).add_to(mapa)
st_folium(mapa, key="mapa_plano", height=560, use_container_width=True, returned_objects=[])

# ---------- rota de cada veículo ----------
for r in usadas:
    v = frota[r.veiculo]
    carga = r.visitas[-1].carga
    with st.container(border=True):
        st.markdown(
            f"**:material/local_shipping: {v.nome}** — {r.metros / 1000:.1f} km · "
            f"sai {hhmm(r.saida_min)} · volta {hhmm(r.volta_min)} ({r.volta_min - r.saida_min} min) · "
            f"marmitas {carga}{f' de {v.capacidade}' if v.capacidade else ''}"
        )
        st.dataframe(
            pd.DataFrame({
                "Ordem": range(1, len(r.visitas) + 1),
                "Unidade": [paradas[x.parada].nome for x in r.visitas],
                "Chega": [hhmm(x.chegada_min) for x in r.visitas],
                "Recebe": [f"{hhmm(p.janela[0])}–{hhmm(p.janela[1])}" if p.janela else "—"
                           for p in (paradas[x.parada] for x in r.visitas)],
                "Marmitas": [paradas[x.parada].marmitas for x in r.visitas],
            }),
            hide_index=True,
            alt=f"Ordem de entrega do {v.nome}",
        )

# ---------- ajuste manual ----------
st.subheader("Ajustar à mão")
st.caption("Troque o veículo ou a ordem e clique em **Aplicar**. Os totais e o mapa são recalculados.")
nome_veiculo = {vid: veiculos.loc[vid, "nome"] for vid in veiculos.index}
linhas_ajuste = [{"uid": u, "Unidade": unidades.loc[u, "nome"], "Veículo": nome_veiculo[vid], "Ordem": n}
                 for vid in frota_plano for n, u in enumerate(rotas[vid], start=1)]
linhas_ajuste += [{"uid": u, "Unidade": unidades.loc[u, "nome"], "Veículo": SEM_VEICULO, "Ordem": None} for u in sobrando]
ajuste = st.data_editor(
    pd.DataFrame(linhas_ajuste),
    key=f"ajuste_{st.session_state.get('versao_plano', 0)}",
    hide_index=True,
    disabled=["Unidade"],
    alt="Veículo e ordem de cada unidade no plano",
    column_config={
        "uid": None,
        "Veículo": st.column_config.SelectboxColumn(options=list(nome_veiculo.values()) + [SEM_VEICULO], required=True),
        "Ordem": st.column_config.NumberColumn(min_value=1, step=1, help="Posição na rota do veículo"),
    },
)
if st.button("Aplicar ajuste", icon=":material/edit_road:"):
    por_nome = {n: vid for vid, n in nome_veiculo.items()}
    novas: dict[int, list[int]] = {}
    for linha in ajuste.sort_values("Ordem", na_position="last", kind="stable").itertuples():
        if linha.Veículo != SEM_VEICULO:
            novas.setdefault(por_nome[linha.Veículo], []).append(int(linha.uid))
    usar_plano(novas, "Ajustada à mão")
    st.rerun()

# ---------- comparar e salvar ----------
st.subheader("Comparar e salvar")
cenarios = st.session_state.setdefault("cenarios", {})
with st.container(horizontal=True, vertical_alignment="bottom"):
    nome_cenario = st.text_input("Nome para comparar", placeholder="Ex.: 4 carros")
    if st.button("Guardar para comparar", icon=":material/compare_arrows:", disabled=not nome_cenario):
        cenarios[nome_cenario] = {
            "rotas": rotas,
            "Plano": plano["origem"],
            "Km": round(sum(r.metros for r in usadas) / 1000, 1),
            "Veículos": len(usadas),
            "Último volta": hhmm(max(r.volta_min for r in usadas)) if usadas else "—",
            "Atendidas": f"{len(paradas) - len(res.fora)} de {len(paradas)}",
            "Avisos": len(avisos),
        }
        st.toast(f"Cenário {nome_cenario} guardado.", icon=":material/check:")
    nome_modelo = st.text_input("Nome do modelo", placeholder="Ex.: Segunda padrão")
    if st.button("Salvar como modelo", icon=":material/save:", disabled=not nome_modelo):
        db.salvar_modelo(con, nome_modelo, rotas)
        st.toast(f"Modelo {nome_modelo} salvo.", icon=":material/check:")
        st.rerun()

if cenarios:
    st.dataframe(
        pd.DataFrame([{"Cenário": n, **{k: v for k, v in c.items() if k != "rotas"}} for n, c in cenarios.items()]),
        hide_index=True,
        alt="Comparação dos cenários guardados",
    )
    with st.container(horizontal=True, vertical_alignment="bottom"):
        abrir = st.selectbox("Cenário", list(cenarios))
        if st.button("Abrir cenário", icon=":material/open_in_new:"):
            usar_plano(cenarios[abrir]["rotas"], f"Cenário {abrir}")
            st.rerun()
        if st.button("Limpar comparação", icon=":material/delete:"):
            cenarios.clear()
            st.rerun()
    st.caption("Os cenários somem ao fechar o app. Para guardar de vez, use **Salvar como modelo**.")

if modelos and modelo and st.button(f"Apagar o modelo {modelo}", icon=":material/delete_forever:", type="tertiary"):
    db.apagar_modelo(con, modelo)
    st.toast(f"Modelo {modelo} apagado.", icon=":material/check:")
    st.rerun()
