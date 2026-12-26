# Home Assistant y MQTT

[English](home-assistant.md) · Español

![Tablero con la última glucosa, el último flujo máximo y dos tablas con la fecha real de cada lectura. Valores inventados.](dashboard-es.png)

Probado con Home Assistant 2026.11.3 y aparatos simulados.

## 1. Conectarlo

Necesitas un **broker**, el programa que reparte los mensajes, y la integración MQTT de Home Assistant:
[su guía](https://www.home-assistant.io/integrations/mqtt/), en inglés, explica los dos.

```bash
mkdir -p ~/.config/usb-health-meters
cp system/mqtt.env.example ~/.config/usb-health-meters/mqtt.env
chmod 600 ~/.config/usb-health-meters/mqtt.env
nano ~/.config/usb-health-meters/mqtt.env      # tu broker, usuario y clave
usb-health-meters read accu-chek-active --mqtt
```

Aparece solo un dispositivo con estos sensores (los nombres salen en inglés):

| Aparato | Sensores |
|---|---|
| Accu-Chek Active | Glucose (mg/dL, con `meal` y `flag` como atributos), Measured at, Recent readings |
| Microlife PF100 | Peak flow (L/min), FEV1 (L), Measured at, Recent readings |

## 2. El tablero

Copia [`home-assistant/dashboard.es.yaml`](../home-assistant/dashboard.es.yaml)
([en inglés](../home-assistant/dashboard.yaml)). Solo usa tarjetas que ya trae Home Assistant, y dice **HI** o **LO**
cuando el aparato lo dijo, en vez de «desconocido».

## 3. Gráficas con la fecha real

![Dos gráficas: glucosa antes y después de comer, y flujo máximo, en treinta días. Valores inventados.](charts.png)

**El historial de Home Assistant pone cada lectura en el momento en que conectaste el aparato**, no cuando mediste. El
sensor «Recent readings» lleva las últimas 30 de tu archivo con su fecha real, aunque hayas limpiado el aparato.
[`home-assistant/charts.yaml`](../home-assistant/charts.yaml) las dibuja. Necesita
[ApexCharts Card](https://github.com/RomRider/apexcharts-card), de HACS. El archivo es una lista de dos tarjetas: pégalo en
el editor de configuración en bruto, debajo del `cards:` de una sección, o usa una sola tarjeta sin su primer guion.

## 4. Mandarlas a otro programa

[`home-assistant/forward-readings.yaml`](../home-assistant/forward-readings.yaml) manda cada lectura a una dirección web:
tu diario, una base de datos. Probado con 200 lecturas de una vez, y llegaron las 200.

## 5. Probarlo sin aparato

```bash
pip install pyusb paho-mqtt      # dentro de un entorno virtual
python3 tools/simulate.py accu-chek-active --mqtt --host TU-BROKER-DE-PRUEBA
python3 tools/simulate.py accu-chek-active --clean --host TU-BROKER-DE-PRUEBA
```

Agrega `--user NOMBRE` si el broker lo pide. Usa un broker de prueba: en el real, una lectura inventada reemplazaría la última tuya.

## Tópicos

| Tópico | Contenido |
|---|---|
| `usb-health-meters/<aparato>/reading` | un mensaje por lectura guardada, QoS 1, sin retener |
| `usb-health-meters/<aparato>/latest` | solo la más nueva, QoS 1, retenido |
| `usb-health-meters/<aparato>/recent` | `{"readings": […]}`, las últimas 30, QoS 1, retenido |

```json
{"device": "accu-chek-active", "measured_at": "2026-01-01T07:30:12+01:00", "glucose_mg_dl": 100, "meal": "before_meal"}
{"device": "microlife-pf100", "measured_at": "2026-01-01T07:30:00+01:00", "pef_l_min": 350, "fev1_l": 2.25}
```

- `measured_at` es cuándo se **midió**. El aparato no tiene zona horaria, así que lleva la de este computador.
- **Toda la memoria se manda en cada conexión**, más lo que antes no se pudo enviar. Quien la guarde descarta las repetidas por aparato, hora local y valores.
- `meal`: `before_meal` o `after_meal`, solo si marcaste la lectura en el aparato.
- `flag`: `high` o `low` cuando la pantalla dijo Hi o Lo. Entonces `glucose_mg_dl` es `null`: no hay número que mostrar.
- `latest` nunca retrocede, y no se mueve después de una descarga incompleta.

## Son datos de salud

`latest` y `recent` quedan en el broker, y los puede leer cualquiera que entre en él. Todavía no hay TLS: úsalo dentro de
tu red, con usuario y clave.
