# Esteira Virtual

Aplicativo experimental para Windows que detecta esteiras Bluetooth Low Energy (BLE), inspeciona seus serviços e, quando compatíveis com **FTMS (Fitness Machine Service)**, recebe velocidade e distância em tempo real.

## Requisitos

- Windows 10/11 com Bluetooth BLE
- Python 3.10+
- Esteira ligada e com Bluetooth ativado

## Instalação

```powershell
py -m venv .venv
.venv\Scripts\Activate.ps1
pip install -r requirements.txt
```

## Uso

```powershell
python main.py scan
python main.py inspect "NOME_OU_IDENTIFICADOR"
python main.py monitor "NOME_OU_IDENTIFICADOR"
```

O comando `scan` procura dispositivos BLE por 12 segundos. `inspect` lista serviços e características do dispositivo escolhido. `monitor` tenta assinar notificações FTMS de dados da esteira (UUID 0x2ACD).

**Privacidade:** os identificadores Bluetooth são exibidos apenas no terminal; não são enviados para servidores.

## Limitações

Nem toda esteira suporta BLE ou FTMS. Algumas utilizam protocolos proprietários ou exigem pareamento/aplicativo do fabricante. O programa não controla a velocidade ou inclinação da esteira. O mapa virtual será implementado após validarmos os dados reais do equipamento. Uma esteira parada em casa não fornece coordenadas GPS; percursos serão simulados com base na distância.

## Próximos passos

1. Testar a descoberta BLE com a esteira ligada.
2. Confirmar a presença do serviço FTMS (0x1826) e da característica Treadmill Data (0x2ACD).
3. Implementar painel local com mapa virtual, histórico e distância percorrida.
