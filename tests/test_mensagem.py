"""Mensagem do WhatsApp. Rodar: .venv\\Scripts\\python.exe tests\\test_mensagem.py"""

import sys
from datetime import date
from pathlib import Path
from urllib.parse import unquote

sys.path.insert(0, str(Path(__file__).parents[1]))
from mensagem import Entrega, link_whatsapp, mensagem  # noqa: E402

BASE = (-18.92, -48.21)


def test_mensagem_de_um_carro():
    entregas = [
        Entrega("CAPS Norte", "Rua A, 10", -18.90, -48.27, 11 * 60),
        Entrega("UAI Roosevelt", "Av. Cesário Crosara, 4000", -18.89, -48.28, 11 * 60 + 20, janela=(0, 12 * 60)),
        Entrega("Irusvil", None, -18.88, -48.29, 11 * 60 + 30, janela=(11 * 60 + 30, 24 * 60 - 1),
                espera_min=5, obs="Entrar pelo portão lateral"),
    ]
    txt = mensagem("Almoço", date(2026, 12, 2), "Hyundai HR 01", 10 * 60 + 45, entregas, BASE)
    assert "ROTA DE ENTREGA — ALMOÇO" in txt and "Data: 02/12/2026" in txt
    assert "Veículo: Hyundai HR 01" in txt and "Saída prevista: 10h45" in txt
    assert txt.index("1ª ENTREGA — CAPS Norte") < txt.index("2ª ENTREGA — UAI Roosevelt") < txt.index("3ª ENTREGA — Irusvil")
    assert "Previsão de chegada: 11h20" in txt
    assert "Recebimento somente após 11h30." in txt and "Recebimento somente até 12h00." in txt
    assert "aguardar 5 min" in txt and "portão lateral" in txt and "Endereço: não cadastrado" in txt
    assert txt.count("https://www.google.com/maps/dir/") == 4  # 3 paradas + rota completa
    assert "Total: 3 unidades." in txt


def test_link_whatsapp_leva_o_texto_inteiro():
    txt = mensagem("Jantar", date(2026, 12, 2), "Fiorino 1", 17 * 60, [Entrega("UCCI", "Rua B", -18.88, -48.24, 17 * 60 + 9)], BASE)
    url = link_whatsapp(txt)
    assert url.startswith("https://wa.me/?text=") and " " not in url
    assert unquote(url.removeprefix("https://wa.me/?text=")) == txt
    assert "Total: 1 unidade." in txt


if __name__ == "__main__":
    test_mensagem_de_um_carro()
    test_link_whatsapp_leva_o_texto_inteiro()
    print("ok")
