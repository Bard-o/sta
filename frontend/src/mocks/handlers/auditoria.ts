// Consulta de la auditoría (HU-50): solo lectura, del administrador y el root (RNF-16). Valores
// de prueba: docs/api/iteracion-4.md, «Mocks para el frontend».
import { db, error, exigirRol, paginar } from "../estado";
import { http } from "../http";
import { fechaLocal, ZONA_COLOMBIA } from "../reglas";

const ACCIONES = [
  "vuelo.crear",
  "vuelo.editar",
  "vuelo.cancelar",
  "vuelo.cancelar_fuerza_mayor",
  "promocion.crear",
  "administrador.crear",
  "administrador.reenviar_invitacion",
  "administrador.desactivar",
  "administrador.reactivar",
  "muro.responder",
];

const invalido = (campos: Record<string, string>) =>
  error(422, "datos_invalidos", "Revisa los campos marcados.", campos);

/** Una fecha aaaa-mm-dd que existe de verdad: `2026-13-01` y `2026-02-30` no. */
function fechaValida(texto: string): boolean {
  if (!/^\d{4}-\d{2}-\d{2}$/.test(texto)) return false;
  const [a, m, d] = texto.split("-").map(Number);
  const fecha = new Date(Date.UTC(a, m - 1, d));
  return fecha.getUTCFullYear() === a && fecha.getUTCMonth() === m - 1 && fecha.getUTCDate() === d;
}

/** Entero con un mínimo y un máximo opcional, con los mensajes del backend. */
function errorDeEntero(texto: string | null, min: number, max?: number): string | undefined {
  if (texto === null) return undefined;
  const n = Number(texto);
  if (texto.trim() === "" || !Number.isInteger(n)) return "Debe ser un número entero.";
  if (n < min) return `Debe ser mayor o igual que ${min}.`;
  if (max !== undefined && n > max) return `Debe ser menor o igual que ${max}.`;
  return undefined;
}

export const auditoriaHandlers = [
  http.get("/api/v1/auditoria", ({ request, response }) => {
    const bloqueo = exigirRol(["admin", "root"]);
    if (bloqueo) return response.untyped(bloqueo);
    const q = new URL(request.url).searchParams;
    const [usuarioId, accion, desde, hasta] = [
      q.get("usuario_id"),
      q.get("accion"),
      q.get("desde"),
      q.get("hasta"),
    ];
    const campos: Record<string, string> = {};
    const fallas = {
      usuario_id: errorDeEntero(usuarioId, 1),
      pagina: errorDeEntero(q.get("pagina"), 1),
      por_pagina: errorDeEntero(q.get("por_pagina"), 1, 100),
    };
    for (const [campo, falla] of Object.entries(fallas)) if (falla) campos[campo] = falla;
    if (accion && !ACCIONES.includes(accion)) campos.accion = "No es una opción válida.";
    const noEsFecha = "Debe ser una fecha válida (aaaa-mm-dd).";
    if (desde && !fechaValida(desde)) campos.desde = noEsFecha;
    if (hasta && !fechaValida(hasta)) campos.hasta = noEsFecha;
    if (Object.keys(campos).length > 0) return response.untyped(invalido(campos));
    if (desde && hasta && hasta < desde) {
      return response.untyped(
        error(422, "rango_invalido", "Revisa los rangos marcados.", {
          hasta: "La fecha final no puede ser anterior a la inicial.",
        }),
      );
    }
    const items = db.auditoria
      .filter((r) => {
        const dia = fechaLocal(r.creado_en, ZONA_COLOMBIA);
        return (
          (!usuarioId || r.usuario.id === Number(usuarioId)) &&
          (!accion || r.accion === accion) &&
          (!desde || dia >= desde) &&
          (!hasta || dia <= hasta)
        );
      })
      .sort((a, b) => b.creado_en.localeCompare(a.creado_en) || b.id - a.id);
    return response(200).json(paginar(items, q.get("pagina"), q.get("por_pagina")));
  }),

  // Los usuarios con al menos un registro, para el filtro «Usuario».
  http.get("/api/v1/auditoria/usuarios", ({ response }) => {
    const bloqueo = exigirRol(["admin", "root"]);
    if (bloqueo) return response.untyped(bloqueo);
    const porId = new Map(db.auditoria.map((r) => [r.usuario.id, r.usuario]));
    const usuarios = [...porId.values()].sort((a, b) =>
      a.nombre_usuario.localeCompare(b.nombre_usuario),
    );
    return response(200).json(usuarios);
  }),
];
