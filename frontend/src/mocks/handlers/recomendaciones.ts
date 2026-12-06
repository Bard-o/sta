// Recomendaciones del cliente (HU-44). Son fijas por cliente (los mocks no puntúan perfiles) y
// solo las ve el cliente. Valores de prueba: docs/api/iteracion-4.md, «Mocks para el frontend».
import type { Schemas } from "@/api/client";
import { RECOMENDACIONES } from "../datos-recomendaciones";
import { db, exigirRol, ofertaDe, sesion } from "../estado";
import { http } from "../http";
import { RECOMENDACIONES_MAX } from "../reglas";

export const recomendacionesHandlers = [
  http.get("/api/v1/recomendaciones", ({ response }) => {
    const bloqueo = exigirRol(["cliente"]);
    if (bloqueo) return response.untyped(bloqueo);
    const guardadas = RECOMENDACIONES[sesion.get()!.nombre_usuario] ?? [];
    const recomendaciones: Schemas["Recomendacion"][] = [];
    for (const { vuelo_id, clase, dimension, motivo } of guardadas.slice(0, RECOMENDACIONES_MAX)) {
      const v = db.vuelos.find((x) => x.id === vuelo_id);
      if (!v) continue;
      const oferta = ofertaDe(v, clase);
      recomendaciones.push({
        vuelo: {
          id: v.id,
          codigo: v.codigo,
          tipo: v.tipo,
          origen: {
            codigo: v.origen.codigo,
            nombre: v.origen.nombre,
            zona_horaria: v.origen.zona_horaria,
          },
          destino: {
            codigo: v.destino.codigo,
            nombre: v.destino.nombre,
            zona_horaria: v.destino.zona_horaria,
          },
          salida: v.salida,
        },
        clase,
        precio_base: oferta.precio_base,
        precio_vigente: oferta.precio_vigente,
        porcentaje_descuento: oferta.porcentaje_descuento,
        dimension,
        motivo,
      });
    }
    if (recomendaciones.length === 0) {
      return response(200).json({ estado: "sin_historial", recomendaciones: [] });
    }
    return response(200).json({ estado: "con_recomendaciones", recomendaciones });
  }),
];
