"""Tempo e distância pelas ruas (OSRM), guardados no banco.

Só chama o servidor quando muda a posição de algum ponto: a chave do cache
é a lista de coordenadas.
"""

import hashlib
import json

import db
import geo
from componentes import tem_posicao

OSRM = "https://router.project-osrm.org"


def _coords(pontos) -> str:
    return ";".join(f"{lon:.6f},{lat:.6f}" for lat, lon in pontos)  # OSRM usa lon,lat


def _chave(tipo: str, pontos) -> str:
    return tipo + ":" + hashlib.sha1(_coords(pontos).encode()).hexdigest()


def _do_cache(con, chave):
    linha = con.execute("SELECT dados FROM cache_osrm WHERE chave = ?", (chave,)).fetchone()
    return json.loads(linha[0]) if linha else None


def _guardar(con, chave, dados) -> None:
    with con:
        con.execute("INSERT OR REPLACE INTO cache_osrm (chave, dados) VALUES (?, ?)", (chave, json.dumps(dados)))


def _osrm(url: str) -> dict:
    resposta = geo.pedir_json(url)
    if resposta.get("code") != "Ok":
        raise ValueError(f"OSRM recusou: {resposta.get('code')} {resposta.get('message', '')}")
    return resposta


def pontos_do_cadastro(con) -> tuple[list[int | None], list[str], list[tuple[float, float]]] | None:
    """(ids, nomes, pontos): empresa primeiro (id None), depois todas as unidades com posição.

    Usa todas (ativas ou não) para a matriz não mudar quando uma unidade é ativada ou desativada.
    Devolve None se a empresa ainda não tem posição.
    """
    base = db.ler_base(con)
    if not tem_posicao(base["lat"], base["lon"]):
        return None
    unidades = db.ler_unidades(con)
    ids, nomes, pontos = [None], [base["nome"] or "Empresa"], [(base["lat"], base["lon"])]
    for _, u in unidades.iterrows():
        if tem_posicao(u["lat"], u["lon"]):
            ids.append(int(u["id"]))
            nomes.append(u["nome"])
            pontos.append((u["lat"], u["lon"]))
    return ids, nomes, pontos


def matriz_guardada(con, pontos) -> dict | None:
    return _do_cache(con, _chave("tabela", pontos))


def matriz(con, pontos) -> dict:
    """{"segundos": NxN, "metros": NxN} entre os pontos [(lat, lon), ...]."""
    chave = _chave("tabela", pontos)
    dados = _do_cache(con, chave)
    if dados:
        return dados
    r = _osrm(f"{OSRM}/table/v1/driving/{_coords(pontos)}?annotations=duration,distance")
    if any(v is None for linha in r["durations"] + r["distances"] for v in linha):
        raise ValueError("Algum ponto não tem caminho pelas ruas. Confira as posições no mapa.")
    dados = {"segundos": r["durations"], "metros": r["distances"]}
    _guardar(con, chave, dados)
    return dados


def rota(con, pontos) -> dict:
    """Caminho pelas ruas passando pelos pontos na ordem dada.

    {"linha": [(lat, lon), ...], "segundos": float, "metros": float}
    """
    chave = _chave("rota", pontos)
    dados = _do_cache(con, chave)
    if dados:
        return dados
    r = _osrm(f"{OSRM}/route/v1/driving/{_coords(pontos)}?overview=full&geometries=geojson")
    caminho = r["routes"][0]
    dados = {
        "linha": [(lat, lon) for lon, lat in caminho["geometry"]["coordinates"]],
        "segundos": caminho["duration"],
        "metros": caminho["distance"],
    }
    _guardar(con, chave, dados)
    return dados
