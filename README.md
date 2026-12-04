# Roteirizador de Entregas

Sistema web para **planejar as rotas diárias de entrega** de uma cozinha industrial que distribui refeições para cerca de 26 unidades de saúde e assistência em Uberlândia-MG, com uma frota pequena e heterogênea.

Ele resolve um **problema de roteamento de veículos (VRP)** com janelas de horário, limite de capacidade e horários de saída diferentes por veículo, mostra as rotas no mapa e deixa o planejador **ajustar tudo arrastando as paradas**, vendo na hora o impacto nos horários de chegada.

> *Delivery route planner for a meal distribution operation: a capacitated VRP with time windows and per-vehicle departure times, solved with Google OR-Tools, with an interactive drag-and-drop board and WhatsApp-ready route messages. Built with Python and Streamlit.*

![Resultado do planejamento: indicadores, regras quebradas e rotas no mapa](docs/resultado-mapa.png)

## O problema

A rota de entregas era montada de cabeça e repetida todos os dias. Na prática ela precisa mudar com frequência:

- os veículos ficam indisponíveis (manutenção, imprevistos);
- cada unidade recebe em uma **janela de horário** definida pela instituição gestora (ex.: *10:00–10:20*), diferente no almoço e no jantar;
- os veículos têm **capacidades diferentes** e **saem em horários diferentes**;
- nem sempre a rota mais curta é viável, então o planejador precisa **testar alternativas** rapidamente.

## Funcionalidades

**Otimização**
- Distribui as unidades entre os veículos e define a ordem de entrega (VRP com Google OR-Tools).
- Respeita janelas de horário, limite de unidades e de marmitas por veículo, tempo de descarga, saída e retorno à base.
- Duas prioridades: **terminar mais cedo** (equilibra os veículos) ou **rodar menos km**.
- Quando não dá para atender tudo, **explica o motivo** de cada unidade que ficou de fora (frota insuficiente, horário impossível, não cabe em nenhum veículo), em vez de gerar uma rota inválida.

**Planejamento manual**
- Quadro com uma coluna por veículo: **arraste** (mouse ou toque) as unidades para mudar a ordem ou trocar de veículo.
- Horários, quilometragem e mapa são **recalculados a cada mudança**.
- Os indicadores mostram a **diferença em relação à rota sugerida** pelo otimizador.
- Cartões em vermelho quando a chegada fica fora da janela da unidade ou o veículo passa do limite.

![Quadro de arrastar com horários de chegada e conflitos destacados](docs/quadro-arrastar.png)

**Operação do dia a dia**
- Turnos de **almoço e jantar** com horários de recebimento por turno e por dia da semana.
- **Rotas padrão** reutilizáveis (ex.: *Almoço — segunda a sexta*): abrem sozinhas no dia certo, e alterações do dia **não modificam o modelo** salvo, a menos que o usuário peça.
- **Recalcular mantendo a rota**: ao tirar um veículo, só as unidades dele são redistribuídas.
- **Mensagem para o motorista** pronta para o WhatsApp, com a ordem das entregas, horários previstos, restrições e links do Google Maps (sem API paga).

![Tela de planejamento em três passos](docs/planejamento.png)

## Como funciona

```
Cadastro (SQLite) ──► Matriz de tempos e distâncias (OSRM, em cache)
                                   │
                                   ▼
             Otimizador VRP (OR-Tools) ──► Rotas sugeridas
                                   │
        Ajuste manual (quadro) ◄───┴───► Avaliação das regras
                                   │
                    Mapa (Folium) · Mensagem do WhatsApp
```

| Camada | Arquivo | Responsabilidade |
|---|---|---|
| Interface | `app.py`, `app_pages/` | Páginas Streamlit: planejamento, cadastros, mapa |
| Quadro interativo | `quadro.py` | Componente próprio (Streamlit Custom Components v2) de arrastar e soltar |
| Otimização | `otimizador.py` | Modelo VRP: janelas de tempo, capacidades, saídas por veículo, motivos de inviabilidade; avaliação de rotas manuais |
| Distâncias | `distancias.py`, `geo.py` | Matriz e geometria das rotas pelo OSRM, geocodificação pelo Nominatim, com cache no banco |
| Dados | `db.py` | SQLite com migrações automáticas que preservam os dados existentes |
| Mensagens | `mensagem.py` | Texto da rota de cada veículo e links do WhatsApp e Google Maps |

### Decisões técnicas

- **Otimização clássica em vez de IA generativa.** Para ~26 paradas e 5 veículos, o OR-Tools encontra boas soluções em segundos, de forma determinística e sem custo por uso.
- **Custo zero de infraestrutura.** Mapas do OpenStreetMap, rotas pelo OSRM e geocodificação pelo Nominatim, todos gratuitos. A matriz de distâncias é calculada uma vez e guardada, então o serviço externo quase não é usado.
- **Roda em qualquer PC Windows sem permissão de administrador.** O `iniciar.bat` usa o [uv](https://github.com/astral-sh/uv) para criar o ambiente com versões fixas.
- **Restrições obrigatórias têm prioridade sobre a distância.** Unidades impossíveis entram como "opcionais com penalidade alta" e saem do plano com a explicação, em vez de quebrar a otimização.

## Como rodar

Requisitos: Windows, internet na primeira execução.

```bat
git clone https://github.com/hugo808ts/roteirizador-de-entregas.git
cd roteirizador-de-entregas
iniciar.bat
```

O app abre em `http://localhost:8501`. Em outros sistemas:

```bash
uv venv && uv pip install -r requirements.txt
.venv/bin/python -m streamlit run app.py
```

Na primeira vez, cadastre a empresa (ponto de saída), os veículos e as unidades. As posições podem ser buscadas pelo endereço e corrigidas com um clique no mapa.

## Testes

```bash
python tests/test_otimizador.py      # regras do VRP: capacidade, janelas, saídas por veículo, motivos
python tests/test_horarios_modelos.py # horários por turno e dia, migração do banco, rotas padrão
python tests/test_mensagem.py        # mensagem do WhatsApp
python tests/test_cenarios_tela.py   # 10 cenários operacionais executando a tela de verdade (AppTest)
```

Os cenários de tela cobrem, entre outros: unidade que não aceita entrega antes de um horário, horários diferentes de almoço e jantar, veículo em manutenção, frota insuficiente, compartilhamento pelo WhatsApp, carregamento de rota padrão, alteração temporária sem mudar o modelo e reotimização após retirar um veículo.

## Tecnologias

Python 3.14 · Streamlit 1.68 · Google OR-Tools · Folium / Leaflet · OSRM · Nominatim · SQLite · Pandas

## Limitações conhecidas

- Os tempos de deslocamento não consideram trânsito em tempo real. Há um **fator de trânsito** ajustável.
- O servidor público do OSRM é para uso leve. Em produção, o ideal é hospedar uma instância própria.
- O link de rota completa do Google Maps aceita até 9 paradas por veículo.

## Licença

[MIT](LICENSE)
