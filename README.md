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

O painel recebe dados FTMS por WebSocket local. O mapa agora usa **MapLibre GL JS** com alternância **2D/3D**, câmera que segue o marcador e qualidade gráfica média/baixa (configuração inicial para Ryzen 5 4600G com 16 GB RAM). Clique em **Escolher origem e destino** e selecione dois pontos no mapa para solicitar uma rota **pedestre** ao Valhalla via proxy local Python. O perfil de carro não é utilizado como alternativa automática. A disponibilidade e precisão dos caminhos dependem dos dados OpenStreetMap. O cronômetro é estimado enquanto a página permanece aberta. O painel mostra porcentagem e distância restante, desenha em verde o trecho concluído e oferece três modos de câmera: panorâmica, próxima e primeira pessoa orientada pela geometria do percurso. O histórico é persistido no servidor Python em SQLite. O histórico agora é salvo no banco SQLite `historico.db` na raiz do clone, independentemente do navegador. Faça backup desse arquivo. Ele está no `.gitignore` e não é enviado ao GitHub. O botão Salvar caminhada registra data, rota, distância, duração e geometria do percurso; não há salvamento automático. A geometria 3D dos prédios depende da cobertura do provedor de mapa; não são imagens de Street View. Serviços externos exigem internet. O servidor escuta somente em `127.0.0.1`, sem expor dados Bluetooth à rede.

## Limitações e segurança

- Os percursos são linhas de demonstração sobre o mapa, não rotas verificadas para pedestres. O sistema não sabe sua posição geográfica real.
- A distância virtual é calculada a partir da diferença entre o valor atual e a leitura inicial. Reinícios da contagem da esteira podem reiniciar o progresso.
- Não existe controle remoto de velocidade, inclinação ou motor.
- Ainda não foram implementados histórico em banco de dados, download offline ou Street View. O histórico atual é local ao computador e fica no banco SQLite. O roteamento pedestre depende da disponibilidade do servidor público Valhalla.
- O código precisa ser testado no Windows com o equipamento real; a conectividade foi confirmada pelo usuário com a versão de diagnóstico.
- Não há autenticação no painel, que deve permanecer acessível apenas localmente.

## Próximos passos

1. Validar o painel em movimento.
2. Melhorar a precisão dos dados FTMS e o tratamento de reinicializações.
3. Validar o modo 3D e as rotas pedestres no Windows; depois adicionar histórico de sessões e mapas offline por região.


## Relevo 3D (experimental)

O painel oferece o botão **Relevo** para ativar terreno 3D no MapLibre, com exagero vertical de 1×, 1,5× ou 2×. O terreno utiliza tiles raster DEM com codificação Terrarium de `https://s3.amazonaws.com/elevation-tiles-prod/terrarium/{z}/{x}/{y}.png` (AWS Terrain Tiles / Mapzen), e exige internet. O modo 2D desliga o terreno sem perder a preferência para quando o 3D for reativado. Os dados de altitude são aproximados, variam em resolução e não devem ser usados para segurança ou navegação real. A inclinação física da esteira não é controlada. A implementação ainda precisa ser validada no navegador do usuário.

## Mapa híbrido com imagens reais (padrão)

O seletor **Mapa** inicia em **Híbrido** (imagens aéreas MapTiler Satellite + rótulos e vias vetoriais OpenFreeMap). Também oferece **Satélite** e **Ruas**. A integração requer uma chave MapTiler criada pelo próprio usuário, conforme as condições de uso e cotas do provedor. Sem chave, o aplicativo usa o mapa de ruas OpenFreeMap e exibe um aviso, sem recorrer a serviços de imagens não autorizados.

Crie sua chave em https://cloud.maptiler.com/ e configure-a antes de iniciar o servidor, por exemplo no PowerShell:

```powershell
$env:MAPTILER_API_KEY="SUA_CHAVE_MAPTILER"
python dashboard.py --device "BA:33:DD:19:E8:CF"
```

A chave é lida no servidor local e enviada ao navegador para carregar as imagens; **não é uma credencial secreta** nesse modelo. Restrinja o uso da chave no painel do provedor, respeite limites do plano e não a adicione ao Git. Atribuições de MapTiler, OpenFreeMap e OpenStreetMap devem permanecer visíveis. Imagens são transmitidas pela internet e não são baixadas para uso offline. Consulte https://www.maptiler.com/terms/ e https://www.maptiler.com/copyright/.

A opção **Relevo** continua desligada por padrão e pode ser ativada no modo 3D. Rotas pedestres, leitura FTMS e histórico em `historico.db` permanecem independentes do estilo do mapa.


### Sobreposição de ruas no satélite

No modo **Híbrido** ou **Satélite**, marque **Sobrepor linhas de rua** para desenhar vias vetoriais OpenFreeMap sobre as imagens MapTiler. O controle oferece intensidades **Discretas**, **Normais** e **Fortes**. As linhas ficam desligadas quando a opção é desmarcada; no modo **Ruas**, o mapa vetorial original já apresenta as vias. As linhas da rota pedestre e do percurso concluído permanecem acima da sobreposição. A precisão das linhas depende dos dados cartográficos e do alinhamento das imagens.


### Busca mundial de cidades e edifícios 3D

O campo **Buscar cidade** utiliza a API de geocodificação MapTiler com a mesma chave `MAPTILER_API_KEY` do mapa híbrido. Digite uma cidade (preferencialmente com país) e pressione Enter ou **Buscar**. O mapa se desloca até o primeiro resultado, sem alterar a rota ativa; em seguida, use **Escolher origem e destino** para criar uma rota pedestre na região. A busca exige internet e está sujeita à cobertura e aos limites do plano MapTiler.

A caixa **Prédios 3D** permite exibir ou ocultar as extrusões dos edifícios independentemente do relevo e do estilo do mapa. Desmarcar pode melhorar a visibilidade das imagens aéreas e o desempenho. O controle 2D/3D continua disponível.


### Qualidade Alta (experimental)

O seletor **Qualidade** agora inclui **Alta** além de **Média** e **Baixa**. O modo Alta reduz a inclinação da câmera de acompanhamento (aproximadamente 48° em primeira pessoa, 45° em panorâmica) e evita zoom excessivo, para reduzir a ampliação e o borrão das imagens de satélite. A renderização do mapa utiliza antialiasing. A camada raster usa interpolação linear. Essas mudanças não aumentam a resolução nativa das imagens MapTiler; a nitidez real depende da cobertura da região. Teste o desempenho na GPU integrada Ryzen 5 4600G e use Média ou Baixa se necessário.


## Seletor de provedores de mapas

O campo **Provedor** oferece MapTiler, Mapbox e OpenFreeMap (somente ruas). A preferência fica no localStorage do navegador. O registro `providers` em `web/index.html` centraliza URL, atribuição e verificação de token, permitindo adicionar/remover provedores sem alterar o rastreamento Bluetooth, o roteamento pedestre ou o banco SQLite. O estilo Híbrido usa ruas OpenFreeMap sobre a imagem aérea selecionada. Sem chave, o mapa de ruas permanece disponível.

Para habilitar Mapbox, configure um **token público** (prefixo `pk.`) no PowerShell antes de iniciar:

```powershell
$env:MAPBOX_ACCESS_TOKEN="SEU_TOKEN_PUBLICO_MAPBOX"
$env:MAPTILER_API_KEY="SUA_CHAVE_MAPTILER"
python dashboard.py --device "BA:33:DD:19:E8:CF"
```

A chave é exposta ao navegador por `/api/map-config` para carregamento dos tiles; nunca use token secreto (`sk.`) nesse campo. Restrinja o token público no painel Mapbox. **Mapbox tem franquias e possíveis cobranças conforme a conta e o uso**: verifique as condições do plano, não habilite faturamento se não desejar cobrança, e monitore o consumo. A qualidade das imagens varia por região. A integração ainda requer teste no navegador local.


## PE3D: ortoimagem local sem cobrança por tiles

O seletor **Provedor > PE3D (arquivo local)** lê `mapas/pe3d.mbtiles` pelo servidor local, sem token. Para gerar a partir do ZIP do PE3D:

```powershell
pip install rasterio pillow
python convert_pe3d.py "SB-24-Z-D-VI-4-SO-C-IV.zip" "mapas/pe3d.mbtiles"
python dashboard.py --device "BA:33:DD:19:E8:CF"
```

Alternativamente, copie um MBTiles já convertido para `mapas/pe3d.mbtiles`. O arquivo não deve ser versionado no GitHub (pode ser grande). O conversor gera tiles JPEG zoom 12–17. A ortoimagem cobre **somente a quadrícula baixada**, não o planeta; fora da área o mapa vetorial de ruas continua visível. A foto local funciona offline, mas a base OpenFreeMap, busca de cidades e roteamento Valhalla ainda exigem internet. Após copiar o MBTiles, reinicie o servidor e atualize o navegador. Respeite as condições de uso e atribuição do PE3D.
