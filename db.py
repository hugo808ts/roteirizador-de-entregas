"""Banco SQLite do app: empresa (base), veículos, unidades, horários e modelos de rota."""

import json
import math
import sqlite3
from datetime import datetime, time
from pathlib import Path

import pandas as pd

ARQUIVO = Path(__file__).parent / "dados.db"
DIAS = ["seg", "ter", "qua", "qui", "sex", "sab", "dom"]
STATUS = ["disponível", "indisponível", "manutenção"]
TURNOS = {"almoco": "Almoço", "jantar": "Jantar"}
TODOS_OS_DIAS = "todos"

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
CREATE TABLE IF NOT EXISTS horarios (
    unidade_id INTEGER NOT NULL,
    turno TEXT NOT NULL,           -- almoco | jantar
    dia TEXT NOT NULL,             -- todos | seg..dom (o dia específico vale mais que "todos")
    inicio TEXT, fim TEXT,         -- "HH:MM"; vazio = sem limite
    PRIMARY KEY (unidade_id, turno, dia)
);
"""

# Colunas acrescentadas depois da primeira versão: criadas sem apagar dados.
MIGRACOES = [
    ("veiculos", "max_unidades", "INTEGER"),
    ("unidades", "turnos", "TEXT"),  # "almoco,jantar"; vazio = os dois
    ("modelos", "turno", "TEXT"),
    ("modelos", "dias", "TEXT"),
    ("modelos", "saida", "TEXT"),
    ("modelos", "obs", "TEXT"),
    ("veiculos", "saida_almoco", "TEXT"),  # "HH:MM"; vazio = horário geral do turno
    ("veiculos", "saida_jantar", "TEXT"),
]

# Frota informada pelo Hugo; capacidade fica em branco até ele preencher.
VEICULOS_INICIAIS = [
    ("HR 1", "Hyundai HR", "caminhão"),
    ("HR 2", "Hyundai HR", "caminhão"),
    ("EFFA", "EFFA", "caminhão"),
    ("Fiorino 1", "Fiat Fiorino", "utilitário"),
    ("Fiorino 2", "Fiat Fiorino", "utilitário"),
]


def conectar(arquivo: Path | None = None) -> sqlite3.Connection:
    arquivo = arquivo or ARQUIVO  # lido na hora: os testes trocam db.ARQUIVO por uma cópia
    novo = not Path(arquivo).exists()
    con = sqlite3.connect(arquivo)
    con.executescript(ESQUEMA)
    _migrar(con)
    if novo:
        with con:
            con.executemany(
                "INSERT INTO veiculos (nome, modelo, tipo) VALUES (?, ?, ?)",
                VEICULOS_INICIAIS,
            )
    return con


def _migrar(con) -> None:
    with con:
        for tabela, coluna, tipo in MIGRACOES:
            existentes = {c[1] for c in con.execute(f"PRAGMA table_info({tabela})")}
            if coluna not in existentes:
                con.execute(f"ALTER TABLE {tabela} ADD COLUMN {coluna} {tipo}")
        # janela única da 1ª versão -> horário de almoço para todos os dias (uma vez só)
        con.execute(
            "INSERT OR IGNORE INTO horarios (unidade_id, turno, dia, inicio, fim)"
            " SELECT id, 'almoco', 'todos', janela_inicio, janela_fim FROM unidades"
            " WHERE janela_inicio IS NOT NULL OR janela_fim IS NOT NULL"
        )
        con.execute("UPDATE unidades SET janela_inicio = NULL, janela_fim = NULL")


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
    df = pd.read_sql_query(
        "SELECT id, nome, modelo, tipo, max_unidades, capacidade, saida_almoco, saida_jantar, status"
        " FROM veiculos ORDER BY id", con
    )
    for col in ["saida_almoco", "saida_jantar"]:
        df[col] = pd.Series([_para_hora(h) for h in df[col]], index=df.index, dtype=object)
    return df


def salvar_veiculos(con, df: pd.DataFrame) -> None:
    linhas = [
        tuple(_limpo(r.get(c)) for c in ["id", "nome", "modelo", "tipo", "capacidade", "max_unidades"])
        + tuple(_para_texto(r.get(c)) for c in ["saida_almoco", "saida_jantar"])
        + (r["status"] if not _vazio(r["status"]) else "disponível",)
        for _, r in df.iterrows()
        if not _vazio(r["nome"])
    ]
    with con:
        con.execute("DELETE FROM veiculos")
        con.executemany(
            "INSERT INTO veiculos (id, nome, modelo, tipo, capacidade, max_unidades, saida_almoco, saida_jantar,"
            " status) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
            linhas,
        )


# ---------- unidades ----------

def _lista(v) -> list:
    if isinstance(v, (list, tuple)):
        return list(v)
    return [] if _vazio(v) else list(v)


def _para_hora(texto):
    return time.fromisoformat(texto) if texto else None


def _para_texto(hora):
    return hora.strftime("%H:%M") if isinstance(hora, time) else None


def ler_unidades(con) -> pd.DataFrame:
    df = pd.read_sql_query(
        "SELECT id, nome, endereco, lat, lon, dias, turnos, marmitas, atendimento_min, ativa, obs"
        " FROM unidades ORDER BY id", con
    )
    # dtype object: com a tabela vazia o pandas criaria float e o editor recusaria a coluna.
    df["dias"] = pd.Series([d.split(",") if d else [] for d in df["dias"]], index=df.index, dtype=object)
    df["turnos"] = pd.Series([t.split(",") if t else list(TURNOS) for t in df["turnos"]],
                             index=df.index, dtype=object)
    df["ativa"] = df["ativa"].astype(bool)
    return df


def salvar_unidades(con, df: pd.DataFrame) -> None:
    linhas = []
    for _, r in df.iterrows():
        if _vazio(r["nome"]):
            continue
        dias, turnos = _lista(r["dias"]), _lista(r.get("turnos"))
        linhas.append((
            _limpo(r["id"]), r["nome"], _limpo(r["endereco"]), _limpo(r["lat"]), _limpo(r["lon"]),
            ",".join(d for d in DIAS if d in dias) or None,
            ",".join(t for t in TURNOS if t in turnos) or None,
            _limpo(r["marmitas"]), _limpo(r["atendimento_min"]),
            0 if r["ativa"] is False else 1, _limpo(r["obs"]),
        ))
    with con:
        con.execute("DELETE FROM unidades")
        con.executemany(
            "INSERT INTO unidades (id, nome, endereco, lat, lon, dias, turnos,"
            " marmitas, atendimento_min, ativa, obs) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
            linhas,
        )
        con.execute("DELETE FROM horarios WHERE unidade_id NOT IN (SELECT id FROM unidades)")


def salvar_posicao_unidade(con, unidade_id: int, lat: float, lon: float) -> None:
    with con:
        con.execute("UPDATE unidades SET lat = ?, lon = ? WHERE id = ?", (lat, lon, unidade_id))


# ---------- horários de recebimento ----------

def ler_horarios(con, unidade_id: int) -> pd.DataFrame:
    df = pd.read_sql_query(
        "SELECT turno, dia, inicio, fim FROM horarios WHERE unidade_id = ? ORDER BY turno, dia",
        con, params=(unidade_id,),
    )
    for col in ["inicio", "fim"]:
        df[col] = pd.Series([_para_hora(t) for t in df[col]], index=df.index, dtype=object)
    return df


def salvar_horarios(con, unidade_id: int, df: pd.DataFrame) -> None:
    linhas = {}
    for _, r in df.iterrows():
        if _vazio(r["turno"]):
            continue
        dia = TODOS_OS_DIAS if _vazio(r["dia"]) else r["dia"]
        linhas[(r["turno"], dia)] = (unidade_id, r["turno"], dia, _para_texto(r["inicio"]), _para_texto(r["fim"]))
    with con:
        con.execute("DELETE FROM horarios WHERE unidade_id = ?", (unidade_id,))
        con.executemany("INSERT INTO horarios VALUES (?, ?, ?, ?, ?)", list(linhas.values()))


def janelas_do_dia(con, turno: str, dia: str) -> dict[int, tuple[str | None, str | None]]:
    """{id da unidade: (início, fim)} valendo no turno e dia. O dia específico vence "todos"."""
    janelas = {}
    for uid, ini, fim in con.execute(
        "SELECT unidade_id, inicio, fim FROM horarios WHERE turno = ? AND dia IN (?, ?) ORDER BY dia = ?",
        (turno, TODOS_OS_DIAS, dia, dia),
    ):
        janelas[uid] = (ini, fim)  # "todos" vem antes e é sobrescrito pelo dia específico
    return janelas


# ---------- modelos de rota ----------
# rotas: {id do veículo: [ids das unidades na ordem]}

def listar_modelos(con) -> list[dict]:
    return [
        {"nome": n, "turno": t, "dias": d.split(",") if d else [], "saida": s}
        for n, t, d, s in con.execute("SELECT nome, turno, dias, saida FROM modelos ORDER BY nome")
    ]


def salvar_modelo(con, nome: str, rotas: dict[int, list[int]], turno: str | None = None,
                  dias: list[str] | None = None, saida: str | dict | None = None, obs: str | None = None) -> None:
    """`saida`: um horário para todos ("10:30") ou um por carro ({id do carro: "10:30"})."""
    if isinstance(saida, dict):
        saida = json.dumps({str(v): h for v, h in saida.items()})
    with con:
        con.execute(
            "INSERT OR REPLACE INTO modelos (nome, rotas, salvo_em, turno, dias, saida, obs)"
            " VALUES (?, ?, ?, ?, ?, ?, ?)",
            (nome, json.dumps({str(v): u for v, u in rotas.items()}), datetime.now().isoformat(timespec="minutes"),
             turno, ",".join(d for d in DIAS if d in (dias or [])) or None, saida, obs or None),
        )


def ler_modelo(con, nome: str) -> dict | None:
    linha = con.execute("SELECT rotas, turno, dias, saida, obs FROM modelos WHERE nome = ?", (nome,)).fetchone()
    if not linha:
        return None
    rotas, turno, dias, saida, obs = linha
    if saida and saida.startswith("{"):
        saida = {int(v): h for v, h in json.loads(saida).items()}
    return {"nome": nome, "rotas": {int(v): u for v, u in json.loads(rotas).items()}, "turno": turno,
            "dias": dias.split(",") if dias else [], "saida": saida, "obs": obs}


def renomear_modelo(con, nome: str, novo: str) -> None:
    with con:
        con.execute("UPDATE modelos SET nome = ? WHERE nome = ?", (novo, nome))


def duplicar_modelo(con, nome: str, novo: str) -> None:
    m = ler_modelo(con, nome)
    salvar_modelo(con, novo, m["rotas"], m["turno"], m["dias"], m["saida"], m["obs"])


def apagar_modelo(con, nome: str) -> None:
    with con:
        con.execute("DELETE FROM modelos WHERE nome = ?", (nome,))
