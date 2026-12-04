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


def test_limite_de_unidades_por_carro():
    seg, met = matriz_em_linha([5, 6, 7, 8, 9])
    paradas = [Parada(f"P{i}") for i in range(5)]
    res = otimizar(seg, met, [Veiculo("HR", max_paradas=3), Veiculo("Fiorino", max_paradas=2)], paradas, limite_seg=2)
    assert not res.fora
    assert [len(r.visitas) for r in res.rotas] in ([3, 2], [2, 3]) or max(len(r.visitas) for r in res.rotas) <= 3
    assert len(res.rotas[1].visitas) <= 2


def test_frota_insuficiente_explica_o_motivo():
    seg, met = matriz_em_linha([5, 6, 7])
    res = otimizar(seg, met, [Veiculo("Fiorino", max_paradas=2)], [Parada(f"P{i}") for i in range(3)], limite_seg=2)
    assert len(res.fora) == 1
    assert "frota insuficiente: 3 unidades para 2 vagas" in res.motivos[res.fora[0]]


def test_horario_impossivel_explica_o_motivo():
    seg, met = matriz_em_linha([20])
    # sai 10h30, a unidade fica a 20 min e só recebe até 10h00
    res = otimizar(seg, met, [Veiculo("HR")], [Parada("Fechada", janela=(0, 10 * 60))], saida_min=10 * 60 + 30, limite_seg=1)
    assert res.fora == [0] and res.motivos[0].startswith("horário impossível: mesmo indo direto, chega 10:50")


def test_nao_antes_das_11h30_mesmo_sendo_mais_perto():
    seg, met = matriz_em_linha([2, 10])
    # Irusvil é a mais perto, mas só recebe depois das 11h30; saída 10h45
    paradas = [Parada("Irusvil", janela=(11 * 60 + 30, 14 * 60)), Parada("Outra")]
    res = otimizar(seg, met, [Veiculo("HR")], paradas, saida_min=10 * 60 + 45, limite_seg=2)
    chegada = {paradas[v.parada].nome: v.chegada_min for v in res.rotas[0].visitas}
    assert chegada["Irusvil"] >= 11 * 60 + 30 and not res.fora
    aval, avisos = avaliar(seg, met, [Veiculo("HR")], paradas, [[0, 1]], saida_min=10 * 60 + 45)
    assert aval.rotas[0].visitas[0].espera_min == 43 and aval.rotas[0].visitas[0].chegada_min == 11 * 60 + 30
    assert not avisos  # esperar não quebra regra


def test_aviso_manual_mostra_horario_permitido_e_limite():
    seg, met = matriz_em_linha([30, 31])
    paradas = [Parada("Longe"), Parada("Fecha cedo", janela=(10 * 60, 11 * 60))]
    _, avisos = avaliar(seg, met, [Veiculo("Fiorino", max_paradas=1)], paradas, [[0, 1]], saida_min=10 * 60 + 45)
    assert any("Fecha cedo: chega 11:16, mas só recebe de 10:00 até 11:00" in a for a in avisos), avisos
    assert any("Fiorino: 2 unidades, passa do limite de 1" in a for a in avisos), avisos


def test_cada_carro_sai_no_seu_horario():
    seg, met = matriz_em_linha([10, 10])
    # duas unidades iguais; a que só recebe depois das 11h vai no carro que sai 11h
    paradas = [Parada("Cedo", janela=(10 * 60, 10 * 60 + 30)), Parada("Tarde", janela=(11 * 60, 12 * 60))]
    frota = [Veiculo("Sai 10h", max_paradas=1), Veiculo("Sai 11h", max_paradas=1)]
    res = otimizar(seg, met, frota, paradas, saida_min=[10 * 60, 11 * 60], limite_seg=2)
    assert not res.fora
    assert res.rotas[0].saida_min == 600 and res.rotas[1].saida_min == 660
    assert [paradas[v.parada].nome for v in res.rotas[1].visitas] == ["Tarde"]
    assert res.rotas[1].visitas[0].chegada_min == 11 * 60 + 10
    aval, avisos = avaliar(seg, met, frota, paradas, [[1], [0]], saida_min=[10 * 60, 11 * 60])
    assert any("Cedo: chega 11:10" in a for a in avisos), avisos  # trocar os carros quebra o horário


if __name__ == "__main__":
    for nome, f in list(globals().items()):
        if nome.startswith("test_"):
            f()
            print("ok", nome)
