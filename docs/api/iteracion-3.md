# Contrato de la API · Iteración 3

HU-32 a HU-43: cancelación de un vuelo por fuerza mayor, decisión del cliente (reembolso o reubicación), cancelación de compras y reservas, histórico de viajes, check-in, cambio de silla, pasabordo y muro de clientes. Este archivo es el contrato acordado antes de implementar: los `schemas.py` de `vuelos`, `reservas`, `checkin` y `muro` ya lo reflejan y la documentación interactiva (http://localhost:8000/docs) lo muestra completo.

Las convenciones generales (prefijo, `snake_case`, UTC, COP, cookie de sesión, formato único de error) están en [`README.md`](README.md), las de la iteración 1 (roles, paginación, validación) en [`iteracion-1.md`](iteracion-1.md#convenciones-de-este-contrato) y las de reservas y monedero en [`iteracion-2.md`](iteracion-2.md#convenciones-de-este-contrato). Aquí solo se agrega lo nuevo.

## Estado

- Cada endpoint de este archivo existe en el backend como **stub**: valida la sesión, el rol y el cuerpo, y responde `501 no_implementado`. El issue de cada HU reemplaza el stub por la implementación sin cambiar la firma. El docstring de cada endpoint y las `description` de los campos salen en `schema.d.ts`: si cambian, hay que correr `npm run gen:api`.
- Los modelos y las funciones que el check-in toma de `reservas` (#177) y el mapa de sillas `SeatMap` (#179) ya están en `main`. Los modelos y el `service.py` del check-in (#178 y #200) también están en `main`; solo les faltan los endpoints. `muro` todavía no tiene `service.py` ni `models.py`: su dueño los crea en #186. Este contrato no toca ningún `service.py`, salvo los `Literal` de acciones y entidades de `auditoria.service`.
- El frontend puede avanzar sin esperar al backend con la API simulada (MSW); ver [Mocks para el frontend](#mocks-para-el-frontend).

| Endpoints o funciones | Issue que los implementa |
|---|---|
| `GET` y `POST /vuelos/{vuelo_id}/fuerza-mayor`, `reservas.service.cancelar_por_fuerza_mayor`, `vuelos.service.fuerza_mayor_de`, la tarea `reservas.reembolsar_sin_decision` | #180 |
| `GET` y `POST /compras/{compra_id}/decision`, `vuelos.service.alternativas_de` | #195 |
| `POST /reservas/{reserva_id}/cancelar` | #181 |
| `GET /compras/{compra_id}/cancelacion`, `POST /compras/{compra_id}/cancelar` | #182 |
| `GET /mis-viajes` ampliado, `GET /reservas/{reserva_id}` y los campos nuevos de `Viaje` | #183 |
| `POST /checkin/consultas`, `POST /checkin/confirmaciones`, `GET` y `POST /checkin/compras/{compra_id}`, `POST /checkin/tiquetes/{tiquete_id}/reenviar` | #184 |
| `GET /checkin/tiquetes/{tiquete_id}/sillas`, `POST /checkin/tiquetes/{tiquete_id}/silla` | #185 |
| `GET /muro`, `POST /muro/mensajes`, `GET /muros/mensajes`, `GET /muros/clientes/{cliente_id}`, `POST /muros/mensajes/{mensaje_id}/respuestas` | #186 |
| `checkin.service` (ventana, límite por IP) y los modelos del check-in | #178 y #200 (ya en `main`) |
| `checkin.pasabordo` (PDF y QR) | #176 |
| `core` (configuración e IP del cliente) | #175 |

Lo que ya existe en `main` y este contrato usa tal como está:

- `reservas.models.EstadoTiquete` ya tiene `pendiente_decision`, pero `reservas/schemas.py` no lo tenía: este contrato lo agrega y es un **cambio de un schema que ya existe** (ver [Tipos del módulo](#tipos-del-módulo)).
- La reubicación ya tiene su modelo (#177): el tiquete nuevo se guarda con `tiquete_original_id` (único) en la misma compra y hay un tramo por vuelo (`uq_tramos_transaccion_orden_clase_vuelo`).
- `reservas.service._reembolsar_tiquetes` (privado) es el reembolso común. Lo usan #180, #182 y #195.
- `reservas.service._viaje_de` (que arma `Viaje`) todavía no soporta la reubicación: con un tiquete reubicado lanza `KeyError`, porque arma un tramo por `orden`. Lo corrigen #195 y #183 según este contrato (`TramoViaje.reemplaza_tramo`).

## Convenciones de este contrato

**Roles (Apéndice B).** El check-in rápido es del **visitante y del cliente**: administrador y root reciben `403 sin_permiso`. El mapa de sillas y el cambio de silla son del cliente o de quien trae el acceso del check-in rápido. El check-in desde la cuenta, el reenvío del pasabordo, las cancelaciones, la decisión y el histórico son solo del cliente. La bandeja de muros y las respuestas son solo del administrador (el root recibe `403`); escribir en el muro es solo del cliente. Sin sesión, `401 no_autenticado`, y con otro rol `403 sin_permiso` (RNF-10). Un cliente nunca ve ni toca lo de otro: un id ajeno responde `404 no_encontrado`, igual que uno que no existe. Las reglas de rol van en dependencias del router, así que el `403` sale antes que el `422` del cuerpo.

**El correo sin verificar no bloquea.** Cancelar, decidir, hacer el check-in y escribir en el muro no cobran nada, así que no piden el correo verificado (HU-02 solo exige verificarlo para reservar, comprar y pagar).

**El acceso del check-in rápido.**

- `POST /checkin/consultas` entrega `acceso`: un JWT HS256 firmado con `settings.jwt_secret`, con `aud="checkin"`, la lista de `tiquete_ids` consultados y vencimiento a los 30 minutos.
- Viaja en el encabezado `X-Acceso-Checkin` en `POST /checkin/confirmaciones`, `GET /checkin/tiquetes/{id}/sillas` y `POST /checkin/tiquetes/{id}/silla`. **Nunca** va en la URL ni en el cuerpo de un GET.
- Solo alcanza los tiquetes de esa consulta: otro tiquete responde `404`.
- Un acceso vencido o adulterado responde **`403 acceso_vencido`**, no `401`: un `401` cerraría la sesión de un cliente que usa el check-in rápido (`auth/consultas.ts`).
- Si llega el encabezado, manda el encabezado; si no, la sesión del cliente comprador. Sin ninguno de los dos, `401`.

**Horas.**

- Todo instante viaja en UTC y cada ciudad trae su `zona_horaria`. Los mensajes de error que citan una hora la dan en la **hora local del origen** del vuelo, con el formato `dd/mm/aaaa hh:mm` (IU-05).
- La ventana del check-in es el intervalo semiabierto `[salida − 24 h, salida − 1 h)` (RF-49): para una salida el 10/12 a las 08:00, el 09/12 a las 08:00:00 ya está abierta, el 10/12 a las 06:59:59 sigue abierta y el 10/12 a las 07:00:00 ya cerró. Es la misma convención del límite de venta (`ahora < límite`).
- El límite para cancelar una compra es el límite de venta: `vuelos.service.limite_de_venta` (1 hora antes de la salida, 3 si es internacional; SUP-07, RF-43).
- El plazo para decidir tras una fuerza mayor es de 48 horas desde la cancelación (RF-20).
- Los filtros por fecha de la bandeja usan la fecha de Colombia.

**Estados de un tiquete.** A los de la [iteración 2](iteracion-2.md#tipos-del-módulo-2) se suma `pendiente_decision`.

| Estado | Significado |
|---|---|
| `comprado` | Pagado y vigente. |
| `pendiente_decision` | Su vuelo se canceló por fuerza mayor y el cliente tiene 48 horas para decidir (HU-33). No es un estado activo: su silla y su documento quedan libres desde la cancelación del vuelo. |
| `reembolsado` | Reembolsado por fuerza mayor: por decisión del cliente o porque el plazo venció (`valor_reembolsado`). |
| `reubicado` | Cambiado a un vuelo alternativo. El tiquete nuevo tiene `tiquete_original_id`. Libera su silla. |
| `cancelado` | Cancelado por el cliente (HU-34 o HU-35). Si estaba pagado, trae `valor_reembolsado`. |

**Estados de una compra pagada.** Se derivan de sus tiquetes, en este orden:

| Si… | Estado |
|---|---|
| Hay tiquetes vigentes (`comprado` en un vuelo que no ha llegado, o `pendiente_decision`) y alguno se reubicó | `reubicada` |
| Hay tiquetes vigentes y ninguno se reubicó | `activa` |
| No hay vigentes pero sí `comprado` de vuelos que ya llegaron | `realizada` |
| Todos están en estado terminal y todos terminaron `reembolsado` | `reembolsada` |
| Todos están en estado terminal y alguno no terminó `reembolsado` | `cancelada` |

`cancelada`, `reembolsada` y `reubicada` se **guardan**: el service las recalcula tras cada cambio con un ayudante privado de reservas, y `cancelada_en` se guarda al pasar a `cancelada` o `reembolsada`. `realizada` **se calcula al leer**, como estado efectivo (igual que `vencida`): no hay tarea nueva, porque `listar_mis_viajes` ya filtra en Python y así no se suman dos tolerancias de RNF-18. `GET /mis-viajes?estado=` filtra por el estado efectivo, `realizada` incluida.

**Dinero.** Enteros en COP. El reembolso es el precio congelado del tramo (RF-24), que ya incluye la promoción. Cada operación acredita **un movimiento por compra**, con `referencia` igual al código de reserva: cancelar N tiquetes de una compra o decidir varios reembolsos a la vez suma un solo movimiento. La tarea de las 48 horas crea uno por compra en cada corrida.

**Todo o nada.** Las decisiones, las cancelaciones y el check-in por lotes se aplican completos o no se aplica ninguno (RNF-17).

**Topes técnicos.** Una solicitud de decisión, de cancelación o de check-in lleva como máximo 40 tiquetes (20 viajeros × 2 tramos). Los textos del muro, hasta 2000 caracteres. Los topes de negocio (5 tiquetes por vuelo, 48 horas, 24 h y 1 h del check-in) no van en los schemas, para poder configurarlos (RNF-23).

**Validación.** Como en la iteración 1: tipo y formato los valida Pydantic (`422 datos_invalidos` con `campos`) y las reglas de negocio el `service.py`, con los códigos de cada tabla. Los errores de una lista van con el índice: `decisiones.0.vuelo_id`.

### Errores comunes

Además de los de [`README.md`](README.md), de la [iteración 1](iteracion-1.md#errores-comunes) y de la [iteración 2](iteracion-2.md#errores-comunes):

| HTTP | `codigo` | Cuándo |
|---|---|---|
| 409 | `vuelo_cerrado` | El vuelo ya salió, se realizó o está cancelado. Mensaje: «El vuelo ya salió, se realizó o está cancelado.» (HU-32). |
| 409 | `plazo_vencido` | Decidir un tiquete que sigue `pendiente_decision` con `decidir_hasta ≤ ahora`, o que la tarea ya reembolsó (`cancelado_en ≥ decidir_hasta`). Mensaje: «Pasó el plazo de 48 horas para decidir: reembolsamos el tiquete a tu monedero.» |
| 409 | `decision_tomada` | El cliente ya decidió sobre el tiquete (reembolsado o reubicado por él), aunque el plazo ya haya vencido. Mensaje: «Ya decidiste sobre este tiquete.» |
| 422 | `alternativa_invalida` | El vuelo de la reubicación no es una de las alternativas, o llega después de la salida del regreso que se conserva. Mensaje: «El vuelo elegido no sirve para reubicar el tiquete.»; `campos["decisiones.N.vuelo_id"]`: «Elige uno de los vuelos alternativos que te ofrecemos.» o «Este vuelo llega después de la salida de tu regreso.» |
| 409 | `estado_invalido` | Cancelar o previsualizar la cancelación de una compra que no está pagada. Mensaje: «Solo se cancela una compra pagada.» |
| 409 | `tiquete_con_checkin` | Cancelar un tiquete cuyo viajero ya hizo el check-in, hacer el check-in de quien ya lo hizo o cambiar la silla después del check-in. Mensajes: «Un viajero ya hizo el check-in: su tiquete no se puede cancelar.», «Un viajero ya hizo el check-in.» y «Este viajero ya hizo el check-in: su silla ya no se cambia.» |
| 409 | `fuera_de_plazo` | Cancelar un tiquete pasado el límite (el de la venta). Mensaje: «La cancelación de STA-00210 cerró el 02/12/2026 a las 08:40: se cancela hasta 1 hora antes de la salida (3 horas si es internacional).» |
| 422 | `menor_sin_adulto` | La cancelación deja a un menor sin adulto en el vuelo. `campos.tiquete_ids`: «Cancela también a los menores o deja a un adulto en el vuelo.» También al reubicar (RF-35). |
| 409 | `reserva_no_vigente` | Cancelar una reserva vencida, cancelada o pagada. Mensaje: «La reserva ya no está vigente: venció, se canceló o ya está pagada.» |
| 409 | `viajero_duplicado` | Al reubicar, el documento ya tiene un tiquete activo en el vuelo alternativo (RF-34). |
| 409 | `clase_agotada` | Al reubicar, el vuelo alternativo ya no tiene sillas en la clase (RF-33). |
| 404 | `sin_tiquetes_para_checkin` | La consulta del check-in rápido no encontró nada. Es la misma respuesta (y el mismo mensaje) si el código no existe, si no tiene tiquetes pagados de vuelos programados o si el documento no tiene tiquetes con la ventana abierta. Mensaje: «No encontramos tiquetes para hacer el check-in con esos datos. Revisa el código o el documento.» |
| 403 | `acceso_vencido` | El acceso de la consulta venció o no es válido. Mensaje: «Tu consulta de check-in venció. Vuelve a buscar con tu código de reserva o tu documento.» |
| 409 | `checkin_cerrado` | La ventana no está abierta. Mensajes: «El check-in de STA-00214 abre el 04/12/2026 a las 09:00.» o «El check-in de STA-00210 cerró el 02/12/2026 a las 08:40.» |
| 409 | `sin_checkin` | Reenviar el pasabordo de un viajero sin check-in. Mensaje: «Este tiquete todavía no tiene check-in: no hay pasabordo para reenviar.» |
| 409 | `silla_ocupada` | La silla ya tiene dueño (otro viajero la tomó mientras se elegía). Mensaje: «La silla 9A acaba de ser ocupada por otro viajero. Elige otra.» |
| 409 | `cambio_de_silla_usado` | El viajero ya usó su único cambio de silla del vuelo (RF-53). Mensaje: «Ya usaste el cambio de silla de este vuelo. Puedes confirmar la silla que tienes.» |
| 422 | `silla_de_otra_clase` | La silla no es de la clase del tiquete o no existe en la cabina. `campos.numero_silla`: «Elige una silla de tu clase.» |
| 429 | `demasiados_intentos` | 10 consultas fallidas en 10 minutos desde la misma IP (RNF-13). Trae el encabezado `Retry-After` (segundos). Mensaje: «Hiciste demasiadas consultas de check-in. Intenta de nuevo en 10 minutos.» |
| 422 | `rango_invalido` | `GET /muros/mensajes` con `hasta` anterior a `desde`. `campos.hasta`: «La fecha final no puede ser anterior a la inicial.» |
| 501 | `no_implementado` | El endpoint todavía es un stub. |

Los montos de los mensajes van en COP con punto de miles («$ 300.000»), igual que en la interfaz (IU-06).

## Endpoints por historia

### Módulo vuelos · dueño: Backend B

#### HU-32 Cancelar vuelo por fuerza mayor

| Método | Ruta | Rol | Respuesta |
|---|---|---|---|
| GET | `/api/v1/vuelos/{vuelo_id}/fuerza-mayor` | Administrador | `200 FuerzaMayorVistaPrevia` |
| POST | `/api/v1/vuelos/{vuelo_id}/fuerza-mayor` | Administrador | `200 FuerzaMayorSalida` |

`GET` es la vista previa del diálogo S10: lo que pasaría al cancelar, sin guardar nada.

```json
{
  "vuelo": { "id": 135, "codigo": "STA-00135", "tipo": "nacional", "…": "Vuelo" },
  "tiquetes_afectados": 42,
  "reservas_anuladas": 1,
  "plazo_horas": 48,
  "decidir_hasta": "2026-12-04T14:00:00Z"
}
```

`FuerzaMayorEntrada`, el cuerpo del `POST`:

```json
{ "motivo": "huelga", "detalle": "Paro de controladores aéreos." }
```

- `motivo` es obligatorio y sale de un catálogo: `desastre_natural` (Desastre natural), `protesta` (Protesta), `huelga` (Huelga), `obstruccion_pista` (Obstrucción de pista) y `otro` (Otro). Son las opciones del select de S10 y de RF-20.
- `detalle` es opcional, hasta 500 caracteres, y es el texto que ven los pasajeros. Con `otro` es obligatorio.

`FuerzaMayorSalida`:

```json
{
  "vuelo": { "id": 135, "estado": "cancelado", "cancelable": false, "…": "VueloAdmin" },
  "motivo": "huelga",
  "detalle": "Paro de controladores aéreos.",
  "tiquetes_afectados": 42,
  "reservas_anuladas": 1,
  "decidir_hasta": "2026-12-04T14:00:00Z"
}
```

Reglas:

- Aplica a un vuelo `programado` que todavía no salió, **tenga o no tiquetes vendidos**. Es la única forma de cancelar uno con tiquetes (`POST /vuelos/{id}/cancelar` responde `vuelo_con_tiquetes`, HU-16).
- En una sola transacción (RNF-17): el vuelo pasa a `cancelado`; cada tiquete `comprado` pasa a `pendiente_decision` con `decidir_hasta = cancelado_en + 48 h`; las reservas vigentes y las compras sin pagar se anulan (sus tiquetes pasan a `cancelado` y se liberan sus sillas); las promociones del vuelo se cancelan; se guarda el motivo; se encola el aviso por correo al **cliente comprador** de cada compra afectada **y a cada viajero** con tiquete en el vuelo (RF-20), con el motivo, el plazo y el enlace a la decisión; y se audita con `vuelo.cancelar_fuerza_mayor` (motivo, tiquetes y reservas).
- El motivo **no** viaja en `VueloDetalle`: sale en `GET /compras/{id}/decision` (`fuerza_mayor`) con `vuelos.service.fuerza_mayor_de`.
- El stub ya valida `motivo`/`detalle`: con `otro` y sin detalle (o solo espacios) responde `422` con `campos.detalle`. En la implementación esa regla va después del `404` y del `409`.
- Las 48 horas corren desde la cancelación: es el momento en que se encola el aviso.
- La tarea `reservas.reembolsar_sin_decision` reembolsa lo que no se decidió a tiempo (ver [Procesos programados nuevos](#procesos-programados-nuevos)).

| HTTP | `codigo` | Cuándo |
|---|---|---|
| 404 | `no_encontrado` | El vuelo no existe. |
| 409 | `vuelo_cerrado` | El vuelo ya salió, se realizó o está cancelado. |
| 422 | `datos_invalidos` | `campos.motivo` (obligatorio o fuera del catálogo); con `otro` y sin detalle, `campos.detalle`: «Describe el motivo para los pasajeros.» |

### Módulo reservas · dueño: Backend B

#### Tipos del módulo

Los schemas de [la iteración 2](iteracion-2.md#tipos-del-módulo-2) cambian así. Es un **cambio de contrato** de los schemas existentes `EstadoTiquete`, `TiqueteViaje`, `TramoViaje` y `Viaje`: los campos nuevos tienen valor por defecto en el backend, y cada modelo lleva `json_schema_serialization_defaults_required`, como `UsuarioSalida`, para que salgan **requeridos** en los tipos de TypeScript. Quien arma un `Viaje` a mano (los mocks, los tests de las páginas) debe completarlos.

`EstadoTiquete` agrega `pendiente_decision`:

`bloqueado`, `reservado`, `comprado`, **`pendiente_decision`**, `cancelado`, `vencido`, `reembolsado`, `reubicado`.

`TiqueteViaje` agrega:

| Campo | Significado |
|---|---|
| `decidir_hasta` | `datetime \| null`. Fin del plazo de 48 horas para decidir (UTC). Solo en los tiquetes que pasaron por una fuerza mayor. |
| `cancelado_en` | `datetime \| null`. Cuándo se canceló, se reembolsó o se reubicó. |
| `valor_reembolsado` | `int \| null`. COP acreditados al monedero; solo en un tiquete reembolsado o cancelado con reembolso. |
| `tiquete_original_id` | `int \| null`. En el tiquete nuevo de una reubicación, el tiquete reubicado al que reemplaza. |
| `checkin` | `bool`. El viajero ya hizo el check-in. |

`TramoViaje` agrega:

| Campo | Significado |
|---|---|
| `orden` | `int`. `0` es la ida y `1` el regreso (RF-40). El vuelo alternativo de una reubicación **hereda el `orden`** del tramo que reemplaza. Es lo que dice qué tramo es la ida y cuál el regreso: la posición en `tramos` ya no lo dice. |
| `reemplaza_tramo` | `int \| null`. Reubicación: índice del tramo cancelado que este vuelo alternativo reemplaza. El alternativo va **al final** de `tramos`. `null` en los demás. |

`TiqueteViaje.tramo` y `TiqueteCancelable.tramo` son el **índice en `tramos`**; para saber si es la ida o el regreso se mira `TramoViaje.orden` (y `reemplaza_tramo` para saber cuál reemplaza). La ida de un viaje es el tramo con `orden` 0 (el original o, tras una reubicación, el alternativo); el regreso, el de `orden` 1.

`orden` tiene un valor por defecto en el schema y `Viaje` lo completa con el índice del tramo (o con el `orden` del tramo que reemplaza) cuando quien lo arma no lo da, así que `viaje_de` sigue funcionando sin cambios. #183 lo llena explícitamente al armar la reubicación.

`Viaje` agrega, después de `total_pendiente`:

| Campo | Significado |
|---|---|
| `cancelada_en` | `datetime \| null`. Cuándo se canceló la reserva o la compra, o se reembolsó (UTC). |
| `total_reembolsado` | `int`, 0 por defecto. Suma de `valor_reembolsado` de sus tiquetes. |
| `acciones` | `AccionesViaje`. Lo que el cliente puede hacer ahora con el viaje. |

**`total` cambia de definición** con la reubicación (B1): es la suma de los precios congelados de los tiquetes que **no** están `reubicado`, porque el valor de un tiquete reubicado pasa al tiquete nuevo (que repite su precio) y no se cuenta dos veces. Los cancelados y los reembolsados sí cuentan: es lo que se cobró. `_viaje_de` hoy suma todos los tiquetes; #183 lo corrige al soportar la reubicación (junto con el `KeyError` de arriba).

`AccionesViaje` lo calcula el servidor con la hora de la consulta; la interfaz no repite las reglas:

| Campo | Regla |
|---|---|
| `pagar` | Reserva `vigente` con `total_pendiente > 0` (HU-27). |
| `cancelar` | Reserva `vigente` (HU-35), o compra con algún tiquete cancelable ahora: `comprado`, sin check-in y antes del límite de su vuelo (HU-34). |
| `cancelar_hasta` | Reserva: `vence_en`. Compra: el límite más próximo de sus tiquetes cancelables. `null` si no se puede cancelar. |
| `decidir` | Algún tiquete `pendiente_decision` con `decidir_hasta > ahora` (HU-33). |
| `decidir_hasta` | El plazo más próximo de los pendientes de decisión. |
| `checkin` | Algún tiquete `comprado` sin check-in y con la ventana abierta (HU-38). |
| `checkin_abre_en` | Si `checkin` es `false` y algún tiquete tiene la ventana por abrir: la apertura más próxima. |
| `checkin_cierra_en` | Si `checkin` es `false`, ningún tiquete tiene la ventana por abrir y alguno la cerró sin check-in en un vuelo `programado` que no ha llegado: el cierre más reciente (HU-38). |
| `cambiar_silla` | Algún tiquete `comprado`, sin check-in ni cambio usado y antes del cierre del check-in (HU-39). |

Los tres campos del check-in se excluyen: con la ventana abierta solo `checkin`; si no, la apertura o, a falta de ella, el cierre. Sin tiquetes pendientes de check-in (todos lo hicieron, o están cancelados, reembolsados, reubicados o pendientes de decisión, o su vuelo ya llegó o se canceló) los tres quedan en `false`/`null`. La ventana sale de la configuración (RNF-23); la interfaz no la recalcula.

Una compra reubicada (U2B6KM, vuelos 211 y 212) se ve así:

```json
{
  "id": 920,
  "tipo": "compra",
  "codigo": "U2B6KM",
  "estado": "reubicada",
  "total": 320000,
  "cancelada_en": null,
  "total_reembolsado": 0,
  "acciones": { "pagar": false, "cancelar": true, "cancelar_hasta": "2027-04-16T13:00:00Z", "decidir": false, "decidir_hasta": null, "checkin": false, "checkin_abre_en": "2027-04-15T14:00:00Z", "checkin_cierra_en": null, "cambiar_silla": true },
  "tramos": [
    { "vuelo": { "id": 211, "codigo": "STA-00211", "estado": "cancelado", "…": "VueloViaje" }, "orden": 0, "reemplaza_tramo": null },
    { "vuelo": { "id": 212, "codigo": "STA-00212", "estado": "programado", "…": "VueloViaje" }, "orden": 0, "reemplaza_tramo": 0 }
  ],
  "viajeros": [
    {
      "id": 9201,
      "nombres": "Laura",
      "tiquetes": [
        { "id": 92010, "tramo": 0, "clase": "economica", "silla": "14A", "numero_silla": 66, "precio": 320000, "estado": "reubicado", "decidir_hasta": "2026-11-26T09:00:00Z", "cancelado_en": "2026-11-24T15:00:00Z", "valor_reembolsado": null, "tiquete_original_id": null, "checkin": false },
        { "id": 92011, "tramo": 1, "clase": "economica", "silla": "18A", "numero_silla": 86, "precio": 320000, "estado": "comprado", "decidir_hasta": null, "cancelado_en": null, "valor_reembolsado": null, "tiquete_original_id": 92010, "checkin": false }
      ]
    }
  ]
}
```

(`"…"` abrevia los demás campos de `Viaje`.) El tiquete nuevo repite el **precio congelado** del original, para que una cancelación posterior devuelva exactamente lo pagado (RF-24); por eso `total` es $ 320.000 y no $ 640.000. Los dos tramos tienen `orden` 0: ambos son la ida.

`GET /mis-viajes` no cambia de firma: sus filtros y su paginación son los de [la iteración 2](iteracion-2.md#hu-27-pagar-una-reserva), pero `estado` filtra por el estado efectivo (incluido `realizada`) y cada `Viaje` trae `acciones`. Los estados de HU-36:

| Pestaña | Estados |
|---|---|
| Reservas | `vigente`, `pagada`, `vencida`, `cancelada` |
| Compras | `activa`, `realizada`, `cancelada`, `reembolsada`, `reubicada` |

#### HU-33 Decidir entre reembolso o reubicación

| Método | Ruta | Rol | Respuesta |
|---|---|---|---|
| GET | `/api/v1/compras/{compra_id}/decision` | Cliente comprador | `200 DecisionCompra` |
| POST | `/api/v1/compras/{compra_id}/decision` | Cliente comprador | `200 DecisionSalida` |

`GET` lista **solo** los tiquetes pendientes de decisión dentro del plazo, con el motivo, el valor pagado y los vuelos alternativos de cada uno. Una compra sin pendientes (ya decidió, o el plazo venció) responde `200` con `tiquetes: []`. `DecisionCompra` de la compra F7M4YR:

```json
{
  "compra_id": 911,
  "codigo": "F7M4YR",
  "tiquetes": [
    {
      "tiquete_id": 91110,
      "viajero_id": 9111,
      "nombres": "Laura",
      "apellidos": "Gómez Ríos",
      "clase": "primera",
      "silla": "2A",
      "numero_silla": 6,
      "valor_pagado": 6900000,
      "vuelo": { "id": 201, "codigo": "STA-00201", "estado": "cancelado", "…": "VueloViaje" },
      "fuerza_mayor": {
        "motivo": "protesta",
        "detalle": "El aeropuerto El Dorado suspendió operaciones internacionales esa noche.",
        "cancelado_en": "2026-12-02T07:00:00Z"
      },
      "decidir_hasta": "2026-12-04T07:00:00Z",
      "regreso": {
        "tiquete_id": 91111,
        "vuelo": { "id": 204, "codigo": "STA-00204", "salida": "2027-04-17T15:00:00Z", "…": "VueloViaje" },
        "valor_pagado": 3900000
      },
      "alternativas": [
        { "vuelo": { "id": 202, "codigo": "STA-00202", "salida": "2027-04-11T03:00:00Z", "…": "VueloViaje" }, "disponibles": 6, "compatible_con_regreso": true },
        { "vuelo": { "id": 203, "codigo": "STA-00203", "salida": "2027-04-13T03:00:00Z", "…": "VueloViaje" }, "disponibles": 21, "compatible_con_regreso": true },
        { "vuelo": { "id": 205, "codigo": "STA-00205", "salida": "2027-04-18T03:00:00Z", "…": "VueloViaje" }, "disponibles": 40, "compatible_con_regreso": false }
      ]
    }
  ]
}
```

- `regreso` solo existe en la **ida** de un trayecto completo cuyo regreso sigue comprado (SUP-14). La ida es el tramo con `orden` 0 (también el vuelo alternativo de una reubicación anterior) y el regreso, el de `orden` 1; el índice en `tramos` no sirve para distinguirlos. En cualquier otro tiquete es `null`, y `compatible_con_regreso` también.
- `alternativas` sale de `vuelos.service.alternativas_de`: misma ruta, salida posterior a la del vuelo cancelado, a la venta, con cupo en la clase del tiquete, ordenadas por salida y **como máximo `MAX_ALTERNATIVAS` (3)**. Puede ir vacía (sin alternativas solo se puede reembolsar).
- `compatible_con_regreso` es `true` si la alternativa llega **antes** de la salida del regreso.

`DecisionEntrada` del `POST`, una decisión por tiquete:

```json
{
  "decisiones": [
    { "tiquete_id": 91110, "opcion": "reubicacion", "vuelo_id": 202, "conservar_regreso": true }
  ]
}
```

| Campo | Regla |
|---|---|
| `tiquete_id` | Un tiquete pendiente de esta compra, una sola vez en la lista. |
| `opcion` | `reembolso` o `reubicacion`. |
| `vuelo_id` | Obligatorio con `reubicacion`: una de las `alternativas`. Se ignora con `reembolso`. |
| `conservar_regreso` | Obligatorio **con cualquier opción** si el tiquete es la ida de un trayecto completo (tiene `regreso`). |

`DecisionSalida`: `{ "compra": Viaje, "reembolsado": 0 }`. `reembolsado` suma lo acreditado en esta operación (0 si todo fue reubicación).

Qué pasa con el regreso de un trayecto completo cuando se decide la ida (decisión 7):

| Opción | `conservar_regreso` | Resultado |
|---|---|---|
| `reembolso` | `true` | Se reembolsa la ida y el regreso sigue `comprado`. |
| `reembolso` | `false` | Se reembolsan los dos al 100 %: el regreso queda `reembolsado`, sin el límite de RF-43 y aunque tuviera check-in, porque la causa es la fuerza mayor. |
| `reubicacion` | `true` | El vuelo alternativo debe llegar antes de la salida del regreso (`compatible_con_regreso`); si no, `alternativa_invalida`. |
| `reubicacion` | `false` | La ida se reubica y el regreso se reembolsa. |

Si el cancelado es el regreso, solo ese tiquete queda pendiente y no se pregunta nada de la ida. Si el cliente no decide en 48 horas, la tarea reembolsa solo el tiquete cancelado y **conserva el regreso**.

Valida en este orden, y responde el primer error:

1. `404`.
2. `422 datos_invalidos`: `campos["decisiones.N.tiquete_id"]`: «Elige un tiquete de esta compra afectado por la cancelación.» (o «Este tiquete ya está en la lista.» si se repite).
3. `409 plazo_vencido`: algún tiquete sigue `pendiente_decision` con `decidir_hasta ≤ ahora`, o lo reembolsó la tarea (`cancelado_en ≥ decidir_hasta`).
4. `409 decision_tomada`: cualquier otro tiquete que ya no está pendiente. Si el cliente lo decidió (reembolso o reubicación) responde esto, aunque el plazo ya haya vencido: decidir otra vez el tiquete reubicado 92010 es `decision_tomada`, no `plazo_vencido`.
5. `422 datos_invalidos`: `campos["decisiones.N.vuelo_id"]`: «Elige el vuelo de la reubicación.», o `campos["decisiones.N.conservar_regreso"]`: «Indica si conservas el regreso.»
6. `422 alternativa_invalida`.
7. `422 menor_sin_adulto`.
8. `409 viajero_duplicado`.
9. `409 clase_agotada`.

Reglas:

- En una sola transacción (RNF-17), tomando los locks de vuelos, transacciones y monedero en el mismo orden que el pago (#131): todas las decisiones se aplican o ninguna.
- **Reembolso:** el tiquete pasa a `reembolsado` con `valor_reembolsado` y `cancelado_en`, y se acredita el valor al monedero (un movimiento `reembolso` por operación, con el código de reserva como referencia).
- **Reubicación:** el original queda `reubicado` (libera su silla) con `cancelado_en`; se crea un tiquete **nuevo**, `comprado`, en la misma compra y con el mismo código, con un tramo nuevo (mismo `orden` y clase, vuelo alternativo) y el mismo precio congelado. Lleva `tiquete_original_id`. En `Viaje`, el vuelo alternativo se agrega al final de `tramos` con `reemplaza_tramo` y con el `orden` del tramo que reemplaza.
- **La silla nueva** se asigna con el algoritmo de bloques de RF-41 (`reservas.sillas.asignar_sillas`), una llamada por vuelo y clase, así que varios viajeros reubicados juntos quedan juntos si hay cupo.
- **El aviso.** Al decidir, cada viajero afectado recibe por correo el detalle de lo que se decidió: el reembolso con su valor o el vuelo nuevo con su silla (RF-21).
- No aplica el límite de 5 tiquetes (RF-32). Sí aplican el cupo de la clase, el documento duplicado y los menores.
- Después de decidir, la compra recalcula su estado (`reubicada`, `reembolsada` o `activa`).

| HTTP | `codigo` | Cuándo |
|---|---|---|
| 404 | `no_encontrado` | La compra no existe, es de otro cliente o no está pagada. |
| 409 | `plazo_vencido`, `decision_tomada`, `viajero_duplicado`, `clase_agotada` | Ver errores comunes. |
| 422 | `datos_invalidos`, `alternativa_invalida`, `menor_sin_adulto` | Ver errores comunes. |

#### HU-34 Cancelar compra

| Método | Ruta | Rol | Respuesta |
|---|---|---|---|
| GET | `/api/v1/compras/{compra_id}/cancelacion` | Cliente comprador | `200 CancelacionCompraVistaPrevia` |
| POST | `/api/v1/compras/{compra_id}/cancelar` | Cliente comprador | `200 CancelacionCompraSalida` |

`GET` es la vista previa del diálogo S20: los tiquetes vigentes de la compra (`comprado` y `pendiente_decision`), con el límite, el valor a reembolsar y por qué no se puede cancelar alguno.

```json
{
  "compra_id": 914,
  "codigo": "M2Z6RD",
  "tramos": [{ "vuelo": { "id": 208, "codigo": "STA-00208", "…": "VueloViaje" }, "reemplaza_tramo": null }, { "vuelo": { "id": 209, "codigo": "STA-00209", "…": "VueloViaje" }, "reemplaza_tramo": null }],
  "cancelar_hasta": "2027-04-24T00:00:00Z",
  "tiquetes": [
    {
      "tiquete_id": 91410,
      "viajero_id": 9141,
      "nombres": "Laura",
      "apellidos": "Gómez Ríos",
      "menor": false,
      "tramo": 0,
      "clase": "economica",
      "silla": "16A",
      "valor": 2450000,
      "cancelar_hasta": "2027-04-24T00:00:00Z",
      "cancelable": true,
      "motivo_no_cancelable": null,
      "arrastra": [91411]
    },
    {
      "tiquete_id": 91430,
      "viajero_id": 9143,
      "nombres": "Tomás",
      "apellidos": "Gómez Ríos",
      "menor": true,
      "tramo": 0,
      "clase": "economica",
      "silla": "16C",
      "valor": 2450000,
      "cancelar_hasta": "2027-04-24T00:00:00Z",
      "cancelable": true,
      "motivo_no_cancelable": null,
      "arrastra": [91431]
    }
  ]
}
```

- `cancelar_hasta` de la compra es el límite más próximo de los tiquetes cancelables; `null` si no hay ninguno. El de cada tiquete es el límite de venta de su vuelo (1 h antes de la salida, 3 h si es internacional).
- `motivo_no_cancelable`: `pendiente_decision` (se decide con HU-33, no se cancela), `checkin` (el viajero ya hizo el check-in) o `fuera_de_plazo`. Si hay varios, el orden es ese.
- `arrastra` lista los tiquetes que se cancelan **junto con este**: la ida de un trayecto completo arrastra el regreso del mismo viajero (SUP-14). El regreso se puede cancelar solo, sin la ida. La ida es el tramo con `orden` 0 (incluido el vuelo alternativo de una reubicación) y el regreso el de `orden` 1; el índice del tramo no sirve para distinguirlos.
- `menor` es verdadero si el viajero tiene menos de 18 años el día de la salida de su vuelo (RF-35).

`CancelacionCompraEntrada`:

```json
{ "tiquete_ids": [91410, 91430] }
```

`CancelacionCompraSalida`:

```json
{ "compra": { "id": 914, "estado": "activa", "total_reembolsado": 8400000, "…": "Viaje" }, "tiquetes_cancelados": [91410, 91411, 91430, 91431], "reembolsado": 8400000 }
```

`tiquetes_cancelados` incluye los regresos arrastrados, ordenados por id.

Valida en este orden. Antes de validar, se agregan los regresos arrastrados (SUP-14). Toma los locks como el pago (#131).

1. `404`.
2. `409 estado_invalido`: «Solo se cancela una compra pagada.»
3. `422 datos_invalidos`: `campos.tiquete_ids`: «Elige tiquetes vigentes de esta compra.» Incluye los `pendiente_decision` y los de otra compra.
4. `409 tiquete_con_checkin`.
5. `409 fuera_de_plazo`.
6. `422 menor_sin_adulto`: `campos.tiquete_ids`: «Cancela también a los menores o deja a un adulto en el vuelo.»

Reglas:

- Cada tiquete cancelado pasa a `cancelado` con `cancelado_en` y `valor_reembolsado` igual al precio congelado (RF-43), y libera su silla y su documento. Se acredita **un** movimiento `reembolso` por compra, con el código como referencia.
- Cancelar no tiene límite de tiquetes por solicitud más allá del tope técnico.
- Después de cancelar, la compra recalcula su estado: si no queda nada vigente pasa a `cancelada` (con `cancelada_en`).
- Los tiquetes `pendiente_decision` no se cancelan con esta historia: se deciden con HU-33.

| HTTP | `codigo` | Cuándo |
|---|---|---|
| 404 | `no_encontrado` | La compra no existe o es de otro cliente. |
| 409 | `estado_invalido`, `tiquete_con_checkin`, `fuera_de_plazo` | Ver errores comunes. |
| 422 | `datos_invalidos`, `menor_sin_adulto` | Ver errores comunes. |

#### HU-35 Cancelar reserva

| Método | Ruta | Rol | Respuesta |
|---|---|---|---|
| POST | `/api/v1/reservas/{reserva_id}/cancelar` | Cliente | `200 Viaje` |

Sin cuerpo. Devuelve la reserva con `estado: "cancelada"` y `cancelada_en`.

- Solo se cancela una reserva `vigente`. Una reserva vencida, cancelada o ya pagada responde `409 reserva_no_vigente`.
- **Reserva pagada en parte** (HU-27): cancelarla anula solo los viajeros que siguen `reservado` (sus tiquetes pasan a `cancelado` y se liberan las sillas). La reserva queda `cancelada` con `cancelada_en`, y su compra (con los viajeros pagados) no cambia.
- No hay cobro ni reembolso: lo reservado no se pagó (RF-44).

| HTTP | `codigo` | Cuándo |
|---|---|---|
| 404 | `no_encontrado` | La reserva no existe o es de otro cliente. |
| 409 | `reserva_no_vigente` | Ver errores comunes. |

#### HU-36 Consultar histórico

| Método | Ruta | Rol | Respuesta |
|---|---|---|---|
| GET | `/api/v1/mis-viajes` | Cliente | `200 PaginaViajes` |
| GET | `/api/v1/reservas/{reserva_id}` | Cliente | `200 Viaje` |
| GET | `/api/v1/compras/{compra_id}` | Cliente | `200 Viaje` (iteración 2) |

- El histórico y su detalle traen los campos nuevos de `Viaje` descritos en [Tipos del módulo](#tipos-del-módulo): `cancelada_en`, `total_reembolsado`, `acciones` y, en cada tiquete, `decidir_hasta`, `cancelado_en`, `valor_reembolsado`, `tiquete_original_id` y `checkin`.
- `GET /reservas/{reserva_id}` devuelve una reserva del cliente en cualquier estado (`404` si no existe o es de otro). Es el detalle que abre S19 para una reserva, como `GET /compras/{id}` lo es para una compra.
- Las acciones de cada viaje son las de `AccionesViaje`: el botón «Cancelar» (S20 o S19) sale de `acciones.cancelar`, «Decidir» de `acciones.decidir`, «Hacer check-in» habilitado de `acciones.checkin` y, fuera de la ventana, deshabilitado con la fecha de `acciones.checkin_abre_en` o de `acciones.checkin_cierra_en` (HU-38), y «Cambiar silla» de `acciones.cambiar_silla`.
- La compra de una reserva pagada en parte comparte código con la reserva; las dos aparecen en sus pestañas.

| HTTP | `codigo` | Cuándo |
|---|---|---|
| 404 | `no_encontrado` | La reserva no existe o es de otro cliente. |
| 422 | `rango_invalido` | `GET /mis-viajes` con `hasta` anterior a `desde`. |

### Módulo checkin · dueño: Backend B; lo implementa Backend A en esta iteración

#### Tipos del módulo

El módulo no importa los schemas de otros módulos: `TipoDocumento`, `Clase`, `TipoVuelo` y `PATRON_DOCUMENTO` se duplican en `checkin/schemas.py`.

`VueloCheckin` y `VentanaCheckin`:

```json
{
  "vuelo": {
    "id": 213,
    "codigo": "STA-00213",
    "tipo": "nacional",
    "origen": { "codigo": "PEI", "nombre": "Pereira", "zona_horaria": "America/Bogota" },
    "destino": { "codigo": "BOG", "nombre": "Bogotá", "zona_horaria": "America/Bogota" },
    "salida": "2026-12-03T00:00:00Z",
    "llegada": "2026-12-03T00:45:00Z",
    "duracion_minutos": 45
  },
  "ventana": {
    "abre_en": "2026-12-02T00:00:00Z",
    "cierra_en": "2026-12-02T23:00:00Z",
    "estado": "abierta"
  }
}
```

`estado` de la ventana: `por_abrir`, `abierta` o `cerrada`, calculado con la hora de la consulta (ver [Horas](#convenciones-de-este-contrato)).

`TiqueteCheckin`, lo que ve quien consulta (por documento, `codigo_reserva` es `null`):

```json
{
  "id": 91610,
  "codigo_reserva": "T3K9WE",
  "nombres": "Laura",
  "apellidos": "Gómez Ríos",
  "tipo_documento": "CC",
  "documento_enmascarado": "****5921",
  "clase": "economica",
  "silla": "18C",
  "numero_silla": 88,
  "checkin": true,
  "cambio_de_silla_usado": false
}
```

`VueloCheckinTiquetes`: `{ "vuelo": VueloCheckin, "ventana": VentanaCheckin, "tiquetes": [TiqueteCheckin] }`.

`SillaCabina`: `{ "silla": "18D", "numero_silla": 89 }`. Todas las respuestas traen ambos: `silla` («12C») y `numero_silla` (58), como en reservas (SUP-26). La **entrada** del cambio usa `numero_silla`: no es ambiguo y es lo que recibe `reservas.service.cambiar_silla`.

`Pasabordo`, lo que devuelve el check-in (RF-52):

```json
{
  "tiquete_id": 91630,
  "codigo_reserva": "T3K9WE",
  "nombres": "Tomás",
  "apellidos": "Gómez Ríos",
  "tipo_documento": "TI",
  "numero_documento": "1088902114",
  "vuelo": { "id": 213, "codigo": "STA-00213", "…": "VueloCheckin" },
  "clase": "economica",
  "silla": "18E",
  "correo_enmascarado": "l****@correo.co",
  "qr": "T3K9WE|TI|1088902114|STA-00213",
  "qr_imagen": "data:image/svg+xml,…",
  "checkin_en": "2026-12-02T14:05:00Z"
}
```

- El pasabordo trae el documento completo: es el contenido de RF-52 y el mismo que va al correo y al QR. Las consultas, en cambio, solo muestran el documento enmascarado.
- `qr` es el texto exacto del QR: `CODIGO|TIPO_DOCUMENTO|NUMERO_DOCUMENTO|CODIGO_VUELO`, en mayúsculas y sin espacios.
- `qr_imagen` es una URI de datos (`data:image/svg+xml,…` o `data:image/png;base64,…`) lista para `<img src>`. El PDF solo viaja por correo; no hay descarga pública.
- `correo_enmascarado` es el correo del viajero con solo la primera letra: `l****@correo.co`.

#### HU-37 Hacer check-in rápido

| Método | Ruta | Rol | Respuesta |
|---|---|---|---|
| POST | `/api/v1/checkin/consultas` | Visitante o cliente | `200 ConsultaCheckinSalida` |
| POST | `/api/v1/checkin/confirmaciones` | Visitante o cliente, con `X-Acceso-Checkin` | `200 CheckinSalida` |

`ConsultaCheckinEntrada`: el código de reserva **o** el tipo y el número de documento, nunca los dos.

```json
{ "codigo": "T3K9WE" }
```

```json
{ "tipo_documento": "CC", "numero_documento": "1088345921" }
```

`ConsultaCheckinSalida`:

```json
{
  "acceso": "eyJhbGciOiJIUzI1NiIsInR5cCI6IkpXVCJ9…",
  "acceso_vence_en": "2026-12-02T14:30:00Z",
  "vuelos": [
    {
      "vuelo": { "id": 213, "codigo": "STA-00213", "…": "VueloCheckin" },
      "ventana": { "abre_en": "2026-12-02T00:00:00Z", "cierra_en": "2026-12-02T23:00:00Z", "estado": "abierta" },
      "tiquetes": [
        { "id": 91610, "codigo_reserva": "T3K9WE", "nombres": "Laura", "documento_enmascarado": "****5921", "silla": "18C", "checkin": true, "cambio_de_silla_usado": false, "…": "TiqueteCheckin" },
        { "id": 91620, "codigo_reserva": "T3K9WE", "nombres": "Marta", "documento_enmascarado": "****8907", "silla": "18D", "checkin": false, "cambio_de_silla_usado": false, "…": "TiqueteCheckin" }
      ]
    }
  ]
}
```

`CheckinEntrada`, el cuerpo de `POST /checkin/confirmaciones` (y del check-in de la cuenta):

```json
{ "tiquete_ids": [91630] }
```

`CheckinSalida`: `{ "pasabordos": [Pasabordo] }`, un pasabordo por viajero, en el orden pedido.

Reglas de la consulta (RF-49, RF-50, RNF-11, RNF-13):

- **Por código:** los viajeros **pagados** de esa compra, de vuelos programados, con nombre, apellidos, tipo de documento, documento enmascarado (`****5921`), clase, silla, si ya hizo el check-in y si usó el cambio de silla. Nunca el correo, el teléfono ni la fecha de nacimiento. Un código cuyos tiquetes tienen la ventana por abrir o ya cerrada responde `200` con el estado de la ventana, porque RF-49 obliga a decir cuándo abre o que ya cerró.
- **Por documento:** solo sus tiquetes con la ventana **abierta** (RF-50), y **sin `codigo_reserva`** (`null`): quien conoce un documento no debe obtener con él el código de reserva de una compra ajena (RNF-11). Por código, `codigo_reserva` sí se devuelve, porque el viajero ya lo escribió. El pasabordo y la consulta de la cuenta lo traen siempre.
- **Sin revelar si un código existe.** Código inexistente, código sin tiquetes pagados de vuelos programados y documento sin tiquetes en ventana responden lo mismo: `404 sin_tiquetes_para_checkin`, con el mismo mensaje, y los tres cuentan igual para el límite de intentos.
- **Límite por IP (RNF-13).** Con 10 consultas fallidas en 10 minutos desde la misma IP, cualquier consulta responde `429 demasiados_intentos` con `Retry-After`. Solo las consultas que se cobran son las que fallan; las que encuentran tiquetes no cuentan.
- El acceso solo alcanza los tiquetes de esa consulta y se cobra una sola vez contra el límite: las confirmaciones y el cambio de silla no repiten el documento ni consultan de nuevo.
- Con los dos criterios (o sin ninguno) responde `422 datos_invalidos` con `campos.codigo`; con un tipo sin número, `campos.numero_documento`, y con un número sin tipo, `campos.tipo_documento`.

Reglas de la confirmación (RF-51, RF-52, RF-54):

- El encabezado `X-Acceso-Checkin` es obligatorio (sin él, `422`); si venció o no es válido, `403 acceso_vencido`.
- Valida en este orden: `403 acceso_vencido`, `422` (`campos.tiquete_ids`: «Elige viajeros de tu consulta con el check-in pendiente.», si un id no es de la consulta o se repite), `409 tiquete_con_checkin`, `409 checkin_cerrado`.
- Todo o nada (RNF-17): se hace el check-in de todos los viajeros elegidos o de ninguno. Cada uno recibe su pasabordo por correo (PDF con QR) y la respuesta trae los mismos datos y el QR, para mostrarlos en S24.
- El cliente con sesión hace el check-in desde su cuenta sin este encabezado (HU-38).

| HTTP | `codigo` | Cuándo |
|---|---|---|
| 403 | `sin_permiso` | Administrador o root. |
| 403 | `acceso_vencido` | Ver errores comunes. |
| 404 | `sin_tiquetes_para_checkin` | Ver errores comunes. |
| 409 | `tiquete_con_checkin`, `checkin_cerrado` | Ver errores comunes. |
| 422 | `datos_invalidos` | Código y documento a la vez, o ninguno; `tiquete_ids` que no son de la consulta; encabezado ausente. |
| 429 | `demasiados_intentos` | Ver errores comunes. |

#### HU-38 Hacer check-in desde la cuenta

| Método | Ruta | Rol | Respuesta |
|---|---|---|---|
| GET | `/api/v1/checkin/compras/{compra_id}` | Cliente comprador | `200 CheckinCompra` |
| POST | `/api/v1/checkin/compras/{compra_id}` | Cliente comprador | `200 CheckinSalida` |

`CheckinCompra`:

```json
{
  "compra_id": 916,
  "codigo": "T3K9WE",
  "vuelos": [
    {
      "vuelo": { "id": 213, "codigo": "STA-00213", "…": "VueloCheckin" },
      "ventana": { "abre_en": "2026-12-02T00:00:00Z", "cierra_en": "2026-12-02T23:00:00Z", "estado": "abierta" },
      "tiquetes": [{ "id": 91610, "checkin": true, "cambio_de_silla_usado": false, "…": "TiqueteCheckin" }, "…"]
    }
  ]
}
```

- `GET` trae los viajeros **pagados** de la compra (tiquetes `comprado`), agrupados por vuelo y con la ventana de cada uno, con el check-in hecho o pendiente. Una compra que no es del cliente o que no está pagada responde `404`.
- `POST` recibe `CheckinEntrada`; no necesita el acceso, porque lo autoriza la sesión. Valida y aplica lo mismo que las confirmaciones: `422` (`campos.tiquete_ids`: «Elige viajeros de tu consulta con el check-in pendiente.», si un id no es de la compra), `409 tiquete_con_checkin` y `409 checkin_cerrado` (con la hora de apertura o de cierre).
- El check-in desde la cuenta y el rápido producen el mismo pasabordo y el mismo registro.

| HTTP | `codigo` | Cuándo |
|---|---|---|
| 404 | `no_encontrado` | La compra no existe, es de otro cliente o no está pagada. |
| 409 | `tiquete_con_checkin`, `checkin_cerrado` | Ver errores comunes. |
| 422 | `datos_invalidos` | `campos.tiquete_ids`. |

#### HU-39 Cambiar o confirmar silla

| Método | Ruta | Rol | Respuesta |
|---|---|---|---|
| GET | `/api/v1/checkin/tiquetes/{tiquete_id}/sillas` | Cliente, o quien trae `X-Acceso-Checkin` | `200 MapaSillas` |
| POST | `/api/v1/checkin/tiquetes/{tiquete_id}/silla` | Cliente, o quien trae `X-Acceso-Checkin` | `200 CambioSillaSalida` |

`MapaSillas`:

```json
{
  "tiquete_id": 91620,
  "nombres": "Marta",
  "apellidos": "Ríos Salazar",
  "vuelo": { "id": 213, "codigo": "STA-00213", "…": "VueloCheckin" },
  "clase": "economica",
  "silla_actual": { "silla": "18D", "numero_silla": 89 },
  "ocupadas": [
    { "silla": "1A", "numero_silla": 1 },
    { "silla": "1B", "numero_silla": 2 },
    { "silla": "2D", "numero_silla": 9 },
    { "silla": "3C", "numero_silla": 13 },
    { "silla": "6A", "numero_silla": 26 }
  ],
  "cambio_disponible": true,
  "checkin": false,
  "ventana": { "abre_en": "2026-12-02T00:00:00Z", "cierra_en": "2026-12-02T23:00:00Z", "estado": "abierta" }
}
```

`ocupadas` trae las sillas ocupadas de **las dos clases**, sin la actual: así el mapa `SeatMap` marca las de la otra clase como no elegibles. `cambio_disponible` es `false` si el viajero ya usó su único cambio del vuelo (RF-53).

`CambioSillaEntrada`: `{ "numero_silla": 45 }` (de 1 a 250). `CambioSillaSalida`:

```json
{ "tiquete_id": 91620, "silla": { "silla": "9E", "numero_silla": 45 }, "cambiada": true, "cambio_disponible": false }
```

Valida en este orden:

1. Rol y acceso, en la dependencia `viajero_o_cliente`, **antes que el cuerpo**: administrador o root `403`; sin sesión ni encabezado `401`; acceso vencido o adulterado `403 acceso_vencido`.
2. El cuerpo (`422`): `numero_silla` obligatorio, entero y de 1 a 250 (con un valor no entero, `campos.numero_silla`: «Debe ser un número entero.»).
3. `404`: el tiquete no existe, no está comprado, no es del cliente, o no está en el acceso.
4. `409 tiquete_con_checkin`: el viajero ya hizo el check-in.
5. `409 checkin_cerrado`: la ventana ya cerró. El cambio se permite desde la compra hasta el cierre del check-in, antes del check-in del viajero.
6. **Misma silla:** `200` con `cambiada: false`. Es confirmar la silla: el servidor revalida, no guarda nada y **no gasta** el cambio (SUP-27).
7. `409 cambio_de_silla_usado`.
8. `422 silla_de_otra_clase`: la silla no es de la clase del tiquete, o no existe en la cabina.
9. `409 silla_ocupada`.

Reglas:

- Cambiar la silla llama a `reservas.service.cambiar_silla`, que valida la silla dentro de la clase y la ocupación con sus locks; el check-in, la ventana y el cambio usado los valida `checkin` **antes** de llamarla.
- Un cambio exitoso registra el uso del único cambio de silla del viajero (RF-53).
- Para el viajero del check-in rápido, `X-Acceso-Checkin` autoriza el mapa y el cambio de **sus** tiquetes; con el acceso vencido, S26 lo lleva de vuelta a S24. El cliente con sesión usa los mismos endpoints sin encabezado. Si llegan los dos, manda el encabezado.
- Una silla que otro viajero toma mientras se elige responde `409 silla_ocupada`; la interfaz recarga el mapa (`GET`) con esa silla ya ocupada.

| HTTP | `codigo` | Cuándo |
|---|---|---|
| 401 | `no_autenticado` | Sin sesión ni encabezado. |
| 403 | `sin_permiso`, `acceso_vencido` | Administrador o root; acceso vencido o inválido. |
| 404 | `no_encontrado` | El tiquete no existe o no es de quien llama. |
| 409 | `tiquete_con_checkin`, `checkin_cerrado`, `cambio_de_silla_usado`, `silla_ocupada` | Ver errores comunes. |
| 422 | `silla_de_otra_clase`, `datos_invalidos` | Ver errores comunes; `numero_silla` fuera de 1 a 250. |

#### HU-40 Reenviar pasabordo

| Método | Ruta | Rol | Respuesta |
|---|---|---|---|
| POST | `/api/v1/checkin/tiquetes/{tiquete_id}/reenviar` | Cliente comprador | `200 ReenvioPasabordo` |

Sin cuerpo.

```json
{ "tiquete_id": 91610, "correo_enmascarado": "l****@correo.co" }
```

- Reenvía el pasabordo del viajero al correo que dio al comprar (RF-54). Solo si ya hizo el check-in: si no, `409 sin_checkin`.
- Un tiquete que no existe, que no es de una compra del cliente o que no está pagado responde `404`.
- Se puede reenviar las veces que haga falta; cada envío se encola como cualquier correo.
- **Se reenvía el mismo archivo.** El PDF se genera una sola vez al hacer el check-in (`checkin.pasabordo.generar_pasabordo`) y se guarda con `app.core.archivos`; su clave queda en `Checkin.pasabordo_clave` (#200). El reenvío lo lee de ahí y lo adjunta con `core.mail.encolar_correo(..., adjuntos=...)`, sin volver a generarlo (RF-52).

| HTTP | `codigo` | Cuándo |
|---|---|---|
| 404 | `no_encontrado` | El tiquete no existe o no es del cliente. |
| 409 | `sin_checkin` | Ver errores comunes. |

### Módulo muro · dueño: Backend A

#### Tipos del módulo

`MensajeMuro`:

```json
{
  "id": 301,
  "tipo": "reclamo",
  "texto": "Mi vuelo STA-00012 salió con 40 minutos de retraso y nadie avisó. ¿Qué compensación aplica?",
  "creado_en": "2026-09-29T00:02:00Z",
  "estado": "respondido",
  "respuestas": [
    {
      "id": 3011,
      "texto": "Laura, lamentamos el retraso. Revisamos el caso y te escribimos con la respuesta formal antes del viernes.",
      "creada_en": "2026-09-29T13:15:00Z",
      "administrador": { "id": 4, "nombre": "María López" }
    },
    {
      "id": 3012,
      "texto": "Ya quedó registrado el reclamo con el número 2026-118.",
      "creada_en": "2026-09-30T15:40:00Z",
      "administrador": { "id": 3, "nombre": "Carlos Ruiz" }
    }
  ]
}
```

- `tipo`: `peticion`, `queja`, `reclamo` o `felicitacion`; obligatorio.
- `texto`: de 1 a 2000 caracteres. No puede estar vacío ni tener solo espacios. Se guarda **tal cual**, sin escapar ni recortar, y la interfaz siempre lo muestra como texto (RNF-11): un mensaje con `<script>` se ve como ese texto.
- `estado`: `respondido` si tiene al menos una respuesta de un administrador, y `sin_responder` si no. Las respuestas van de la más antigua a la más reciente.
- Páginas: `PaginaMensajesMuro` es `{ "items": [MensajeMuro], "total": 3, "pagina": 1, "por_pagina": 20 }`.

#### HU-41 Escribir en el muro

| Método | Ruta | Rol | Respuesta |
|---|---|---|---|
| GET | `/api/v1/muro` | Cliente | `200 PaginaMensajesMuro` |
| POST | `/api/v1/muro/mensajes` | Cliente | `201 MensajeMuro` |

`GET` trae los mensajes del cliente con sus respuestas, del más reciente al más antiguo (`pagina` y `por_pagina`, 20 por defecto, máximo 100). Un cliente sin mensajes recibe una página vacía.

`MensajeMuroEntrada`:

```json
{ "tipo": "peticion", "texto": "¿Pueden revisar si mi pasabordo llegó?" }
```

- Cada mensaje del cliente es un hilo nuevo: el cliente **no responde** las respuestas de los administradores.
- No se editan ni se borran: no hay `PUT`, `PATCH` ni `DELETE` (HU-41, RNF-16).
- El mensaje queda `sin_responder`.

| HTTP | `codigo` | Cuándo |
|---|---|---|
| 422 | `datos_invalidos` | `campos.tipo` (obligatorio o fuera del catálogo); `campos.texto`: «Este campo es obligatorio.» si está vacío o son espacios, «Es demasiado largo.» si pasa de 2000. |

#### HU-42 Consultar bandeja de muros

| Método | Ruta | Rol | Respuesta |
|---|---|---|---|
| GET | `/api/v1/muros/mensajes` | Administrador | `200 PaginaBandejaMuros` |
| GET | `/api/v1/muros/clientes/{cliente_id}` | Administrador | `200 MuroDeCliente` |

Filtros de `GET /muros/mensajes`, todos opcionales:

| Parámetro | Tipo | Filtro |
|---|---|---|
| `estado` | `sin_responder` \| `respondido` | Estado del mensaje. |
| `cliente_id` | entero ≥ 1 | Mensajes de ese cliente. |
| `desde`, `hasta` | `aaaa-mm-dd` | Día del mensaje en la hora de Colombia, ambos extremos incluidos. |
| `pagina`, `por_pagina` | | 20 por defecto, máximo 100. |

```json
{
  "items": [
    {
      "id": 304,
      "tipo": "peticion",
      "texto": "¿Puedo llevar a mi hijo de 16 años solo a Madrid?",
      "creado_en": "2026-12-02T09:00:00Z",
      "estado": "sin_responder",
      "respuestas": [],
      "cliente": { "id": 13, "nombre": "Pedro Ríos Arango", "nombre_usuario": "pedrorios" }
    }
  ],
  "total": 6,
  "pagina": 1,
  "por_pagina": 20,
  "sin_responder": 4
}
```

- **Orden:** primero los sin responder y, dentro de cada grupo, el más reciente primero.
- `sin_responder` cuenta los mensajes sin responder que cumplen los demás filtros (cliente y fecha), **sin importar `estado`**: es el contador de la bandeja.
- `GET /muros/clientes/{cliente_id}` devuelve `{ "cliente": ClienteMuro, "items": [MensajeMuro], "total", "pagina", "por_pagina" }`: el muro completo de un cliente, del más reciente al más antiguo. Un cliente que no existe responde `404` («El cliente no existe.»).
- El root no tiene acceso a la bandeja: recibe `403`.

| HTTP | `codigo` | Cuándo |
|---|---|---|
| 404 | `no_encontrado` | `GET /muros/clientes/{id}` con un cliente que no existe. |
| 422 | `rango_invalido` | `hasta` anterior a `desde`. |

#### HU-43 Responder mensaje del muro

| Método | Ruta | Rol | Respuesta |
|---|---|---|---|
| POST | `/api/v1/muros/mensajes/{mensaje_id}/respuestas` | Administrador | `201 MensajeMuro` |

`RespuestaMuroEntrada`: `{ "texto": "Con una autorización de los padres puede viajar solo." }`, con las mismas reglas de texto que el mensaje.

- Devuelve el mensaje completo, ya `respondido`, con la respuesta nueva al final.
- Responder uno ya respondido **agrega otra respuesta** (RF-58); las respuestas de los distintos administradores se muestran todas. No se editan ni se borran (no hay `PUT` ni `DELETE`).
- Se encola el aviso por correo al cliente y se audita con `muro.responder` (`entidad="mensaje_muro"`), RF-58.

| HTTP | `codigo` | Cuándo |
|---|---|---|
| 404 | `no_encontrado` | El mensaje no existe. Mensaje: «El mensaje no existe.» |
| 422 | `datos_invalidos` | `campos.texto`. |

## Rutas del frontend

Cada pantalla ya tiene su ruta y una página vacía, para que ningún issue de pantalla edite `router.tsx`. Las rutas de la iteración 2 siguen igual.

| Ruta | Pantalla | Rol | Issue | Parámetros |
|---|---|---|---|---|
| `/check-in` | S24 Check-in rápido | Público (visitante o cliente) | #190 | — |
| `/check-in/sillas/:tiqueteId` | S26 Cambiar o confirmar silla | Público con acceso, o cliente | #192 | `?volver=<ruta interna>` (opcional). |
| `/mis-viajes/compras/:compraId/decision` | S21 Decisión por fuerza mayor | Cliente | #189 | — |
| `/mis-viajes/compras/:compraId/check-in` | S25 Check-in de la compra | Cliente | #191 | — |
| `/muro` | S27 Muro del cliente | Cliente | #193 | — |
| `/admin/muros` | S28 Bandeja de muros | Administrador | #194 | `?cliente=<id>` (opcional: abre el muro de ese cliente). |

- S10 (cancelar un vuelo por fuerza mayor) es un **diálogo** de `/admin/vuelos` (#187); S19 y S20 (histórico y cancelación de una compra) son de `/mis-viajes` (#188). No tienen ruta propia.
- El menú no cambia: el visitante ya tiene «Check-in» (`/check-in`), el cliente «Muro» (`/muro`) y el administrador «Muros» (`/admin/muros`).
- `/check-in/sillas/:tiqueteId` es pública porque la usa el viajero del check-in rápido; el cliente con sesión llega desde S25 con el mismo componente. `?volver` solo se acepta si es una ruta interna (empieza por `/` y no por `//`, ni lleva `\`, tabulador ni saltos de línea: la regla de `esRutaInterna`); si no, vuelve a `/check-in`.
- **El acceso del check-in rápido.** S24 guarda en `sessionStorage` (`sta-checkin-acceso`) el `acceso` de la consulta junto con los ids de sus tiquetes, y S26 manda `X-Acceso-Checkin` solo si el tiquete de la ruta está en esa consulta; si no, decide la sesión. Un `403 acceso_vencido` borra el acceso y lleva a S24 sin cerrar la sesión de un cliente.

Flujos:

- **Check-in rápido.** `/check-in` → `POST /checkin/consultas` → viajeros por vuelo con su ventana → `POST /checkin/confirmaciones` con los elegidos → pasabordo con el QR (`qr_imagen`) y aviso del correo. «Cambiar silla» abre `/check-in/sillas/<tiquete_id>?volver=%2Fcheck-in`.
- **Check-in desde la cuenta.** Mis viajes → «Check-in» (`acciones.checkin`) → `/mis-viajes/compras/<compra_id>/check-in` → `POST /checkin/compras/<id>`. Con el check-in hecho, «Reenviar pasabordo» llama a `POST /checkin/tiquetes/<id>/reenviar`.
- **Decisión por fuerza mayor.** El correo y Mis viajes (`acciones.decidir`) llevan a `/mis-viajes/compras/<compra_id>/decision`; al decidir vuelve a Mis viajes.
- **Cancelar.** Mis viajes → «Cancelar» (`acciones.cancelar`) → diálogo S20 con `GET /compras/<id>/cancelacion`; una reserva se cancela con `POST /reservas/<id>/cancelar` tras confirmar.

## Funciones entre módulos

Cuando un módulo necesita a otro, llama a estas funciones públicas del `service.py` del dueño. Ninguna hace commit: corren dentro de la transacción de quien llama (RNF-17). Los tipos de retorno son dataclasses del `service.py` del dueño, porque nadie importa `schemas.py` ni `models.py` ajenos. Cada dueño crea las suyas en su issue; este issue no toca ningún `service.py`, salvo los `Literal` de auditoría. Lo que ya existe en `main` está marcado como tal y se describe como es.

**Import circular.** Entre `checkin` y `reservas` hay un import circular (`checkin` usa las consultas de `reservas`, y `reservas` consulta el check-in para saber si un tiquete lo tiene). Se resuelve con **import diferido** dentro de cada función, como ya se hace con `vuelos_service`.

### `reservas.service` · ya existen desde #177 · las llama `checkin`

Las funciones del check-in ya están en `main`; estas son sus firmas **tal como existen**. `TiqueteDeViaje` es la fila que comparten todas: un tiquete `comprado` de un vuelo `programado`, con su viajero, su vuelo y su silla. Las fechas van en UTC; `checkin` las pasa a la hora local con `origen_zona_horaria` y `destino_zona_horaria`.

```python
@dataclass(frozen=True)
class TiqueteDeViaje:
    id: int                      # el id del tiquete (no `tiquete_id`)
    transaccion_id: int          # la compra
    codigo: str                  # código de reserva
    estado: EstadoTiquete
    vuelo_id: int
    vuelo_codigo: str
    origen: str                  # código de la ciudad
    origen_zona_horaria: str
    destino: str
    destino_zona_horaria: str
    salida: datetime
    llegada: datetime
    duracion_minutos: int
    clase: Clase
    numero_silla: int
    silla: str                   # fila y letra, p. ej. 12C
    precio: int
    tipo_documento: str
    numero_documento: str
    nombres: str
    apellidos: str
    email: str
    telefono: str
    cliente_id: int              # el cliente que compró; chequeo de propiedad sin locks (#184, #185)


def tiquetes_por_codigo(db: Session, codigo: str) -> list[TiqueteDeViaje]:
    """Tiquetes pagados de una reserva o compra, por su código. Un código de una reserva pagada
    devuelve los tiquetes de su compra. No salen los tiquetes sin pagar, cancelados, vencidos,
    reembolsados, reubicados ni pendientes de decisión, ni los de vuelos que no están
    programados."""


def tiquetes_por_documento(
    db: Session, tipo_documento: str, numero_documento: str
) -> list[TiqueteDeViaje]:
    """Tiquetes pagados de un viajero, por su documento (de cualquier compra)."""


def tiquetes_de_compra(db: Session, compra_id: int) -> list[TiqueteDeViaje]:
    """Tiquetes pagados de una compra, para el check-in desde la cuenta."""


def obtener_tiquete(db: Session, tiquete_id: int) -> TiqueteDeViaje:
    """Un tiquete pagado de un vuelo programado. Lanza `TiqueteNoEncontrado` (404) si no existe,
    si no está pagado o si su vuelo ya no está programado. El endpoint decide si además
    pertenece al cliente que lo pide."""


def sillas_ocupadas(db: Session, vuelo_id: int) -> set[int]:
    """Números internos de las sillas ocupadas del vuelo, de las dos clases. Incluye bloqueos y
    reservas, no solo ventas: una silla retenida tampoco se puede elegir."""


def cambiar_silla(
    db: Session, tiquete_id: int, numero_silla: int, *, ahora: datetime | None = None
) -> TiqueteDeViaje:
    """Mueve un tiquete `comprado` de un vuelo `programado` a otra silla libre de su clase.
    Confirmar la misma silla no hace nada. El lock de asesoría del vuelo serializa los cambios con
    las ventas y el índice único `uq_tiquetes_vuelo_silla_activa` decide la carrera. Lanza
    `SillaOcupada` si otro tomó la silla y `SillaDeOtraClase` si la silla no es de la clase (o no
    existe en la cabina). No revisa el check-in, el cambio usado ni la ventana: eso lo valida
    `checkin` antes de llamarla. No hace commit."""
```

| Excepción | HTTP, `codigo` y mensaje por defecto |
|---|---|
| `SillaOcupada(Conflicto)` | 409 `silla_ocupada`: «Esa silla ya está ocupada. Elige otra.» |
| `SillaDeOtraClase(DatosInvalidos)` | 422 `silla_de_otra_clase`: «Elige una silla de la misma clase de tu tiquete.» |
| `TiqueteNoEncontrado(NoEncontrado)` | 404 `no_encontrado`: «El tiquete no existe.» |

Notas:

- **El dueño del tiquete.** `TiqueteDeViaje.cliente_id` es el cliente que compró (el de la compra; en una reserva pagada es el mismo cliente de la reserva). `checkin` **no** usa `reservas.service.obtener_compra` como chequeo de propiedad: esa función toma `FOR UPDATE` sobre la compra y, mezclada con `cambiar_silla` y `_reembolsar_tiquetes` (que bloquean vuelo, transacciones y tiquetes), puede causar un interbloqueo. En su lugar compara `tiquete.cliente_id` con el usuario **sin locks**. Es el chequeo de propiedad de HU-38, HU-39 y HU-40.
- **Mensajes y `campos` del contrato.** Las excepciones de reservas traen su propio mensaje. #185 captura `SillaOcupada` y `SillaDeOtraClase` y las relanza con el mensaje y los `campos` de este contrato (`silla_ocupada`: «La silla 9A acaba de ser ocupada por otro viajero. Elige otra.»; `silla_de_otra_clase`: `campos.numero_silla`: «Elige una silla de tu clase.»).
- **`_reembolsar_tiquetes` es privada.** Acredita **un movimiento por compra y por llamada**, con la referencia igual al código, y pone `cancelado_en` y `valor_reembolsado`. Solo procesa tiquetes `comprado` o `pendiente_decision`, así que repetir la llamada no acredita dos veces (SUP-04). Al pasar un tiquete a `pendiente_decision` no se pone `cancelado_en`: la hora de la fuerza mayor vive en `vuelos`. #180, #182 y #195 la llaman desde el propio `reservas.service`.
- **`pendiente_decision` no retiene la silla.** No está en `ESTADOS_TIQUETE_ACTIVOS`: la silla y el documento quedan libres desde la cancelación, y por eso `sillas_ocupadas` no los cuenta.

### `reservas.service` · nuevas de #180 · las llama `vuelos`

```python
@dataclass(frozen=True)
class FuerzaMayorAplicada:
    tiquetes_afectados: int
    reservas_anuladas: int
    decidir_hasta: datetime


def cancelar_por_fuerza_mayor(
    db: Session,
    vuelo_id: int,
    *,
    motivo: str,
    detalle: str | None,
    ahora: datetime | None = None,
) -> FuerzaMayorAplicada:
    """Pasa los tiquetes `comprado` del vuelo a `pendiente_decision` con
    `decidir_hasta = ahora + 48 h`, anula sus reservas vigentes y sus compras sin pagar, libera
    sus sillas y encola el aviso al cliente comprador y a cada viajero (RF-20). `motivo` es el texto legible del catálogo
    («Huelga»), para el correo. Con el vuelo ya bloqueado por quien llama. No hace commit."""


def reembolsar_sin_decision(db: Session, ahora: datetime) -> int:
    """La tarea `reservas.reembolsar_sin_decision`: reembolsa los tiquetes `pendiente_decision`
    con `decidir_hasta ≤ ahora`, un movimiento por compra. Idempotente. Devuelve cuántos
    tiquetes reembolsó."""
```

### `vuelos.service` · nuevas de #180 y #195 · las llaman reservas y el router

```python
MAX_ALTERNATIVAS = 3  # alternativas que se ofrecen como máximo al reubicar (HU-33)
MotivoFuerzaMayor = Literal["desastre_natural", "protesta", "huelga", "obstruccion_pista", "otro"]
NOMBRE_MOTIVO: dict[str, str] = {
    "desastre_natural": "Desastre natural",
    "protesta": "Protesta",
    "huelga": "Huelga",
    "obstruccion_pista": "Obstrucción de pista",
    "otro": "Otro",
}


@dataclass(frozen=True)
class FuerzaMayor:
    motivo: MotivoFuerzaMayor
    detalle: str | None
    cancelado_en: datetime


def fuerza_mayor_de(db: Session, vuelo_ids: Sequence[int]) -> dict[int, FuerzaMayor]:
    """El motivo, el detalle y la hora de la cancelación por fuerza mayor de cada vuelo (#180).
    Es de donde `GET /compras/{id}/decision` saca `fuerza_mayor`. Un vuelo que no se canceló
    por fuerza mayor no aparece."""


def alternativas_de(
    db: Session,
    vuelo_id: int,
    clase: Clase,
    *,
    cantidad: int = 1,
    maximo: int = MAX_ALTERNATIVAS,
    ahora: datetime | None = None,
) -> list[VueloDetalleGestion]:
    """Vuelos alternativos de uno cancelado (#195): misma ruta (origen y destino), salida
    posterior, a la venta (`programado` y antes del límite), con `disponibles ≥ cantidad` en
    `clase`, ordenados por salida y como máximo `maximo`. Lanza `NoEncontrado` si el vuelo no existe."""
```

La vista previa de HU-32 usa `ocupacion_de_vuelos` (`tiquetes_vendidos`, `reservas_activas`), que ya existe.

### `checkin.service` · dueño: Backend B (@pandi-5) · #178 y #200 ya están en `main`

El módulo ya tiene sus modelos (`checkin/models.py`) y su `service.py`; estas son las firmas **tal como existen**. Ninguna hace commit.

```python
# RF-49, SUP-23, RNF-13: constantes de solo lectura que se leen de core/config.py en cada acceso
# (#175). Los valores son los del SRS por defecto; no son asignaciones del módulo.
HORAS_APERTURA        # int, Settings.apertura_checkin_horas (24)
HORAS_CIERRE          # int, Settings.cierre_checkin_horas (1)
MAX_CONSULTAS_FALLIDAS  # int, Settings.consultas_checkin_fallidas_max (10)
VENTANA_CONSULTAS     # timedelta, Settings.ventana_consultas_checkin (10 minutos)


@dataclass(frozen=True)
class Ventana:
    """Ventana de check-in de un vuelo (RF-49, SUP-23).

    Los bordes son [apertura, cierre): el check-in abre exactamente a la hora de apertura y
    deja de estar disponible al llegar a la hora de cierre.
    """

    apertura: datetime
    cierre: datetime

    def abierta_en(self, ahora: datetime) -> bool:
        """True si `ahora` está dentro de la ventana; los bordes son los del contrato."""


def ventana_de_checkin(salida: datetime) -> Ventana:
    """Ventana de check-in de un vuelo: abre 24 h antes y cierra 1 h antes (RF-49, SUP-23).

    `salida` debe ser una fecha y hora con zona horaria, como las que devuelve `vuelos`."""


def tiquetes_con_checkin(db: Session, tiquete_ids: Sequence[int]) -> set[int]:
    """Ids de los tiquetes que ya tienen check-in (HU-37, HU-38, RF-49).

    La llama `reservas` para rechazar la cancelación de un tiquete con check-in (HU-34) y para
    las acciones del histórico. No filtra estados: quien llama pasa solo los tiquetes que le
    interesan."""


def cambio_de_silla_usado(db: Session, tiquete_id: int) -> bool:
    """True si el tiquete ya gastó su único cambio de silla (HU-39, RF-53, SUP-27)."""


def verificar_limite_de_consultas(db: Session, ip: str, *, ahora: datetime | None = None) -> None:
    """Rechaza la consulta si la IP alcanzó el máximo de fallidas en la ventana (RNF-13).

    Lanza `DemasiadosIntentos` (429 `demasiados_intentos`) con `Retry-After`: los segundos que
    faltan para que la fallida más antigua salga de la ventana. Se debe llamar antes de buscar,
    para que la consulta número 11 se rechace sin ejecutar la búsqueda."""


def registrar_consulta_fallida(db: Session, ip: str, *, ahora: datetime | None = None) -> None:
    """Registra una consulta fallida y borra las que ya salieron de la ventana (RNF-13).

    No hace commit. Quien llama debe confirmar el registro antes de responder el error; si la
    petición se revierte, el intento no se cuenta. Se debe llamar solo después de una búsqueda
    que no encontró tiquetes para check-in."""
```

Notas:

- **El `estado` de la ventana no está en el service.** `Ventana` solo sabe si está abierta (`abierta_en`). El `estado` de `VentanaCheckin` (`por_abrir`, `abierta` o `cerrada`, el schema de la API) lo calculan #184 y #185 a partir de `Ventana`: `por_abrir` si `ahora < apertura`, `abierta` si `abierta_en(ahora)` y `cerrada` desde `cierre`. `abre_en` y `cierra_en` de la API son `apertura` y `cierre`.
- **Versión por lotes.** `cambio_de_silla_usado` recibe un solo tiquete. Si la consulta del check-in rápido necesita saberlo de varios a la vez, el dueño de `checkin` agrega la versión por lotes (p. ej. `cambios_de_silla_usados(db, tiquete_ids) -> set[int]`); este contrato no la da por existente.
- **Límite de consultas (RNF-13).** El mensaje del `429` es el del service: «Hiciste demasiadas consultas de check-in. Intenta de nuevo en N minutos.», con `Retry-After` en segundos. Se llama a `verificar_limite_de_consultas` antes de buscar; solo las búsquedas sin tiquetes llaman a `registrar_consulta_fallida`.
- **Lo que guardan los modelos de #200.**
  - `Checkin` (`checkins`): un check-in por tiquete (único). `realizado_en` es la hora del check-in (UTC) y es el `checkin_en` del `Pasabordo`. `pasabordo_clave` es la clave del PDF guardado con `app.core.archivos`.
  - `CambioDeSilla` (`cambios_de_silla`): un cambio por tiquete (único), con `silla_anterior`, `silla_nueva` (números internos) y `realizado_en`. Solo se crea cuando la silla **cambia**: confirmar la silla actual no crea fila ni gasta el cambio (SUP-27). El cambio usado es la existencia de esa fila.
  - `ConsultaCheckinFallida` (`consultas_checkin_fallidas`): una fila por consulta fallida e IP; el service borra las que salen de la ventana.
  - Hacer el check-in de un tiquete que ya lo tiene lo rechaza también la base (`uq_checkins_tiquete_id`), aunque lleguen dos peticiones a la vez.

### `checkin.pasabordo` · dueño: Líder (#176) · la llama `checkin.service`

```python
@dataclass(frozen=True, kw_only=True)
class DatosPasabordo:
    """Lo que lleva el pasabordo (RF-52). Se arma siempre con nombres de campo."""

    codigo_reserva: str
    nombres: str
    apellidos: str
    tipo_documento: str  # CC, TI, RC, CE o PA
    numero_documento: str
    vuelo_codigo: str  # STA-00213
    origen_codigo: str  # PEI
    origen_nombre: str  # Pereira
    origen_zona_horaria: str  # IANA, para la hora local de salida
    destino_codigo: str
    destino_nombre: str
    destino_zona_horaria: str  # IANA, para la hora local de llegada
    salida: datetime  # UTC, con zona
    llegada: datetime  # UTC, con zona
    duracion_minutos: int
    clase: Literal["economica", "primera"]
    silla: str  # fila y letra, p. ej. 18C (SUP-26)
    checkin_en: datetime  # UTC, con zona


def contenido_qr(
    codigo_reserva: str, tipo_documento: str, numero_documento: str, codigo_vuelo: str
) -> str:
    """`CODIGO|TIPO_DOCUMENTO|NUMERO_DOCUMENTO|CODIGO_VUELO`, en mayúsculas y sin espacios."""


def imagen_qr(contenido: str) -> str:
    """El QR como URI de datos (`data:image/svg+xml,…`), para `<img src>` en S24."""


def generar_pasabordo(datos: DatosPasabordo) -> bytes:
    """El PDF del pasabordo, con el QR del contenido de `contenido_qr`. Solo viaja por correo."""
```

`imagen_qr` es la única función que no estaba en el issue #176: se agrega porque S24 muestra el QR en pantalla (decisión 3). `segno` se agrega con `uv add`.

**De dónde sale cada campo de `DatosPasabordo`** (para #184; `t` es el `reservas.service.TiqueteDeViaje` del tiquete y `checkin` su fila de `Checkin`):

| Campo | Origen |
|---|---|
| `codigo_reserva` | `t.codigo` |
| `nombres`, `apellidos`, `tipo_documento`, `numero_documento` | `t.nombres`, `t.apellidos`, `t.tipo_documento`, `t.numero_documento` |
| `vuelo_codigo` | `t.vuelo_codigo` |
| `origen_codigo`, `destino_codigo` | `t.origen`, `t.destino` (códigos de ciudad; `TiqueteDeViaje` no usa el sufijo `_codigo`) |
| `origen_nombre`, `destino_nombre` | `vuelos.service.obtener_ciudad(db, t.origen).nombre` y `obtener_ciudad(db, t.destino).nombre`: `TiqueteDeViaje` no trae el nombre de la ciudad |
| `origen_zona_horaria`, `destino_zona_horaria` | `t.origen_zona_horaria`, `t.destino_zona_horaria` |
| `salida`, `llegada`, `duracion_minutos` | `t.salida`, `t.llegada`, `t.duracion_minutos` |
| `clase`, `silla` | `t.clase`, `t.silla` (fila y letra, SUP-26; no `t.numero_silla`) |
| `checkin_en` | `Checkin.realizado_en` (la hora del check-in, UTC). No estaba en el docstring original: es la fecha del documento PDF, así el mismo check-in da siempre los mismos bytes (HU-40) y el PDF no depende del reloj |

- `kw_only=True`: son 18 campos y varios del mismo tipo; `checkin.service` los pasa siempre por nombre.
- `generar_pasabordo` lanza `ValueError` si `salida`, `llegada` o `checkin_en` no traen zona horaria, si la `llegada` no es posterior a la `salida`, si `duracion_minutos` no es exactamente `llegada - salida` (así llegan de `vuelos.service`) o si un dato del QR queda vacío o lleva «|».
- El texto del PDF usa Helvetica (Windows-1252): lo que no cabe se reduce a su letra base o a «?», para que un nombre raro nunca haga fallar el check-in (RNF-17).

### `core` · dueño: Líder (#175)

Las reglas de negocio del Apéndice C del SRS viven en `Settings` (`app/core/config.py`), enteros mayores que 0 con el valor del SRS por defecto (RNF-23). Se cambian en el `.env` y se aplican con `docker compose up -d backend` (`restart` no relee el `.env`). Un valor inválido detiene el arranque con `ConfiguracionInvalida`, que nombra la variable.

| Campo de `Settings` | Variable del `.env` | Defecto | Regla |
|---|---|---|---|
| `vigencia_reserva_horas` | `VIGENCIA_RESERVA_HORAS` | 24 | RF-36 |
| `limite_venta_nacional_horas` | `LIMITE_VENTA_NACIONAL_HORAS` | 1 | SUP-07, RF-36, RF-43 |
| `limite_venta_internacional_horas` | `LIMITE_VENTA_INTERNACIONAL_HORAS` | 3 | SUP-07, RF-36, RF-43 |
| `maximo_tiquetes_por_vuelo` | `MAXIMO_TIQUETES_POR_VUELO` | 5 | RF-32 |
| `bloqueo_compra_minutos` | `BLOQUEO_COMPRA_MINUTOS` | 15 | SUP-15, RF-30 |
| `apertura_checkin_horas` | `APERTURA_CHECKIN_HORAS` | 24 | RF-49, SUP-23 |
| `cierre_checkin_horas` | `CIERRE_CHECKIN_HORAS` | 1 | RF-49, SUP-23 |
| `plazo_decision_fuerza_mayor_horas` | `PLAZO_DECISION_FUERZA_MAYOR_HORAS` | 48 | RF-20 |
| `consultas_checkin_fallidas_max` | `CONSULTAS_CHECKIN_FALLIDAS_MAX` | 10 | RNF-13 |
| `consultas_checkin_ventana_minutos` | `CONSULTAS_CHECKIN_VENTANA_MINUTOS` | 10 | RNF-13 |

`apertura_checkin_horas` debe ser mayor que `cierre_checkin_horas`. Propiedades derivadas de solo lectura (`timedelta`): `vigencia_reserva`, `bloqueo_compra`, `ventana_consultas_checkin` y `plazo_decision_fuerza_mayor`. `REGLAS_DE_NEGOCIO` lista los diez nombres.

Los módulos leen la regla con `get_settings()` en cada uso, nunca al importar. Las constantes con nombre siguen existiendo y se leen de `Settings` en cada acceso. Son de solo lectura (`constantes_desde_configuracion` las instala como propiedades del módulo): asignarlas o parchearlas con `monkeypatch.setattr` lanza `AttributeError`, y en los tests se cambian con `cambiar_reglas`. Un módulo nuevo las declara con `constantes_desde_configuracion(__name__, NOMBRE="campo_de_settings")` al final de sus imports: `reservas.service.MAXIMO_TIQUETES_POR_VUELO`, `VIGENCIA_RESERVA` y `BLOQUEO_COMPRA`; las dos primeras también en `carrito.service`; `checkin.service.HORAS_APERTURA`, `HORAS_CIERRE`, `MAX_CONSULTAS_FALLIDAS` y `VENTANA_CONSULTAS`. `vuelos.service.limite_de_venta` lee `limite_venta_*_horas` en cada llamada. #180 usa `get_settings().plazo_decision_fuerza_mayor` (y `plazo_decision_fuerza_mayor_horas` para `plazo_horas`).

En los tests, el fixture `cambiar_reglas` cambia reglas con los nombres de `Settings` y las devuelve al valor del SRS al terminar el test; los tests siempre parten de los valores del SRS aunque el `.env` cambie alguna:

```python
def test_algo(db, cambiar_reglas):
    cambiar_reglas(limite_venta_internacional_horas=4)  # hasta el final del test
    with cambiar_reglas(plazo_decision_fuerza_mayor_horas=1):  # o solo dentro del bloque
        ...
```

Y la IP del cliente para el límite de consultas (RNF-13), que cabe en `String(45)`:

```python
# app/core/red.py
def ip_del_cliente(request: Request) -> str:
    """La IP de quien llama, para el límite de consultas del check-in (RNF-13)."""
```

El proxy de Vite agrega `X-Forwarded-For` (`xfwd: true` en `vite.config.ts`). El backend solo le cree cuando la conexión viene de `FORWARDED_ALLOW_IPS` (por defecto `127.0.0.1`; en docker compose, `STA_IP_RANGE`, por defecto `172.28.0.128/25`: los contenedores de su red, que se parametriza con `STA_SUBNET`, `STA_IP_RANGE` y `STA_GATEWAY` si la subred choca con otra). uvicorn con `--proxy-headers` hace el trabajo principal; `ip_del_cliente` aplica la misma regla sin depender de él y devuelve `desconocida` si lo que queda como IP de la conexión no es una IP válida. #184 usa `verificar_limite_de_consultas(db, ip_del_cliente(request))`.

### `usuarios.service` · dueño: Backend A (#186) · lo llama `muro`

```python
@dataclass(frozen=True)
class NombreDeUsuario:
    id: int
    nombre_usuario: str
    nombre: str
    rol: Rol
    email: str | None


def nombres_de_usuarios(db: Session, usuario_ids: Sequence[int]) -> dict[int, NombreDeUsuario]:
    """Nombre completo y usuario de cada id, para mostrar al cliente y al administrador en el
    muro y en la bandeja sin importar `usuarios.models`."""
```

### Las que ya existen

- `monedero.service.acreditar` acredita un reembolso (RF-48); la usa `_reembolsar_tiquetes`.
- `core.mail.encolar_correo(..., adjuntos=...)` encola el correo con el pasabordo en PDF.
- `auditoria.service.registrar` con las acciones nuevas de este contrato: `vuelo.cancelar_fuerza_mayor` (con motivo, tiquetes y reservas) y `muro.responder` con `entidad="mensaje_muro"`. Los `Literal` se agregan en este issue; las columnas son `String(40)` y `String(20)`, así que no hay migración.

## Procesos programados nuevos

| Tarea | Issue | Qué hace |
|---|---|---|
| `reservas.reembolsar_sin_decision` | #180 | Tiquetes `pendiente_decision` con `decidir_hasta ≤ ahora` → `reembolsado`, con un movimiento por compra, y encola el aviso. Conserva el regreso de un trayecto completo (RF-20). |

Cada minuto, idempotente y sin commit, como dice `AGENTS.md` (RNF-18: como máximo 2 minutos de atraso). Para `realizada` **no hay tarea**: se calcula al leer (ver [Estados de una compra pagada](#convenciones-de-este-contrato)).

## Pendientes de infraestructura

Necesitan un issue del líder porque tocan `core/`, Docker o recursos compartidos:

1. **Resuelto en #175.** **Configuración e IP.** Los campos de `Settings` y `ip_del_cliente` de la sección anterior.
2. **Librería del QR (#176).** `segno`, con `uv add`. El acceso del check-in rápido **no** necesita nada nuevo: usa PyJWT y `jwt_secret`, que ya existen, sin tocar `core`.
3. **Resuelto en #175.** **Parametrización (RNF-23).** El plazo de 48 horas, las ventanas del check-in y el límite de consultas deben leerse de `core/config.py`. Mientras tanto, cada módulo los declara como constantes con nombre.

## Decisiones de este contrato

Puntos que el SRS y las HU dejan abiertos y que este contrato fija. Si alguno cambia, se cambia aquí, en el `schemas.py`, en los mocks y en los issues que lo citan:

1. **Acceso sin sesión en el check-in rápido.** La consulta entrega un acceso firmado de 30 minutos (JWT HS256, `aud="checkin"`, con los `tiquete_ids` consultados) que viaja en el encabezado `X-Acceso-Checkin`, nunca en la URL ni en el cuerpo de un GET. Así no se repite el documento en cada llamada (RNF-11), el GET del mapa no necesita cuerpo, el límite por IP se cobra una sola vez (RNF-13) y el acceso solo alcanza los tiquetes consultados. Un acceso vencido responde `403 acceso_vencido`, no `401`.
2. **Qué ve quien consulta.** Por código, los viajeros pagados con el documento enmascarado, nunca el correo, el teléfono ni la fecha de nacimiento; por documento, solo los tiquetes con la ventana abierta y **sin el código de reserva** (`codigo_reserva: null`), para no revelar el código de una compra con solo conocer un documento. Código inexistente, sin tiquetes o documento sin tiquetes en ventana: la misma respuesta (`404 sin_tiquetes_para_checkin`) y el mismo cómputo para el límite. Un código con la ventana cerrada o por abrir responde `200` con el estado de la ventana (RF-49). El pasabordo trae el documento completo (RF-52).
3. **Pasabordo en S24.** La respuesta de la confirmación trae los datos y el QR (`qr`, el texto exacto, y `qr_imagen`, una URI de datos). El PDF solo viaja por correo; no hay descarga pública. El contenido del QR es `CODIGO|TIPO_DOCUMENTO|NUMERO_DOCUMENTO|CODIGO_VUELO` en mayúsculas y sin espacios (`T3K9WE|CC|42118907|STA-00213`).
4. **Bordes de la ventana de check-in.** Intervalo semiabierto `[salida − 24 h, salida − 1 h)`, la misma convención del límite de venta.
5. **Estado de una compra con tiquetes en estados distintos.** Se deriva de sus tiquetes (ver la tabla de [Convenciones](#convenciones-de-este-contrato)). `cancelada`, `reembolsada` y `reubicada` se guardan; `realizada` se calcula al leer, sin tarea nueva.
6. **Tiquete reubicado.** El original queda `reubicado` (libera su silla) con `cancelado_en`. El nuevo queda `comprado` en la misma compra y con el mismo código, con un tramo nuevo (mismo `orden` y clase, vuelo alternativo), **el mismo precio congelado** y `tiquete_original_id`. En `Viaje`, el alternativo va al final de `tramos` con `reemplaza_tramo` y hereda el `orden` del tramo reemplazado. `Viaje.total` no cuenta el tiquete reubicado.
7. **Regreso de un trayecto completo.** Si se cancela la ida, el regreso no cambia hasta que el cliente decide: `conservar_regreso` es obligatorio en la decisión de la ida (tabla de HU-33). Si no decide en 48 horas, solo se reembolsa la ida y el regreso se conserva. Si el cancelado es el regreso, solo ese tiquete queda pendiente.
8. **Movimientos del monedero.** Uno por operación y por compra, con el código de reserva como referencia. La tarea crea uno por compra en cada corrida.
9. **Motivo de fuerza mayor.** Catálogo obligatorio (`desastre_natural`, `protesta`, `huelga`, `obstruccion_pista`, `otro`) más `detalle` opcional de hasta 500 caracteres, obligatorio con `otro`. Sale de RF-20 y del select de S10. No va en `VueloDetalle`: sale en `GET /compras/{id}/decision`.
10. **Desde cuándo corren las 48 horas.** Desde la cancelación, en la misma transacción que encola el aviso: `decidir_hasta = cancelado_en + 48 h`. Se decide mientras `ahora < decidir_hasta`.
11. **Reserva pagada en parte.** Cancelarla anula solo los viajeros que siguen `reservado`. La reserva queda `cancelada` con `cancelada_en` y su compra no cambia. Una reserva ya `pagada` responde `reserva_no_vigente`.
12. **Confirmar la silla.** Es el mismo `POST …/silla` con la silla actual. El servidor revalida, no guarda nada, no gasta el cambio (SUP-27) y responde `cambiada: false`.
13. **Formato de las sillas (SUP-26).** Las respuestas traen ambos: `silla` («12C») y `numero_silla` (58). La entrada del cambio usa `numero_silla`.
14. **Muro.** Tipos `peticion`, `queja`, `reclamo` y `felicitacion`. `texto` de 1 a 2000 caracteres, sin vacío ni solo espacios, guardado tal cual (sin escapar ni recortar) y mostrado siempre como texto. Un mensaje está `respondido` si tiene al menos una respuesta de un administrador; responder uno ya respondido agrega otra respuesta (RF-58). El cliente no responde respuestas: cada mensaje suyo es un hilo nuevo.

Además:

- **Alternativas de la reubicación.** Son como máximo `MAX_ALTERNATIVAS` (3), las de salida más próxima, para que S21 muestre pocas opciones. El resto del criterio es el de RF-21 (misma ruta, salida posterior, a la venta, con cupo).
- **Roles.** El check-in rápido es del visitante y del cliente; administrador y root reciben `403`. El mapa y el cambio de silla son del cliente o de quien trae el acceso. La bandeja es solo del administrador.
- **Correo sin verificar.** No se exige para cancelar, decidir, hacer el check-in ni escribir en el muro: no hay cobro.
- **Fuerza mayor.** Aplica a un vuelo `programado` que no ha salido, tenga o no tiquetes vendidos.
- **Límite de cancelación.** Es el mismo límite de venta: `vuelos.service.limite_de_venta`.
- **Cambio de silla.** Se permite desde la compra hasta el cierre del check-in, antes del check-in del viajero.
- **Límites en la reubicación.** No aplica el límite de 5 tiquetes (RF-32). Sí aplican el cupo de la clase (`clase_agotada`), el documento duplicado (`viajero_duplicado`, que ya impone el índice) y los menores (`menor_sin_adulto`).
- **Tiquetes pendientes de decisión.** No se cancelan con HU-34: se deciden con HU-33.
- **Todo o nada.** Decisiones, cancelaciones y check-in por lotes se aplican completos o no se aplica ninguno (RNF-17).
- **Cambio de contrato en reservas.** `EstadoTiquete` suma `pendiente_decision`, y `TiqueteViaje`, `TramoViaje` y `Viaje` suman los campos de [Tipos del módulo](#tipos-del-módulo). `AccionesViaje` suma `checkin_cierra_en` (#222). El frontend regenera sus tipos con `npm run gen:api`.

## Mocks para el frontend

`frontend/src/mocks/` simula toda la API de esta iteración con MSW, igual que en la [iteración 2](iteracion-2.md#mocks-para-el-frontend): datos tipados con `src/api/schema.d.ts`, handlers con `openapi-msw` y las reglas justas para ver cada estado de las pantallas. Se activan con `VITE_API_MOCK=true` en el `.env` y `docker compose up -d frontend`.

- Lo que se crea o cambia dura hasta recargar la página. Los vuelos STA-00210, STA-00213 y STA-00214 y varios viajes se miden **desde que cargan los mocks**: STA-00210 sale 40 minutos después, STA-00213 10 horas después y STA-00214 3 días después.
- Los viajes nuevos no crean movimientos de compra, para que el saldo de `lauragomez` siga en $ 1.000.000. Solo las acciones crean reembolsos.
- Los vuelos nuevos salen en abril de 2027, salvo los relativos a la carga y los que ya pasaron.
- Las horas de los ejemplos de este documento corresponden a mocks cargados el 02/12/2026 a las 09:00 (14:00 UTC).

Usuarios de prueba (contraseña `Clave1234`), además de los de las iteraciones 1 y 2:

| Usuario | Para probar |
|---|---|
| `lauragomez` | Cliente verificado con 3 mensajes en el muro (uno con HTML), reservas y compras en cada estado y un check-in abierto. |
| `sofiamarin` | Cliente con el muro vacío. |
| `cruiz` | Administrador: bandeja de muros y fuerza mayor. Responde como «Carlos Ruiz». |
| `root` | Recibe `403` en la bandeja, en el muro y en el check-in rápido. |

Vuelos nuevos (precios: económica / primera):

| Vuelo | Ruta y salida (UTC) | Estado y ventas | Para probar |
|---|---|---|---|
| STA-00201 | BOG → MAD, 10/04/2027 03:00, 600 min, $ 2.450.000 / $ 6.900.000 | Cancelado por fuerza mayor: `protesta`, «El aeropuerto El Dorado suspendió operaciones internacionales esa noche.», 7 horas antes de la carga | Ida de F7M4YR (quedan 41 horas para decidir). |
| STA-00202 | BOG → MAD, 11/04/2027 03:00 | Vendidas 44 en primera y 120 en económica: 6 libres en primera | Alternativa compatible con el regreso. |
| STA-00203 | BOG → MAD, 13/04/2027 03:00 | Vendidas 29 y 100: 21 libres en primera | Alternativa compatible con el regreso. |
| STA-00204 | MAD → CTG, 17/04/2027 15:00, $ 1.750.000 / $ 3.900.000 | Vendidas 10 y 90 | Regreso de F7M4YR. |
| STA-00205 | BOG → MAD, 18/04/2027 03:00 | Vendidas 10 y 50 | Alternativa con `compatible_con_regreso: false`. |
| STA-00206 | PEI → LET, 12/04/2027 14:00, $ 480.000 / $ 1.100.000 | Cancelado: `desastre_natural`, «Inundaciones en la pista del aeropuerto de Leticia.», 2 horas antes de la carga | Tiquete sin alternativas. |
| STA-00207 | PEI → SMR, 14/04/2027 13:00, $ 350.000 / $ 820.000 | Cancelado: `huelga`, sin detalle, 48 h 30 min antes de la carga | Plazo de decisión vencido. |
| STA-00208 | BOG → MAD, 24/04/2027 03:00 | Vendidas 20 y 150 | Ida de M2Z6RD (se cancela hasta el 23/04 a las 19:00, hora de Bogotá). |
| STA-00209 | MAD → CTG, 01/05/2027 15:00 | Vendidas 5 y 60 | Regreso de M2Z6RD. |
| STA-00210 | PEI → BOG, 40 minutos después de la carga, $ 280.000 / $ 750.000 | Vendidas 3 y 60 | Cancelación fuera de plazo y check-in cerrado. |
| STA-00211 | PEI → CTG, 25/11/2026 14:00 | Cancelado: `obstruccion_pista`, 24/11/2026 09:00 | Original de una reubicación. |
| STA-00212 | PEI → CTG, 16/04/2027 14:00, $ 320.000 / $ 890.000 | Vendidas 2 y 40 | Vuelo nuevo de la reubicación. |
| STA-00213 | PEI → BOG, 10 horas después de la carga | Vendidas 6 y 22 | Check-in abierto. |
| STA-00214 | PEI → MDE, 3 días después de la carga, $ 240.000 / $ 690.000 | Vendidas 4 y 30 | Check-in por abrir. |
| STA-00216 | PEI → MDE, 02/10/2026 12:40 UTC, $ 185.000 / $ 520.000 | Realizado | Compra cancelada Q8W2RT. |

La compra realizada R7L2DQ usa el vuelo existente STA-00012. STA-00158 incluye la venta de Laura de la compra J6V3XB (41 vendidas en económica en vez de 40) y la reserva de Marta (1 reservada), para que cancelar la reserva 44 no deje la ocupación en negativo. Siguen los de las iteraciones 1 y 2: STA-00135 (para la fuerza mayor) y STA-00160 (la alternativa de P3X7KD).

Viajes de `lauragomez`. El id del tiquete es `id_viajero × 10 + índice`:

| Código | Id y estado | Tramos | Viajeros y tiquetes |
|---|---|---|---|
| F7M4YR | Compra 911, activa | STA-00201 y STA-00204 | Laura (9111): ida en primera, silla 2A (6), $ 6.900.000, `pendiente_decision` hasta 41 horas después de la carga (91110); regreso en primera, 2B, $ 3.900.000, comprado (91111). |
| G8T3VW | Compra 912, activa | STA-00206 | Laura (9121): económica, 12E, $ 480.000, pendiente hasta 46 horas después de la carga (91210). |
| H9K5PN | Compra 913, reembolsada | STA-00207 | Laura (9131): 11A, $ 350.000, reembolsado media hora antes de la carga (91310), con el plazo vencido. |
| M2Z6RD | Compra 914, activa | STA-00208 y STA-00209 | Económica, $ 2.450.000 y $ 1.750.000. Laura (9141: 16A y 21A), Marta (9142: 16B y 21B), Tomás, 14 años (9143: 16C y 21C). |
| Q4W8ZT | Compra 915, activa | STA-00210 | Laura (9151: 6A) y Jorge (9152: 6B), $ 280.000. |
| T3K9WE | Compra 916, activa | STA-00213 | $ 280.000. Laura (9161: 18C, **con check-in**), Marta (9162: 18D, cambio de silla disponible), Tomás (9163: 18E), Jorge (9164: 19C, **cambio usado**), Lucía (9165: 19D). |
| J6V3XB | Reserva 44, vigente, y compra 917, activa | STA-00158 | Laura (4401: 9A, comprado en la compra 917) y Marta (4402: 9B, reservado). $ 240.000. La reserva vence 20 horas después de la carga. |
| Q8W2RT | Compra 918, cancelada | STA-00216 | Laura (9181: 13A, $ 185.000), cancelado el 21/09/2026 con valor reembolsado de $ 185.000. Cuadra con los movimientos 32 y 33 del monedero. |
| R7L2DQ | Compra 919, activa (efectiva **realizada**) | STA-00012 | Laura (9191: 15B, $ 260.000). |
| U2B6KM | Compra 920, reubicada | STA-00211 y STA-00212 (`reemplaza_tramo: 0`) | Laura (9201): tiquete 92010 reubicado (14A) y tiquete 92011 comprado (18A, `tiquete_original_id: 92010`). $ 320.000 los dos. |
| V6N4JA | Compra 921, activa | STA-00214 | Laura (9211: 7A) y Ana (9212: 7B), $ 240.000. |
| N4D8HC | Reserva 45, pagada, y compra 922, activa | STA-00203 | Ana (4501): económica, 17K, $ 2.450.000. |
| X5C7RN | Reserva 46, cancelada | STA-00202 | Camilo (4601): 18K, cancelado el 28/11/2026. |

El check-in: Laura (91610) ya lo hizo una hora antes de la carga y Jorge (91640) ya usó el cambio de silla. Sillas ocupadas fijas de STA-00213: primera 1A, 1B, 2D, 3C, 3D y 3E, y 17 de económica; a eso se suman los tiquetes activos de los viajes. La silla 41 (9A) aparece libre pero la toma otro viajero: el primer cambio hacia ella responde `silla_ocupada` y desde ahí sale ocupada.

El muro (los clientes de la bandeja son Laura, Pedro Ríos Arango, Ana Pérez y Julián Mesa; las dos últimas no tienen cuenta de prueba):

| Id | Cliente | Tipo | Fecha | Texto | Respuestas |
|---|---|---|---|---|---|
| 301 | Laura | reclamo | 28/09/2026 19:02 | «Mi vuelo STA-00012 salió con 40 minutos de retraso…» | Dos de María López y Carlos Ruiz. |
| 302 | Laura | felicitación | 30/09/2026 11:02 | «Gracias por la atención del personal en Bogotá.» | — |
| 303 | Laura | petición | 01/10/2026 09:30 | `<script>alert("hola")</script><img src=x onerror=alert(1)> ¿Pueden revisar si mi pasabordo llegó?` | — (mensaje con HTML) |
| 304 | Pedro | petición | 5 horas antes de la carga | «¿Puedo llevar a mi hijo de 16 años solo a Madrid?» | — |
| 305 | Ana | queja | 26 horas antes de la carga | «No me llegó el pasabordo al correo.» | — |
| 306 | Julián | felicitación | 27/09/2026 15:00 | «Gracias por la reubicación tan rápida.» | Una de Carlos Ruiz. |

La bandeja trae 4 mensajes sin responder.

Valores que disparan cada estado:

- **Fuerza mayor (S10, HU-32).** STA-00135 tiene 42 tiquetes y 1 reserva; al confirmarla, P3X7KD (904) queda pendiente con la alternativa STA-00160 y R5T2LM (reserva 43) se anula. STA-00012 y STA-00044 responden `vuelo_cerrado`. Sin motivo: `422` con `campos.motivo`. `otro` sin detalle: `422` con `campos.detalle`.
- **Decisión (S21, HU-33).** 911: alternativas STA-00202, STA-00203 y STA-00205 (`compatible_con_regreso: false`); reubicar a STA-00131 o a STA-00205 conservando el regreso responde `alternativa_invalida`. 912: sin alternativas. 913: `plazo_vencido`. Repetir una decisión responde `decision_tomada`.
- **Cancelar (S20 y S19, HU-34 y HU-35).** 914: cancelar a Laura y a Marta en la ida da `menor_sin_adulto`; a Laura y a Tomás en la ida, reembolso de $ 8.400.000 con sus regresos. 915: `fuera_de_plazo`. El tiquete 91610 de 916: `tiquete_con_checkin`. La reserva 41 (vigente) se cancela; la 44 deja a Marta cancelada y la compra 917 intacta; la 46 y la 42 responden `reserva_no_vigente`.
- **Histórico (HU-36).** Un viaje en cada estado. Compras: activa (903, 904), cancelada (918), realizada (919), reembolsada (913) y reubicada (920). Reservas: vigente (41, 43, 44), pagada (45), vencida (42) y cancelada (46).
- **Check-in rápido (S24, HU-37).** Código T3K9WE: ventana abierta. M2Z6RD o V6N4JA: por abrir. Q4W8ZT: cerrada. `ZZZZZZ`: `404 sin_tiquetes_para_checkin`. Documento CC 1088345921 (Laura) o CC 42118907 (Marta): los tiquetes con la ventana abierta (el vuelo STA-00213). CC 1088765432 (Ana): `404`. IP bloqueada: 10 consultas fallidas y la 11.ª responde `429`; o el código `BLQ429` responde `429` de inmediato con `Retry-After: 600`. Encabezado `vencido`: `403 acceso_vencido`. Los accesos del mock son `acceso-<n>`.
- **Sillas (S26, HU-39).** 91620 (Marta): cambio disponible; la 41 (9A) devuelve `silla_ocupada` la primera vez; la 3 (1C) da `silla_de_otra_clase`. 91640 (Jorge): `cambio_de_silla_usado`, y confirmar la actual responde `200` con `cambiada: false`. 91610: `tiquete_con_checkin`.
- **Cuenta (S25, HU-38 y HU-40).** 916: Laura aparece con el check-in hecho; reenviarle el pasabordo responde `200` y reenviárselo a Jorge, `sin_checkin`. 921: `checkin_cerrado`, porque la ventana todavía no abre.
- **Muro y bandeja (HU-41 a HU-43).** `lauragomez` (3 mensajes), `sofiamarin` (vacío) y `cruiz` (bandeja). El root recibe `403`.

`src/mocks/handlers.test.ts` prueba los handlers de la iteración 3 en este orden, para que cada test use sus propios datos: muro y bandeja, check-in rápido, check-in desde la cuenta, sillas, cancelar reserva, cancelar compra, decisión, histórico y, **al final**, la fuerza mayor sobre STA-00135 (porque anula R5T2LM).
