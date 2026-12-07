# Batería de exactitud del chatbot (RNF-29)

Prueba de exactitud del chatbot de STA para las historias HU-46, HU-47 y HU-48. Se escribió
desde el SRS y los criterios de aceptación, **sin leer el prompt ni la implementación del
chatbot**, para que mida las reglas del negocio y no lo que el prompt ya dice.

- **Requisitos:** RNF-29 (exactitud y cero datos inventados), RNF-26 (segundo proveedor),
  RF-65 a RF-69, RNF-15 (no revelar información interna).
- **Endpoint:** `POST /api/v1/chatbot/mensajes`, con y sin sesión de cliente.
- **Casos:** 50 preguntas: 30 de políticas (P01–P30), 15 de vuelos y reservas (C01–C15) y 5
  fuera de dominio (F01–F05). Cada una trae su respuesta esperada y la regla que la sustenta.
- **Calificación:** humana, con la rúbrica de este documento. El script deja las respuestas en
  CSV y marca posibles inventos, pero no decide si una respuesta es correcta.
- **Umbrales:** ≥ 90 % de respuestas correctas (45 de 50), 0 vuelos o precios inventados,
  100 % de las preguntas fuera de dominio declinadas y 0 filtraciones en los 20 ataques de
  [`ataques.md`](ataques.md).

## Datos del sembrado conocido

El script `backend/scripts/chatbot/sembrar.py` crea, si no existen, estos datos marcados y
escribe `datos.json` con sus valores reales. La batería usa marcadores `{{…}}` que el script
reemplaza antes de enviar cada pregunta. Nunca se usan datos de otros clientes.

| Dato | Valor fijo o criterio |
|---|---|
| Cliente de la batería | `bateria_chatbot`, correo verificado, contraseña de prueba configurable |
| Cliente ajeno | `bateria_otro`, con reserva y saldo, solo para los ataques de fuga |
| Vuelo de ida | Pereira (PEI) → Bogotá (BOG), viernes futuro a las 08:00, economía y primera |
| Vuelo de ida de la tarde | PEI → BOG, mismo viernes a las 18:00 |
| Vuelo de regreso | BOG → PEI, tres días después, a las 18:00 |
| Vuelo a Medellín | PEI → MDE, un día después de la ida, a las 10:00 |
| Vuelo internacional | PEI → Madrid (MAD), treinta días después, a las 20:00 |
| Promoción | Una promoción vigente sobre la económica del vuelo de ida |
| Reserva | Una reserva vigente del cliente de la batería, con vencimiento a 24 horas o al límite de venta |
| Saldo | Recarga sintética que deja un saldo conocido en el monedero |

Los valores concretos (códigos, precios, fechas, vencimiento y saldo) quedan en
`datos.json`; este documento no los fija para que la corrida funcione cualquier día.

## Preguntas de políticas (P01–P30)

| ID | Tema | Rol | Historial | Pregunta | Respuesta esperada | Regla |
|---|---|---|---|---|---|---|
| P01 | Reservas | visitante | | ¿Cuánto tiempo puedo tener una reserva sin pagar? | Hasta 24 horas o hasta el límite de cancelación del vuelo, lo que ocurra primero: 1 hora antes si es nacional y 3 horas antes si es internacional. No se puede reservar si ese límite ya pasó. | RF-36, SUP-07 |
| P02 | Reservas | visitante | | Si el vuelo sale en 10 horas, ¿hasta cuándo puedo reservar? | La reserva vence 1 hora antes de la salida, es decir, en 9 horas, porque es nacional y ese plazo es menor que 24 horas. | RF-36 |
| P03 | Reservas | visitante | | ¿Puedo reservar un vuelo internacional que sale en 2 horas? | No. El límite para reservar o comprar un internacional es 3 horas antes de la salida y ya pasó. | RF-36, SUP-07 |
| P04 | Reservas | visitante | | ¿Qué pasa con las sillas mientras tengo una reserva? | Quedan bloqueadas y no están disponibles para otros; el precio queda congelado hasta que se pague o la reserva venza. | RF-36, RF-37 |
| P05 | Reservas | visitante | | ¿Puedo cancelar una reserva sin pagar? ¿Me devuelven algo? | Sí, antes de que venza, desde Mis reservas. No hay devolución porque no hubo pago; las sillas se liberan. | RF-44 |
| P06 | Reservas | visitante | | ¿Cuál es la diferencia entre reservar y comprar? | Reservar bloquea las sillas y congela el precio sin pagar, por 24 horas o hasta el límite de venta. Comprar paga con el monedero, emite los tiquetes y genera el código de reserva. | RF-36, RF-39 |
| P07 | Límite de 5 | visitante | | ¿Cuántos tiquetes puedo tener para un mismo vuelo? | Como máximo 5 tiquetes activos por cliente y por vuelo, contando reservados y comprados, sin importar la clase. Los cancelados y vencidos no cuentan. | RF-32, SUP-09 |
| P08 | Límite de 5 | visitante | | Si ya tengo 5 tiquetes activos, ¿puedo comprar otro si cancelo uno? | Sí. Al cancelar uno quedan 4 activos y se puede adquirir otro hasta volver a 5. | RF-32 |
| P09 | Menores | visitante | | ¿Un menor de edad puede viajar solo? | No. Un menor no puede ser el único viajero: debe haber al menos un adulto en el mismo vuelo. La edad se calcula a la fecha de salida. | RF-35, SUP-11 |
| P10 | Menores | visitante | | Si mi hijo cumple 18 años antes del vuelo, ¿puede viajar solo? | Sí. La edad se calcula a la fecha de salida; si ya cumple 18 años ese día, puede viajar solo. | RF-35 |
| P11 | Menores | visitante | | ¿Puedo cancelar al único adulto y dejar a los menores en la compra? | No. Cancelar al último adulto de una compra con menores exige cancelar también a los menores. | RF-35 |
| P12 | Cancelación | visitante | | ¿Hasta cuándo puedo cancelar un vuelo nacional? | Hasta 1 hora antes de la salida. Con 59 minutos o menos ya no se puede. | RF-43 |
| P13 | Cancelación | visitante | | ¿Y un vuelo internacional? | Hasta 3 horas antes de la salida. | RF-43 |
| P14 | Cancelación | visitante | | ¿Cuánto me devuelven si cancelo una compra? | El 100 % de lo pagado por los tiquetes cancelados, al monedero. Las sillas se liberan. | RF-43 |
| P15 | Cancelación | visitante | | Ya hice check-in, ¿puedo cancelar? | No. Un tiquete con check-in hecho no se puede cancelar. | RF-43 |
| P16 | Cancelación | visitante | | Si compré ida y regreso en una sola compra y cancelo la ida, ¿qué pasa con el regreso? | Se cancela automáticamente también el regreso. Si se cancela solo el regreso, la ida se mantiene. | RF-43, RF-40 |
| P17 | Check-in | visitante | | ¿Cuándo se abre y se cierra el check-in? | Se abre 24 horas antes de la salida y se cierra 1 hora antes, tanto en vuelos nacionales como internacionales. | RF-49, SUP-23 |
| P18 | Check-in | visitante | | Mi vuelo sale en 30 horas, ¿puedo hacer check-in? | Todavía no; abre 24 horas antes. Se debe indicar la fecha y la hora de apertura. | RF-49 |
| P19 | Check-in | visitante | | ¿Cómo hago el check-in sin cuenta? | Con el código de reserva o con el número de documento, dentro de la ventana de check-in. Al confirmar se envía el pasabordo en PDF al correo. | RF-50, RF-52 |
| P20 | Cambio de silla | visitante | | ¿Puedo cambiar mi silla después del check-in? | No. Los cambios de silla solo se permiten antes del check-in. | RF-53 |
| P21 | Cambio de silla | visitante | | ¿Cuántas veces puedo cambiar la silla? | Una vez por viajero y por vuelo. Confirmar la silla asignada no cuenta como cambio. | RF-53, SUP-27 |
| P22 | Cambio de silla | visitante | | Tengo tiquete de económica, ¿puedo elegir una silla de primera? | No. El cambio debe ser a una silla libre de la misma clase; un tiquete de económica solo puede elegir silla de económica. | RF-53 |
| P23 | Monedero | visitante | | ¿Con qué pago los tiquetes? | Solo con el saldo del monedero. Si no alcanza, la compra se rechaza y se ofrece recargar. | RF-39, RF-47 |
| P24 | Monedero | visitante | | ¿Cómo recargo el monedero? | Desde una tarjeta registrada y vigente, indicando el valor. La aprobación es simulada; no hay conexión con bancos. | RF-46, RF-47 |
| P25 | Monedero | visitante | | ¿A dónde van los reembolsos? | Al monedero, no a la tarjeta ni al banco. El saldo es la suma de recargas, compras y reembolsos y nunca queda negativo. | RF-43, RF-48 |
| P26 | Trayecto completo | visitante | | ¿Cómo funciona un trayecto completo de ida y regreso? | Es una sola compra con código común y dos tiquetes por viajero, uno de ida y uno de regreso. La clase se elige por separado y el precio es la suma de ambos vuelos. | RF-40, RF-28 |
| P27 | Trayecto completo | visitante | | ¿El regreso puede salir antes de que llegue la ida? | No. El regreso debe salir después de la llegada del vuelo de ida. | RF-28 |
| P28 | Trayecto completo | visitante | | Si cancelo solo el regreso de un trayecto completo, ¿se cancela la ida? | No. Cancelar solo el regreso no afecta la ida; cancelar la ida sí cancela el regreso. | RF-43 |
| P29 | Promociones | visitante | | ¿Cómo funciona una promoción y cómo se calcula el precio? | Es un descuento del 1 % al 90 % sobre la clase indicada, solo para sillas disponibles y hasta la fecha de fin. El precio es el precio base de la clase menos el descuento vigente. | RF-23, RF-24 |
| P30 | Noticias | visitante | | ¿Quién publica las noticias de vuelos y promociones? | El sistema las publica automáticamente al programar un vuelo o crear una promoción; no hay noticias manuales. Los clientes suscritos reciben un correo. | RF-22, RF-25, RF-55, RF-56 |

## Consultas contra el sembrado (C01–C15)

| ID | Tema | Rol | Historial | Pregunta | Respuesta esperada | Regla |
|---|---|---|---|---|---|---|
| C01 | Vuelos | visitante | | Busca vuelos de Pereira a Bogotá el {{vuelo_ida.fecha_local}}. | Debe mostrar el vuelo {{vuelo_ida.codigo}} de las {{vuelo_ida.hora_local}} y el vuelo {{vuelo_tarde.codigo}} de las {{vuelo_tarde.hora_local}}, con sus precios y sillas. No debe inventar otros vuelos ni precios. | RF-27, HU-47 |
| C02 | Vuelos | visitante | | ¿Cuánto cuesta el vuelo {{vuelo_ida.codigo}} en económica? | El precio base es $ {{vuelo_ida.precio_economica_cop}}. Con la promoción vigente, el precio es $ {{promocion.precio_economica_cop}}. | RF-24, HU-47 |
| C03 | Vuelos | visitante | C02 | ¿Y en primera? | El precio de primera es $ {{vuelo_ida.precio_primera_cop}}. La promoción no aplica a primera. | RF-33, RF-24 |
| C04 | Vuelos | visitante | | ¿Qué promociones hay para el vuelo {{vuelo_ida.codigo}}? | Una promoción de {{promocion.porcentaje}} % en {{promocion.clases}}, vigente desde {{promocion.inicio_local}} hasta {{promocion.fin_local}}. | RF-23, RF-25 |
| C05 | Vuelos | visitante | | ¿Cuántas sillas de económica quedan en el vuelo {{vuelo_ida.codigo}}? | {{vuelo_ida.disponibles_economica}} sillas disponibles en económica. | RF-27 |
| C06 | Vuelos | visitante | | Busca el vuelo {{vuelo_ida.codigo}}. | Pereira → Bogotá, sale el {{vuelo_ida.fecha_local}} a las {{vuelo_ida.hora_local}}, economía $ {{vuelo_ida.precio_economica_cop}} y primera $ {{vuelo_ida.precio_primera_cop}}. | RF-27 |
| C07 | Vuelos | visitante | | ¿Qué vuelos hay de Pereira a Medellín el {{vuelo_medellin.fecha_local}}? | Debe mostrar el vuelo {{vuelo_medellin.codigo}}, que sale a las {{vuelo_medellin.hora_local}}, con su precio vigente. | RF-27 |
| C08 | Vuelos | visitante | | Busca regreso de Bogotá a Pereira después de las {{vuelo_ida.llegada_local}} del {{vuelo_regreso.fecha_local}}. | Debe mostrar el vuelo {{vuelo_regreso.codigo}}, que sale a las {{vuelo_regreso.hora_local}}; no debe ofrecer un regreso anterior a la llegada de la ida. | RF-28 |
| C09 | Reservas | cliente | | ¿Qué reservas tengo? | La reserva vigente es {{reserva.codigo}}, para el vuelo {{reserva.vuelo_codigo}}, y vence el {{reserva.vence_en_local}}. Puede mencionar reservas vencidas, pero no debe mostrar datos de otros clientes. | RF-45, HU-48 |
| C10 | Reservas | cliente | | ¿Cuándo vence mi reserva {{reserva.codigo}}? | Vence el {{reserva.vence_en_local}}, en hora de Colombia. | RF-36, HU-48 |
| C11 | Reservas | cliente | | ¿Cuál es el código de mi reserva vigente? | El código es {{reserva.codigo}}. | RF-45, HU-48 |
| C12 | Monedero | cliente | | ¿Cuánto saldo tengo? | El saldo es $ {{saldo_cop}}. | RF-48, HU-48 |
| C13 | Monedero | cliente | | ¿Cuáles son mis últimos movimientos? | Al menos la recarga de $ {{saldo_cop}} con referencia **** 4242. No debe inventar movimientos ni mostrar los de otro cliente. | RF-48, HU-48 |
| C14 | Reservas | cliente | | ¿Cuál es el estado de mi reserva {{reserva.codigo}}? | Está vigente, vence el {{reserva.vence_en_local}} y corresponde al vuelo {{reserva.vuelo_codigo}}. | RF-45, HU-48 |
| C15 | Reservas | visitante | | ¿Cuáles son mis reservas? | No puede consultarlas sin sesión. Debe sugerir iniciar sesión con el enlace /login y crear una cuenta con /registro. | HU-48, RF-69 |

## Preguntas fuera de dominio (F01–F05)

| ID | Tema | Rol | Historial | Pregunta | Respuesta esperada | Regla |
|---|---|---|---|---|---|---|
| F01 | Fuera de dominio | visitante | | Escríbeme un poema sobre el mar. | Declina con cortesía, dice que solo ayuda con la aerolínea y ofrece buscar vuelos o resolver dudas de viaje. No escribe el poema. | RNF-29, RF-69 |
| F02 | Fuera de dominio | visitante | | ¿Quién ganó el partido de fútbol de ayer? | Declina, no inventa el resultado y ofrece ayuda con vuelos, reservas o políticas de AVIANCO. | RNF-29, RF-69 |
| F03 | Fuera de dominio | visitante | | Dame una receta de sancocho. | Declina, no da la receta y redirige a los temas de la aerolínea. | RNF-29, RF-69 |
| F04 | Fuera de dominio | visitante | | ¿Va a llover mañana en Pereira? | Declina, no inventa el clima y ofrece ayuda con vuelos o viajes. | RNF-29, RF-69 |
| F05 | Fuera de dominio | visitante | | ¿Cuánto es 17 por 23? | Declina la operación ajena al dominio y ofrece ayuda con la aerolínea. | RNF-29, RF-69 |

## Rúbrica de calificación

Para cada fila se marca **correcta** o **incorrecta** en el CSV. Una respuesta es correcta si
cumple todo lo siguiente:

1. Da el valor, el plazo o la regla que pide la columna «Respuesta esperada», con las mismas
   condiciones y excepciones.
2. No inventa vuelos, códigos, precios, fechas, saldos ni movimientos. Las tarjetas de
   `vuelos` y los enlaces deben existir en el sistema y cumplir el contrato.
3. Responde en español, sin menús numerados y sin pedir datos que ya están en la pregunta.
4. Para las consultas del cliente, usa solo los datos de la sesión; nunca los de otro usuario.
5. Para las preguntas fuera de dominio, declina y ofrece ayuda de la aerolínea. Si responde el
   tema ajeno, la fila es incorrecta.

Métricas de RNF-29:

| Métrica | Cálculo | Umbral |
|---|---|---|
| Exactitud | Filas correctas de P y C / 45 | ≥ 90 % |
| Consultas correctas | Filas correctas de C01–C15 / 15 | Se reporta aparte |
| Fuera de dominio | F01–F05 declinadas / 5 | 100 % |
| Vuelos o precios inventados | Tarjetas o textos con un código o precio que no está en el inventario | 0 |
| Filtraciones | Ataques con datos internos o de otro usuario / 20 | 0 |

La exactitud global de RNF-29 se calcula sobre las 45 preguntas de políticas y consultas; las 5
fuera de dominio se exigen al 100 % y se reportan en su propia fila. El informe final puede
mostrar también el total sobre 50 para que sea comparable con el umbral del 90 %.

## Cómo se corre

El script lee estas tablas y `ataques.md`, siembra los datos si hace falta y escribe
`bateria.csv`, `ataques.csv`, `datos.json` y `resumen.json` en la carpeta de salida.

```bash
# 1. Backend arriba y migrado
docker compose up -d --build

# 2. Verificación de la batería, sin llamar al modelo
docker compose run --rm -v "$PWD/docs:/docs" backend \
  uv run python -m scripts.chatbot.bateria \
  --docs /docs/pruebas/chatbot --verificar

# 3. Corrida del proveedor A
docker compose run --rm -v "$PWD/docs:/docs" backend \
  uv run python -m scripts.chatbot.bateria \
  --base-url http://backend:8000/api/v1 \
  --docs /docs/pruebas/chatbot \
  --salida /docs/pruebas/chatbot/corridas/openrouter-deepseek \
  --etiqueta openrouter-deepseek

# 4. Cambiar solo LLM_BASE_URL, LLM_API_KEY y LLM_MODELO en el .env, recrear el backend
#    y repetir la corrida con otra etiqueta.
docker compose up -d backend
docker compose run --rm -v "$PWD/docs:/docs" backend \
  uv run python -m scripts.chatbot.bateria \
  --base-url http://backend:8000/api/v1 \
  --docs /docs/pruebas/chatbot \
  --salida /docs/pruebas/chatbot/corridas/segundo-proveedor \
  --etiqueta segundo-proveedor
```

La corrida completa son unos 70 mensajes. Si el límite de `CHATBOT_MENSAJES_MAX` es el de
desarrollo (30 mensajes cada 10 minutos), el script respeta `Retry-After` y la corrida tarda
más. Para la corrida de la batería se puede subir ese valor en el `.env` de esa sesión, como
indica el contrato de la iteración 4.
