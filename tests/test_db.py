"""Confere ida e volta do banco. Rodar: .venv\\Scripts\\python.exe tests\\test_db.py"""

import sys
import tempfile
from datetime import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parents[1]))
import db  # noqa: E402


def test_tudo():
    with tempfile.TemporaryDirectory() as pasta:
        con = db.conectar(Path(pasta) / "t.db")

        veiculos = db.ler_veiculos(con)
        assert len(veiculos) == 5 and set(veiculos["status"]) == {"disponível"}
        veiculos.loc[0, "status"] = "manutenção"
        db.salvar_veiculos(con, veiculos.iloc[:4])
        assert list(db.ler_veiculos(con)["status"])[:1] == ["manutenção"]
        assert len(db.ler_veiculos(con)) == 4

        unidades = db.ler_unidades(con)
        unidades.loc[0] = {
            "id": None, "nome": "UAI Teste", "endereco": "Av. X, 100", "lat": None, "lon": None,
            "dias": ["sex", "seg"], "janela_inicio": time(7, 30), "janela_fim": None,
            "marmitas": 40, "atendimento_min": 10, "ativa": True, "obs": None,
        }
        db.salvar_unidades(con, unidades)
        lida = db.ler_unidades(con).iloc[0]
        assert lida["dias"] == ["seg", "sex"]  # ordem da semana
        assert lida["janela_inicio"] == time(7, 30) and lida["janela_fim"] is None
        assert lida["ativa"] is True or lida["ativa"] == True  # noqa: E712

        db.salvar_posicao_unidade(con, int(lida["id"]), -18.9, -48.27)
        assert db.ler_unidades(con).iloc[0]["lat"] == -18.9

        db.salvar_base(con, "LCP", "Rua Y", -18.91, -48.28)
        assert db.ler_base(con)["lat"] == -18.91

        db.salvar_modelo(con, "Segunda padrão", {1: [3, 1], 2: [2]})
        assert db.listar_modelos(con) == ["Segunda padrão"]
        assert db.ler_modelo(con, "Segunda padrão") == {1: [3, 1], 2: [2]}
        db.apagar_modelo(con, "Segunda padrão")
        assert db.ler_modelo(con, "Segunda padrão") is None
        con.close()


if __name__ == "__main__":
    test_tudo()
    print("ok")
