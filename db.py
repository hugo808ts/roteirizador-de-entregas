"""Banco SQLite do app: empresa (base), veículos e unidades."""

import json
import math
import sqlite3
from datetime import datetime, time
from pathlib import Path

import pandas as pd

ARQUIVO = Path(__file__).parent / "dados.db"
DIAS = ["seg", "ter", "qua", "qui", "sex", "sab", "dom"]
STATUS = ["disponível", "indisponível", "manutenção"]

ESQUEMA = """
CREATE TABLE IF NOT EXISTS base (
    id INTEGER PRIMARY KEY CHECK (id = 1),
    nome TEXT, endereco TEXT, lat REAL, lon REAL
);
CREATE TABLE IF NOT EXISTS veiculos (
    id INTEGER PRIMARY KEY,
    nome TEXT NOT NULL, modelo TEXT, tipo TEXT, capacidade INTEGER,
    status TEXT NOT NULL DEFAULT 'disponível'
);
CREATE TABLE IF NOT EXISTS unidades (
    id INTEGER PRIMARY KEY,
    nome TEXT NOT NULL, endereco TEXT, lat REAL, lon REAL,
    dias TEXT, janela_inicio TEXT, janela_fim TEXT,
    marmitas INTEGER, atendimento_min INTEGER,
    ativa INTEGER NOT NULL DEFAULT 1, obs TEXT
);
CREATE TABLE IF NOT EXISTS cache_osrm (
    chave TEXT PRIMARY KEY, dados TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS modelos (
    nome TEXT PRIMARY KEY, rotas TEXT NOT NULL, salvo_em TEXT NOT NULL
);
"""

# Frota informada pelo Hugo; capacidade fica em branco até ele preencher.
VEICULOS_INICIAIS = [
    ("HR 1", "Hyundai HR", "caminhão"),
    ("HR 2", "Hyundai HR", "caminhão"),
    ("EFFA", "EFFA", "caminhão"),
    ("Fiorino 1", "Fiat Fiorino", "utilitário"),
    ("Fiorino 2", "Fiat Fiorino", "utilitário"),
]


def conectar(arquivo: Path = ARQUIVO) -> sqlite3.Connection:
    novo = not Path(arquivo).exists()
    con = sqlite3.connect(arquivo)
    con.executescript(ESQUEMA)
    if novo:
        with con:
            con.executemany(
                "INSERT INTO veiculos (nome, modelo, tipo) VALUES (?, ?, ?)",
                VEICULOS_INICIAIS,
            )
    return con


def _vazio(v) -> bool:
    return v is None or (isinstance(v, float) and math.isnan(v)) or v is pd.NaT


def _limpo(v):
    return None if _vazio(v) else v


# ---------- empresa ----------

def ler_base(con) -> dict:
    linha = con.execute("SELECT nome, endereco, lat, lon FROM base WHERE id = 1").fetchone()
    return dict(zip(["nome", "endereco", "lat", "lon"], linha or [None] * 4))


def salvar_base(con, nome, endereco, lat, lon) -> None:
    with con:
        con.execute(
            "INSERT OR REPLACE INTO base (id, nome, endereco, lat, lon) VALUES (1, ?, ?, ?, ?)",
            (nome, endereco, lat, lon),
        )


# ---------- veículos ----------

def ler_veiculos(con) -> pd.DataFrame:
    return pd.read_sql_query("SELECT * FROM veiculos ORDER BY id", con)


def salvar_veiculos(con, df: pd.DataFrame) -> None:
    linhas = [
        tuple(_limpo(r[c]) for c in ["id", "nome", "modelo", "tipo", "capacidade"])
        + (r["status"] if not _vazio(r["status"]) else "disponível",)
        for _, r in df.iterrows()
        if not _vazio(r["nome"])
    ]
    with con:
        con.execute("DELETE FROM veiculos")
        con.executemany(
            "INSERT INTO veiculos (id, nome, modelo, tipo, capacidade, status) VALUES (?, ?, ?, ?, ?, ?)",
            linhas,
        )


# ---------- unidades ----------

def _para_hora(texto):
    return time.fromisoformat(texto) if texto else None


def _para_texto(hora):
    return hora.strftime("%H:%M") if isinstance(hora, time) else None


def ler_unidades(con) -> pd.DataFrame:
    df = pd.read_sql_query("SELECT * FROM unidades ORDER BY id", con)
    # dtype object: com a tabela vazia o pandas criaria float e o editor recusaria a coluna.
    df["dias"] = pd.Series([d.split(",") if d else [] for d in df["dias"]], index=df.index, dtype=object)
    for col in ["janela_inicio", "janela_fim"]:
        df[col] = pd.Series([_para_hora(t) for t in df[col]], index=df.index, dtype=object)
    df["ativa"] = df["ativa"].astype(bool)
    return df


def salvar_unidades(con, df: pd.DataFrame) -> None:
    linhas = []
    for _, r in df.iterrows():
        if _vazio(r["nome"]):
            continue
        dias = r["dias"] if isinstance(r["dias"], (list, tuple)) else list(r["dias"] if not _vazio(r["dias"]) else [])
        linhas.append((
            _limpo(r["id"]), r["nome"], _limpo(r["endereco"]), _limpo(r["lat"]), _limpo(r["lon"]),
            ",".join(d for d in DIAS if d in dias) or None,
            _para_texto(r["janela_inicio"]), _para_texto(r["janela_fim"]),
            _limpo(r["marmitas"]), _limpo(r["atendimento_min"]),
            0 if r["ativa"] is False else 1, _limpo(r["obs"]),
        ))
    with con:
        con.execute("DELETE FROM unidades")
        con.executemany(
            "INSERT INTO unidades (id, nome, endereco, lat, lon, dias, janela_inicio, janela_fim,"
            " marmitas, atendimento_min, ativa, obs) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
            linhas,
        )


def salvar_posicao_unidade(con, unidade_id: int, lat: float, lon: float) -> None:
    with con:
        con.execute("UPDATE unidades SET lat = ?, lon = ? WHERE id = ?", (lat, lon, unidade_id))


# ---------- modelos de rota ----------
# rotas: {id do veículo: [ids das unidades na ordem]}

def listar_modelos(con) -> list[str]:
    return [n for (n,) in con.execute("SELECT nome FROM modelos ORDER BY nome")]


def salvar_modelo(con, nome: str, rotas: dict[int, list[int]]) -> None:
    with con:
        con.execute(
            "INSERT OR REPLACE INTO modelos (nome, rotas, salvo_em) VALUES (?, ?, ?)",
            (nome, json.dumps({str(v): u for v, u in rotas.items()}), datetime.now().isoformat(timespec="minutes")),
        )


def ler_modelo(con, nome: str) -> dict[int, list[int]] | None:
    linha = con.execute("SELECT rotas FROM modelos WHERE nome = ?", (nome,)).fetchone()
    return {int(v): u for v, u in json.loads(linha[0]).items()} if linha else None


def apagar_modelo(con, nome: str) -> None:
    with con:
        con.execute("DELETE FROM modelos WHERE nome = ?", (nome,))
