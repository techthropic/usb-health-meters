# usb-health-meters

**[English](README.md)** · Español

**Lee tu glucómetro o tu flujómetro USB en Linux sin el programa del fabricante.** Lo conectas, y las lecturas quedan
guardadas en tu computador y aparecen en Home Assistant. Solo lee: nunca borra ni cambia nada en el aparato.

![Demostración: dos órdenes leen los aparatos simulados, y las lecturas aparecen en Home Assistant. Valores inventados.](docs/demo.gif)

## ¿Es lo que buscas?

- Tienes un **Accu-Chek Active** con puerto USB y quieres tus lecturas **en Linux, en CSV o JSON, o en Home
  Assistant**, sin SmartPix, el programa del
  fabricante para Windows.
- Tienes un **Microlife PF100** (flujo máximo y FEV1) y quieres descargarlo **sin Asthma Analyzer+**, que solo existe
  para Windows y Mac y **borra el aparato después de descargar**.
- Quieres saber cómo habla alguno de los dos por USB: los protocolos están escritos, en inglés, para el
  [Accu-Chek Active](docs/accu-chek-active-protocol.md) y el [PF100](docs/microlife-pf100-protocol.md).

No sirve para el Accu-Chek **Guide** (prueba [emogenet/accuchek](https://github.com/emogenet/accuchek)), ni para
aparatos Bluetooth o sensores continuos de glucosa.

> **No es un dispositivo médico.** No decidas un tratamiento con lo que veas aquí: revisa la pantalla del aparato y
> habla con tu médico.

## Probado con

| Aparato | ID USB | Estado |
|---|---|---|
| Accu-Chek Active, modelo GB, mg/dL | `173a:21cc` | ✅ un aparato, lecturas comparadas con su pantalla |
| Microlife PF100 | `04b4:5500` | ✅ un aparato; falta comparar las lecturas una por una con su pantalla |
| Accu-Chek Active en mmol/L | `173a:21cc` | ❓ sin probar |
| Microlife PF200 | desconocido | ❓ usa el mismo programa oficial, no se sabe más |
| Accu-Chek Guide | `173a:21d5` | ❌ registros distintos: se rechaza, para no mostrar valores errados |

**Estado: beta.** Probado con una unidad de cada aparato. En 24 sesiones grabadas, esta versión da las mismas lecturas y manda
los mismos bytes que el código anterior del que viene; con los dos aparatos conectados también dio las mismas lecturas. El arranque automático al
conectar un aparato aún no se ha probado con esta versión. Las grabaciones tienen datos de salud reales, así que no están aquí.

**¿Lo probaste con otro? [Cuéntalo](https://github.com/techthropic/usb-health-meters/issues/new?template=device-report.yml)**, haya funcionado o no.

## Qué trae

![Una lectura va del aparato, por USB, a tu computador con Linux, y de ahí a un archivo, a Home Assistant o a tu propio programa. Las órdenes de borrar, escribir o cambiar la hora nunca se mandan.](docs/how-it-works-es.png)

- **Automático**: conectas el aparato y ya. Un aviso dice cuándo terminó.
- **Tu archivo**: todas las lecturas, guardadas aunque limpies el aparato. Dos idénticas en el mismo minuto
  cuentan como una. Las fechas imposibles van a un archivo aparte.
- **Marcas de comida** del Accu-Chek Active: antes y después de comer.
- **[Un tablero de Home Assistant](docs/home-assistant.es.md)** listo para pegar, y gráficas con la fecha real de cada medición.
- **[Reenvío](docs/home-assistant.es.md#4-mandarlas-a-otro-programa)** a otro programa, sin perder lecturas.
- **Un simulador**, para probar todo sin aparato: `python3 tools/simulate.py accu-chek-active`.
- **[Lo que aprendimos y lo que no funcionó](docs/lessons.es.md)**, los dos protocolos, y
  [cómo agregar otro aparato](docs/adding-a-meter.md) (en inglés).

[![Tablero con glucosa y respiración. Valores inventados.](docs/dashboard-es.png)](docs/home-assistant.es.md)
[![Gráficas de glucosa y flujo máximo. Valores inventados.](docs/charts.png)](docs/home-assistant.es.md#3-gráficas-con-la-fecha-real)

## Instalar

Debian o Ubuntu, con Python 3.10 o posterior:

```bash
sudo apt install git pipx libusb-1.0-0 libnotify-bin
git clone https://github.com/techthropic/usb-health-meters
cd usb-health-meters
pipx install .
pipx ensurepath        # luego abre otra terminal, en esta misma carpeta
system/install.sh      # permiso para usar el aparato y lectura automática
```

`system/install.sh --show` muestra lo que instalaría sin cambiar nada; `--remove` lo desinstala, y
`pipx uninstall usb-health-meters` quita el programa. Tus lecturas se quedan.

## Usar

**Conecta el aparato.** (El PF100, además, enciéndelo.) Un aviso de escritorio dice cuándo puedes desconectarlo.

A mano:

```bash
usb-health-meters info accu-chek-active                   # modelo y reloj, sin lecturas
usb-health-meters read accu-chek-active                   # muestra y guarda
usb-health-meters read microlife-pf100 --format csv > flujo.csv
```

Tus lecturas quedan en `~/.local/share/usb-health-meters/`, un archivo por aparato, y nunca se borran de ahí, aunque
limpies el aparato.

**Home Assistant:** pon tu broker MQTT (el programa que le pasa los mensajes a Home Assistant) en `~/.config/usb-health-meters/mqtt.env` y los sensores aparecen solos:
[paso a paso](docs/home-assistant.es.md).

**La nuestra: Bitácora Health**, una plataforma abierta para tus datos de salud que corre en tu propio servidor, sin
servicios de terceros. Reúne estos aparatos con un reloj, una báscula inteligente, tus entrenamientos y tus objetivos.
Está en construcción y pronto estará en línea.

## Qué puede salir mal

- **El reloj del aparato.** Sin pilas se detiene o retrocede años, y las lecturas nuevas quedan con una fecha errada.
  El programa avisa si el reloj está desfasado, y pasa las lecturas con fecha imposible o en desorden a un archivo aparte,
  `<aparato>.set-aside.jsonl`. **No detecta todos los casos**: con la memoria vacía, una fecha errada parece tan buena como otra.
- **El PF100 comparte su ID USB con otros productos**, incluidos algunos tensiómetros. Si conectas uno, el programa le
  pide que se identifique, hasta por un minuto, y se detiene si la respuesta no es la de un PF100. Si tienes uno, borra
  las dos líneas del PF100 en `/etc/udev/rules.d/70-usb-health-meters.rules`.
- **Conectado, el PF100 ocupa un puerto `/dev/ttyUSB*`.** Desconéctalo antes de flashear un microcontrolador.
- **Antes de limpiar un aparato a mano**, comprueba que sus lecturas están en tu archivo.
- **No ajusta el reloj del aparato**, a propósito. Hazlo en el aparato.
- Las lecturas `Hi` y `Lo` y las pruebas de control se manejan como las documentaron otros: no hemos visto una real.

## Quién lo hace

> Una gota de tu sangre se vuelve un número. Desde ahí, el número le responde al programa de otro.

¿Qué poder tiene alguien cuando tu salud depende de una máquina que solo él entiende? Es una de las preguntas de **Techthropic**, un
canal documental sobre cómo la tecnología transforma la cultura, el poder, la economía y la vida diaria. Los primeros
documentales están en camino:
**[suscríbete en YouTube para ver el primero](https://www.youtube.com/@Techthropic)**.

También en [Instagram](https://www.instagram.com/techthropic) · [TikTok](https://www.tiktok.com/@techthropic) ·
[X](https://x.com/techthropic).

## Licencia y créditos

[MIT](LICENSE). Se apoya en el trabajo de [otras personas](CREDITS.md). Sin relación con Roche ni Microlife. Hecho con
la ayuda de un asistente de IA (Claude). Es un proyecto personal: los reportes son bienvenidos, sin plazos de respuesta.
