"""Horários por turno/dia, migração do banco antigo e rotas padrão.
Rodar: .venv\\Scripts\\python.exe tests\\test_horarios_modelos.py
"""

import sqlite3
import sys
import tempfile
from datetime import time
from pathlib import Path

import pandas as pd

sys.path.insert(0, str(Path(__file__).parents[1]))
import db  # noqa: E402


def test_almoco_e_jantar_diferentes_e_dia_especifico_vence():
    with tempfile.TemporaryDirectory() as pasta:
        con = db.conectar(Path(pasta) / "t.db")
        db.salvar_horarios(con, 7, pd.DataFrame([
            {"turno": "almoco", "dia": "todos", "inicio": time(11, 30), "fim": None},
            {"turno": "jantar", "dia": "todos", "inicio": time(17, 0), "fim": time(18, 30)},
            {"turno": "almoco", "dia": "sab", "inicio": time(12, 0), "fim": time(13, 0)},
        ]))
        assert db.janelas_do_dia(con, "almoco", "qua") == {7: ("11:30", None)}
        assert db.janelas_do_dia(con, "jantar", "qua") == {7: ("17:00", "18:30")}
        assert db.janelas_do_dia(con, "almoco", "sab") == {7: ("12:00", "13:00")}
        assert db.janelas_do_dia(con, "jantar", "sab") == {7: ("17:00", "18:30")}
        assert db.janelas_do_dia(con, "almoco", "dom") == {7: ("11:30", None)}
        con.close()


def test_migracao_do_banco_antigo_preserva_dados():
    with tempfile.TemporaryDirectory() as pasta:
        arquivo = Path(pasta) / "antigo.db"
        velho = sqlite3.connect(arquivo)
        velho.executescript("""
            CREATE TABLE veiculos (id INTEGER PRIMARY KEY, nome TEXT NOT NULL, modelo TEXT, tipo TEXT,
                                   capacidade INTEGER, status TEXT NOT NULL DEFAULT 'disponível');
            CREATE TABLE unidades (id INTEGER PRIMARY KEY, nome TEXT NOT NULL, endereco TEXT, lat REAL, lon REAL,
                                   dias TEXT, janela_inicio TEXT, janela_fim TEXT, marmitas INTEGER,
                                   atendimento_min INTEGER, ativa INTEGER NOT NULL DEFAULT 1, obs TEXT);
            CREATE TABLE modelos (nome TEXT PRIMARY KEY, rotas TEXT NOT NULL, salvo_em TEXT NOT NULL);
            INSERT INTO veiculos (nome, capacidade) VALUES ('HR 1', 300);
            INSERT INTO unidades (nome, janela_inicio, janela_fim) VALUES ('Irusvil', '11:30', NULL);
            INSERT INTO modelos VALUES ('Antigo', '{"1": [1]}', '2026-12-01T10:00');
        """)
        velho.close()
        con = db.conectar(arquivo)
        assert db.ler_veiculos(con).iloc[0]["capacidade"] == 300
        assert db.ler_unidades(con).iloc[0]["turnos"] == ["almoco", "jantar"]
        assert db.janelas_do_dia(con, "almoco", "seg") == {1: ("11:30", None)}  # janela antiga virou almoço
        assert db.ler_modelo(con, "Antigo")["rotas"] == {1: [1]}
        db.conectar(arquivo).close()  # rodar a migração de novo não duplica nada
        assert len(db.ler_horarios(con, 1)) == 1
        con.close()


def test_modelo_completo_duplicar_renomear():
    with tempfile.TemporaryDirectory() as pasta:
        con = db.conectar(Path(pasta) / "t.db")
        db.salvar_modelo(con, "Almoço seg-sex", {1: [3, 2], 2: [5]}, "almoco", ["seg", "ter", "qua", "qui", "sex"],
                         "10:45", "Levar caixas extras")
        db.duplicar_modelo(con, "Almoço seg-sex", "Almoço sábado")
        db.renomear_modelo(con, "Almoço sábado", "Almoço sáb-dom")
        m = db.ler_modelo(con, "Almoço sáb-dom")
        assert m["rotas"] == {1: [3, 2], 2: [5]} and m["turno"] == "almoco" and m["saida"] == "10:45"
        assert m["obs"] == "Levar caixas extras" and m["dias"] == ["seg", "ter", "qua", "qui", "sex"]
        assert [x["nome"] for x in db.listar_modelos(con)] == ["Almoço seg-sex", "Almoço sáb-dom"]
        con.close()


if __name__ == "__main__":
    for nome, f in list(globals().items()):
        if nome.startswith("test_"):
            f()
            print("ok", nome)
