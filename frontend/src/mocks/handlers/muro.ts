// Muro del cliente y bandeja de muros (HU-41 a HU-43). El muro es solo del cliente; la bandeja y
// las respuestas, solo del administrador (el root recibe 403). El texto se guarda tal cual, sin
// escapar ni recortar. Valores de prueba: docs/api/iteracion-3.md, «Mocks para el frontend».
import type { Schemas } from "@/api/client";
import { ADMINS_MURO, CLIENTES_SIN_CUENTA, type MensajeGuardado } from "../datos-muro";
import { db, error, exigirRol, nuevoId, paginar, sesion } from "../estado";
import { http } from "../http";
import { fechaLocal, ZONA_COLOMBIA } from "../reglas";
import { aIso } from "../tiempo";

const TIPOS = ["peticion", "queja", "reclamo", "felicitacion"];
const MAX_TEXTO = 2000;

const invalido = (campos: Record<string, string>) =>
  error(422, "datos_invalidos", "Revisa los campos marcados.", campos);

/** Los errores del texto, igual que el schema del backend: obligatorio y hasta 2000 caracteres. */
function errorDeTexto(texto: string | undefined): string | undefined {
  if (!texto?.trim()) return "Este campo es obligatorio.";
  return texto.length > MAX_TEXTO ? "Es demasiado largo." : undefined;
}

const estadoDe = (m: MensajeGuardado): Schemas["MensajeMuro"]["estado"] =>
  m.respuestas.length > 0 ? "respondido" : "sin_responder";

function aMensaje(m: MensajeGuardado): Schemas["MensajeMuro"] {
  return {
    id: m.id,
    tipo: m.tipo,
    texto: m.texto,
    creado_en: m.creado_en,
    estado: estadoDe(m),
    respuestas: [...m.respuestas]
      .sort((a, b) => a.creada_en.localeCompare(b.creada_en))
      .map(({ administrador_id, ...r }) => ({
        ...r,
        administrador: {
          id: administrador_id,
          nombre: ADMINS_MURO[administrador_id] ?? "Administrador",
        },
      })),
  };
}

/** El cliente de un mensaje: su cuenta de los mocks (incluidos los que se registran en esta
 *  sesión) o, si no tiene cuenta, la lista fija. */
function clienteDe(id: number): Schemas["ClienteMuro"] | undefined {
  const cuenta = db.cuentas.find((c) => c.usuario.id === id && c.usuario.rol === "cliente");
  if (!cuenta) return CLIENTES_SIN_CUENTA.find((c) => c.id === id);
  const { nombres, apellidos, nombre_usuario } = cuenta.usuario;
  return {
    id,
    nombre: [nombres, apellidos].filter(Boolean).join(" ") || nombre_usuario,
    nombre_usuario,
  };
}
const masReciente = (a: MensajeGuardado, b: MensajeGuardado) =>
  b.creado_en.localeCompare(a.creado_en);

export const muroHandlers = [
  // lauragomez tiene 3 mensajes (uno con HTML) y sofiamarin, el muro vacío.
  http.get("/api/v1/muro", ({ request, response }) => {
    const bloqueo = exigirRol(["cliente"]);
    if (bloqueo) return response.untyped(bloqueo);
    const q = new URL(request.url).searchParams;
    const propios = db.mensajes.filter((m) => m.usuario_id === sesion.get()!.id).sort(masReciente);
    const pagina = paginar(propios, q.get("pagina"), q.get("por_pagina"));
    return response(200).json({ ...pagina, items: pagina.items.map(aMensaje) });
  }),

  http.post("/api/v1/muro/mensajes", async ({ request, response }) => {
    const bloqueo = exigirRol(["cliente"]);
    if (bloqueo) return response.untyped(bloqueo);
    const datos = await request.json();
    const campos: Record<string, string> = {};
    if (!datos.tipo) campos.tipo = "Este campo es obligatorio.";
    else if (!TIPOS.includes(datos.tipo)) campos.tipo = "No es una opción válida.";
    const falla = errorDeTexto(datos.texto);
    if (falla) campos.texto = falla;
    if (Object.keys(campos).length > 0) return response.untyped(invalido(campos));
    const mensaje: MensajeGuardado = {
      id: nuevoId(),
      usuario_id: sesion.get()!.id,
      tipo: datos.tipo,
      texto: datos.texto,
      creado_en: aIso(new Date()),
      respuestas: [],
    };
    db.mensajes.push(mensaje);
    return response(201).json(aMensaje(mensaje));
  }),

  // La bandeja trae 4 mensajes sin responder; primero los sin responder y luego el más reciente.
  http.get("/api/v1/muros/mensajes", ({ request, response }) => {
    const bloqueo = exigirRol(["admin"]);
    if (bloqueo) return response.untyped(bloqueo);
    const q = new URL(request.url).searchParams;
    const [estado, clienteId, desde, hasta] = [
      q.get("estado"),
      q.get("cliente_id"),
      q.get("desde"),
      q.get("hasta"),
    ];
    if (estado && estado !== "sin_responder" && estado !== "respondido") {
      return response.untyped(invalido({ estado: "No es una opción válida." }));
    }
    if (desde && hasta && hasta < desde) {
      return response.untyped(
        error(422, "rango_invalido", "Revisa los rangos marcados.", {
          hasta: "La fecha final no puede ser anterior a la inicial.",
        }),
      );
    }
    const delFiltro = db.mensajes.filter((m) => {
      const dia = fechaLocal(m.creado_en, ZONA_COLOMBIA);
      return (
        (!clienteId || m.usuario_id === Number(clienteId)) &&
        (!desde || dia >= desde) &&
        (!hasta || dia <= hasta)
      );
    });
    // `sin_responder` cuenta con los filtros de cliente y fecha, sin importar `estado`.
    const sin_responder = delFiltro.filter((m) => estadoDe(m) === "sin_responder").length;
    const items = delFiltro
      .filter((m) => !estado || estadoDe(m) === estado)
      .sort(
        (a, b) =>
          Number(estadoDe(b) === "sin_responder") - Number(estadoDe(a) === "sin_responder") ||
          masReciente(a, b),
      );
    const pagina = paginar(items, q.get("pagina"), q.get("por_pagina"));
    return response(200).json({
      ...pagina,
      sin_responder,
      items: pagina.items.map((m) => ({ ...aMensaje(m), cliente: clienteDe(m.usuario_id)! })),
    });
  }),

  http.get("/api/v1/muros/clientes/{cliente_id}", ({ params, request, response }) => {
    const bloqueo = exigirRol(["admin"]);
    if (bloqueo) return response.untyped(bloqueo);
    const cliente = clienteDe(Number(params.cliente_id));
    if (!cliente) return response.untyped(error(404, "no_encontrado", "El cliente no existe."));
    const q = new URL(request.url).searchParams;
    const propios = db.mensajes.filter((m) => m.usuario_id === cliente.id).sort(masReciente);
    const pagina = paginar(propios, q.get("pagina"), q.get("por_pagina"));
    return response(200).json({ cliente, ...pagina, items: pagina.items.map(aMensaje) });
  }),

  // Un mensaje ya respondido recibe otra respuesta (RF-58): no se editan ni se borran.
  http.post(
    "/api/v1/muros/mensajes/{mensaje_id}/respuestas",
    async ({ params, request, response }) => {
      const bloqueo = exigirRol(["admin"]);
      if (bloqueo) return response.untyped(bloqueo);
      const datos = await request.json();
      const falla = errorDeTexto(datos.texto);
      if (falla) return response.untyped(invalido({ texto: falla }));
      const mensaje = db.mensajes.find((m) => m.id === Number(params.mensaje_id));
      if (!mensaje) return response.untyped(error(404, "no_encontrado", "El mensaje no existe."));
      const admin = sesion.get()!;
      ADMINS_MURO[admin.id] ??=
        [admin.nombres, admin.apellidos].filter(Boolean).join(" ") || admin.nombre_usuario;
      mensaje.respuestas.push({
        id: nuevoId(),
        texto: datos.texto,
        creada_en: aIso(new Date()),
        administrador_id: admin.id,
      });
      return response(201).json(aMensaje(mensaje));
    },
  ),
];
