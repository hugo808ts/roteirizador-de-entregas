from datetime import date, time

import folium
import pandas as pd
import streamlit as st
from streamlit_folium import st_folium

import db
import distancias
from componentes import novo_mapa
from mensagem import Entrega, link_whatsapp, mensagem
from otimizador import Parada, Veiculo, avaliar, otimizar

CORES = ["#2563EB", "#059669", "#DC2626", "#D97706", "#7C3AED", "#0891B2", "#DB2777", "#65A30D"]
PRIORIDADES = {"Terminar mais cedo": "cedo", "Rodar menos km": "km"}
NOME_DIA = dict(zip(db.DIAS, ["Segunda", "Terça", "Quarta", "Quinta", "Sexta", "Sábado", "Domingo"]))
SAIDA_PADRAO = {"almoco": time(10, 30), "jantar": time(16, 30)}
SEM_VEICULO = "— sem carro"


def hhmm(minutos: int) -> str:
    return f"{minutos // 60:02d}:{minutos % 60:02d}"


def em_minutos(hora) -> int | None:
    if isinstance(hora, str) and hora:
        hora = time.fromisoformat(hora)
    return hora.hour * 60 + hora.minute if isinstance(hora, time) else None


def numero(valor, padrao=None):
    return padrao if pd.isna(valor) else int(valor)


def usar_plano(rotas: dict[int, list[int]], origem: str, modelo: dict | None = None, motivos=None) -> None:
    """Troca o plano mostrado. rotas = {id do carro: [ids das unidades na ordem]}.

    É uma cópia: mudar o plano do dia nunca altera a rota padrão salva.
    """
    st.session_state.plano = {"rotas": {v: list(u) for v, u in rotas.items()}, "origem": origem,
                              "modelo": modelo, "motivos": motivos or {}}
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
no_mapa = [i for i in ids[1:] if unidades.loc[i, "ativa"]]


def carregar_modelo(nome: str) -> None:
    """Callback: roda antes de desenhar a tela, por isso pode marcar carros, unidades e horário.

    Abre a própria conexão: o callback roda em outra thread e o SQLite não aceita reusar a da tela.
    """
    m = db.ler_modelo(db.conectar(), nome)
    turno = st.session_state.get("turno", "almoco")
    if m["saida"]:
        st.session_state[f"saida_{turno}"] = time.fromisoformat(m["saida"])
    nas_rotas = {u for us in m["rotas"].values() for u in us}
    marcar_unidades([u for u in no_mapa if u in nas_rotas], no_mapa)
    st.session_state.unidades_de = (st.session_state.get("data"), turno)
    for vid in veiculos.index:
        st.session_state[f"carro_{vid}"] = bool(m["rotas"].get(vid)) and veiculos.loc[vid, "status"] == "disponível"
    usar_plano(m["rotas"], f"Rota padrão: {nome}", modelo=m)


# ---------- passo 1: quando ----------
st.subheader("1. Quando?", icon=":material/calendar_today:")
with st.container(horizontal=True, vertical_alignment="bottom"):
    data = st.date_input("Data", date.today(), format="DD/MM/YYYY", key="data", persist_state="session", width=170)
    turno = st.segmented_control("Entrega", list(db.TURNOS), format_func=db.TURNOS.get, default="almoco",
                                 required=True, key="turno", persist_state="session")
    saida = st.time_input("Os carros saem às", SAIDA_PADRAO[turno], step=300, key=f"saida_{turno}",
                          persist_state="session", width=160)
dia = db.DIAS[data.weekday()]
st.caption(f"{NOME_DIA[dia]}, {data:%d/%m/%Y} · {db.TURNOS[turno]}")

modelos = db.listar_modelos(con)
sugeridos = [m["nome"] for m in modelos if m["turno"] == turno and dia in m["dias"]]
with st.container(border=True):
    if sugeridos:
        st.markdown(f":material/star: Rota padrão para **{db.TURNOS[turno].lower()} de {NOME_DIA[dia].lower()}**: "
                    f"**{sugeridos[0]}**")
    with st.container(horizontal=True, vertical_alignment="bottom"):
        if sugeridos:
            st.button(f"Usar {sugeridos[0]}", type="primary", icon=":material/folder_open:",
                      on_click=carregar_modelo, args=(sugeridos[0],))
        if modelos:
            outro = st.selectbox("Outra rota salva", [m["nome"] for m in modelos], index=None,
                                 placeholder="Escolha uma rota salva")
            st.button("Carregar", icon=":material/folder_open:", disabled=outro is None,
                      on_click=carregar_modelo, args=(outro,))
        else:
            st.caption("Nenhuma rota padrão salva ainda. Monte as rotas abaixo e salve na aba **Salvar rota padrão**.")

# ---------- passo 2: carros ----------
st.subheader("2. Quais carros saem?", icon=":material/local_shipping:")
frota_ids = []
with st.grid("auto", min_column_width=200, gap="small"):
    for vid, v in veiculos.iterrows():
        disponivel = v["status"] == "disponível"
        with st.container(border=True):
            if st.toggle(f"**{v['nome']}**", value=disponivel, key=f"carro_{vid}", persist_state="session",
                         disabled=not disponivel) and disponivel:
                frota_ids.append(vid)
            limites = [f"até {int(v['max_unidades'])} unidades" if pd.notna(v["max_unidades"]) else "sem limite de unidades"]
            if pd.notna(v["capacidade"]):
                limites.append(f"{int(v['capacidade'])} marmitas")
            st.caption(" · ".join(limites) if disponivel else f":orange-badge[{v['status']}]")

# ---------- passo 3: unidades ----------
st.subheader("3. Quais unidades recebem?", icon=":material/location_on:")
do_turno = [i for i in no_mapa if turno in unidades.loc[i, "turnos"]]
do_dia = [i for i in do_turno if not unidades.loc[i, "dias"] or dia in unidades.loc[i, "dias"]]
if st.session_state.get("unidades_de") != (data, turno) or any(f"unidade_{u}" not in st.session_state for u in no_mapa):
    marcar_unidades(do_dia, no_mapa)  # outro dia/turno (ou primeira vez): marca as que recebem nele
    st.session_state.unidades_de = (data, turno)

with st.container(horizontal=True, vertical_alignment="center"):
    st.button("Marcar todas", icon=":material/done_all:", on_click=marcar_unidades, args=(do_turno, no_mapa))
    st.button("Desmarcar todas", icon=":material/remove_done:", on_click=marcar_unidades, args=([], no_mapa))
    st.button(f"Só as de {NOME_DIA[dia].lower()}", icon=":material/event:", on_click=marcar_unidades,
              args=(do_dia, no_mapa))
with st.grid("auto", min_column_width=240, gap="small", border=True):
    for u in do_turno:
        st.checkbox(unidades.loc[u, "nome"], key=f"unidade_{u}", persist_state="session")
escolhidas = [u for u in no_mapa if st.session_state.get(f"unidade_{u}")]
fora_turno = [u for u in no_mapa if u not in do_turno]
st.caption(f"**{len(escolhidas)}** unidades marcadas."
           + (f" Não recebem {db.TURNOS[turno].lower()}: {', '.join(unidades.loc[u, 'nome'] for u in fora_turno)}."
              if fora_turno else ""))

with st.expander("Opções avançadas", icon=":material/tune:"):
    prioridade = st.segmented_control("O que é mais importante?", list(PRIORIDADES), default="Terminar mais cedo",
                                      required=True, key="prioridade", persist_state="session")
    with st.container(horizontal=True):
        fator = st.number_input("Fator de trânsito", 1.0, 2.0, 1.0, 0.1, format="%.1f", key="fator",
                                persist_state="session", help="1,2 deixa todos os tempos 20% maiores, para considerar trânsito.")
        descarga = st.number_input("Minutos de descarga (padrão)", 0, 60, 10, key="descarga", persist_state="session",
                                   help="Usado nas unidades que não têm tempo de descarga cadastrado.")

janelas = db.janelas_do_dia(con, turno, dia)


def parada(uid: int, veiculo_fixo: int | None = None) -> Parada:
    u = unidades.loc[uid]
    ini, fim = (em_minutos(h) for h in janelas.get(uid, (None, None)))
    return Parada(
        u["nome"],
        marmitas=numero(u["marmitas"], 0),
        descarga_min=numero(u["atendimento_min"], descarga),
        janela=(ini or 0, fim or 24 * 60 - 1) if ini is not None or fim is not None else None,
        veiculo_fixo=veiculo_fixo,
    )


def veiculo(vid: int) -> Veiculo:
    v = veiculos.loc[vid]
    return Veiculo(v["nome"], numero(v["capacidade"]), numero(v["max_unidades"]))


def submatriz(uids: list[int]):
    sub = [0] + [na_matriz[u] for u in uids]
    return ([[matriz["segundos"][a][b] for b in sub] for a in sub],
            [[matriz["metros"][a][b] for b in sub] for a in sub])


def montar(fixar: dict[int, int] | None = None) -> None:
    """Otimiza com os carros e unidades marcados. `fixar` = {unidade: carro} que não pode trocar de carro."""
    fixar = fixar or {}
    seg, met = submatriz(escolhidas)
    paradas_ = [parada(u, frota_ids.index(fixar[u]) if fixar.get(u) in frota_ids else None) for u in escolhidas]
    with st.spinner("Montando as melhores rotas... (leva uns 5 segundos)"):
        res = otimizar(seg, met, [veiculo(v) for v in frota_ids], paradas_,
                       saida_min=em_minutos(saida), fator_tempo=fator, prioridade=PRIORIDADES[prioridade])
    anterior = st.session_state.get("plano") or {}
    usar_plano({frota_ids[r.veiculo]: [escolhidas[v.parada] for v in r.visitas] for r in res.rotas},
               "Recalculada mantendo a rota" if fixar else "Montada pelo sistema",
               modelo=anterior.get("modelo"), motivos={escolhidas[i]: m for i, m in res.motivos.items()})


# ---------- botões principais ----------
faltando = [t for t, ok in [("marque pelo menos 1 carro", frota_ids), ("marque pelo menos 1 unidade", escolhidas)] if not ok]
plano = st.session_state.get("plano")
with st.container(horizontal=True):
    if st.button("Montar as rotas", type="primary", icon=":material/route:", width="stretch", disabled=bool(faltando),
                 help="Distribui todas as unidades marcadas entre os carros marcados, do zero."):
        montar()
    if plano and st.button("Recalcular mantendo a rota atual", icon=":material/sync:", width="stretch",
                           disabled=bool(faltando),
                           help="Cada unidade continua no mesmo carro (só a ordem pode mudar). Unidades de carro "
                                "que saiu ou sem carro são encaixadas nos outros."):
        montar(fixar={u: v for v, us in plano["rotas"].items() if v in frota_ids for u in us})
if faltando:
    st.caption("Para montar as rotas, " + " e ".join(faltando) + ".")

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
        avisos.append(f"{veiculos.loc[vid, 'nome']}: unidades apagadas ou sem posição foram tiradas da rota.")
    for u in validas:
        if not unidades.loc[u, "ativa"]:
            avisos.append(f"{unidades.loc[u, 'nome']} está desativada no cadastro, mas está na rota.")
        elif turno not in unidades.loc[u, "turnos"]:
            avisos.append(f"{unidades.loc[u, 'nome']} não recebe {db.TURNOS[turno].lower()}, mas está na rota.")
        elif unidades.loc[u, "dias"] and dia not in unidades.loc[u, "dias"]:
            avisos.append(f"{unidades.loc[u, 'nome']} não recebe às {NOME_DIA[dia].lower()}s, mas está na rota.")
    if validas and vid not in frota_ids:
        status = veiculos.loc[vid, "status"]
        motivo = "não vai sair hoje" if status == "disponível" else f"está em {status}"
        avisos.append(f"O {veiculos.loc[vid, 'nome']} {motivo}, mas tem {len(validas)} entrega{'s' if len(validas) > 1 else ''} "
                      "nesta rota. Clique em **Recalcular mantendo a rota atual** para passar para os outros carros.")
    rotas[vid] = validas
frota_plano = list(rotas)
uids_plano = [u for vid in frota_plano for u in rotas[vid]]
sobrando = [u for u in escolhidas if u not in uids_plano]  # marcadas hoje, mas sem carro
uids_todos = uids_plano + sobrando
paradas = [parada(u) for u in uids_todos]
frota = [veiculo(v) for v in frota_plano]
seg, met = submatriz(uids_todos)
res, avisos_rota = avaliar(seg, met, frota, paradas,
                           [[uids_todos.index(u) for u in rotas[v]] for v in frota_plano],
                           saida_min=em_minutos(saida), fator_tempo=fator)
usadas = [r for r in res.rotas if r.visitas]

st.header(f"Rotas do {db.TURNOS[turno].lower()} — {NOME_DIA[dia].lower()}, {data:%d/%m}", icon=":material/assignment:")
st.caption(plano["origem"] + (" · as mudanças de hoje não alteram a rota padrão salva" if plano.get("modelo") else ""))
if plano.get("modelo") and plano["modelo"].get("obs"):
    st.markdown(f":material/sticky_note_2: {plano['modelo']['obs']}")
with st.grid(4):
    st.metric("Carros na rua", f"{len(usadas)}", border=True)
    st.metric("Entregas", f"{len(paradas) - len(res.fora)} de {len(paradas)}", border=True)
    st.metric("Km no total", f"{sum(r.metros for r in usadas) / 1000:.0f} km", border=True)
    st.metric("Último carro volta", hhmm(max(r.volta_min for r in usadas)) if usadas else "—", border=True)

if res.fora:
    st.error("\n".join(f"- **{paradas[i].nome}**: {plano['motivos'].get(uids_todos[i], 'não está em nenhum carro')}"
                       for i in res.fora), title=f"{len(res.fora)} unidade(s) sem carro")
if avisos_rota:
    st.error("\n".join(f"- {a}" for a in avisos_rota), title="Regras quebradas nesta rota")
if avisos:
    st.warning("\n".join(f"- {a}" for a in avisos), title="Confira")


def uso(r) -> str:
    """Ex.: '4/5 unidades · 120/300 marmitas', com cor vermelha quando passa do limite."""
    v = frota[r.veiculo]
    partes = []
    n = len(r.visitas)
    if v.max_paradas is not None:
        cor = "red" if n > v.max_paradas else "green"
        partes.append(f":{cor}-badge[{n}/{v.max_paradas} unidades]")
    else:
        partes.append(f":gray-badge[{n} unidade{'s' if n != 1 else ''}]")
    carga = r.visitas[-1].carga if r.visitas else 0
    if v.capacidade is not None:
        partes.append(f":{'red' if carga > v.capacidade else 'green'}-badge[{carga}/{v.capacidade} marmitas]")
    return " ".join(partes)


aba_lista, aba_mapa, aba_ajuste, aba_salvar = st.tabs([
    ":material/send: Rotas e WhatsApp", ":material/map: Mapa",
    ":material/edit: Ajustar", ":material/save: Salvar rota padrão",
])

# ---------- rota de cada carro + WhatsApp ----------
with aba_lista:
    with st.grid("auto", min_column_width=440, gap="medium"):
        for r in usadas:
            v = frota[r.veiculo]
            entregas = [
                Entrega(paradas[x.parada].nome, unidades.loc[uids_todos[x.parada], "endereco"],
                        *pontos[na_matriz[uids_todos[x.parada]]], x.chegada_min, paradas[x.parada].janela,
                        x.espera_min, unidades.loc[uids_todos[x.parada], "obs"] or None)
                for x in r.visitas
            ]
            texto = mensagem(db.TURNOS[turno], data, v.nome, r.saida_min, entregas, pontos[0],
                             (plano.get("modelo") or {}).get("obs"))
            with st.container(border=True):
                st.markdown(f"#### :material/local_shipping: {v.nome}")
                st.markdown(uso(r))
                st.markdown(f"Sai **{hhmm(r.saida_min)}** · volta **{hhmm(r.volta_min)}** · {r.metros / 1000:.0f} km")
                st.dataframe(
                    pd.DataFrame({
                        "Ordem": range(1, len(r.visitas) + 1),
                        "Unidade": [e.nome for e in entregas],
                        "Chega": [hhmm(e.chegada_min) for e in entregas],
                        "Recebe": [f"{hhmm(e.janela[0])}–{hhmm(e.janela[1])}" if e.janela else "livre" for e in entregas],
                        "Espera": [f"{e.espera_min} min" if e.espera_min else "" for e in entregas],
                    }),
                    hide_index=True,
                    alt=f"Ordem de entrega do {v.nome}",
                )
                with st.container(horizontal=True):
                    st.link_button("Compartilhar rota", link_whatsapp(texto), type="primary", icon=":material/send:",
                                   help="Abre o WhatsApp com a mensagem pronta. Escolha o motorista e envie.")
                    with st.popover("Copiar mensagem", icon=":material/content_copy:"):
                        st.caption("Clique no ícone de copiar, no canto do quadro.")
                        st.code(texto, language=None, wrap_lines=True)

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
    # capacidade usada enquanto monta (antes de aplicar)
    contagem = ajuste["Carro"].value_counts() if len(ajuste) else pd.Series(dtype=int)
    selos = []
    for vid, nome in nome_veiculo.items():
        n = int(contagem.get(nome, 0))
        if not n and vid not in frota_ids:
            continue
        limite = veiculos.loc[vid, "max_unidades"]
        if pd.notna(limite):
            selos.append(f":{'red' if n > limite else 'green'}-badge[{nome} — {n}/{int(limite)} unidades]")
        else:
            selos.append(f":gray-badge[{nome} — {n} unidades]")
    st.markdown(" ".join(selos))
    if st.button("Aplicar mudanças", type="primary", icon=":material/check:"):
        por_nome = {n: vid for vid, n in nome_veiculo.items()}
        novas: dict[int, list[int]] = {}
        for linha in ajuste.sort_values("Ordem", na_position="last", kind="stable").itertuples():
            if linha.Carro != SEM_VEICULO:
                novas.setdefault(por_nome[linha.Carro], []).append(int(linha.uid))
        usar_plano(novas, "Ajustada à mão", modelo=plano.get("modelo"))
        st.rerun()

# ---------- salvar e gerenciar rotas padrão ----------
with aba_salvar:
    modelo_atual = plano.get("modelo")
    if modelo_atual:
        st.markdown(f"Esta rota veio da rota padrão **{modelo_atual['nome']}**. O que você mudou hoje "
                    "**só vale para hoje**. Para gravar as mudanças na rota padrão, clique abaixo.")
        if st.button(f"Atualizar a rota padrão {modelo_atual['nome']}", icon=":material/published_with_changes:"):
            db.salvar_modelo(con, modelo_atual["nome"], rotas, turno, modelo_atual["dias"],
                             saida.strftime("%H:%M"), modelo_atual["obs"])
            plano["modelo"] = db.ler_modelo(con, modelo_atual["nome"])
            st.toast(f"Rota padrão {modelo_atual['nome']} atualizada.", icon=":material/check:")

    with st.form("novo_modelo", border=True):
        st.markdown("**Salvar como nova rota padrão**")
        nome_modelo = st.text_input("Nome", placeholder=f"Ex.: {db.TURNOS[turno]} — segunda a sexta")
        dias_modelo = st.pills("Usar nos dias", db.DIAS, selection_mode="multi", default=[dia], format_func=NOME_DIA.get)
        obs_modelo = st.text_input("Observação para os motoristas (opcional)")
        st.caption(f"Também guarda: {db.TURNOS[turno].lower()}, saída {saida:%H:%M}, carros e ordem das entregas.")
        if st.form_submit_button("Salvar rota padrão", type="primary", icon=":material/save:"):
            if not nome_modelo:
                st.error("Dê um nome para a rota padrão.")
            else:
                db.salvar_modelo(con, nome_modelo, rotas, turno, dias_modelo, saida.strftime("%H:%M"), obs_modelo)
                st.toast(f"Rota padrão salva: {nome_modelo}", icon=":material/check:")
                st.rerun()

    if modelos:
        st.markdown("**Rotas padrão salvas**")
        st.dataframe(
            pd.DataFrame([{"Nome": m["nome"], "Entrega": db.TURNOS.get(m["turno"], "—"),
                           "Dias": ", ".join(NOME_DIA[d][:3] for d in m["dias"]) or "—", "Saída": m["saida"] or "—"}
                          for m in modelos]),
            hide_index=True, alt="Rotas padrão salvas",
        )
        with st.container(horizontal=True, vertical_alignment="bottom"):
            alvo = st.selectbox("Rota padrão", [m["nome"] for m in modelos], key="alvo_modelo")
            novo_nome = st.text_input("Novo nome", key="novo_nome_modelo")
            if st.button("Renomear", icon=":material/edit:", disabled=not novo_nome):
                db.renomear_modelo(con, alvo, novo_nome)
                st.rerun()
            if st.button("Duplicar", icon=":material/content_copy:", disabled=not novo_nome):
                db.duplicar_modelo(con, alvo, novo_nome)
                st.rerun()
            if st.button("Excluir", icon=":material/delete_forever:"):
                db.apagar_modelo(con, alvo)
                st.toast(f"Rota padrão excluída: {alvo}", icon=":material/check:")
                st.rerun()
        st.caption("Para **editar** uma rota padrão: carregue-a lá em cima, ajuste e clique em **Atualizar a rota padrão**.")
