from datetime import date, time

import folium
import pandas as pd
import streamlit as st
from streamlit_folium import st_folium

import db
import distancias
from componentes import novo_mapa
from otimizador import Parada, Veiculo, otimizar

CORES = ["#2563EB", "#059669", "#DC2626", "#D97706", "#7C3AED", "#0891B2", "#DB2777", "#65A30D"]
PRIORIDADES = {"Terminar mais cedo": "cedo", "Menos km": "km"}


def hhmm(minutos: int) -> str:
    return f"{minutos // 60:02d}:{minutos % 60:02d}"


def em_minutos(hora) -> int | None:
    return hora.hour * 60 + hora.minute if isinstance(hora, time) else None


def numero(valor, padrao=None):
    return padrao if pd.isna(valor) else int(valor)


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

    clicou = st.button("Otimizar", type="primary", icon=":material/route:",
                       disabled=not (dia and prioridade and frota_ids and escolhidas))

assinatura = (dia, saida, prioridade, fator, descarga, tuple(frota_ids), tuple(escolhidas))

if clicou:
    sub = [0] + [ids.index(i) for i in escolhidas]  # posições na matriz; 0 = empresa
    paradas = []
    for i in escolhidas:
        u = unidades.loc[i]
        ini, fim = em_minutos(u["janela_inicio"]), em_minutos(u["janela_fim"])
        paradas.append(Parada(
            u["nome"],
            marmitas=numero(u["marmitas"], 0),
            descarga_min=numero(u["atendimento_min"], descarga),
            janela=(ini or 0, fim or 24 * 60 - 1) if ini is not None or fim is not None else None,
        ))
    frota = [Veiculo(veiculos.loc[v, "nome"], numero(veiculos.loc[v, "capacidade"])) for v in frota_ids]
    with st.spinner("Calculando as rotas..."):
        res = otimizar(
            [[matriz["segundos"][a][b] for b in sub] for a in sub],
            [[matriz["metros"][a][b] for b in sub] for a in sub],
            frota, paradas,
            saida_min=em_minutos(saida), fator_tempo=fator, prioridade=PRIORIDADES[prioridade],
        )
        linhas = []
        for r in res.rotas:
            caminho = [pontos[0]] + [pontos[sub[v.parada + 1]] for v in r.visitas] + [pontos[0]]
            try:
                linhas.append(distancias.rota(con, caminho)["linha"] if r.visitas else [])
            except (OSError, ValueError):
                linhas.append(caminho)  # sem internet: linha reta entre as paradas
    st.session_state.plano = {"res": res, "paradas": paradas, "frota": frota, "sub": sub,
                              "linhas": linhas, "assinatura": assinatura}

plano = st.session_state.get("plano")
if not plano:
    st.info("Escolha as opções e clique em **Otimizar**.")
    st.stop()
if plano["assinatura"] != assinatura:
    st.info("As opções mudaram. Clique em **Otimizar** para atualizar as rotas.")

res, paradas, frota, sub = plano["res"], plano["paradas"], plano["frota"], plano["sub"]
usadas = [r for r in res.rotas if r.visitas]

# ---------- resumo ----------
with st.container(horizontal=True):
    st.metric("Total rodado", f"{sum(r.metros for r in usadas) / 1000:.1f} km", border=True)
    st.metric("Veículos usados", f"{len(usadas)} de {len(frota)}", border=True)
    st.metric("Último volta às", hhmm(max(r.volta_min for r in usadas)) if usadas else "—", border=True)
    st.metric("Unidades atendidas", f"{len(paradas) - len(res.fora)} de {len(paradas)}", border=True)

if res.fora:
    st.error("Ficaram de fora (não cabem nos veículos ou não dá tempo no horário): "
             + ", ".join(paradas[i].nome for i in res.fora), title="Unidades sem rota")

# ---------- mapa ----------
mapa = novo_mapa()
folium.Marker(pontos[0], tooltip=nomes[0], icon=folium.Icon(color="red", icon="home")).add_to(mapa)
for r, linha in zip(res.rotas, plano["linhas"]):
    if not r.visitas:
        continue
    cor = CORES[r.veiculo % len(CORES)]
    camada = folium.FeatureGroup(name=f"{frota[r.veiculo].nome} ({len(r.visitas)} parada{'s' if len(r.visitas) > 1 else ''})")
    folium.PolyLine(linha, color=cor, weight=5, opacity=0.85).add_to(camada)
    for n, v in enumerate(r.visitas, start=1):
        folium.Marker(
            pontos[sub[v.parada + 1]],
            tooltip=f"{n}. {paradas[v.parada].nome} — {frota[r.veiculo].nome}, chega {hhmm(v.chegada_min)}",
            icon=folium.DivIcon(
                html=f'<div style="background:{cor};color:#fff;border:2px solid #fff;border-radius:50%;'
                     f'width:26px;height:26px;display:flex;align-items:center;justify-content:center;'
                     f'font:700 13px sans-serif;box-shadow:0 1px 3px #0006">{n}</div>',
                icon_size=(26, 26), icon_anchor=(13, 13),
            ),
        ).add_to(camada)
    camada.add_to(mapa)
folium.LayerControl(collapsed=False).add_to(mapa)
st_folium(mapa, key="mapa_plano", height=560, use_container_width=True, returned_objects=[])

# ---------- rota de cada veículo ----------
for r in usadas:
    veiculo = frota[r.veiculo]
    carga = r.visitas[-1].carga
    cap = f"{carga} de {veiculo.capacidade}" if veiculo.capacidade else f"{carga}"
    with st.container(border=True):
        st.markdown(
            f"**:material/local_shipping: {veiculo.nome}** — {r.metros / 1000:.1f} km · "
            f"sai {hhmm(r.saida_min)} · volta {hhmm(r.volta_min)} ({r.volta_min - r.saida_min} min) · "
            f"marmitas {cap}"
        )
        st.dataframe(
            pd.DataFrame({
                "Ordem": range(1, len(r.visitas) + 1),
                "Unidade": [paradas[v.parada].nome for v in r.visitas],
                "Chega": [hhmm(v.chegada_min) for v in r.visitas],
                "Recebe": [f"{hhmm(p.janela[0])}–{hhmm(p.janela[1])}" if p.janela else "—"
                           for p in (paradas[v.parada] for v in r.visitas)],
                "Marmitas": [paradas[v.parada].marmitas for v in r.visitas],
            }),
            hide_index=True,
            alt=f"Ordem de entrega do {veiculo.nome}",
        )
