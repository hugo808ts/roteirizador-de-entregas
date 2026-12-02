"""Regras do otimizador. Rodar: .venv\\Scripts\\python.exe tests\\test_otimizador.py"""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parents[1]))
from otimizador import Parada, Veiculo, avaliar, otimizar  # noqa: E402


def matriz_em_linha(posicoes_km):
    """Empresa no km 0 e paradas numa reta; 1 km = 1 min."""
    pts = [0] + posicoes_km
    seg = [[abs(a - b) * 60 for b in pts] for a in pts]
    met = [[abs(a - b) * 1000 for b in pts] for a in pts]
    return seg, met


def todas_visitas(res):
    return [v for r in res.rotas for v in r.visitas]


def test_capacidade_divide_entre_veiculos():
    seg, met = matriz_em_linha([5, 6, 7, 8])
    paradas = [Parada(f"P{i}", marmitas=30) for i in range(4)]
    res = otimizar(seg, met, [Veiculo("A", 60), Veiculo("B", 60)], paradas, limite_seg=2)
    assert not res.fora
    for r in res.rotas:
        assert sum(paradas[v.parada].marmitas for v in r.visitas) <= 60
        assert r.visitas[-1].carga <= 60
    assert sorted(v.parada for v in todas_visitas(res)) == [0, 1, 2, 3]


def test_horario_respeitado_e_volta_a_empresa():
    seg, met = matriz_em_linha([10, 20])
    # P0 só recebe depois das 8h; saída 7h; P1 até 7h30
    paradas = [Parada("P0", janela=(8 * 60, 9 * 60), descarga_min=10), Parada("P1", janela=(7 * 60, 7 * 60 + 30))]
    res = otimizar(seg, met, [Veiculo("A"), Veiculo("B")], paradas, saida_min=7 * 60, limite_seg=2)
    assert not res.fora
    for v in todas_visitas(res):
        ini, fim = paradas[v.parada].janela
        assert ini <= v.chegada_min <= fim, (v, paradas[v.parada])
    for r in res.rotas:
        if r.visitas:
            assert r.volta_min > r.visitas[-1].chegada_min  # termina na empresa
            assert r.metros > 0


def test_impossivel_fica_de_fora():
    seg, met = matriz_em_linha([5, 50])
    # P1 fica a 50 min e fecha 7h10: não dá tempo saindo 7h
    paradas = [Parada("P0", marmitas=10), Parada("P1", janela=(7 * 60, 7 * 60 + 10))]
    res = otimizar(seg, met, [Veiculo("A", 100)], paradas, limite_seg=2)
    assert res.fora == [1]
    assert [v.parada for v in todas_visitas(res)] == [0]


def test_maior_que_a_capacidade_fica_de_fora():
    seg, met = matriz_em_linha([5])
    res = otimizar(seg, met, [Veiculo("Fiorino", 50)], [Parada("Grande", marmitas=80)], limite_seg=1)
    assert res.fora == [0]


def test_veiculo_fixo():
    seg, met = matriz_em_linha([5, 6])
    paradas = [Parada("P0"), Parada("P1", veiculo_fixo=1)]
    res = otimizar(seg, met, [Veiculo("A"), Veiculo("B")], paradas, limite_seg=2)
    assert [v.parada for v in res.rotas[1].visitas].count(1) == 1


def test_fator_tempo_deixa_mais_lento():
    seg, met = matriz_em_linha([10])
    normal = otimizar(seg, met, [Veiculo("A")], [Parada("P")], limite_seg=1)
    lento = otimizar(seg, met, [Veiculo("A")], [Parada("P")], fator_tempo=1.5, limite_seg=1)
    assert normal.rotas[0].visitas[0].chegada_min == 7 * 60 + 10
    assert lento.rotas[0].visitas[0].chegada_min == 7 * 60 + 15


def test_prioridade_km_roda_menos_que_cedo():
    # 3 paradas juntas: "cedo" espalha entre carros, "km" faz tudo com 1 e roda menos
    seg, met = matriz_em_linha([10, 11, 12])
    paradas = [Parada("A"), Parada("B"), Parada("C")]
    frota = [Veiculo("X"), Veiculo("Y"), Veiculo("Z")]
    cedo = otimizar(seg, met, frota, paradas, prioridade="cedo", limite_seg=2)
    km = otimizar(seg, met, frota, paradas, prioridade="km", limite_seg=2)
    total = lambda r: sum(x.metros for x in r.rotas)  # noqa: E731
    assert total(km) <= total(cedo)
    assert max(r.volta_min for r in cedo.rotas) <= max(r.volta_min for r in km.rotas)
    assert sum(1 for r in km.rotas if r.visitas) == 1


def test_avaliar_bate_com_otimizar():
    seg, met = matriz_em_linha([5, 9, 14])
    paradas = [Parada("A", marmitas=10, descarga_min=5), Parada("B", marmitas=10, janela=(7 * 60 + 30, 9 * 60)), Parada("C", marmitas=5)]
    frota = [Veiculo("X", 100), Veiculo("Y", 100)]
    res = otimizar(seg, met, frota, paradas, limite_seg=2)
    ordem = [[v.parada for v in r.visitas] for r in res.rotas]
    aval, avisos = avaliar(seg, met, frota, paradas, ordem)
    assert not avisos
    for r1, r2 in zip(res.rotas, aval.rotas):
        assert [v.chegada_min for v in r1.visitas] == [v.chegada_min for v in r2.visitas]
        assert r1.metros == r2.metros and r1.volta_min == r2.volta_min


def test_avaliar_avisa_capacidade_e_atraso():
    seg, met = matriz_em_linha([30])
    paradas = [Parada("Longe", marmitas=80, janela=(7 * 60, 7 * 60 + 10))]
    res, avisos = avaliar(seg, met, [Veiculo("Fiorino", 50)], paradas, [[0]])
    assert len(avisos) == 2 and res.rotas[0].visitas[0].chegada_min == 7 * 60 + 30
    res, avisos = avaliar(seg, met, [Veiculo("A"), Veiculo("B")], paradas, [[], []])
    assert res.fora == [0] and res.rotas[0].volta_min == 7 * 60


if __name__ == "__main__":
    for nome, f in list(globals().items()):
        if nome.startswith("test_"):
            f()
            print("ok", nome)
