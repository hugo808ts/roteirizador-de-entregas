"""Mensagem de texto da rota de um carro, pronta para o WhatsApp (sem API paga).

O botão abre https://wa.me/?text=... : no celular abre o app, no PC abre o WhatsApp Web,
e a pessoa escolhe o contato do motorista.
"""

from dataclasses import dataclass
from datetime import date
from urllib.parse import quote, urlencode


@dataclass
class Entrega:
    nome: str
    endereco: str | None
    lat: float
    lon: float
    chegada_min: int
    janela: tuple[int, int] | None = None  # minutos desde 0h
    espera_min: int = 0
    obs: str | None = None


def _h(minutos: int) -> str:
    return f"{minutos // 60}h{minutos % 60:02d}"


def link_maps(lat: float, lon: float) -> str:
    return "https://www.google.com/maps/dir/?" + urlencode({"api": 1, "destination": f"{lat:.6f},{lon:.6f}"})


def link_rota_completa(base: tuple[float, float], entregas: list[Entrega]) -> str | None:
    """Rota inteira no Google Maps, saindo e voltando da empresa. O link aceita até 9 paradas."""
    if not entregas or len(entregas) > 9:
        return None
    return "https://www.google.com/maps/dir/?" + urlencode({
        "api": 1,
        "origin": f"{base[0]:.6f},{base[1]:.6f}",
        "destination": f"{base[0]:.6f},{base[1]:.6f}",
        "waypoints": "|".join(f"{e.lat:.6f},{e.lon:.6f}" for e in entregas),
        "travelmode": "driving",
    })


def _restricao(janela: tuple[int, int] | None) -> str | None:
    if not janela:
        return None
    ini, fim = janela
    if ini > 0 and fim < 24 * 60 - 1:
        return f"Recebe somente entre {_h(ini)} e {_h(fim)}."
    if ini > 0:
        return f"Recebimento somente após {_h(ini)}."
    if fim < 24 * 60 - 1:
        return f"Recebimento somente até {_h(fim)}."
    return None


def mensagem(turno: str, dia: date, veiculo: str, saida_min: int, entregas: list[Entrega],
             base: tuple[float, float], obs_geral: str | None = None) -> str:
    linhas = [
        f"🚚 *ROTA DE ENTREGA — {turno.upper()}*",
        f"📅 Data: {dia:%d/%m/%Y}",
        f"🚘 Veículo: {veiculo}",
        f"🕐 Saída prevista: {_h(saida_min)}",
    ]
    if obs_geral:
        linhas.append(f"📝 {obs_geral}")
    for n, e in enumerate(entregas, start=1):
        linhas += ["", f"*{n}ª ENTREGA — {e.nome}*"]
        linhas.append(f"📍 Endereço: {e.endereco or 'não cadastrado'}")
        linhas.append(f"🕐 Previsão de chegada: {_h(e.chegada_min)}")
        if e.espera_min:
            linhas.append(f"⏳ Chega antes: aguardar {e.espera_min} min para entregar.")
        if aviso := _restricao(e.janela):
            linhas.append(f"⚠️ {aviso}")
        if e.obs:
            linhas.append(f"📝 {e.obs}")
        linhas.append(f"🗺️ {link_maps(e.lat, e.lon)}")
    linhas += ["", f"*Total: {len(entregas)} unidade{'s' if len(entregas) != 1 else ''}.*"]
    if completa := link_rota_completa(base, entregas):
        linhas.append(f"🧭 Rota completa no mapa: {completa}")
    return "\n".join(linhas)


def link_whatsapp(texto: str) -> str:
    return "https://wa.me/?text=" + quote(texto)
