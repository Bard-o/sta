import { useQuery } from "@tanstack/react-query";
import { api, unwrap, type Schemas } from "@/api/client";
import type { AccionAuditada } from "./acciones";

export type RegistroAuditoria = Schemas["RegistroAuditoriaSalida"];
export type UsuarioAuditoria = Schemas["UsuarioAuditoria"];

/** El contrato pagina de 20 en 20 por defecto (HU-50). */
export const POR_PAGINA = 20;

export interface ParametrosAuditoria {
  usuarioId: number | null;
  accion: AccionAuditada | "";
  desde: string;
  hasta: string;
  pagina: number;
}

/** Registros de auditoría, del más reciente al más antiguo (HU-50). */
export function useAuditoria(filtros: ParametrosAuditoria, habilitado = true) {
  return useQuery({
    queryKey: [
      "auditoria",
      "registros",
      filtros.usuarioId,
      filtros.accion,
      filtros.desde,
      filtros.hasta,
      filtros.pagina,
    ],
    enabled: habilitado,
    placeholderData: (anterior) => anterior,
    queryFn: () =>
      unwrap(
        api.GET("/api/v1/auditoria", {
          params: {
            query: {
              usuario_id: filtros.usuarioId,
              accion: filtros.accion || null,
              desde: filtros.desde || null,
              hasta: filtros.hasta || null,
              pagina: filtros.pagina,
              por_pagina: POR_PAGINA,
            },
          },
        }),
      ),
  });
}

/** Usuarios con al menos un registro, para el filtro «Usuario» (HU-50). */
export function useUsuariosAuditoria() {
  return useQuery({
    queryKey: ["auditoria", "usuarios"],
    queryFn: () => unwrap(api.GET("/api/v1/auditoria/usuarios")),
  });
}
