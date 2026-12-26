# Lo que aprendimos, y lo que no funcionó

[English](lessons.md) · Español

Todo esto costó tiempo. Está escrito para quien arregle esto, agregue un aparato o pelee con uno parecido. El formato de
los bytes está en las páginas del [Accu-Chek Active](accu-chek-active-protocol.md) y del
[PF100](microlife-pf100-protocol.md), en inglés.

## Accu-Chek Active

| Qué probamos | Qué pasó |
|---|---|
| Mandar el primer mensaje | El medidor responde `E6 00 00 02 00 00` (aborto) o nada. **La conversación la empieza él**; el computador espera el `E2 00` |
| Las órdenes de los Accu-Chek viejos, de infrarrojo (`01`, `0B`, `0D`, `C`…) | Silencio y tiempos agotados. Este modelo habla otra cosa |
| Tomar cualquier respuesta como éxito | Un script viejo celebraba el mensaje de aborto. Hay que mirar *qué* respondió |
| Posiciones copiadas del Accu-Chek Guide | Glucosas creíbles y erradas: sus registros son de 12 bytes y estos de 10 |
| Pasar por el programa oficial | Sirve: SmartPix (Windows) genera un PDF y se le puede sacar el texto. Exige Windows y una persona cada vez |
| Encontrar la marca del asterisco | Está en la pantalla y en ninguno de los cuatro segmentos que manda por USB |

- **Para saber qué significa un código, cambia una sola cosa en el aparato y descarga otra vez.** Así salieron las marcas de
  comida: marcar una lectura, descargar y comparar con la pantalla.
- Después de una sesión, el medidor puede ignorar la siguiente durante unos segundos. No está dañado.
- No mide mientras tiene el cable conectado (manual). Desconéctalo primero.
- Al cambiar la pila conserva las lecturas (manual), pero el reloj puede volver en otro año.

## Microlife PF100

| Qué probamos | Qué pasó |
|---|---|
| Escribir en `/dev/ttyUSB0` | Linux ofrece un puerto serial, pero el aparato no habla así. Son reportes de interrupción |
| Repetir bytes copiados de una captura de USBPcap | Traían la cabecera del propio USBPcap, que no es parte del mensaje |
| Leer todos los bytes de cada reporte | El final es sobra de mensajes anteriores. Solo vale la cantidad que dice el primer byte |
| Un límite de 3 segundos para la descarga | Bien con pocas lecturas; fallaba desde unas 120. El límite va sobre el *silencio*, no sobre el total |

- **Lo que hace el programa oficial**, visto en una captura: ping, ping, `4a`, descarga, reloj, ping. Unos 7,5 segundos
  después, por su cuenta, escribe el mejor valor y **borra el aparato**.
- **Cómo se encontró:** el programa oficial en una máquina virtual con Windows, grabando el tráfico USB. Bastó una sesión
  corta. Si lo haces, ten en cuenta que la captura contiene tus lecturas y que el programa va a vaciar el aparato.
- Una lectura por encendido, el mejor soplido (manual). Para guardar tres por separado, apágalo y enciéndelo entre uno y
  otro. Aun así hemos visto registros idénticos en el mismo minuto, y no sabemos por qué.
- **Limpiarlo a mano** (manual): mantén las dos flechas de memoria 5 segundos y suelta; mientras `clr` parpadea, unos 3
  segundos, **ON/OFF borra todo**. Las dos flechas otra vez borran solo la última lectura.
- Sin pilas conserva las lecturas pero no la hora, y no mide hasta que ajustes el reloj.
- Aparece como un puerto `ttyUSB`. Un programa que flashea microcontroladores podría elegirlo: desconéctalo antes.

## Los relojes mienten

La peor falla no es un error: es una fecha errada que parece buena. Un aparato que se quedó sin energía le pone a la
lectura de hoy una fecha de hace años.

- La memoria va de la más vieja a la más nueva, así que una fecha anterior a la previa es imposible. Esa lectura se aparta.
- Una fecha en el futuro también se aparta, y **sigue** apartada cuando llega ese día: sigue errada, y sacaría todas las
  lecturas buenas que vienen después.
- Corregir el reloj después **no** corrige las lecturas ya tomadas.
- Con la memoria vacía no hay con qué comparar, y ningún programa puede saberlo.
- El aparato no sabe de zonas horarias. Si la zona es parte de lo que identifica una lectura, viajar duplica todo tu
  historial.

## Números que no son números

- **Hi y Lo no son valores.** Algunos programas guardan 601 y 9 en su lugar, y luego un promedio o una alarma los usa. Aquí
  viajan como `null` más una marca.
- `3 + 28/100` es `3.2800000000000002` en un computador. Se arma como `328/100`, o la misma lectura puede parecer dos.

## MQTT y Home Assistant

- **Una lectura está enviada cuando el broker la confirma**, no cuando el programa lo dice. Los brokers se reinician.
- Toda la memoria sale en cada conexión. Parece un desperdicio, y es lo que hace que todo se recupere solo.
- Una automatización con `mode: queued` se detiene en 10 por defecto. Llegan doscientas lecturas de una vez y **las demás
  desaparecen sin error**. Pon `max`.
- No pases los números por una plantilla: `100` puede llegar como `"100"` o `100.0`, y un programa estricto lo rechaza.
- **Sin `state_class`**: las estadísticas guardarían la lectura de la semana pasada en el día de hoy.
- La gráfica normal del historial hace lo mismo. Para fechas reales está el tópico `recent`: mira
  [el tablero](home-assistant.es.md).
- En las plantillas del tablero, un campo ausente necesita `| default('')`: sin eso la tarjeta entera salía vacía, sin nada en el
  registro.
- Mosquitto guarda en disco los mensajes retenidos cada cierto tiempo. Un corte de luz justo después de medir puede perder
  `latest`; por eso se manda otra vez en cada conexión.

## Lo que no sabemos

- Cómo viaja un **Hi** en el PF100, y si un **Hi** o **Lo** real del Accu-Chek coincide con lo que otros documentaron.
- Cómo se ve una prueba con solución de control en el Accu-Chek Active.
- Cómo manda el PF100 una memoria que ya dio la vuelta (más de 240 lecturas).
- Qué significan `4a` y el `00 20 56` del ping en el PF100.
- Si un medidor en mmol/L sigue mandando mg/dL.

Si tienes la respuesta a alguna, [cuéntanos](https://github.com/techthropic/usb-health-meters/issues).
