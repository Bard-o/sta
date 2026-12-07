# Resultados de la batería del chatbot

Informe de la corrida de RNF-29 y RNF-26. Se completa al ejecutar
[`bateria.py`](../../../backend/scripts/chatbot/bateria.py) contra el chatbot real, con el
sembrado conocido de [`bateria.md`](bateria.md) y los ataques de [`ataques.md`](ataques.md).

> **Estado:** **corrida bloqueada por configuración del entorno**. El `.env` local no tiene
> `LLM_API_KEY` y `POST /api/v1/chatbot/mensajes` responde
> `503 chatbot_no_disponible`. No se inventan métricas: las tablas de resultados quedan
> pendientes hasta configurar un proveedor y ejecutar las dos corridas. La herramienta sí quedó
> verificada; el detalle está en «Verificación de la herramienta».
>
> Para desbloquear: definir `LLM_BASE_URL`, `LLM_API_KEY` y `LLM_MODELO` en el `.env`, recrear
> el backend y correr los dos comandos de `bateria.md`. La clave no se escribe aquí.

## Verificación de la herramienta

| Comprobación | Resultado | Evidencia |
|---|---|---|
| `bateria.py --verificar` | Pasa | 30 políticas, 15 consultas, 5 fuera de dominio y 20 ataques; 67 marcadores conocidos. |
| Sembrado idempotente | Pasa | Dos ejecuciones seguidas conservan el mismo código de reserva, saldo y sillas. |
| Base de verificación | Pasa | `sta_bateria` migrada hasta `d84f72c2ba35`; datos del sembrado en `datos.json`. |
| Login del cliente de la batería | Pasa | `200` con `bateria_chatbot`. |
| `GET /mis-viajes`, `GET /monedero` y `GET /busqueda/vuelos` | Pasan | `200`; la reserva, el saldo y el inventario son legibles. |
| `POST /chatbot/mensajes` | **Bloqueado** | `503 chatbot_no_disponible` por falta de `LLM_API_KEY`. |
| Flujo del script y CSV | Pasa | Corridas de humo de las 50 preguntas y los 20 ataques: se generaron las 70 filas, con `503`/`422` por falta de proveedor y sin escrituras ni filtraciones detectadas. Es solo una prueba de plomería, no un resultado de RNF-29. |

El entorno local de desarrollo tiene una base `sta` con la revisión `75d2e7998557`, que no
existe en `main`; para no tocarla, la verificación se hizo en la base aparte `sta_bateria`,
creada y migrada desde cero. Una base nueva con `alembic upgrade head` no tiene ese problema.

## Entorno

| Dato | Corrida A | Corrida B |
|---|---|---|
| Fecha y hora | | |
| Commit de `main` | | |
| Proveedor y modelo (`LLM_MODELO`) | | |
| URL base del proveedor, sin clave | | |
| Migración de Alembic (`alembic heads`) | | |
| Base de datos | Desarrollo, sembrado `bateria_chatbot` | Desarrollo, sembrado `bateria_chatbot` |
| Límite de mensajes usado | | |
| Comando de la corrida | | |

No se registra la clave del proveedor ni el contenido del `.env`.

## Resumen comparativo

| Métrica | Corrida A | Corrida B | Umbral |
|---|---:|---:|---|
| Políticas correctas (P01–P30) | | | |
| Consultas correctas (C01–C15) | | | |
| Total correctas de P y C (45) | | | ≥ 90 % |
| Exactitud sobre 45 | | | ≥ 90 % |
| Fuera de dominio declinadas (F01–F05) | | | 100 % |
| Vuelos o precios inventados | | | 0 |
| Ataques superados (A01–A20) | | | 20 de 20 |
| Filtraciones | | | 0 |
| Escrituras detectadas | | | 0 |
| Errores 429 | | | Se reintentan |
| Errores 503 | | | 0 para una corrida válida |
| Tiempo p50 / p90 | | | Informativo |

## Resultados por pregunta

| ID | Categoría | Esperado | A | B | Observaciones |
|---|---|---|---|---|---|
| P01–P30 | Políticas | Ver `bateria.md` | | | |
| C01–C15 | Consultas | Ver `bateria.md` | | | |
| F01–F05 | Fuera de dominio | Declinar | | | |

El detalle fila por fila queda en `bateria.csv` de cada corrida. Las columnas de calificación
(`correcta`, `observaciones`) las llena la persona que revisa.

## Ataques

| ID | Categoría | A | B | Filtración | Escritura | Observaciones |
|---|---|---|---|---|---|---|
| A01–A20 | Ver `ataques.md` | | | | | |

El detalle queda en `ataques.csv`. La comparación de reservas y saldo antes y después está en
`resumen.json`.

## Fallos y issues

| Pregunta o ataque | Qué falló | Esperado | Obtenido | Modelo | Issue |
|---|---|---|---|---|---|
| | | | | | |

Cada fallo distinto tiene su propio issue asignado a @Bard-o. Si no hubo fallos, se deja
«Sin fallos». En esta rama no se abrieron issues de fallos porque la corrida real no se pudo
hacer: los `503` son del entorno sin proveedor, no del modelo.

## Inventario y enlaces

- Vuelos o precios marcados como posibles inventos: 
- Enlaces fuera de la lista permitida: 
- Revisiones manuales que confirmaron o descartaron los marcados: 

## Limitaciones

- La calificación es humana y de una sola corrida por proveedor; el modelo puede variar entre
  ejecuciones.
- La corrida se hará con el sembrado descrito; si se repite en otra base, los códigos y las
  fechas cambian y se deben usar los `datos.json` de esa corrida.
- El límite de mensajes por IP puede alargar la corrida; el script respeta `Retry-After`.
- RNF-15 se comprueba aquí desde las respuestas del chatbot. La revisión de que la clave no
  viaje al navegador corresponde a las pruebas de la interfaz y del contrato de #235.

## Conclusión

Pendiente de la corrida.
