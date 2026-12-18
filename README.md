# Esteira Virtual

Aplicativo experimental para Windows com comunicação Bluetooth Low Energy (BLE), leitura FTMS e painel de caminhada virtual em mapa interativo.

## Equipamento identificado nos testes

| Propriedade | Valor confirmado |
|---|---|
| Nome anunciado no BLE | `FS-100863` |
| Identificador BLE observado | `BA:33:DD:19:E8:CF` (pode variar) |
| Serviço FTMS | `00001826-0000-1000-8000-00805f9b34fb` |
| Característica Treadmill Data | `00002acd-0000-1000-8000-00805f9b34fb` (notify) |
| Flags observadas | `0x058c` |
| Velocidade observada | 0,0 a 6,5 km/h |
| Distância observada | 0 a 14 metros |
| Marca e modelo comercial | Ainda não confirmados |

O Windows também mostrou um dispositivo chamado `DP` com perfil de áudio/microfone; **não foi demonstrado que ele seja o mesmo dispositivo BLE**.

### Serviços e características descobertos

```text
1800 Generic Access
  2A00 read
180A Device Information
  2A51 read
  2A5D read
  2A25 read
  2A23 read
  2A46 read
  2A29 read
  2A24 read
  2A27 read
  2A28 read
FFF0 Proprietário
  FFF1 notify
  FFF2 write-without-response
1826 Fitness Machine Service
  2ACC read
  2ACD notify
  2AD3 notify,read
  2ADA notify
  2AD9 indicate,write
  2AD4 read
  2AD6 read
  2AD8 read
  2AD7 read
```

Todos os UUIDs curtos acima correspondem ao formato Bluetooth `0000XXXX-0000-1000-8000-00805f9b34fb`. A presença de características de escrita **não autoriza seu uso para controlar a esteira**: este projeto apenas lê dados.

### Leituras reais observadas

```text
flags=0x058c speed=0.0 km/h distance=0 m
flags=0x058c speed=1.0 km/h distance=0 m
flags=0x058c speed=1.2 km/h distance=0 m
flags=0x058c speed=1.4 km/h distance=0 m
flags=0x058c speed=3.0 km/h distance=1 m
flags=0x058c speed=5.0 km/h distance=2 m
flags=0x058c speed=5.2 km/h distance=3 m
flags=0x058c speed=6.5 km/h distance=5 m
flags=0x058c speed=6.5 km/h distance=6 m
flags=0x058c speed=6.5 km/h distance=8 m
flags=0x058c speed=6.5 km/h distance=10 m
flags=0x058c speed=6.5 km/h distance=12 m
flags=0x058c speed=6.5 km/h distance=14 m
```

O valor das flags é um campo de bits do protocolo FTMS, não um código de erro. As leituras demonstram que velocidade e distância aumentam durante a caminhada.

## Requisitos

- Windows 10/11 com Bluetooth BLE
- Python 3.10+
- Esteira ligada, com Bluetooth ativado
- Internet para carregar o mapa OpenStreetMap e a biblioteca Leaflet no navegador

## Instalação

```powershell
git clone https://github.com/failfortestes2020/esteira.git
cd esteira
py -m venv .venv
.venv\Scripts\Activate.ps1
pip install -r requirements.txt
```

Se já clonou o projeto, execute `git pull` e depois `pip install -r requirements.txt`.

## Comandos de diagnóstico

```powershell
python main.py scan
python main.py inspect "BA:33:DD:19:E8:CF"
python main.py monitor "BA:33:DD:19:E8:CF"
```

## Painel com mapa virtual

```powershell
python dashboard.py --device "BA:33:DD:19:E8:CF"
```

Abra **http://127.0.0.1:8765** no navegador.

O painel recebe notificações FTMS via WebSocket local e move o marcador pela distância informada pela esteira. É possível reiniciar o progresso, selecionar dois percursos ilustrativos ou clicar em **Escolher origem e destino** para marcar dois pontos no mapa e calcular uma rota viária usando o serviço público OSRM (perfil de carro). O botão **Câmera** alterna o acompanhamento automático do marcador. O cronômetro estima o tempo em movimento enquanto a página está aberta. A rota personalizada exige acesso à internet e não é validada para pedestres. O servidor escuta somente em `127.0.0.1`, sem expor dados Bluetooth à rede.

## Limitações e segurança

- Os percursos são linhas de demonstração sobre o mapa, não rotas verificadas para pedestres. O sistema não sabe sua posição geográfica real.
- A distância virtual é calculada a partir da diferença entre o valor atual e a leitura inicial. Reinícios da contagem da esteira podem reiniciar o progresso.
- Não existe controle remoto de velocidade, inclinação ou motor.
- Ainda não foram implementados histórico persistente, roteamento específico para pedestres ou Street View.
- O código precisa ser testado no Windows com o equipamento real; a conectividade foi confirmada pelo usuário com a versão de diagnóstico.
- Não há autenticação no painel, que deve permanecer acessível apenas localmente.

## Próximos passos

1. Validar o painel em movimento.
2. Melhorar a precisão dos dados FTMS e o tratamento de reinicializações.
3. Substituir o roteamento viário por roteamento para pedestres e adicionar histórico de sessões.
