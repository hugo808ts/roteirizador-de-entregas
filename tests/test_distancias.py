"""Cache das distâncias. Rodar: .venv\\Scripts\\python.exe tests\\test_distancias.py [--rede]

--rede também faz uma chamada real ao OSRM com 3 pontos de Uberlândia.
"""

import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parents[1]))
import db  # noqa: E402
import distancias  # noqa: E402
import geo  # noqa: E402

PONTOS = [(-18.9176, -48.2585), (-18.9186, -48.2772), (-18.9000, -48.2749)]


def test_cache_e_erros():
    chamadas = []

    def falso(url):
        chamadas.append(url)
        if "/table/" in url:
            return {"code": "Ok", "durations": [[0, 60, 90], [60, 0, 30], [90, 30, 0]],
                    "distances": [[0, 900, 1500], [900, 0, 400], [1500, 400, 0]]}
        return {"code": "Ok", "routes": [{"geometry": {"coordinates": [[-48.25, -18.91], [-48.27, -18.92]]},
                                          "duration": 60, "distance": 900}]}

    original, geo.pedir_json = geo.pedir_json, falso
    try:
        with tempfile.TemporaryDirectory() as pasta:
            con = db.conectar(Path(pasta) / "t.db")
            assert distancias.matriz_guardada(con, PONTOS) is None
            m = distancias.matriz(con, PONTOS)
            assert m["segundos"][0][2] == 90 and "-48.258500,-18.917600" in chamadas[0]  # lon,lat
            distancias.matriz(con, PONTOS)
            assert len(chamadas) == 1, "segunda vez deve vir do banco"
            assert distancias.matriz_guardada(con, PONTOS) == m

            r = distancias.rota(con, PONTOS[:2])
            assert r["linha"][0] == [-18.91, -48.25] or r["linha"][0] == (-18.91, -48.25)
            distancias.rota(con, PONTOS[:2])
            assert len(chamadas) == 2

            geo.pedir_json = lambda url: {"code": "Ok", "durations": [[0, None], [1, 0]], "distances": [[0, 1], [1, 0]]}
            try:
                distancias.matriz(con, PONTOS[:2][::-1])
                raise AssertionError("ponto sem caminho deveria dar erro")
            except ValueError:
                pass
            con.close()
    finally:
        geo.pedir_json = original


def test_osrm_de_verdade():
    with tempfile.TemporaryDirectory() as pasta:
        con = db.conectar(Path(pasta) / "t.db")
        m = distancias.matriz(con, PONTOS)
        assert len(m["segundos"]) == 3 and all(v > 0 for i, linha in enumerate(m["segundos"]) for j, v in enumerate(linha) if i != j)
        print("UFU -> centro:", round(m["segundos"][0][1] / 60), "min,", round(m["metros"][0][1] / 1000, 1), "km")
        con.close()


if __name__ == "__main__":
    test_cache_e_erros()
    if "--rede" in sys.argv:
        test_osrm_de_verdade()
    print("ok")
