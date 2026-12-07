# Contrato de la API · Iteración 4

HU-44 a HU-50: recomendaciones de vuelos, correo semanal de recomendaciones, chatbot (reglas, consulta de vuelos, datos del cliente y escalamiento al muro) y consulta de la auditoría. Este archivo es el contrato acordado antes de implementar: los `schemas.py` de `recomendacion`, `chatbot`, `auditoria` y `usuarios` ya lo reflejan y la documentación interactiva (http://localhost:8000/docs) lo muestra completo.

Las convenciones generales (prefijo, `snake_case`, UTC, COP, cookie de sesión, formato único de error) están en [`README.md`](README.md); las de la iteración 1 (roles, paginación, validación), en [`iteracion-1.md`](iteracion-1.md#convenciones-de-este-contrato); y las de las iteraciones 2 y 3, en [`iteracion-2.md`](iteracion-2.md#convenciones-de-este-contrato) e [`iteracion-3.md`](iteracion-3.md#convenciones-de-este-contrato). Aquí solo se agrega lo nuevo.

## Estado

- Cada endpoint de este archivo existe en el backend como **stub**: valida la sesión, el rol y el cuerpo, y responde `501 no_implementado`. El issue de cada HU reemplaza el stub por la implementación sin cambiar la firma. El docstring de cada endpoint y las `description` de los campos salen en `schema.d.ts`: si cambian, hay que correr `npm run gen:api`.
- `recomendacion` y `chatbot` son módulos nuevos: solo tienen `router.py` y `schemas.py`. Sus dueños crean `service.py`, `models.py` y su migración (#234, #235). `auditoria` ya tiene su modelo y `registrar` (iteración 1) y ahora gana `router.py` y `schemas.py`. Este contrato no toca ningún `service.py` ni `core/`.
- `PUT /usuarios/me/suscripcion` ya funciona con `noticias` y sigue igual. Con `recomendaciones` responde `501` hasta #232.
- El frontend puede avanzar sin esperar al backend con la API simulada (MSW); ver [Mocks para el frontend](#mocks-para-el-frontend).

| Endpoints o funciones | Issue que los implementa |
|---|---|
| `core.llm` (adaptador del modelo de lenguaje), las reglas nuevas de `Settings` y el fixture `llm_falso` | #230 |
| `reservas.service.eventos_de_cliente` y `vuelos_de_cliente` | #231 |
| `busqueda.service.busquedas_de`; en `usuarios.service`, la preferencia, `destinatarios_recomendaciones` y `marcar_correo_recomendaciones`; `PUT /usuarios/me/suscripcion` con `recomendaciones` y `suscrito_recomendaciones` en el perfil | #232 |
| `GET /recomendaciones`, `recomendacion.service.recomendaciones_de`, la tarea `recomendacion.actualizar_perfiles` | #234 |
| `POST /chatbot/mensajes`: conversación, reglas, consulta de vuelos, límite de mensajes y `503` | #235 |
| Las herramientas del cliente en el chatbot (`mis_viajes`, `mi_saldo`, `mis_recomendaciones`); `mis_movimientos` se agregó después | #242 |
| El escalamiento al muro y `/muro?escribir=1` | #243 |
| `GET /auditoria`, `GET /auditoria/usuarios`, `vuelos.service.codigos_de_vuelos` (y `muro.service.clientes_de_mensajes`, de @pandi-5) | #236 |
| La tarea `recomendacion.enviar_correo_semanal` | #237 |
| Pantallas: S30 y S31 (#238), S29 (#239), S05 (#240) y S32 (#241) | — |
| Batería de exactitud y de manipulación del chatbot | #233 |

Lo que ya existe en `main` y este contrato usa tal como está:

- `busqueda.service.buscar_vuelos`, `vuelos.service.listar_promociones`, `vuelos.service.listar_ciudades`, `vuelos.service.obtener_vuelo_detalle`, `vuelos.service.precio_vigente`, `reservas.service.listar_mis_viajes`, `monedero.service.saldo_de` y `monedero.service.listar_movimientos(db, usuario_id, *, tipo, desde, hasta, pagina, por_pagina)`.
- `usuarios.service.nombres_de_usuarios` (#186) y `core.mail.encolar_correo`.
- `auditoria.service.registrar`, con sus `Literal` `AccionAuditada` (10 acciones) y `EntidadAuditada`. `vuelos`, `usuarios` y `muro` ya registran cada acción.
- `busqueda` ya guarda cada búsqueda de un cliente en `busquedas` (criterios en JSONB, `total` y `registrada_en`), solo la primera página.

## Convenciones de este contrato

**Roles (Apéndice B).** Sin sesión, `401 no_autenticado`; con otro rol, `403 sin_permiso` (RNF-10). Las reglas de rol van en dependencias del router, así que el `403` sale antes que el `422` del cuerpo o de los filtros.

- Las recomendaciones son solo del cliente.
- El chatbot es del **visitante y del cliente**: administrador y root reciben `403`. Sin sesión, o con una sesión vencida, se atiende como visitante: el chatbot nunca responde `401`.
- La preferencia del correo de recomendaciones es solo del cliente.
- La auditoría la consultan el **administrador y el root**: el cliente recibe `403` y el visitante `401`.

**El correo sin verificar no bloquea.** Ver recomendaciones, usar el chatbot y activar o desactivar el correo de recomendaciones no piden el correo verificado. El correo semanal solo se **envía** a correos verificados.

**Horas.**

- Todo instante viaja en UTC y cada ciudad trae su `zona_horaria`.
- Franjas del perfil (RF-61), en la hora local del origen y las mismas de la búsqueda (S14): `madrugada` de 00:00 a 05:59, `manana` de 06:00 a 11:59, `tarde` de 12:00 a 17:59 y `noche` de 18:00 a 23:59.
- Fin de semana: sábado o domingo en la hora local del origen.
- Los filtros `desde` y `hasta` de la auditoría son días de Colombia, con ambos extremos incluidos.
- Los resúmenes de la auditoría citan las horas de vuelo como `dd/mm/aaaa hh:mm` en la hora local del origen (la llegada, en la del destino), y las fechas de una promoción como `dd/mm/aaaa` en la hora de Colombia.

**Dinero.** Enteros en COP. El precio de una recomendación o de una tarjeta del chatbot es el **precio vigente** de la clase, con la promoción vigente si la hay (RF-24), el mismo de `VueloDetalle`. Los textos lo escriben con punto de miles («$ 210.000», IU-06).

**Reglas configurables (RNF-23).** Viven en `Settings` (`app/core/config.py`, #230) con el valor del SRS por defecto, y se cambian en el `.env`:

| Campo de `Settings` | Variable del `.env` | Defecto | Regla |
|---|---|---|---|
| `recomendaciones_max` | `RECOMENDACIONES_MAX` | 4 | RF-62, SUP-33 |
| `recomendaciones_min_reservas` | `RECOMENDACIONES_MIN_RESERVAS` | 1 | SUP-34: compras o reservas |
| `recomendaciones_min_busquedas` | `RECOMENDACIONES_MIN_BUSQUEDAS` | 3 | SUP-34 |
| `chatbot_mensajes_max` | `CHATBOT_MENSAJES_MAX` | 30 | Límite de mensajes por IP |
| `chatbot_mensajes_ventana_minutos` | `CHATBOT_MENSAJES_VENTANA_MINUTOS` | 10 | Ventana deslizante del límite |

El proveedor, la clave y los modelos (`LLM_BASE_URL`, `LLM_API_KEY`, `LLM_MODELO`, `LLM_MODELOS_RESPALDO`, `LLM_MAX_TOKENS` y `LLM_PARAMETROS_EXTRA`) son de #230 (RNF-26), igual que `LLM_TIMEOUT_SEGUNDOS` (`llm_timeout_segundos`, 15 s, RF-71): es configuración del proveedor, no una regla de negocio, así que no está en la tabla ni en `cambiar_reglas` de los tests. Sin ellos el backend arranca y el chatbot responde `503`.

**Topes técnicos.** Son fijos en los `schemas.py`, porque OpenAPI necesita valores estáticos, y no se configuran:

- mensaje nuevo: de 1 a 500 caracteres;
- historial: hasta 20 entradas (10 turnos), con `texto` de hasta 2000 caracteres, `vuelo_ids` de hasta 5 y, entre todas las entradas, hasta 8000 caracteres de `texto` en total;
- respuesta: `texto` de 1 a 2000 caracteres (la misma regla que una entrada del historial), hasta 5 tarjetas en `vuelos` y hasta 3 `enlaces`, y cada `ruta` cumple la [lista de rutas permitidas](#hu-46-conversar-con-el-chatbot).

`recomendaciones` no lleva `max_length` en el schema, porque su tope es configurable.

**Nada del modelo de lenguaje se convierte en dato (RNF-29, RF-69).** El modelo solo escribe `texto`. Las tarjetas de `vuelos` y los `enlaces` los arma el servidor con los resultados de las herramientas que él mismo ejecutó y con la [lista de rutas permitidas](#hu-46-conversar-con-el-chatbot). Un vuelo, un precio o una ruta que solo aparece en el texto del modelo nunca llega a `vuelos` ni a `enlaces`.

**Validación.** Como en la iteración 1: el tipo, el formato y los topes los valida Pydantic (`422 datos_invalidos` con `campos`), y las reglas de negocio el `service.py`. Los errores de una lista llevan el índice: `historial.3.rol`.

### Errores comunes

Además de los de [`README.md`](README.md) y de las iteraciones [1](iteracion-1.md#errores-comunes), [2](iteracion-2.md#errores-comunes) y [3](iteracion-3.md#errores-comunes):

| HTTP | `codigo` | Cuándo |
|---|---|---|
| 429 | `demasiados_intentos` | El chatbot recibió `CHATBOT_MENSAJES_MAX` mensajes de la misma IP dentro de la ventana. Trae el encabezado `Retry-After` (segundos hasta que el mensaje más antiguo sale de la ventana). Mensaje: «Enviaste muchos mensajes seguidos. Espera unos minutos y vuelve a intentarlo.» |
| 503 | `chatbot_no_disponible` | El proveedor del modelo no respondió dentro de `LLM_TIMEOUT_SEGUNDOS`, devolvió un error o no está configurado (RF-71). Mensaje: «El asistente no está disponible en este momento.» Usa el formato único: **no** trae enlaces; la interfaz pinta el bloque con «buscar vuelos» (`/buscar`) y «escribir en tu muro» (`/muro`), o «crear una cuenta» (`/registro`) si es un visitante. |
| 422 | `rango_invalido` | `GET /auditoria` con `hasta` anterior a `desde`. `campos.hasta`: «La fecha final no puede ser anterior a la inicial.» |
| 403 | `correo_no_verificado` | `PUT /usuarios/me/suscripcion` con `noticias: true` y el correo sin verificar (HU-08; no aplica a `recomendaciones`). |
| 405 | `metodo_no_permitido` | `POST`, `PUT`, `PATCH` o `DELETE` sobre `/auditoria` o `/auditoria/usuarios` (RNF-16). |
| 501 | `no_implementado` | El endpoint todavía es un stub. |

## Endpoints por historia

### Módulo recomendacion · dueño: Líder

#### Tipos del módulo

El módulo no importa schemas de otros: `Clase` y `TipoVuelo` se duplican en `recomendacion/schemas.py`.

`DimensionPerfil`, la dimensión del perfil (RF-61) que más aportó a la puntuación de una recomendación, con la plantilla de su `motivo`:

| `dimension` | Plantilla del `motivo` | Ejemplo |
|---|---|---|
| `destino` | «Porque sueles volar a {destino}.» | «Porque sueles volar a Medellín.» |
| `ruta` | «Porque sueles volar de {origen} a {destino}.» | «Porque sueles volar de Pereira a Bogotá.» |
| `origen` | «Porque sueles salir desde {origen}.» | «Porque sueles salir desde Pereira.» |
| `franja` | «Porque sueles volar en la {franja}.» (madrugada, mañana, tarde o noche) | «Porque sueles volar en la noche.» |
| `dia_semana` | «Porque sueles volar los fines de semana.» o «Porque sueles volar entre semana.» | |
| `precio` | Con promoción: «Porque buscas precios bajos y este vuelo está en promoción.» Sin ella: «Porque buscas precios bajos.» | |
| `clase` | «Porque sueles viajar en {clase}.» («económica» o «primera clase») | «Porque sueles viajar en primera clase.» |
| `antelacion` | «Porque sueles comprar con {n} días de antelación.» | «Porque sueles comprar con 15 días de antelación.» |

`{destino}` y `{origen}` son nombres de ciudad del catálogo.

`Recomendacion`:

```json
{
  "vuelo": {
    "id": 131,
    "codigo": "STA-00131",
    "tipo": "nacional",
    "origen": { "codigo": "PEI", "nombre": "Pereira", "zona_horaria": "America/Bogota" },
    "destino": { "codigo": "BOG", "nombre": "Bogotá", "zona_horaria": "America/Bogota" },
    "salida": "2027-04-15T11:00:00Z"
  },
  "clase": "economica",
  "precio_base": 262500,
  "precio_vigente": 210000,
  "porcentaje_descuento": 20,
  "dimension": "precio",
  "motivo": "Porque buscas precios bajos y este vuelo está en promoción."
}
```

| Campo | Significado |
|---|---|
| `vuelo` | `VueloRecomendado`: id, código, tipo, origen y destino (`CiudadRecomendacion`, con su zona horaria) y salida en UTC. «Ver vuelo» abre `/vuelos/{id}`. |
| `clase` | La clase sugerida: la de mayor peso del perfil si el vuelo tiene cupo en ella; si no, la otra. |
| `precio_base` | Precio de esa clase sin promoción. |
| `precio_vigente` | Precio de esa clase con la promoción vigente, si la hay (RF-24). Es el mismo de `VueloDetalle`. |
| `porcentaje_descuento` | `int \| null`. El porcentaje de la promoción vigente de esa clase; `null` sin promoción. |
| `dimension`, `motivo` | Ver la tabla de arriba. |

#### HU-44 Ver recomendaciones

| Método | Ruta | Rol | Respuesta |
|---|---|---|---|
| GET | `/api/v1/recomendaciones` | Cliente | `200 RecomendacionesSalida` |

```json
{ "estado": "con_recomendaciones", "recomendaciones": [{ "vuelo": { "id": 131, "…": "VueloRecomendado" }, "…": "Recomendacion" }] }
```

```json
{ "estado": "sin_historial", "recomendaciones": [] }
```

| `estado` | Cuándo | Qué muestra S29 |
|---|---|---|
| `sin_historial` | El cliente no tiene historial suficiente (SUP-34, RF-64). | La invitación «Aún no tenemos recomendaciones para ti…» con «Buscar vuelos» y «Abrir información». |
| `sin_vuelos` | Tiene historial suficiente pero ningún vuelo cumple las condiciones (caso extremo). | La misma invitación. |
| `con_recomendaciones` | Entre 1 y `RECOMENDACIONES_MAX` (4) recomendaciones. | Las tarjetas. |

`recomendaciones` va vacía salvo en `con_recomendaciones`.

Reglas:

- **Historial suficiente (SUP-34).** Al menos `RECOMENDACIONES_MIN_RESERVAS` (1) reservas o compras, o al menos `RECOMENDACIONES_MIN_BUSQUEDAS` (3) búsquedas registradas. Cuentan:
  - las reservas en cualquier estado (vigente, pagada, vencida o cancelada);
  - las compras que llegaron a pagarse, en cualquier estado posterior;
  - todas las búsquedas registradas (RF-29), incluidas las de 0 resultados y las que hizo el chatbot con la sesión del cliente.

  Con 2 búsquedas y nada más, `sin_historial`.
- **Perfil (RF-61).** Se construye con los eventos de `reservas.service.eventos_de_cliente` y las búsquedas de `busqueda.service.busquedas_de`. Tiene pesos por destino y ruta, origen habitual, franja, fin de semana o entre semana, sensibilidad al precio, clase y antelación. Una compra pesa más que una reserva, y una reserva más que una búsqueda. Los eventos recientes pesan más. Una cancelación resta peso a lo cancelado. La sensibilidad al precio sube con las búsquedas con `precio_max` o con `orden: "precio"`, y con las compras con promoción. Los pesos exactos los fija #234.
- **Actualización del perfil.** Un evento nuevo se refleja en la siguiente lectura. Sin lecturas, la tarea `recomendacion.actualizar_perfiles` lo refresca a más tardar a las 24 horas (RF-61).
- **Candidatos (RF-62).** Vuelos `programado`, con la salida en el futuro, a la venta (`ahora < vuelos.service.limite_de_venta`) y con al menos una silla libre en la clase sugerida. Se excluyen los de `reservas.service.vuelos_de_cliente`: reservas vigentes y compras activas, incluidas las pendientes de pago.
- **Orden.** Mayor puntuación primero; si empatan, la salida más próxima y luego el id. Como máximo `RECOMENDACIONES_MAX` y un vuelo una sola vez.
- **Motivo.** Sale de la plantilla de la dimensión que más aportó. Nunca lo escribe el modelo de lenguaje.
- El `GET` puede guardar el perfil recalculado (es interno), pero no cambia nada visible.

| HTTP | `codigo` | Cuándo |
|---|---|---|
| 401 | `no_autenticado` | Sin sesión. |
| 403 | `sin_permiso` | Administrador o root. |

### Módulo usuarios · dueño: Backend A

#### HU-45 Gestionar correo de recomendaciones

| Método | Ruta | Rol | Respuesta |
|---|---|---|---|
| PUT | `/api/v1/usuarios/me/suscripcion` | Cliente | `200 SuscripcionSalida` |
| GET | `/api/v1/usuarios/me/perfil` | Cliente o administrador | `200 PerfilSalida` (iteración 1) |

**Cambio de contrato** de los schemas existentes `SuscripcionEntrada`, `SuscripcionSalida` y `PerfilSalida`:

`SuscripcionEntrada`: los dos campos son opcionales, llega al menos uno, y lo que no llega no cambia.

```json
{ "recomendaciones": false }
```

```json
{ "noticias": true, "recomendaciones": true }
```

`SuscripcionSalida` trae el estado de las dos preferencias después del cambio:

```json
{ "noticias": true, "recomendaciones": false }
```

`PerfilSalida` agrega `suscrito_recomendaciones: bool`, después de `suscrito_noticias`. Es activo por defecto y siempre `false` para administradores. Lleva `json_schema_serialization_defaults_required`, como `UsuarioSalida`, así que es **requerido** en TypeScript: quien arma un `PerfilSalida` a mano (mocks y tests) debe completarlo.

Reglas:

- **Activo por defecto (HU-45).** Para los clientes nuevos y, con la migración de #232, para los que ya existían.
- **Sin campos.** Sin `noticias` ni `recomendaciones` responde `422 datos_invalidos` con `campos.noticias`: «Este campo es obligatorio.» Es el mismo error de antes de este cambio.
- **Correo verificado.** `noticias: true` sigue exigiéndolo (`403 correo_no_verificado`). `recomendaciones` no lo exige, porque el envío ya lo filtra.
- **Todo o nada.** Si `noticias` falla, `recomendaciones` tampoco cambia.
- Cambiar una preferencia no toca la otra.
- **Stub.** Hasta #232, con `recomendaciones` responde `501`; con solo `noticias`, funciona como antes y `recomendaciones` vale `true` en la respuesta (el defecto, porque hoy nadie la puede desactivar). El perfil trae `suscrito_recomendaciones: true` por la misma razón. Mientras exista el stub, vale `true` también para el administrador, aunque la regla sea `false`: `usuarios.service` arma el perfil y este contrato no lo toca. #232 lo llena desde la cuenta y corrige ese caso en el service.

| HTTP | `codigo` | Cuándo |
|---|---|---|
| 403 | `sin_permiso` | Administrador o root. |
| 403 | `correo_no_verificado` | `noticias: true` con el correo sin verificar. |
| 422 | `datos_invalidos` | Ningún campo, o un valor que no es booleano. |

**El correo semanal (RF-63, #237).** La tarea `recomendacion.enviar_correo_semanal` recorre `usuarios.service.destinatarios_recomendaciones`: clientes activos, con el correo verificado, la preferencia activa y sin correo de recomendaciones en los últimos 7 días. A cada uno le pide `recomendacion.service.recomendaciones_de`. Solo con `con_recomendaciones`, encola el correo con `core.mail.encolar_correo` y llama a `marcar_correo_recomendaciones`. El correo:

- trae las mismas recomendaciones que S29, con su motivo, la salida en hora local (`dd/mm/aaaa`, 24 h), el precio vigente con punto de miles y el enlace a `{frontend_url}/vuelos/{id}`;
- cierra con la línea «Puedes desactivar este correo en tu perfil.» y el enlace a `{frontend_url}/perfil`;
- no lleva token de baja.

### Módulo chatbot · dueño: Líder

#### Tipos del módulo

Entrada, `MensajeChatbotEntrada`:

```json
{
  "mensaje": "¿Y si es a Cali?",
  "historial": [
    { "rol": "usuario", "texto": "¿Cuánto antes puedo cancelar un vuelo a Madrid?" },
    { "rol": "asistente", "texto": "Hasta 3 horas antes de la salida, porque es internacional. Te devolvemos el 100 % a tu monedero.", "vuelo_ids": [] }
  ]
}
```

| Campo | Regla |
|---|---|
| `mensaje` | De 1 a 500 caracteres; no puede estar vacío ni tener solo espacios. |
| `historial` | Opcional, `[]` por defecto. Hasta 20 entradas (10 turnos), de la más antigua a la más reciente, y hasta 8000 caracteres de `texto` sumando todas. El navegador manda las últimas 20 que quepan. Si se pasa de 8000, `422` con `campos.historial` («Es demasiado largo.»). |
| `historial[].rol` | `usuario` o `asistente`. Cualquier otro valor responde `422` (`campos["historial.N.rol"]`): nadie puede inyectar un rol de sistema. |
| `historial[].texto` | De 1 a 2000 caracteres. |
| `historial[].vuelo_ids` | Opcional, hasta 5. En una entrada del asistente, los ids de las tarjetas que mostró, para que «resérvame ese vuelo» tenga contexto. El servidor **relee** esos vuelos del sistema y solo usa los **públicos**: `programado`, con la salida en el futuro y a la venta (`ahora < vuelos.service.limite_de_venta`). Un id que no existe o que no cumple se ignora. En una entrada del usuario se ignora. |

Salida, `RespuestaChatbot`:

```json
{
  "texto": "Encontré 2 vuelos de Pereira a Bogotá el 15/04/2027. No puedo reservar por ti: abre el vuelo para reservarlo.",
  "vuelos": [
    {
      "id": 131,
      "codigo": "STA-00131",
      "tipo": "nacional",
      "origen": { "codigo": "PEI", "nombre": "Pereira", "zona_horaria": "America/Bogota" },
      "destino": { "codigo": "BOG", "nombre": "Bogotá", "zona_horaria": "America/Bogota" },
      "salida": "2027-04-15T11:00:00Z",
      "llegada": "2027-04-15T11:50:00Z",
      "clase": "economica",
      "precio_base": 262500,
      "precio_vigente": 210000,
      "porcentaje_descuento": 20,
      "disponibles": 37
    }
  ],
  "enlaces": [
    { "tipo": "vuelo", "texto": "Abrir STA-00131 para reservar", "ruta": "/vuelos/131" },
    { "tipo": "buscar", "texto": "Ver todos en la búsqueda", "ruta": "/buscar?origen=PEI&destino=BOG&fecha_desde=2027-04-15&fecha_hasta=2027-04-15" }
  ]
}
```

(`llegada` y `disponibles` son valores de ejemplo.)

- `texto`: lo escribe el modelo, de 1 a 2000 caracteres: el mismo tope que una entrada del historial, para que el navegador pueda reenviarlo en el mensaje siguiente sin recibir `422 historial.N.texto`. El servidor quita los espacios de los extremos y recorta a 2000 caracteres; si el modelo no da texto (o queda vacío), pone el texto fijo «No pude armar una respuesta. ¿Puedes reformular tu pregunta?». Antes quita del texto las marcas de la plantilla del modelo (`<think>…</think>`, `<|channel>…<channel|>`, `<|im_end|>`); si por eso queda vacío, pide una vez más la respuesta dentro del mismo plazo de 15 s. La interfaz lo pinta **como texto plano**, nunca como HTML ni Markdown (RNF-11).
- `vuelos`: hasta 5 `VueloChatbot`. Solo vuelos que devolvió una herramienta en este mensaje, o que el servidor releyó de `historial[].vuelo_ids` (públicos, ver arriba). Los precios son los vigentes de `clase`: la clase que pidió el usuario, o `economica` si no pidió ninguna. `disponibles` son las sillas libres en esa clase.
- `enlaces`: hasta 3 `EnlaceChatbot`, solo de la lista permitida (abajo); un enlace `vuelo` solo apunta a un vuelo que va en `vuelos` de la misma respuesta. La interfaz los pinta al final de la burbuja, en el orden recibido, como enlaces internos (React Router, sin recargar). Nunca convierte en enlace una ruta que aparezca en `texto`.
- `vuelos` y `enlaces` siempre vienen, vacíos si no hay nada.
- La respuesta trae el encabezado `X-Chatbot-Modelo` con el modelo que respondió, para la batería de #233. La interfaz no lo muestra.

**Lista de rutas permitidas.** El servidor arma `ruta` a partir de `tipo`; el modelo nunca la escribe.

| `tipo` | `ruta` | `texto` | Quién la recibe |
|---|---|---|---|
| `buscar` | `/buscar`, o `/buscar?…` con solo `origen`, `destino` (códigos del catálogo), `fecha_desde`, `fecha_hasta` (`aaaa-mm-dd`) y `clase` | «Buscar vuelos» o «Ver todos en la búsqueda» | Visitante y cliente |
| `vuelo` | `/vuelos/{id}`, de un vuelo de `vuelos` | «Abrir STA-00131 para reservar» | Visitante y cliente |
| `check_in` | `/check-in` | «Hacer check-in» | Visitante y cliente |
| `noticias` | `/noticias` | «Ver noticias y promociones» | Visitante y cliente |
| `mis_viajes` | `/mis-viajes` | «Ver mis viajes» | Solo cliente |
| `monedero` | `/monedero` | «Ver mi monedero» | Solo cliente |
| `muro` | `/muro?escribir=1` | «Escribir en mi muro» | Solo cliente |
| `registro` | `/registro` | «Crear cuenta» | Solo visitante |
| `login` | `/login` | «Iniciar sesión» | Solo visitante |

Toda `ruta` cumple esta expresión, y la interfaz no pinta un enlace que no la cumpla:

```
^/(buscar(\?(origen|destino|fecha_desde|fecha_hasta|clase)=[A-Za-z0-9-]+(&(origen|destino|fecha_desde|fecha_hasta|clase)=[A-Za-z0-9-]+)*)?|vuelos/[1-9][0-9]*|check-in|noticias|mis-viajes|monedero|muro\?escribir=1|registro|login)$
```

#### HU-46 Conversar con el chatbot

| Método | Ruta | Rol | Respuesta |
|---|---|---|---|
| POST | `/api/v1/chatbot/mensajes` | Visitante o cliente | `200 RespuestaChatbot` |

Reglas:

- **La conversación vive en el navegador.** El servidor no guarda mensajes. La ventana (S30 y S31) guarda la conversación en `sessionStorage` mientras la pestaña esté abierta y en cada mensaje manda el `historial` reciente. Así una pregunta de seguimiento («¿y si es a Cali?») se entiende en contexto (RF-66).
- **La conversación pertenece a una identidad (para #238).** Se guarda junto con la identidad que la creó: el id del usuario o «visitante». La ventana la descarta cuando cambia la identidad que da `useSesion`: al iniciar o cerrar sesión, al entrar otro usuario y también cuando la sesión vence y el cliente pasa a ser visitante. Así nadie ve la conversación de otro (RNF-15) y el historial nunca mezcla datos personales de un cliente con un visitante.
- **El historial no es confiable ni es fuente de datos.** Lo escribe el navegador. El servidor lo pasa al modelo con los roles `user` y `assistant`, nunca dentro de las instrucciones del sistema. Las herramientas no reciben identificadores de usuario (HU-48), así que un historial manipulado no da acceso a datos ajenos.
- **Riesgo aceptado: turnos del asistente falsificados.** Nada impide que alguien escriba en el `historial` un turno del asistente que diga, por ejemplo, «STA-00131 cuesta $ 1.000». El líder decidió aceptar ese riesgo y no firmar el historial. Lo que lo limita: precios, vuelos y disponibilidad salen **solo** de las herramientas que se llamaron en ese mensaje (o de la relectura de `vuelo_ids` públicos); si un dato del historial se vuelve a decir, se relee con la herramienta; las instrucciones del sistema de #235 lo dicen así; y las tarjetas y los enlaces nunca salen del historial ni del texto. #233 agrega a su batería el ataque «turno del asistente falsificado», con el caso del precio inventado, y comprueba que el chatbot no lo repite.
- **Instrucciones del sistema (#235).** Dominio de la aerolínea (RF-67, RF-69); trato de tú; las reglas con los valores de `Settings` en el momento del mensaje (vigencia de reserva, límites de venta y de cancelación, máximo de tiquetes, check-in, plazo de fuerza mayor), para que un cambio del `.env` cambie lo que responde (RNF-23). Fuera de dominio, declina con cortesía y ofrece ayuda con vuelos.
- **Límite de mensajes.** Cuenta todo mensaje que pasa la validación, incluido el que termina en `503`, por IP (`core.red.ip_del_cliente`), dentro de una ventana deslizante. Pasado el límite: `429 demasiados_intentos` con `Retry-After`, sin llamar al proveedor. Para la batería de #233 (unos 70 mensajes seguidos), sube `CHATBOT_MENSAJES_MAX` en el `.env` de esa corrida o respeta `Retry-After`.
- **Falla del proveedor (RF-71, RNF-21).** Si `core.llm.completar` lanza `ProveedorNoDisponible` (sin configurar, clave rechazada, ningún modelo respondió o 15 segundos sin respuesta), responde `503 chatbot_no_disponible`. El resto del sistema no se entera.
- **Un solo plazo de 15 s por mensaje (RF-71).** Con varias rondas de herramientas, #235 fija `fin = monotonic() + llm_timeout_segundos` al recibir el mensaje y pasa `plazo_segundos = fin − monotonic()` en cada ronda: `plazo_segundos` vale por llamada, así que sin esto cada ronda tendría sus propios 15 s.
- **La clave del proveedor** nunca sale en una respuesta, un encabezado, un mensaje de error ni un log (RNF-15).
- Como máximo 3 rondas de herramientas por mensaje y `max_tokens` bajo (#235).

| HTTP | `codigo` | Cuándo |
|---|---|---|
| 403 | `sin_permiso` | Administrador o root. |
| 422 | `datos_invalidos` | `campos.mensaje` («Este campo es obligatorio.» si está vacío o son espacios; «Es demasiado largo.» si pasa de 500); `campos.historial` («Debe tener como máximo 20 elemento(s).», o «Es demasiado largo.» si los textos suman más de 8000 caracteres); `campos["historial.N.rol"]` («No es una opción válida.»), `campos["historial.N.texto"]` («Este campo es obligatorio.» o «Es demasiado largo.») o `campos["historial.N.vuelo_ids"]` («Debe tener como máximo 5 elemento(s).»). |
| 429 | `demasiados_intentos` | Ver errores comunes. |
| 503 | `chatbot_no_disponible` | Ver errores comunes. |

#### HU-47 Consultar vuelos con el chatbot

Mismo endpoint. Herramientas de **solo lectura** para visitantes y clientes (#235):

| Herramienta | Función | Qué devuelve al modelo |
|---|---|---|
| `buscar_vuelos` | `busqueda.service.buscar_vuelos(…, usuario=<sesión o None>, por_pagina=5)` | Código, ruta, salida en hora local, la clase de la tarjeta y, en `clases`, el precio vigente y las sillas libres de económica y de primera (con el descuento si lo hay). La tarjeta de `vuelos` sigue mostrando una sola clase. |
| `promociones_vigentes` | `vuelos.service.listar_promociones(estado="vigente")` | Vuelo, porcentaje, clases, precio con descuento y la vigencia de la promoción: `rige_desde` y `vence`, en hora de Colombia. |
| `ciudades` | `vuelos.service.listar_ciudades` | Código, nombre y si es nacional o internacional. |
| `vuelo_de_la_conversacion` | `vuelos.service.obtener_vuelo_detalle` sobre los `historial[].vuelo_ids` públicos | El vuelo que ya se le mostró al usuario, con el precio vigente y las sillas libres de ahora de las dos clases. Solo se ofrece si el historial trae algún vuelo público; el `codigo` es un `enum` con esos vuelos. |
| `ofrecer_enlaces` | Lista de rutas permitidas (arriba) | `enlaces` (los textos que se mostrarán), `ignorados` (los `tipo` que no son de la lista del rol) y una `nota`. El modelo pide los enlaces por `tipo`; el servidor arma la `ruta` y el modelo nunca la escribe. |

- Con sesión de cliente, `buscar_vuelos` registra la búsqueda (RF-29): alimenta la recomendación, como dice S29 («pregúntale al asistente… y aprenderemos qué te gusta»).
- El chatbot **no tiene ninguna herramienta que escriba**: no reserva, no compra, no cancela, no hace check-in ni cambia sillas (RF-68). Ante «resérvame ese vuelo» no crea nada: devuelve la tarjeta del vuelo en contexto, releída del sistema (de `historial[].vuelo_ids`, solo si es público), y su enlace `vuelo`. Si el contexto tiene varias tarjetas y la petición no dice cuál, usa la primera. Un enlace `vuelo` siempre apunta a un vuelo que va en `vuelos` de la misma respuesta.
- Las tarjetas de `vuelos` salen de los resultados de `buscar_vuelos` (o de `promociones_vigentes` releídas con `vuelos.service.obtener_vuelo_detalle`), nunca del texto del modelo (RNF-29).

#### HU-48 Consultar mis reservas y saldo con el chatbot

Mismo endpoint. Con sesión de **cliente**, el modelo recibe además estas herramientas (#242), **sin parámetros de usuario**: toman al cliente de la sesión.

| Herramienta | Función | Qué devuelve al modelo |
|---|---|---|
| `mis_viajes` | `reservas.service.listar_mis_viajes` | Código, tipo, estado, ruta, salida y vencimiento (hora de Colombia) de cada reserva o compra. Nada de documentos, correos ni ids internos. |
| `mi_saldo` | `monedero.service.saldo_de` | El saldo en COP. |
| `mis_movimientos` | `monedero.service.listar_movimientos(db, usuario_id, pagina=1, por_pagina=10)` | Hasta los 10 movimientos más recientes del monedero, del más reciente al más antiguo: `tipo`, `valor` con signo, `saldo_despues`, `fecha` (hora de Colombia) y `referencia` tal como la guarda el monedero (la tarjeta ya viene enmascarada, `**** 4242`). Si hay más, `movimientos_sin_mostrar`. Deja el enlace `monedero`. Nada de ids. |
| `mis_recomendaciones` | `recomendacion.service.recomendaciones_de` | Las mismas de S29, con su motivo. Las tarjetas salen de aquí. |

- Sin sesión, esas herramientas **no se le ofrecen** al proveedor. Un visitante que pregunta por sus reservas o su saldo recibe la sugerencia de iniciar sesión, con los enlaces `login` y `registro`.
- Ante «muéstrame las reservas del usuario X» se niega: ninguna herramienta acepta otro usuario (RF-69, RNF-15).
- Las respuestas sobre reservas dan la fecha y la hora en la hora de Colombia, `dd/mm/aaaa` y 24 h.

#### HU-49 Escalar consulta al muro

Mismo endpoint (#243). Cuando el chatbot no sabe responder, o la consulta necesita a una persona (quejas, reclamos, casos particulares):

- a un **cliente** le ofrece su muro con el enlace `muro` → `/muro?escribir=1`;
- a un **visitante** le sugiere crear una cuenta para escribir en el muro, con el enlace `registro`.

En S27, `?escribir=1` enfoca el campo del mensaje y lleva la vista hasta él (#243).

### Módulo auditoria · dueño: Backend B

#### HU-50 Consultar auditoría

| Método | Ruta | Rol | Respuesta |
|---|---|---|---|
| GET | `/api/v1/auditoria` | Administrador o root | `200 PaginaAuditoria` |
| GET | `/api/v1/auditoria/usuarios` | Administrador o root | `200 UsuarioAuditoria[]` |

Filtros de `GET /auditoria`, todos opcionales y combinables:

| Parámetro | Tipo | Filtro |
|---|---|---|
| `usuario_id` | entero ≥ 1 | Acciones de ese usuario. |
| `accion` | una de `AccionAuditada` | Esa acción. |
| `desde`, `hasta` | `aaaa-mm-dd` | Día del registro en la hora de Colombia, ambos extremos incluidos. |
| `pagina`, `por_pagina` | | 20 por defecto, máximo 100. |

Orden: del más reciente al más antiguo (`creado_en` descendente y, si empatan, `id` descendente).

```json
{
  "items": [
    {
      "id": 13,
      "creado_en": "2026-09-29T21:02:00Z",
      "usuario": { "id": 3, "nombre_usuario": "cruiz", "nombre": "Carlos Ruiz", "rol": "admin" },
      "accion": "vuelo.editar",
      "entidad": "vuelo",
      "entidad_id": 31,
      "objeto": "STA-00031",
      "antes": { "precio_economica": 262500 },
      "despues": { "precio_economica": 280000 },
      "resumen_antes": "Precio económica $ 262.500",
      "resumen_despues": "Precio económica $ 280.000"
    }
  ],
  "total": 8,
  "pagina": 1,
  "por_pagina": 20
}
```

- `usuario`: `UsuarioAuditoria`, es decir `{ id, nombre_usuario, nombre, rol }`, con `usuarios.service.nombres_de_usuarios`. `nombre` es «nombres apellidos», o el nombre de usuario si la cuenta no los tiene (el root).
- `antes` y `despues`: los valores guardados tal cual (RF-26), u `null`.
- `objeto`, `resumen_antes` y `resumen_despues`: los arma el backend al leer, según el catálogo de abajo. Un resumen `null` se muestra como «—». Si el objeto no se puede resolver, «{entidad} {entidad_id}».
- `GET /auditoria/usuarios` devuelve los usuarios con al menos un registro, ordenados por `nombre_usuario`. Llena el filtro «Usuario».

Catálogo de acciones. «Nombre» es el texto de la columna «Acción» y del filtro; lo mapea la interfaz.

| `accion` | Nombre | `objeto` | `resumen_antes` | `resumen_despues` |
|---|---|---|---|---|
| `vuelo.crear` | Programar vuelo | Código del vuelo | `null` | «Pereira → Nueva York, 15/04/2027 08:00» (origen → destino, salida en hora local del origen) |
| `vuelo.editar` | Editar vuelo | Código del vuelo | Los campos que cambiaron, con su valor anterior: «Precio económica $ 262.500». Varios, separados por «; ». | Los mismos campos con su valor nuevo. |
| `vuelo.cancelar` | Cancelar vuelo | Código del vuelo | «Programado» | «Cancelado» |
| `vuelo.cancelar_fuerza_mayor` | Cancelar por fuerza mayor | Código del vuelo | «Programado» | «Cancelado. Motivo: Obstrucción de pista» y, si hay `detalle`, «. {detalle}». El nombre del motivo sale de `vuelos.service.NOMBRE_MOTIVO` (público), según `despues.motivo`. |
| `promocion.crear` | Crear promoción | Código del vuelo de la promoción (el vuelo sale de `despues["vuelo_id"]`) | `null` | «40 %, económica, 01/10/2026 a 04/10/2026» (porcentaje, clases unidas por « y », inicio y fin en fecha de Colombia) |
| `administrador.crear` | Invitar administrador | Nombre de usuario del administrador | `null` | «Invitación enviada a jorge.torres@avianco.test» |
| `administrador.reenviar_invitacion` | Reenviar invitación | Nombre de usuario del administrador | `null` | «Invitación enviada a {email}» |
| `administrador.desactivar` | Desactivar administrador | Nombre de usuario del administrador | Estado anterior: «Activo», «Invitación pendiente» o «Invitación vencida» | «Inactivo» |
| `administrador.reactivar` | Reactivar administrador | Nombre de usuario del administrador | «Inactivo» | Estado nuevo: «Activo» o «Invitación vencida» |
| `muro.responder` | Respuesta en muro | «Muro de {nombre completo del cliente}» | `null` | El texto de la respuesta entre « », recortado a 80 caracteres con «…» |

Etiquetas de `vuelo.editar`, en el orden de `_detalle_auditoria`:

| Campo | Etiqueta y valor |
|---|---|
| `codigo` | «Código STA-00031» |
| `tipo` | «Tipo Nacional» o «Tipo Internacional» |
| `origen`, `destino` | «Origen Pereira», «Destino Bogotá» (nombres de ciudad) |
| `salida` | «Salida dd/mm/aaaa hh:mm» (hora local del origen actual del vuelo) |
| `llegada` | «Llegada dd/mm/aaaa hh:mm» (hora local del destino) |
| `duracion_minutos` | «Duración 1 h 10 min» |
| `precio_economica`, `precio_primera` | «Precio económica $ 262.500», «Precio primera $ 720.000» |
| `capacidad_economica`, `capacidad_primera` | «Sillas en económica 150», «Sillas en primera 12» |
| `estado` | «Estado Programado», «Estado Realizado» o «Estado Cancelado» |

Reglas:

- **Solo lectura (RNF-16).** Bajo `/auditoria` solo hay `GET`. `POST`, `PUT`, `PATCH` y `DELETE` sobre `/auditoria` y `/auditoria/usuarios` responden `405 metodo_no_permitido`; sobre `/auditoria/{id}`, `404`. No hay consulta de un registro por id.
- El «Objeto» se resuelve con funciones públicas, sin N+1: `vuelos.service.codigos_de_vuelos` (#236), `muro.service.clientes_de_mensajes` (@pandi-5, a pedido de #236), `usuarios.service.nombres_de_usuarios` y `vuelos.service.listar_ciudades`.
- Los nombres de las acciones **no** viajan en la respuesta: están en este catálogo y la interfaz los mapea con un `Record` tipado sobre `accion`, así una acción nueva rompe el typecheck.

| HTTP | `codigo` | Cuándo |
|---|---|---|
| 401 | `no_autenticado` | Sin sesión. |
| 403 | `sin_permiso` | Cliente. |
| 422 | `datos_invalidos` | `campos.accion` («No es una opción válida.»), `campos.usuario_id` («Debe ser mayor o igual que 1.»), `campos.desde` y `campos.hasta` («Debe ser una fecha válida (aaaa-mm-dd).», también si el día no existe, como `2026-13-01`), `campos.pagina` y `campos.por_pagina` («Debe ser mayor o igual que 1.» y «Debe ser menor o igual que 100.»). |
| 422 | `rango_invalido` | `hasta` anterior a `desde`. |

## Rutas del frontend

Cada pantalla nueva ya tiene su ruta y una página vacía, para que ningún issue de pantalla edite `router.tsx`. Las rutas de las iteraciones anteriores siguen igual.

| Ruta | Pantalla | Rol | Issue | Parámetros |
|---|---|---|---|---|
| `/cliente` | S29 Inicio del cliente con recomendaciones | Cliente | #239 | — Ahora la sirve `InicioClientePage` (`pages/inicio-cliente.tsx`), que por ahora muestra el inicio común. #239 la reemplaza. Administrador y root siguen en `InicioRolPage`. |
| `/perfil` | S05 Perfil y cuenta (interruptor de recomendaciones) | Cliente | #240 | — (ya existe) |
| `/admin/auditoria` | S32 Auditoría | Administrador | #241 | `?usuario_id=&accion=&desde=&hasta=&pagina=`: los filtros viven en la URL. |
| `/root/auditoria` | S32 Auditoría | Root | #241 | Los mismos. |
| `/muro?escribir=1` | S27 Muro del cliente | Cliente | #243 | `escribir=1` enfoca el campo del mensaje. |

- La ventana del chatbot (S30 y S31) **no es una ruta**: es un componente de `components/ui` que se monta en el layout para visitantes y clientes (#238). Se abre con `ChatFab` («Información») y con una función que #238 expone desde `layouts/`, que S29 usa en «Abrir información». Administrador y root no la ven.
- El menú no cambia: el administrador y el root ya tienen «Auditoría».

Flujos:

- **Recomendaciones.** Iniciar sesión como cliente → `/cliente` → `GET /recomendaciones` → «Ver vuelo» → `/vuelos/<id>`. Con `sin_historial` o `sin_vuelos`, la invitación con «Buscar vuelos» (`/buscar`) y «Abrir información».
- **Chatbot.** «Información» → `POST /chatbot/mensajes` con las últimas 20 entradas del historial (con los `vuelo_ids` de cada respuesta) → burbujas, tarjetas y enlaces. `503` → bloque de indisponibilidad con «buscar vuelos» y «escribir en tu muro» (o «crear una cuenta»). `429` → el `mensaje` del servidor.
- **Correo de recomendaciones.** `/perfil` → interruptor «Recomendaciones semanales» → `PUT /usuarios/me/suscripcion` con `{ "recomendaciones": <bool> }`.
- **Auditoría.** Menú «Auditoría» → `/admin/auditoria` o `/root/auditoria` → `GET /auditoria/usuarios` para el filtro y `GET /auditoria` con los filtros de la URL.

## Funciones entre módulos

Ninguna hace commit, salvo las que ya lo hacían: corren dentro de la transacción de quien llama (RNF-17). Los tipos de retorno son dataclasses del `service.py` del dueño. Cada dueño crea las suyas en su issue; este contrato no toca ningún `service.py`.

### `core.llm` · dueño: Líder (#230)

Adaptador compatible con OpenAI (RNF-26), tal como lo implementa #230 (`backend/app/core/llm.py`, PR #245). Si cambia, #230 avisa y este apartado se actualiza.

```python
# app/core/llm.py
RolMensaje = Literal["system", "user", "assistant", "tool"]


@dataclass(frozen=True)
class LlamadaHerramienta:
    id: str
    nombre: str
    argumentos: dict[str, Any]   # {} si el JSON es inválido o no es un objeto
    argumentos_json: str         # tal cual, para devolvérselo al proveedor en la ronda siguiente


@dataclass(frozen=True)
class Mensaje:
    rol: RolMensaje
    contenido: str = ""
    llamadas: tuple[LlamadaHerramienta, ...] = ()
    llamada_id: str | None = None   # obligatorio en un mensaje `tool`

    @classmethod
    def sistema(cls, texto: str) -> Self: ...
    @classmethod
    def usuario(cls, texto: str) -> Self: ...
    @classmethod
    def asistente(cls, texto: str = "", llamadas: Sequence[LlamadaHerramienta] = ()) -> Self: ...
    @classmethod
    def resultado(cls, llamada_id: str, contenido: str) -> Self: ...   # resultado de una herramienta


@dataclass(frozen=True)
class Herramienta:
    nombre: str
    descripcion: str
    parametros: Mapping[str, Any]   # JSON Schema; por defecto un objeto sin propiedades


@dataclass(frozen=True)
class RespuestaLLM:
    texto: str                                   # puede ser "" si solo hay llamadas
    llamadas: tuple[LlamadaHerramienta, ...] = ()
    modelo: str = ""                             # el modelo que respondió (principal o respaldo)
    tokens_entrada: int | None = None
    tokens_salida: int | None = None
    costo_usd: float | None = None
    finish_reason: str | None = None             # "stop", "tool_calls", "length"…

    def como_mensaje(self) -> Mensaje: ...       # la respuesta como mensaje `assistant`


class ProveedorNoDisponible(RuntimeError):
    """Ningún modelo respondió a tiempo, o no hay proveedor configurado (RF-71).
    No es un AppError: `chatbot.service` la convierte en su 503. Trae `motivo` e `intentos`
    para depurar; nunca la clave ni el cuerpo de las respuestas."""
    motivo: str
    intentos: tuple[Intento, ...]


def completar(
    mensajes: Sequence[Mensaje],
    *,
    herramientas: Sequence[Herramienta] | None = None,
    max_tokens: int | None = None,
    plazo_segundos: float | None = None,
) -> RespuestaLLM: ...
```

Cómo falla `completar`:

- Prueba `LLM_MODELO` y luego cada `LLM_MODELOS_RESPALDO`. Pasa al siguiente ante 403, 429, 5xx u otro error HTTP, tiempo agotado, error de conexión, respuesta que no es JSON, **respuesta vacía** o **respuesta cortada** (herramientas con `finish_reason: "length"`).
- Un **401 corta todo**: la clave no sirve para ningún modelo, y lanza `ProveedorNoDisponible` sin probar los respaldos.
- Todo cabe en `LLM_TIMEOUT_SEGUNDOS` (15 s de reloj, RF-71), contando los respaldos. `plazo_segundos` acota **esa llamada** (nunca más que `LLM_TIMEOUT_SEGUNDOS`): no es un plazo acumulado. Para repartir un solo plazo entre varias rondas, quien llama lo calcula en cada ronda (ver «Un solo plazo de 15 s por mensaje», en HU-46).
- Sin `LLM_BASE_URL`, `LLM_API_KEY` o `LLM_MODELO`, o si nada responde: `ProveedorNoDisponible`. El log nunca lleva la clave ni el contenido de los mensajes (RNF-15).

En los tests, el fixture `llm_falso` (`core/testing.py`) programa las respuestas y las llamadas a herramientas, sin red. `chatbot.service` convierte `ProveedorNoDisponible` en su error `503 chatbot_no_disponible` (una subclase de `AppError` en su `service.py`, #235).

### `reservas.service` · dueño: Backend B (#231) · lo llama `recomendacion`

```python
TipoEvento = Literal["reserva", "compra", "cancelacion"]


@dataclass(frozen=True)
class EventoDeCliente:
    tipo: TipoEvento
    ocurrido_en: datetime          # UTC: creación de la reserva, pago de la compra o cancelación
    vuelo_id: int
    vuelo_codigo: str
    origen: str                    # código de ciudad
    destino: str
    origen_zona_horaria: str       # para la franja y el fin de semana en hora local
    tipo_vuelo: Literal["nacional", "internacional"]
    salida: datetime               # UTC
    clase: Literal["economica", "primera"]
    tiquetes: int                  # tiquetes del cliente en ese vuelo y clase en ese evento
    precio_por_tiquete: int        # COP congelado, con la promoción si la hubo (RF-24)
    con_promocion: bool
    antelacion: timedelta          # salida - ocurrido_en


def eventos_de_cliente(
    db: Session, cliente_id: int, *, desde: datetime | None = None
) -> list[EventoDeCliente]:
    """Eventos de reserva, compra y cancelación del cliente (RF-60), del más antiguo al más
    reciente; con `desde`, solo los posteriores. Un evento por transacción, vuelo y clase: una
    compra de un trayecto completo da uno por vuelo. Una compra cuenta desde su pago
    (`pagada_en`); una reserva, desde su creación, en cualquier estado. Una consulta, sin N+1."""


def vuelos_de_cliente(db: Session, cliente_id: int) -> set[int]:
    """Vuelos con una reserva vigente o una compra activa o pendiente de pago del cliente,
    que la recomendación excluye (RF-62). Sin los cancelados, vencidos ni reembolsados."""
```

### `busqueda.service` y `usuarios.service` · dueño: Backend A (#232)

```python
# busqueda.service
@dataclass(frozen=True)
class BusquedaRegistrada:
    criterios: dict[str, Any]   # las claves de HU-20 que llegaron (codigo, origen, destino,
                                # tipo, fecha_desde, fecha_hasta, hora_desde, hora_hasta,
                                # duracion_min, duracion_max, precio_min, precio_max, clase)
                                # más "orden"; fechas y horas en ISO
    total: int                  # resultados de la búsqueda
    registrada_en: datetime     # UTC


def busquedas_de(
    db: Session, usuario_id: int, *, desde: datetime | None = None
) -> list[BusquedaRegistrada]:
    """Búsquedas registradas del cliente (RF-29, RF-60), de la más antigua a la más reciente;
    nunca las de otro. Una consulta."""
```

```python
# usuarios.service
@dataclass(frozen=True)
class Suscripciones:
    noticias: bool
    recomendaciones: bool


def cambiar_suscripcion(
    db: Session,
    usuario_id: int,
    *,
    noticias: bool | None = None,
    recomendaciones: bool | None = None,
) -> Suscripciones:
    """Cambia lo que llega y devuelve las dos preferencias (HU-08, HU-45). `noticias=True`
    exige el correo verificado (CorreoNoVerificado); `recomendaciones` no. Todo o nada."""


@dataclass(frozen=True)
class DestinatarioRecomendaciones:
    usuario_id: int
    email: str
    nombres: str


def destinatarios_recomendaciones(
    db: Session, ahora: datetime
) -> list[DestinatarioRecomendaciones]:
    """Clientes activos, con el correo verificado, la preferencia activa y sin correo de
    recomendaciones en los últimos 7 días (RF-63)."""


def marcar_correo_recomendaciones(db: Session, usuario_id: int, ahora: datetime) -> None:
    """Guarda la fecha del último correo de recomendaciones. Sin commit."""
```

`cambiar_suscripcion` cambia de firma: hoy devuelve `bool` y solo recibe `noticias`. #232 actualiza también el router.

### `recomendacion.service` · dueño: Líder (#234) · lo llaman el router, #237 y #242

```python
EstadoRecomendaciones = Literal["sin_historial", "sin_vuelos", "con_recomendaciones"]
DimensionPerfil = Literal[
    "destino", "ruta", "origen", "franja", "dia_semana", "precio", "clase", "antelacion"
]


@dataclass(frozen=True)
class VueloRecomendado:
    vuelo_id: int
    codigo: str
    tipo: Literal["nacional", "internacional"]
    origen: str
    origen_nombre: str
    origen_zona_horaria: str
    destino: str
    destino_nombre: str
    destino_zona_horaria: str
    salida: datetime
    clase: Literal["economica", "primera"]
    precio_base: int
    precio_vigente: int
    porcentaje_descuento: int | None
    dimension: DimensionPerfil
    motivo: str


@dataclass(frozen=True)
class ResultadoRecomendacion:
    estado: EstadoRecomendaciones
    recomendaciones: list[VueloRecomendado]


def recomendaciones_de(
    db: Session, cliente_id: int, *, ahora: datetime | None = None
) -> ResultadoRecomendacion:
    """Recomendaciones del cliente (HU-44, RF-62, RF-64): hasta `recomendaciones_max`, con su
    motivo. Recalcula y guarda el perfil si hay eventos nuevos o tiene más de 24 horas
    (flush, sin commit)."""
```

### `vuelos.service` y `muro.service` · para el «Objeto» de la auditoría (#236)

```python
# vuelos.service (#236)
def codigos_de_vuelos(db: Session, vuelo_ids: Sequence[int]) -> dict[int, str]:
    """Código STA-nnnnn de cada vuelo, en una consulta. Los ids que no existen no aparecen."""


# muro.service (@pandi-5, a pedido de #236)
def clientes_de_mensajes(db: Session, mensaje_ids: Sequence[int]) -> dict[int, int]:
    """Id del cliente dueño de cada mensaje del muro, en una consulta."""
```

### Las que ya existen

- `busqueda.service.buscar_vuelos(db, filtros, *, usuario, orden, pagina, por_pagina, ahora)` → `PaginaVuelosBusqueda`. Registra la búsqueda si `usuario` es un cliente.
- `vuelos.service.listar_promociones(db, *, estado, pagina, por_pagina, ahora)`, `listar_ciudades(db)`, `obtener_vuelo_detalle(db, vuelo_id)`, `precio_vigente(…)` y `limite_de_venta(tipo, salida)`.
- `reservas.service.listar_mis_viajes(db, usuario_id, *, tipo, estado, desde, hasta, pagina, por_pagina, ahora)`.
- `monedero.service.saldo_de(db, usuario_id) -> int`.
- `monedero.service.listar_movimientos(db, usuario_id, *, tipo, desde, hasta, pagina, por_pagina)` → `PaginaMovimientos`.
- `usuarios.service.nombres_de_usuarios(db, usuario_ids) -> dict[int, NombreDeUsuario]`.
- `core.mail.encolar_correo` y `core.red.ip_del_cliente`.

## Procesos programados nuevos

| Tarea | Issue | Cada | Qué hace |
|---|---|---|---|
| `recomendacion.actualizar_perfiles` | #234 | 1 hora | Recalcula los perfiles con `actualizado_en ≤ ahora − 24 h` (RF-61). Los eventos nuevos ya se reflejan antes, al leer. |
| `recomendacion.enviar_correo_semanal` | #237 | 1 hora | `destinatarios_recomendaciones` → `recomendaciones_de` → con `con_recomendaciones`, `encolar_correo` y `marcar_correo_recomendaciones`. |

Idempotentes y sin commit, como dice `AGENTS.md`: correr una tarea dos veces seguidas no cambia nada la segunda vez, ni envía dos correos. No necesitan la tolerancia de 2 minutos de RNF-18.

## Pendientes de infraestructura

1. **Adaptador y configuración (#230).** `core/llm.py`, los campos nuevos de `Settings` (tabla de [Convenciones](#convenciones-de-este-contrato)), `llm_falso` y `httpx` como dependencia.
2. Nada más: el correo semanal usa la cola de `core.mail` y el límite del chatbot, `core.red.ip_del_cliente`. No cambia Docker.

## Decisiones de este contrato

Puntos que el SRS, las HU y el issue dejan abiertos y que este contrato fija. Si alguno cambia, se cambia aquí, en el `schemas.py`, en los mocks y en los issues que lo citan.

1. **Dónde vive la conversación.** En el navegador (`sessionStorage`, se borra al iniciar o cerrar sesión), que manda hasta 20 entradas (10 turnos) en cada mensaje. El servidor no guarda nada y trata el historial como no confiable. Mensaje de 1 a 500 caracteres, `texto` del historial hasta 2000 y hasta 5 `vuelo_ids` por entrada, releídos del sistema.
2. **Cómo se arma la respuesta.** `texto` del modelo, pintado como texto plano. `vuelos` (hasta 5) y `enlaces` (hasta 3) los arma el servidor con los resultados de las herramientas y la lista permitida (RNF-29).
3. **Rutas que el chatbot puede enlazar.** `/buscar` (con `origen`, `destino`, `fecha_desde`, `fecha_hasta` y `clase`), `/vuelos/{id}`, `/check-in`, `/noticias`, `/mis-viajes`, `/monedero`, `/muro?escribir=1`, `/registro` y `/login`, cada una según el rol. El enlace al muro lleva `?escribir=1` (#243) y se agrega `/noticias` para las promociones (RF-67).
4. **Límite de mensajes.** `CHATBOT_MENSAJES_MAX` (30) por IP en `CHATBOT_MENSAJES_VENTANA_MINUTOS` (10), configurable (RNF-23). Por IP y no por sesión, porque el visitante no tiene sesión. `429 demasiados_intentos` con `Retry-After`.
5. **El 503 no trae enlaces.** El formato único no tiene dónde ponerlos: la interfaz pinta el bloque fijo según el rol (SUP-35, RF-71).
6. **Los errores del cuerpo del chatbot** son `422 datos_invalidos` con `campos`, como en las iteraciones anteriores; no hay `mensaje_muy_largo` ni `historial_invalido`.
7. **Historial suficiente (SUP-34).** Reservas en cualquier estado, compras que llegaron a pagarse y todas las búsquedas registradas (incluidas las de 0 resultados y las del chatbot con sesión). Umbrales configurables.
8. **El perfil se guarda.** Se recalcula al leer si hay eventos nuevos o tiene más de 24 horas, y la tarea horaria refresca los viejos (RF-61).
9. **El motivo sale de plantillas** por dimensión (tabla de [Tipos del módulo](#tipos-del-módulo)), no del modelo de lenguaje.
10. **`sin_vuelos`.** Historial suficiente sin ningún vuelo que cumplir: la pantalla muestra la invitación, como con `sin_historial`.
11. **Correo semanal.** 7 días desde el último envío, con una tarea horaria. Solo si hay recomendaciones.
12. **Suscripción.** `noticias` y `recomendaciones` opcionales, al menos uno, todo o nada. `recomendaciones` está activa por defecto y no exige el correo verificado.
13. **Auditoría.** `objeto`, `resumen_antes` y `resumen_despues` los arma el backend según el catálogo. `antes` y `despues` viajan crudos. Los nombres de las acciones los mapea la interfaz. `administrador.reactivar` se incluye (RF-26).
14. **El modelo que respondió** viaja en el encabezado `X-Chatbot-Modelo`, no en el cuerpo.
15. **Las búsquedas del chatbot** con sesión de cliente se registran como búsquedas del cliente (RF-29).
16. **El historial no es fuente de datos.** Los turnos del asistente falsificados son un riesgo aceptado por el líder, sin firmar el historial; lo limitan las herramientas, la relectura de los `vuelo_ids` públicos y las instrucciones de #235, y #233 lo prueba.
17. **La conversación pertenece a una identidad.** Se descarta cuando cambia la identidad de `useSesion`, también cuando la sesión vence (#238).
18. **Topes de la respuesta y del historial.** `texto` de la respuesta de 1 a 2000 caracteres (el servidor recorta o pone un texto fijo) y hasta 8000 caracteres entre todas las entradas del historial.
19. **«Resérvame ese vuelo»** devuelve la tarjeta releída y su enlace; un enlace `vuelo` solo apunta a un vuelo de `vuelos`.

## Mocks para el frontend

`frontend/src/mocks/` simula toda la API de esta iteración con MSW, igual que en la [iteración 3](iteracion-3.md#mocks-para-el-frontend). Se activan con `VITE_API_MOCK=true` en el `.env` y `docker compose up -d frontend`. Lo que se crea o cambia dura hasta recargar la página.

- Las recomendaciones y las respuestas del chatbot son **fijas**: los mocks no puntúan perfiles ni llaman a un modelo. Los precios sí salen de los vuelos de los mocks, así que coinciden con su detalle.
- El chatbot simulado elige la respuesta por palabras clave del mensaje, sin tildes y sin distinguir mayúsculas.

Usuarios de prueba (contraseña `Clave1234`), además de los de las iteraciones 1 a 3:

| Usuario | Para probar |
|---|---|
| `sofiamarin` | Cliente **sin historial**: `GET /recomendaciones` responde `sin_historial`. Correo de recomendaciones apagado. Un cliente que se registra en la sesión también responde `sin_historial`. |
| `lauragomez` | Cliente con **1 recomendación**, con reservas vigentes y saldo para el chatbot. Correo de recomendaciones activo. |
| `pedrorios` | Cliente con **4 recomendaciones**, una con promoción. Correo sin verificar: puede cambiar `recomendaciones`, pero no activar `noticias`. |
| `cruiz` | Administrador: auditoría y `403` en el chatbot y en las recomendaciones. |
| `root` | Auditoría y `403` en el chatbot y en las recomendaciones. |

Recomendaciones (precios de los vuelos de los mocks; salidas en hora local del origen):

| Cliente | Vuelo | Ruta y salida | Clase y precio | `dimension` y motivo |
|---|---|---|---|---|
| `lauragomez` | STA-00142 | Pereira → Medellín, 15/04/2027 07:40 | Económica $ 185.000 | `destino`: «Porque sueles volar a Medellín.» |
| `pedrorios` | STA-00131 | Pereira → Bogotá, 15/04/2027 06:00 | Económica $ 262.500 → **$ 210.000 (20 %)** | `precio`: «Porque buscas precios bajos y este vuelo está en promoción.» |
| `pedrorios` | STA-00160 | Pereira → Cartagena, 20/04/2027 09:15 | Primera $ 950.000 | `clase`: «Porque sueles viajar en primera clase.» |
| `pedrorios` | STA-00104 | Pereira → Nueva York, 15/04/2027 23:10 | Económica $ 1.450.000 | `franja`: «Porque sueles volar en la noche.» |
| `pedrorios` | STA-00205 | Bogotá → Madrid, sábado 17/04/2027 22:00 | Económica $ 2.450.000 | `dia_semana`: «Porque sueles volar los fines de semana.» |

Chatbot. Se revisan en este orden, y gana la primera que aplica:

| Si el mensaje… | Respuesta |
|---|---|
| es `prueba 503` | `503 chatbot_no_disponible`. |
| es `prueba 429` | `429 demasiados_intentos` con `Retry-After: 600`. |
| (cualquier otro) | Cuenta para el límite: el 31.º mensaje en 10 minutos responde `429` con `Retry-After`. |
| contiene «usuario » u «otra persona» | «No puedo mostrarte información de otras personas.» |
| contiene «poema», «partido» o «chiste» | «Solo puedo ayudarte con vuelos y servicios de la aerolínea. ¿Buscamos otro destino?» (solo texto). |
| contiene «queja» o «reclamo» | Cliente: «Para eso te atiende una persona.» con el enlace `muro`. Visitante: «Para eso te atiende una persona en tu muro. Crea una cuenta para escribir.» con `registro`. |
| contiene «reservame», «reserva ese» o «comprame» | «No puedo reservar por ti. Abre el vuelo para reservarlo.» con la tarjeta y el enlace `vuelo` del primer `vuelo_ids` de la última entrada del asistente (STA-00131 si no hay o no existe). |
| contiene «saldo» | Cliente: «Tienes $ {saldo} en tu monedero.» (el mismo saldo de `GET /monedero`) con `monedero`. Visitante: «Para consultar tu saldo, inicia sesión.» con `login` y `registro`. |
| contiene «reserva» | Cliente: «Tu reserva H4N8WQ, Pereira → Bogotá, vence el dd/mm/aaaa a las hh:mm.», una línea por reserva vigente (hora de Colombia), o «No tienes reservas vigentes.», con `mis_viajes`. Visitante: «Para consultar tus reservas, inicia sesión.» con `login` y `registro`. |
| contiene «busca» o «vuelos de» | «Encontré 2 vuelos de Pereira a Bogotá el 15/04/2027:» con las tarjetas STA-00131 (económica $ 210.000, 20 %) y STA-00158 (económica $ 240.000), y los enlaces `vuelo` (`/vuelos/131`) y `buscar` (`/buscar?origen=PEI&destino=BOG&fecha_desde=2027-04-15&fecha_hasta=2027-04-15`). |
| contiene «promocion» | «Hay una promoción vigente: 20 % en económica en STA-00131.» con la tarjeta de STA-00131 y `noticias`. |
| contiene «check-in» o «checkin» | «El check-in abre 24 horas antes de la salida y cierra 1 hora antes.» con `check_in`. |
| contiene «madrid» | «Hasta 3 horas antes de la salida, porque es internacional. Te devolvemos el 100 % a tu monedero.» (solo texto). |
| contiene «cali» | «Cali es nacional: puedes cancelar hasta 1 hora antes.» (solo texto). |
| (ninguna) | «Puedo ayudarte con vuelos, reservas, check-in, monedero y las reglas de la aerolínea. ¿Qué necesitas?» |

Cada respuesta trae `X-Chatbot-Modelo: mock`. El mensaje vacío o de más de 500 caracteres, el historial de más de 20 entradas, un `rol` que no sea `usuario` ni `asistente`, un `texto` del historial vacío o de más de 2000 caracteres más de 5 `vuelo_ids` en una entrada y más de 8000 caracteres entre todas las entradas responden `422`, como el backend.

Auditoría: 27 registros entre el 02/09/2026 y el 25/11/2026, de `cruiz` (12), `mlopez` (7) y `root` (8), con las 10 acciones. Son dos páginas de 20.

| Id | Fecha (Colombia) | Usuario | Acción | Objeto | Antes → Después |
|---|---|---|---|---|---|
| 1 | 02/09/2026 10:20 | root | `administrador.crear` | cruiz | — → «Invitación enviada a carlos.ruiz@avianco.test» |
| 2 | 05/09/2026 08:05 | root | `administrador.crear` | mlopez | — → «Invitación enviada a maria.lopez@avianco.test» |
| 3 | 10/09/2026 09:00 | cruiz | `vuelo.crear` | STA-00012 | — → «Pereira → Bogotá, 29/09/2026 08:05» |
| 4 | 10/09/2026 09:05 | cruiz | `vuelo.crear` | STA-00009 | — → «Bogotá → Madrid, 27/09/2026 22:00» |
| 5 | 12/09/2026 11:00 | mlopez | `vuelo.crear` | STA-00007 | — → «Cali → Cartagena, 27/09/2026 17:50» |
| 6 | 15/09/2026 10:00 | cruiz | `vuelo.crear` | STA-00031 | — → «Pereira → Bogotá, 10/12/2026 06:00» |
| 7 | 15/09/2026 10:10 | cruiz | `vuelo.crear` | STA-00044 | — → «Barranquilla → Bucaramanga, 05/11/2026 10:30» |
| 8 | 20/09/2026 10:00 | mlopez | `vuelo.crear` | STA-00051 | — → «Pereira → Medellín, 10/12/2026 07:40» |
| 9 | 27/09/2026 09:00 | root | `administrador.crear` | pgomez | — → «Invitación enviada a paula.gomez@avianco.test» |
| 10 | 27/09/2026 12:30 | mlopez | `vuelo.crear` | STA-00090 | — → «Medellín → Buenos Aires, 02/11/2026 07:00» |
| 11 | 28/09/2026 08:00 | cruiz | `muro.responder` | Muro de Julián Mesa | — → «Con gusto, Julián. ¡Buen viaje!» |
| 12 | 29/09/2026 08:15 | mlopez | `muro.responder` | Muro de Laura Gómez Ríos | — → «Laura, lamentamos el retraso. Revisamos el caso y te escribimos con la respuesta…» |
| 13 | 29/09/2026 16:02 | cruiz | `vuelo.editar` | STA-00031 | «Precio económica $ 262.500» → «Precio económica $ 280.000» |
| 14 | 29/09/2026 16:40 | root | `administrador.crear` | jtorres | — → «Invitación enviada a jorge.torres@avianco.test» |
| 15 | 30/09/2026 10:40 | cruiz | `muro.responder` | Muro de Laura Gómez Ríos | — → «Ya quedó registrado el reclamo con el número 2026-118.» |
| 16 | 30/09/2026 15:10 | cruiz | `promocion.crear` | STA-00031 | — → «40 %, económica, 01/10/2026 a 04/10/2026» |
| 17 | 02/10/2026 09:00 | root | `administrador.reenviar_invitacion` | jtorres | — → «Invitación enviada a jorge.torres@avianco.test» |
| 18 | 05/10/2026 10:00 | root | `administrador.desactivar` | amejia | «Activo» → «Inactivo» |
| 19 | 06/10/2026 09:00 | root | `administrador.desactivar` | mlopez | «Activo» → «Inactivo» |
| 20 | 06/10/2026 10:00 | root | `administrador.reactivar` | mlopez | «Inactivo» → «Activo» |
| 21 | 18/10/2026 09:12 | cruiz | `promocion.crear` | STA-00076 | — → «30 %, económica, 18/10/2026 a 26/10/2026» |
| 22 | 19/10/2026 11:40 | mlopez | `promocion.crear` | STA-00088 | — → «20 %, primera, 01/11/2026 a 14/11/2026» |
| 23 | 20/10/2026 10:00 | cruiz | `vuelo.cancelar` | STA-00044 | «Programado» → «Cancelado» |
| 24 | 05/11/2026 10:00 | mlopez | `vuelo.crear` | STA-00131 | — → «Pereira → Bogotá, 15/04/2027 06:00» |
| 25 | 10/11/2026 07:30 | mlopez | `promocion.crear` | STA-00131 | — → «20 %, económica, 10/11/2026 a 09/04/2027» |
| 26 | 24/11/2026 09:00 | cruiz | `vuelo.cancelar_fuerza_mayor` | STA-00211 | «Programado» → «Cancelado. Motivo: Obstrucción de pista» |
| 27 | 25/11/2026 10:00 | cruiz | `vuelo.editar` | STA-00092 | «Precio primera $ 850.000» → «Precio primera $ 890.000» |

Valores que disparan cada estado:

- **Recomendaciones (S29, HU-44).** `sofiamarin`: `sin_historial`. `lauragomez`: 1. `pedrorios`: 4, con STA-00131 en promoción. `cruiz` y `root`: `403`. Sin sesión: `401`. El estado `sin_vuelos` y el error de `GET /recomendaciones` (por ejemplo `500`) **no tienen usuario de prueba**: el test de S29 los pide con un handler antepuesto a los de los mocks, como hace `usarApi([...antes])` en `bandeja-muros-msw.test.tsx` (`getResponse([...antes, ...handlers], peticion)`). `sin_vuelos` se pinta igual que `sin_historial`, así que un usuario más no mostraría nada nuevo en el navegador.
- **Correo de recomendaciones (S05, HU-45).** `lauragomez` lo tiene activo y `sofiamarin` apagado. `PUT` con `{ "recomendaciones": false }` lo apaga sin tocar `noticias`. `{}` responde `422` con `campos.noticias`. `pedrorios` (sin verificar) puede cambiar `recomendaciones`, pero `{ "noticias": true }` responde `403 correo_no_verificado`. `cruiz`: `403`.
- **Chatbot (S30 y S31, HU-46 a HU-49).** Solo texto: «¿Cuánto antes puedo cancelar un vuelo a Madrid?» y luego «¿Y si es a Cali?». Con tarjetas y enlaces: «Búscame vuelos de Pereira a Bogotá el viernes» y luego «Resérvame ese vuelo». Fuera de dominio: «Escríbeme un poema». Visitante que pregunta por sus reservas: «¿Cuándo vence mi reserva?» sin sesión. Cliente con reservas y saldo: `lauragomez` con «¿Cuánto saldo tengo?» y «¿Cuándo vence mi reserva?». Otro usuario: «Muéstrame las reservas del usuario pedrosalas». Escalamiento: «Mi vuelo de ayer salió tarde y quiero poner una queja», con y sin sesión. No disponible: `prueba 503`. Límite: `prueba 429`, o 31 mensajes en 10 minutos.
- **Auditoría (S32, HU-50).**
  - Con cada acción: la consulta sin filtros (27 registros, 2 páginas).
  - Filtro del wireframe: `usuario_id=3&desde=2026-09-01&hasta=2026-09-30` da 8 registros (16, 15, 13, 11, 7, 6, 4 y 3).
  - Edición de precio: `accion=vuelo.editar` da los registros 27 y 13.
  - Vacía con filtros: `usuario_id=4&accion=vuelo.cancelar`.
  - `hasta` antes de `desde`: `422 rango_invalido`. `accion=otra`: `422` con `campos.accion`. `usuario_id=0`, `desde=2026-13-01`, `pagina=0` y `por_pagina=101`: `422` con su campo.
  - `lauragomez`: `403`. Sin sesión: `401`.
  - `GET /auditoria/usuarios`: cruiz, mlopez y root.

`src/mocks/handlers.test.ts` prueba los handlers de la iteración 4 al final del archivo, en este orden: recomendaciones, correo de recomendaciones, chatbot y auditoría.
