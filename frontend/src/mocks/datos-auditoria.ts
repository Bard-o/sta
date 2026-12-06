// Auditoría de la API simulada (docs/api/iteracion-4.md, HU-50 y «Mocks para el frontend»): 27
// registros entre el 02/09/2026 y el 25/11/2026 de cruiz (12), mlopez (7) y root (8), con las 10
// acciones. `antes` y `despues` van crudos, con la forma que guarda el backend (vuelos.service,
// usuarios.service y muro.service); `objeto` y los resúmenes son los que arma el backend al
// leer. Las horas de los comentarios son de Colombia (UTC − 5).
import type { Schemas } from "@/api/client";
import { VUELOS } from "./datos";

type Registro = Schemas["RegistroAuditoriaSalida"];
type Usuario = Registro["usuario"];

const ROOT: Usuario = { id: 1, nombre_usuario: "root", nombre: "root", rol: "root" };
const CRUIZ: Usuario = { id: 3, nombre_usuario: "cruiz", nombre: "Carlos Ruiz", rol: "admin" };
const MLOPEZ: Usuario = { id: 4, nombre_usuario: "mlopez", nombre: "María López", rol: "admin" };

/** Copia del vuelo como la guarda `vuelos.service._detalle_auditoria` (RF-26). */
function detalleVuelo(id: number): Record<string, unknown> {
  const v = VUELOS.find((x) => x.id === id)!;
  return {
    codigo: v.codigo,
    tipo: v.tipo,
    origen: v.origen.codigo,
    destino: v.destino.codigo,
    salida: v.salida,
    llegada: v.llegada,
    duracion_minutos: v.duracion_minutos,
    precio_economica: v.precio_economica,
    precio_primera: v.precio_primera,
    capacidad_primera: v.capacidad.primera,
    capacidad_economica: v.capacidad.economica,
    estado: v.estado,
  };
}

/** Copia de la promoción como la guarda `vuelos.service._detalle_auditoria_promocion`. */
function detallePromocion(
  vuelo_id: number,
  porcentaje: number,
  clases: string[],
  inicio: string,
  fin: string,
): Record<string, unknown> {
  return { vuelo_id, porcentaje, clases, inicio, fin, estado: "vigente" };
}

/** Copia del administrador como la guarda `usuarios.service._detalle_administrador`. */
const detalleAdmin = (nombre_usuario: string, email: string, estado: string) => ({
  nombre_usuario,
  email,
  rol: "admin",
  estado,
});

const recortar = (t: string, n = 80) => (t.length > n ? `${t.slice(0, n).trimEnd()}…` : t);
/** Resumen de una respuesta del muro: el texto entre « », recortado a 80 caracteres. */
const citar = (texto: string) => `«${recortar(texto)}»`;

type Base = Pick<Registro, "id" | "creado_en" | "usuario" | "accion" | "entidad" | "entidad_id">;
type Contenido = Pick<
  Registro,
  "objeto" | "antes" | "despues" | "resumen_antes" | "resumen_despues"
>;
const registro = (base: Base, contenido: Contenido): Registro => ({ ...base, ...contenido });

const invitacion = (email: string) => `Invitación enviada a ${email}`;
const textoLaura1 =
  "Laura, lamentamos el retraso. Revisamos el caso y te escribimos con la respuesta formal antes del viernes.";
const textoLaura2 = "Ya quedó registrado el reclamo con el número 2026-118.";
const textoJulian = "Con gusto, Julián. ¡Buen viaje!";

export const REGISTROS_AUDITORIA: Registro[] = [
  // 02/09 10:20
  registro(
    {
      id: 1,
      creado_en: "2026-09-02T15:20:00Z",
      usuario: ROOT,
      accion: "administrador.crear",
      entidad: "usuario",
      entidad_id: 3,
    },
    {
      objeto: "cruiz",
      antes: null,
      despues: detalleAdmin("cruiz", "carlos.ruiz@avianco.test", "invitacion_pendiente"),
      resumen_antes: null,
      resumen_despues: invitacion("carlos.ruiz@avianco.test"),
    },
  ),
  // 05/09 08:05
  registro(
    {
      id: 2,
      creado_en: "2026-09-05T13:05:00Z",
      usuario: ROOT,
      accion: "administrador.crear",
      entidad: "usuario",
      entidad_id: 4,
    },
    {
      objeto: "mlopez",
      antes: null,
      despues: detalleAdmin("mlopez", "maria.lopez@avianco.test", "invitacion_pendiente"),
      resumen_antes: null,
      resumen_despues: invitacion("maria.lopez@avianco.test"),
    },
  ),
  // 10/09 09:00
  registro(
    {
      id: 3,
      creado_en: "2026-09-10T14:00:00Z",
      usuario: CRUIZ,
      accion: "vuelo.crear",
      entidad: "vuelo",
      entidad_id: 12,
    },
    {
      objeto: "STA-00012",
      antes: null,
      despues: detalleVuelo(12),
      resumen_antes: null,
      resumen_despues: "Pereira → Bogotá, 29/09/2026 08:05",
    },
  ),
  // 10/09 09:05
  registro(
    {
      id: 4,
      creado_en: "2026-09-10T14:05:00Z",
      usuario: CRUIZ,
      accion: "vuelo.crear",
      entidad: "vuelo",
      entidad_id: 9,
    },
    {
      objeto: "STA-00009",
      antes: null,
      despues: detalleVuelo(9),
      resumen_antes: null,
      resumen_despues: "Bogotá → Madrid, 27/09/2026 22:00",
    },
  ),
  // 12/09 11:00
  registro(
    {
      id: 5,
      creado_en: "2026-09-12T16:00:00Z",
      usuario: MLOPEZ,
      accion: "vuelo.crear",
      entidad: "vuelo",
      entidad_id: 7,
    },
    {
      objeto: "STA-00007",
      antes: null,
      despues: detalleVuelo(7),
      resumen_antes: null,
      resumen_despues: "Cali → Cartagena, 27/09/2026 17:50",
    },
  ),
  // 15/09 10:00
  registro(
    {
      id: 6,
      creado_en: "2026-09-15T15:00:00Z",
      usuario: CRUIZ,
      accion: "vuelo.crear",
      entidad: "vuelo",
      entidad_id: 31,
    },
    {
      objeto: "STA-00031",
      antes: null,
      despues: detalleVuelo(31),
      resumen_antes: null,
      resumen_despues: "Pereira → Bogotá, 10/12/2026 06:00",
    },
  ),
  // 15/09 10:10
  registro(
    {
      id: 7,
      creado_en: "2026-09-15T15:10:00Z",
      usuario: CRUIZ,
      accion: "vuelo.crear",
      entidad: "vuelo",
      entidad_id: 44,
    },
    {
      objeto: "STA-00044",
      antes: null,
      despues: detalleVuelo(44),
      resumen_antes: null,
      resumen_despues: "Barranquilla → Bucaramanga, 05/11/2026 10:30",
    },
  ),
  // 20/09 10:00
  registro(
    {
      id: 8,
      creado_en: "2026-09-20T15:00:00Z",
      usuario: MLOPEZ,
      accion: "vuelo.crear",
      entidad: "vuelo",
      entidad_id: 51,
    },
    {
      objeto: "STA-00051",
      antes: null,
      despues: detalleVuelo(51),
      resumen_antes: null,
      resumen_despues: "Pereira → Medellín, 10/12/2026 07:40",
    },
  ),
  // 27/09 09:00
  registro(
    {
      id: 9,
      creado_en: "2026-09-27T14:00:00Z",
      usuario: ROOT,
      accion: "administrador.crear",
      entidad: "usuario",
      entidad_id: 6,
    },
    {
      objeto: "pgomez",
      antes: null,
      despues: detalleAdmin("pgomez", "paula.gomez@avianco.test", "invitacion_pendiente"),
      resumen_antes: null,
      resumen_despues: invitacion("paula.gomez@avianco.test"),
    },
  ),
  // 27/09 12:30
  registro(
    {
      id: 10,
      creado_en: "2026-09-27T17:30:00Z",
      usuario: MLOPEZ,
      accion: "vuelo.crear",
      entidad: "vuelo",
      entidad_id: 90,
    },
    {
      objeto: "STA-00090",
      antes: null,
      despues: detalleVuelo(90),
      resumen_antes: null,
      resumen_despues: "Medellín → Buenos Aires, 02/11/2026 07:00",
    },
  ),
  // 28/09 08:00
  registro(
    {
      id: 11,
      creado_en: "2026-09-28T13:00:00Z",
      usuario: CRUIZ,
      accion: "muro.responder",
      entidad: "mensaje_muro",
      entidad_id: 306,
    },
    {
      objeto: "Muro de Julián Mesa",
      antes: null,
      despues: { respuesta_id: 3061, texto: textoJulian },
      resumen_antes: null,
      resumen_despues: citar(textoJulian),
    },
  ),
  // 29/09 08:15
  registro(
    {
      id: 12,
      creado_en: "2026-09-29T13:15:00Z",
      usuario: MLOPEZ,
      accion: "muro.responder",
      entidad: "mensaje_muro",
      entidad_id: 301,
    },
    {
      objeto: "Muro de Laura Gómez Ríos",
      antes: null,
      despues: { respuesta_id: 3011, texto: textoLaura1 },
      resumen_antes: null,
      resumen_despues: citar(textoLaura1),
    },
  ),
  // 29/09 16:02
  registro(
    {
      id: 13,
      creado_en: "2026-09-29T21:02:00Z",
      usuario: CRUIZ,
      accion: "vuelo.editar",
      entidad: "vuelo",
      entidad_id: 31,
    },
    {
      objeto: "STA-00031",
      antes: { precio_economica: 262_500 },
      despues: { precio_economica: 280_000 },
      resumen_antes: "Precio económica $ 262.500",
      resumen_despues: "Precio económica $ 280.000",
    },
  ),
  // 29/09 16:40
  registro(
    {
      id: 14,
      creado_en: "2026-09-29T21:40:00Z",
      usuario: ROOT,
      accion: "administrador.crear",
      entidad: "usuario",
      entidad_id: 5,
    },
    {
      objeto: "jtorres",
      antes: null,
      despues: detalleAdmin("jtorres", "jorge.torres@avianco.test", "invitacion_pendiente"),
      resumen_antes: null,
      resumen_despues: invitacion("jorge.torres@avianco.test"),
    },
  ),
  // 30/09 10:40
  registro(
    {
      id: 15,
      creado_en: "2026-09-30T15:40:00Z",
      usuario: CRUIZ,
      accion: "muro.responder",
      entidad: "mensaje_muro",
      entidad_id: 301,
    },
    {
      objeto: "Muro de Laura Gómez Ríos",
      antes: null,
      despues: { respuesta_id: 3012, texto: textoLaura2 },
      resumen_antes: null,
      resumen_despues: citar(textoLaura2),
    },
  ),
  // 30/09 15:10
  registro(
    {
      id: 16,
      creado_en: "2026-09-30T20:10:00Z",
      usuario: CRUIZ,
      accion: "promocion.crear",
      entidad: "promocion",
      entidad_id: 3,
    },
    {
      objeto: "STA-00031",
      antes: null,
      despues: detallePromocion(
        31,
        40,
        ["economica"],
        "2026-10-01T13:00:00Z",
        "2026-10-05T04:59:00Z",
      ),
      resumen_antes: null,
      resumen_despues: "40 %, económica, 01/10/2026 a 04/10/2026",
    },
  ),
  // 02/10 09:00
  registro(
    {
      id: 17,
      creado_en: "2026-10-02T14:00:00Z",
      usuario: ROOT,
      accion: "administrador.reenviar_invitacion",
      entidad: "usuario",
      entidad_id: 5,
    },
    {
      objeto: "jtorres",
      antes: null,
      despues: detalleAdmin("jtorres", "jorge.torres@avianco.test", "invitacion_pendiente"),
      resumen_antes: null,
      resumen_despues: invitacion("jorge.torres@avianco.test"),
    },
  ),
  // 05/10 10:00
  registro(
    {
      id: 18,
      creado_en: "2026-10-05T15:00:00Z",
      usuario: ROOT,
      accion: "administrador.desactivar",
      entidad: "usuario",
      entidad_id: 2,
    },
    {
      objeto: "amejia",
      antes: detalleAdmin("amejia", "andres.mejia@avianco.test", "activo"),
      despues: detalleAdmin("amejia", "andres.mejia@avianco.test", "inactivo"),
      resumen_antes: "Activo",
      resumen_despues: "Inactivo",
    },
  ),
  // 06/10 09:00
  registro(
    {
      id: 19,
      creado_en: "2026-10-06T14:00:00Z",
      usuario: ROOT,
      accion: "administrador.desactivar",
      entidad: "usuario",
      entidad_id: 4,
    },
    {
      objeto: "mlopez",
      antes: detalleAdmin("mlopez", "maria.lopez@avianco.test", "activo"),
      despues: detalleAdmin("mlopez", "maria.lopez@avianco.test", "inactivo"),
      resumen_antes: "Activo",
      resumen_despues: "Inactivo",
    },
  ),
  // 06/10 10:00
  registro(
    {
      id: 20,
      creado_en: "2026-10-06T15:00:00Z",
      usuario: ROOT,
      accion: "administrador.reactivar",
      entidad: "usuario",
      entidad_id: 4,
    },
    {
      objeto: "mlopez",
      antes: detalleAdmin("mlopez", "maria.lopez@avianco.test", "inactivo"),
      despues: detalleAdmin("mlopez", "maria.lopez@avianco.test", "activo"),
      resumen_antes: "Inactivo",
      resumen_despues: "Activo",
    },
  ),
  // 18/10 09:12
  registro(
    {
      id: 21,
      creado_en: "2026-10-18T14:12:00Z",
      usuario: CRUIZ,
      accion: "promocion.crear",
      entidad: "promocion",
      entidad_id: 1,
    },
    {
      objeto: "STA-00076",
      antes: null,
      despues: detallePromocion(
        76,
        30,
        ["economica"],
        "2026-10-18T13:00:00Z",
        "2026-10-27T04:59:00Z",
      ),
      resumen_antes: null,
      resumen_despues: "30 %, económica, 18/10/2026 a 26/10/2026",
    },
  ),
  // 19/10 11:40
  registro(
    {
      id: 22,
      creado_en: "2026-10-19T16:40:00Z",
      usuario: MLOPEZ,
      accion: "promocion.crear",
      entidad: "promocion",
      entidad_id: 2,
    },
    {
      objeto: "STA-00088",
      antes: null,
      despues: detallePromocion(
        88,
        20,
        ["primera"],
        "2026-11-01T13:00:00Z",
        "2026-11-15T04:59:00Z",
      ),
      resumen_antes: null,
      resumen_despues: "20 %, primera, 01/11/2026 a 14/11/2026",
    },
  ),
  // 20/10 10:00
  registro(
    {
      id: 23,
      creado_en: "2026-10-20T15:00:00Z",
      usuario: CRUIZ,
      accion: "vuelo.cancelar",
      entidad: "vuelo",
      entidad_id: 44,
    },
    {
      objeto: "STA-00044",
      antes: { estado: "programado" },
      despues: { estado: "cancelado", reservas_anuladas: 0, promociones_canceladas: 0 },
      resumen_antes: "Programado",
      resumen_despues: "Cancelado",
    },
  ),
  // 05/11 10:00
  registro(
    {
      id: 24,
      creado_en: "2026-11-05T15:00:00Z",
      usuario: MLOPEZ,
      accion: "vuelo.crear",
      entidad: "vuelo",
      entidad_id: 131,
    },
    {
      objeto: "STA-00131",
      antes: null,
      despues: detalleVuelo(131),
      resumen_antes: null,
      resumen_despues: "Pereira → Bogotá, 15/04/2027 06:00",
    },
  ),
  // 10/11 07:30
  registro(
    {
      id: 25,
      creado_en: "2026-11-10T12:30:00Z",
      usuario: MLOPEZ,
      accion: "promocion.crear",
      entidad: "promocion",
      entidad_id: 4,
    },
    {
      objeto: "STA-00131",
      antes: null,
      despues: detallePromocion(
        131,
        20,
        ["economica"],
        "2026-11-10T13:00:00Z",
        "2027-04-10T04:59:00Z",
      ),
      resumen_antes: null,
      resumen_despues: "20 %, económica, 10/11/2026 a 09/04/2027",
    },
  ),
  // 24/11 09:00
  registro(
    {
      id: 26,
      creado_en: "2026-11-24T14:00:00Z",
      usuario: CRUIZ,
      accion: "vuelo.cancelar_fuerza_mayor",
      entidad: "vuelo",
      entidad_id: 211,
    },
    {
      objeto: "STA-00211",
      antes: { estado: "programado" },
      despues: {
        estado: "cancelado",
        motivo: "obstruccion_pista",
        detalle: null,
        tiquetes_afectados: 0,
        reservas_anuladas: 0,
        promociones_canceladas: 0,
        decidir_hasta: "2026-11-26T14:00:00Z",
      },
      resumen_antes: "Programado",
      resumen_despues: "Cancelado. Motivo: Obstrucción de pista",
    },
  ),
  // 25/11 10:00
  registro(
    {
      id: 27,
      creado_en: "2026-11-25T15:00:00Z",
      usuario: CRUIZ,
      accion: "vuelo.editar",
      entidad: "vuelo",
      entidad_id: 92,
    },
    {
      objeto: "STA-00092",
      antes: { precio_primera: 850_000 },
      despues: { precio_primera: 890_000 },
      resumen_antes: "Precio primera $ 850.000",
      resumen_despues: "Precio primera $ 890.000",
    },
  ),
];
