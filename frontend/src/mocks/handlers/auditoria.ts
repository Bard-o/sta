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

const FECHA = /^\d{4}-\d{2}-\d{2}$/;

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
    if (usuarioId !== null && !(Number.isInteger(Number(usuarioId)) && Number(usuarioId) >= 1)) {
      campos.usuario_id = "Debe ser un entero mayor que 0.";
    }
    if (accion && !ACCIONES.includes(accion)) campos.accion = "No es una opción válida.";
    if (desde && !FECHA.test(desde)) campos.desde = "No es una fecha válida.";
    if (hasta && !FECHA.test(hasta)) campos.hasta = "No es una fecha válida.";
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
