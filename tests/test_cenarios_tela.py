"""Cenários da operação rodando a tela "Planejar entregas" de verdade (sem navegador),
sobre uma CÓPIA do banco com as unidades cadastradas. O banco real não é alterado.

Rodar: .venv\\Scripts\\python.exe tests\\test_cenarios_tela.py
"""

import shutil
import sys
import tempfile
from datetime import time
from pathlib import Path
from urllib.parse import unquote

import pandas as pd

RAIZ = Path(__file__).parents[1]
sys.path.insert(0, str(RAIZ))
import db  # noqa: E402
from streamlit.testing.v1 import AppTest  # noqa: E402

LIMITES = {"HR 1": 8, "HR 2": 8, "EFFA": 7, "Fiorino 1": 6, "Fiorino 2": 6}  # 35 vagas
PAMPULHA = "UAI Pampulha"


def preparar(pasta: Path) -> None:
    """Copia o banco real e configura capacidades e horários de teste."""
    copia = Path(pasta) / "dados.db"
    shutil.copy(RAIZ / "dados.db", copia)
    db.ARQUIVO = copia
    con = db.conectar(copia)
    v = db.ler_veiculos(con)
    v["max_unidades"] = v["nome"].map(LIMITES)
    v["status"] = "disponível"
    db.salvar_veiculos(con, v)
    pampulha = int(db.ler_unidades(con).set_index("nome").loc[PAMPULHA, "id"])
    db.salvar_horarios(con, pampulha, pd.DataFrame([
        {"turno": "almoco", "dia": "todos", "inicio": time(11, 30), "fim": None},      # não antes de 11h30
        {"turno": "jantar", "dia": "todos", "inicio": time(17, 30), "fim": time(18, 30)},
    ]))
    for m in db.listar_modelos(con):
        db.apagar_modelo(con, m["nome"])
    for _, u in db.ler_unidades(con).iterrows():  # só a Pampulha com horário, para os cenários ficarem previsíveis
        if u["nome"] != PAMPULHA:
            db.salvar_horarios(con, int(u["id"]), pd.DataFrame(columns=["turno", "dia", "inicio", "fim"]))
    con.close()


def app() -> AppTest:
    at = AppTest.from_file(str(RAIZ / "app.py"), default_timeout=120)
    at.run()
    return at


def clicar(at: AppTest, rotulo: str) -> AppTest:
    botoes = [b for b in at.button if b.label == rotulo]
    assert botoes, f"botão '{rotulo}' não está na tela: {[b.label for b in at.button]}"
    botoes[0].click().run()
    assert not at.exception, [e.value for e in at.exception]
    return at


def chegadas(at: AppTest) -> dict[str, str]:
    """Unidade -> horário de chegada calculado pela tela (o quadro de arrastar não é lido pelo AppTest)."""
    return dict(at.session_state["chegadas"])


def ids_veiculos() -> dict[str, int]:
    return dict(zip(db.ler_veiculos(db.conectar()).nome, db.ler_veiculos(db.conectar()).id))


def cenario_horario_minimo_e_capacidade():
    at = clicar(app(), "Montar as rotas")
    plano = at.session_state["plano"]
    assert chegadas(at)[PAMPULHA] >= "11:30", chegadas(at)[PAMPULHA]
    nomes = {v: k for k, v in ids_veiculos().items()}
    for vid, uids in plano["rotas"].items():
        assert len(uids) <= LIMITES[nomes[vid]], (nomes[vid], len(uids))
    assert not [e for e in at.error], [e.value for e in at.error]
    print("ok 1. não antes de 11h30 + 3. capacidade por unidades respeitada")


def cenario_almoco_e_jantar():
    at = app()
    at.segmented_control(key="turno").set_value("jantar").run()
    clicar(at, "Montar as rotas")
    chegada = chegadas(at)[PAMPULHA]
    assert "17:30" <= chegada <= "18:30", chegada
    print("ok 2. horário de jantar diferente do almoço:", chegada)


def cenario_manutencao():
    con = db.conectar()
    v = db.ler_veiculos(con)
    v.loc[v.nome == "Fiorino 2", "status"] = "manutenção"
    db.salvar_veiculos(con, v)
    at = clicar(app(), "Montar as rotas")
    assert ids_veiculos()["Fiorino 2"] not in at.session_state["plano"]["rotas"]
    assert at.toggle(key=f"carro_{ids_veiculos()['Fiorino 2']}").disabled
    v.loc[v.nome == "Fiorino 2", "status"] = "disponível"
    db.salvar_veiculos(con, v)
    print("ok 4. carro em manutenção fica fora")


def cenario_frota_insuficiente():
    con = db.conectar()
    v = db.ler_veiculos(con)
    v["max_unidades"] = 1
    db.salvar_veiculos(con, v)
    at = clicar(app(), "Montar as rotas")
    erro = " ".join(e.value for e in at.error)
    total = len([u for u in db.ler_unidades(con).itertuples() if u.ativa])
    assert erro.count(f"frota insuficiente: {total} unidades para 5 vagas") == total - 5, erro
    v["max_unidades"] = v["nome"].map(LIMITES)
    db.salvar_veiculos(con, v)
    print("ok 5. frota insuficiente avisada com motivo")


def cenario_whatsapp():
    at = clicar(app(), "Montar as rotas")
    plano = at.session_state["plano"]
    botoes = at.get("link_button")
    assert len(botoes) == len([u for u in plano["rotas"].values() if u])
    nomes_unidades = dict(zip(db.ler_unidades(db.conectar()).id, db.ler_unidades(db.conectar()).nome))
    primeiro_carro, uids = next((v, u) for v, u in plano["rotas"].items() if u)
    texto = unquote(botoes[0].proto.url.removeprefix("https://wa.me/?text="))
    assert "ROTA DE ENTREGA — ALMOÇO" in texto and f"Total: {len(uids)} unidade" in texto
    for u, nome in nomes_unidades.items():
        assert (nome in texto) == (u in uids), f"{nome} {'faltou' if u in uids else 'é de outro carro'}"
    print("ok 6. mensagem do WhatsApp só com as entregas do próprio carro")


def cenario_modelo_e_alteracao_temporaria():
    at = clicar(app(), "Montar as rotas")
    rotas_padrao = at.session_state["plano"]["rotas"]
    con = db.conectar()
    db.salvar_modelo(con, "Almoço seg-sex", rotas_padrao, "almoco", ["seg", "ter", "qua", "qui", "sex"], "10:30")

    at = clicar(app(), "Usar Almoço seg-sex")  # sugerida para almoço de quarta
    assert at.session_state["plano"]["origem"] == "Rota padrão: Almoço seg-sex"
    assert at.session_state["plano"]["rotas"] == rotas_padrao
    print("ok 7. rota padrão sugerida e carregada")

    # um carro quebrou: tira do dia e recalcula mantendo o resto
    sai = next(v for v, u in rotas_padrao.items() if u)
    for vid in ids_veiculos().values():  # todos os outros carros saem; só o quebrado fica
        at.toggle(key=f"carro_{vid}").set_value(vid != sai)
    at.run()
    assert any("Recalcular mantendo" in w.value for w in at.warning)
    clicar(at, "Recalcular mantendo a rota atual")
    novas = at.session_state["plano"]["rotas"]
    assert sai not in novas or not novas[sai]
    assert sorted(u for us in novas.values() for u in us) == sorted(u for us in rotas_padrao.values() for u in us)
    for v, us in rotas_padrao.items():
        if v != sai:
            assert set(us) <= set(novas.get(v, [])), "unidades dos outros carros devem continuar no mesmo carro"
    print("ok 9. recalculo depois de tirar um carro (redistribuiu só o necessário)")

    assert db.ler_modelo(db.conectar(), "Almoço seg-sex")["rotas"] == rotas_padrao
    print("ok 8. mudança do dia não alterou a rota padrão salva")


def cenario_impossivel():
    con = db.conectar()
    uid = int(db.ler_unidades(con).set_index("nome").loc["UAI Luizote", "id"])
    db.salvar_horarios(con, uid, pd.DataFrame([{"turno": "almoco", "dia": "todos", "inicio": None, "fim": time(10, 0)}]))
    at = clicar(app(), "Montar as rotas")
    erro = " ".join(e.value for e in at.error)
    assert "UAI Luizote" in erro and "horário impossível" in erro and "só recebe até 10:00" in erro, erro
    assert "UAI Luizote" not in chegadas(at)
    db.salvar_horarios(con, uid, pd.DataFrame(columns=["turno", "dia", "inicio", "fim"]))
    print("ok 10. regra impossível: avisa o motivo e não gera rota inválida")


if __name__ == "__main__":
    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as pasta:
        preparar(Path(pasta))
        cenario_horario_minimo_e_capacidade()
        cenario_almoco_e_jantar()
        cenario_manutencao()
        cenario_frota_insuficiente()
        cenario_whatsapp()
        cenario_modelo_e_alteracao_temporaria()
        cenario_impossivel()
