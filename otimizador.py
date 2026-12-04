"""Divide as paradas entre os veículos e escolhe a ordem (VRP com OR-Tools).

Considera: capacidade de cada veículo (marmitas e/ou número de unidades), horário de recebimento de cada parada,
tempo de descarga, saída e volta à empresa e equilíbrio entre os veículos.
Paradas impossíveis (não cabem ou fora do horário) ficam de fora e são avisadas.

Guias seguidos: https://developers.google.com/optimization/routing/cvrp e /vrptw
Versão fixa ortools==9.15: a v10 troca estes nomes.
"""

from dataclasses import dataclass, field

from ortools.constraint_solver import pywrapcp, routing_enums_pb2

PENALIDADE_DEIXAR_DE_FORA = 10_000_000  # bem maior que qualquer rota: só deixa de fora se não tiver jeito
DIA_SEG = 24 * 3600
ESPERA_MAX_SEG = 3 * 3600  # quanto um veículo pode esperar até a unidade abrir


@dataclass
class Veiculo:
    nome: str
    capacidade: int | None = None  # marmitas; None = sem limite
    max_paradas: int | None = None  # unidades por viagem; None = sem limite


@dataclass
class Parada:
    nome: str
    marmitas: int = 0
    descarga_min: int = 0
    janela: tuple[int, int] | None = None  # minutos desde 0h, ex.: (7*60, 11*60)
    veiculo_fixo: int | None = None  # índice em `veiculos` quando a parada só pode ir nele


@dataclass
class Visita:
    parada: int  # índice em `paradas`
    chegada_min: int  # minutos desde 0h
    carga: int  # marmitas entregues até aqui, somando esta
    espera_min: int = 0  # minutos parado esperando a unidade abrir


@dataclass
class Rota:
    veiculo: int
    visitas: list[Visita] = field(default_factory=list)
    saida_min: int = 0
    volta_min: int = 0
    metros: float = 0


@dataclass
class Resultado:
    rotas: list[Rota]
    fora: list[int]  # paradas que não couberem
    motivos: dict[int, str] = field(default_factory=dict)  # parada fora -> por quê


def otimizar(
    segundos: list[list[float]],
    metros: list[list[float]],
    veiculos: list[Veiculo],
    paradas: list[Parada],
    saida_min: int | list[int] = 7 * 60,
    fator_tempo: float = 1.0,
    prioridade: str = "cedo",
    limite_seg: int = 5,
) -> Resultado:
    """`segundos`/`metros`: matriz (1 + len(paradas))², posição 0 = empresa.

    `fator_tempo` corrige o tempo sem trânsito do OSRM (ex.: 1.2 = 20% mais lento).
    `prioridade`: "cedo" equilibra os veículos para o último voltar o quanto antes;
    "km" minimiza a distância total (pode usar menos veículos e voltar mais tarde).
    """
    assert prioridade in ("cedo", "km")
    saidas = _saidas(saida_min, len(veiculos))
    n = len(paradas) + 1
    assert len(segundos) == n and len(metros) == n, "matriz precisa ter empresa + paradas"
    if not veiculos:
        return Resultado([], list(range(len(paradas))))

    manager = pywrapcp.RoutingIndexManager(n, len(veiculos), 0)
    routing = pywrapcp.RoutingModel(manager)

    viagem = [[int(s * fator_tempo) for s in linha] for linha in segundos]
    descarga = [0] + [p.descarga_min * 60 for p in paradas]

    def tempo(i, j):
        a, b = manager.IndexToNode(i), manager.IndexToNode(j)
        return viagem[a][b] + descarga[a]

    cb_tempo = routing.RegisterTransitCallback(tempo)
    routing.AddDimension(cb_tempo, ESPERA_MAX_SEG, DIA_SEG, False, "Tempo")
    dim_tempo = routing.GetDimensionOrDie("Tempo")
    if prioridade == "cedo":
        routing.SetArcCostEvaluatorOfAllVehicles(cb_tempo)
        dim_tempo.SetGlobalSpanCostCoefficient(100)
    else:
        distancia = [[int(m) for m in linha] for linha in metros]
        cb_km = routing.RegisterTransitCallback(lambda i, j: distancia[manager.IndexToNode(i)][manager.IndexToNode(j)])
        routing.SetArcCostEvaluatorOfAllVehicles(cb_km)

    for v in range(len(veiculos)):
        dim_tempo.CumulVar(routing.Start(v)).SetRange(saidas[v] * 60, saidas[v] * 60)
        routing.AddVariableMinimizedByFinalizer(dim_tempo.CumulVar(routing.End(v)))

    demanda = [0] + [p.marmitas or 0 for p in paradas]
    sem_limite = sum(demanda) + 1
    cb_carga = routing.RegisterUnaryTransitCallback(lambda i: demanda[manager.IndexToNode(i)])
    routing.AddDimensionWithVehicleCapacity(
        cb_carga, 0, [v.capacidade if v.capacidade is not None else sem_limite for v in veiculos], True, "Carga"
    )
    dim_carga = routing.GetDimensionOrDie("Carga")

    cb_uma = routing.RegisterUnaryTransitCallback(lambda i: 0 if manager.IndexToNode(i) == 0 else 1)
    routing.AddDimensionWithVehicleCapacity(
        cb_uma, 0, [v.max_paradas if v.max_paradas is not None else n for v in veiculos], True, "Unidades"
    )

    for no, p in enumerate(paradas, start=1):
        idx = manager.NodeToIndex(no)
        if p.janela:
            dim_tempo.CumulVar(idx).SetRange(p.janela[0] * 60, p.janela[1] * 60)
        if p.veiculo_fixo is not None:
            routing.VehicleVar(idx).SetValues([-1, p.veiculo_fixo])  # -1 = pode ficar de fora
        routing.AddDisjunction([idx], PENALIDADE_DEIXAR_DE_FORA)

    params = pywrapcp.DefaultRoutingSearchParameters()
    params.first_solution_strategy = routing_enums_pb2.FirstSolutionStrategy.PATH_CHEAPEST_ARC
    params.local_search_metaheuristic = routing_enums_pb2.LocalSearchMetaheuristic.GUIDED_LOCAL_SEARCH
    params.time_limit.FromSeconds(limite_seg)

    solucao = routing.SolveWithParameters(params)
    if solucao is None:
        fora = list(range(len(paradas)))
        return Resultado([], fora, motivos(segundos, veiculos, paradas, fora, saida_min, fator_tempo))

    rotas = []
    for v in range(len(veiculos)):
        idx = routing.Start(v)
        rota = Rota(veiculo=v, saida_min=solucao.Value(dim_tempo.CumulVar(idx)) // 60)
        anterior = 0
        idx = solucao.Value(routing.NextVar(idx))
        while not routing.IsEnd(idx):
            no = manager.IndexToNode(idx)
            rota.visitas.append(Visita(no - 1, solucao.Value(dim_tempo.CumulVar(idx)) // 60, solucao.Value(dim_carga.CumulVar(idx)) + demanda[no]))
            rota.metros += metros[anterior][no]
            anterior = no
            idx = solucao.Value(routing.NextVar(idx))
        rota.metros += metros[anterior][0]
        rota.volta_min = solucao.Value(dim_tempo.CumulVar(idx)) // 60
        rotas.append(rota)

    atendidas = {vis.parada for r in rotas for vis in r.visitas}
    fora = [i for i in range(len(paradas)) if i not in atendidas]
    return Resultado(rotas, fora, motivos(segundos, veiculos, paradas, fora, saida_min, fator_tempo))


def _saidas(saida_min: int | list[int], n: int) -> list[int]:
    """Um horário para todos ou um por veículo -> lista com um por veículo."""
    if isinstance(saida_min, int):
        return [saida_min] * n
    assert len(saida_min) == n, "precisa de um horário de saída por veículo"
    return list(saida_min)


def motivos(segundos, veiculos, paradas, fora, saida_min=7 * 60, fator_tempo=1.0) -> dict[int, str]:
    """Explica em português por que cada parada ficou sem veículo."""
    if not fora:
        return {}
    saida_min = min(_saidas(saida_min, len(veiculos))) if veiculos else 0  # o carro que sai mais cedo
    if not veiculos:
        return {i: "nenhum carro disponível" for i in fora}
    vagas = sum(v.max_paradas for v in veiculos) if all(v.max_paradas is not None for v in veiculos) else None
    maior_carga = None if any(v.capacidade is None for v in veiculos) else max(v.capacidade for v in veiculos)
    explicacao = {}
    for i in fora:
        p = paradas[i]
        chegada_direta = saida_min + int(segundos[0][i + 1] * fator_tempo) // 60
        if p.janela and chegada_direta > p.janela[1]:
            explicacao[i] = (f"horário impossível: mesmo indo direto, chega {_hhmm(chegada_direta)} "
                             f"e só recebe até {_hhmm(p.janela[1])}")
        elif maior_carga is not None and (p.marmitas or 0) > maior_carga:
            explicacao[i] = f"{p.marmitas} marmitas não cabem em nenhum carro (maior: {maior_carga})"
        elif vagas is not None and len(paradas) > vagas:
            explicacao[i] = (f"frota insuficiente: {len(paradas)} unidades para {vagas} vagas "
                             f"nos {len(veiculos)} carros")
        else:
            explicacao[i] = "não coube nas rotas sem quebrar capacidade ou horários"
    return explicacao


def _hhmm(minutos: int) -> str:
    return f"{minutos // 60:02d}:{minutos % 60:02d}"


def avaliar(
    segundos: list[list[float]],
    metros: list[list[float]],
    veiculos: list[Veiculo],
    paradas: list[Parada],
    ordem: list[list[int]],
    saida_min: int | list[int] = 7 * 60,
    fator_tempo: float = 1.0,
) -> tuple[Resultado, list[str]]:
    """Calcula horários, km e carga de rotas montadas à mão, sem otimizar.

    `ordem[v]` = índices de `paradas` na ordem do veículo v. Usa as mesmas regras do
    `otimizar` (espera a unidade abrir, anotado em `Visita.espera_min`). Devolve também os avisos
    do que estourou: horário, capacidade em marmitas e limite de unidades.
    """
    rotas, avisos = [], []
    saidas = _saidas(saida_min, len(ordem))
    for v, sequencia in enumerate(ordem):
        rota = Rota(veiculo=v, saida_min=saidas[v])
        t, anterior, carga = saidas[v] * 60, 0, 0
        for p in sequencia:
            no = p + 1
            t += int(segundos[anterior][no] * fator_tempo) + (paradas[anterior - 1].descarga_min * 60 if anterior else 0)
            janela = paradas[p].janela
            espera = max(0, janela[0] * 60 - t) if janela else 0
            t += espera
            if janela and t > janela[1] * 60:
                avisos.append(f"{paradas[p].nome}: chega {_hhmm(t // 60)}, mas só recebe de "
                              f"{_hhmm(janela[0])} até {_hhmm(janela[1])}")
            carga += paradas[p].marmitas or 0
            rota.visitas.append(Visita(p, t // 60, carga, espera // 60))
            rota.metros += metros[anterior][no]
            anterior = no
        if sequencia:
            t += int(segundos[anterior][0] * fator_tempo) + paradas[anterior - 1].descarga_min * 60
            rota.metros += metros[anterior][0]
        rota.volta_min = t // 60
        cap = veiculos[v].capacidade
        if cap is not None and carga > cap:
            avisos.append(f"{veiculos[v].nome}: {carga} marmitas, passa da capacidade ({cap})")
        limite = veiculos[v].max_paradas
        if limite is not None and len(sequencia) > limite:
            avisos.append(f"{veiculos[v].nome}: {len(sequencia)} unidades, passa do limite de {limite}")
        rotas.append(rota)
    na_rota = {p for seq in ordem for p in seq}
    return Resultado(rotas, [i for i in range(len(paradas)) if i not in na_rota]), avisos
