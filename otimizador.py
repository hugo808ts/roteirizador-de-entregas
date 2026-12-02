"""Divide as paradas entre os veículos e escolhe a ordem (VRP com OR-Tools).

Considera: capacidade de cada veículo, horário de recebimento de cada parada,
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
    capacidade: int | None = None  # None = sem limite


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


def otimizar(
    segundos: list[list[float]],
    metros: list[list[float]],
    veiculos: list[Veiculo],
    paradas: list[Parada],
    saida_min: int = 7 * 60,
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
        dim_tempo.CumulVar(routing.Start(v)).SetRange(saida_min * 60, saida_min * 60)
        routing.AddVariableMinimizedByFinalizer(dim_tempo.CumulVar(routing.End(v)))

    demanda = [0] + [p.marmitas or 0 for p in paradas]
    sem_limite = sum(demanda) + 1
    cb_carga = routing.RegisterUnaryTransitCallback(lambda i: demanda[manager.IndexToNode(i)])
    routing.AddDimensionWithVehicleCapacity(
        cb_carga, 0, [v.capacidade if v.capacidade is not None else sem_limite for v in veiculos], True, "Carga"
    )
    dim_carga = routing.GetDimensionOrDie("Carga")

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
        return Resultado([], list(range(len(paradas))))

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
    return Resultado(rotas, [i for i in range(len(paradas)) if i not in atendidas])


def avaliar(
    segundos: list[list[float]],
    metros: list[list[float]],
    veiculos: list[Veiculo],
    paradas: list[Parada],
    ordem: list[list[int]],
    saida_min: int = 7 * 60,
    fator_tempo: float = 1.0,
) -> tuple[Resultado, list[str]]:
    """Calcula horários, km e carga de rotas montadas à mão, sem otimizar.

    `ordem[v]` = índices de `paradas` na ordem do veículo v. Usa as mesmas regras do
    `otimizar` (espera a unidade abrir) e devolve avisos do que estourou.
    """
    rotas, avisos = [], []
    for v, sequencia in enumerate(ordem):
        rota = Rota(veiculo=v, saida_min=saida_min)
        t, anterior, carga = saida_min * 60, 0, 0
        for p in sequencia:
            no = p + 1
            t += int(segundos[anterior][no] * fator_tempo) + (paradas[anterior - 1].descarga_min * 60 if anterior else 0)
            janela = paradas[p].janela
            if janela and t < janela[0] * 60:
                t = janela[0] * 60
            if janela and t > janela[1] * 60:
                avisos.append(f"{paradas[p].nome}: chega {t // 3600:02d}:{t // 60 % 60:02d}, depois do horário de recebimento")
            carga += paradas[p].marmitas or 0
            rota.visitas.append(Visita(p, t // 60, carga))
            rota.metros += metros[anterior][no]
            anterior = no
        if sequencia:
            t += int(segundos[anterior][0] * fator_tempo) + paradas[anterior - 1].descarga_min * 60
            rota.metros += metros[anterior][0]
        rota.volta_min = t // 60
        cap = veiculos[v].capacidade
        if cap is not None and carga > cap:
            avisos.append(f"{veiculos[v].nome}: {carga} marmitas, passa da capacidade ({cap})")
        rotas.append(rota)
    na_rota = {p for seq in ordem for p in seq}
    return Resultado(rotas, [i for i in range(len(paradas)) if i not in na_rota]), avisos
