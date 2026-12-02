"""Acesso aos serviços gratuitos do OpenStreetMap.

- Nominatim (endereço -> coordenadas): no máximo 1 pedido por segundo,
  User-Agent próprio, guardar o resultado.
  https://operations.osmfoundation.org/policies/nominatim/
- OSRM (servidor público de demonstração): uso leve, 1 pedido por segundo.
  https://github.com/Project-OSRM/osrm-backend/wiki/Demo-server
"""

import json
import time
from urllib.error import HTTPError
from urllib.parse import urlencode
from urllib.request import Request, urlopen

NOMINATIM = "https://nominatim.openstreetmap.org/search"
AGENTE = "roteirizacao-lcp/0.1 (uso interno)"
CAIXA_UBERLANDIA = "-48.45,-18.75,-48.10,-19.10"  # oeste, norte, leste, sul

_ultimo_pedido = 0.0


def pedir_json(url: str):
    """GET com User-Agent próprio e no máximo 1 pedido por segundo."""
    global _ultimo_pedido
    espera = 1.1 - (time.monotonic() - _ultimo_pedido)
    if espera > 0:
        time.sleep(espera)
    try:
        with urlopen(Request(url, headers={"User-Agent": AGENTE}), timeout=30) as r:
            return json.load(r)
    except HTTPError as erro:
        try:  # o OSRM explica o erro no corpo da resposta
            return json.load(erro)
        except ValueError:
            raise erro from None
    finally:
        _ultimo_pedido = time.monotonic()


def buscar(endereco: str) -> tuple[float, float] | None:
    """Devolve (lat, lon) do endereço dentro de Uberlândia, ou None se não achar."""
    params = urlencode({
        "q": f"{endereco}, Uberlândia, MG",
        "format": "jsonv2",
        "limit": 1,
        "countrycodes": "br",
        "viewbox": CAIXA_UBERLANDIA,
        "bounded": 1,
    })
    achados = pedir_json(f"{NOMINATIM}?{params}")
    return (float(achados[0]["lat"]), float(achados[0]["lon"])) if achados else None
