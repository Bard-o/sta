// API de la bandeja de muros y de las respuestas del administrador (HU-42, HU-43).
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { api, unwrap } from "@/api/client";

export const CLAVE_MUROS = ["muros"] as const;
export const MENSAJES_POR_PAGINA = 20;

export type FiltrosBandeja = {
  estado?: "sin_responder" | "respondido";
  clienteId?: number | null;
  desde?: string;
  hasta?: string;
  pagina?: number;
};

/** Bandeja de todos los muros: los sin responder primero y, dentro de cada grupo, el más reciente
 *  (HU-42). `sin_responder` lo calcula el servidor con los filtros de cliente y fecha. */
export function useBandejaMuros(filtros: FiltrosBandeja, habilitada = true) {
  const query = {
    estado: filtros.estado,
    cliente_id: filtros.clienteId ?? undefined,
    desde: filtros.desde || undefined,
    hasta: filtros.hasta || undefined,
    pagina: filtros.pagina ?? 1,
    por_pagina: MENSAJES_POR_PAGINA,
  };
  return useQuery({
    queryKey: [...CLAVE_MUROS, "bandeja", query],
    enabled: habilitada,
    placeholderData: (anterior) => anterior,
    queryFn: () => unwrap(api.GET("/api/v1/muros/mensajes", { params: { query } })),
  });
}

/** Muro completo de un cliente, del más reciente al más antiguo (HU-42). */
export function useMuroDeCliente(clienteId: number | null, pagina = 1) {
  return useQuery({
    queryKey: [...CLAVE_MUROS, "cliente", clienteId, pagina],
    enabled: clienteId !== null,
    queryFn: () =>
      unwrap(
        api.GET("/api/v1/muros/clientes/{cliente_id}", {
          params: {
            path: { cliente_id: clienteId as number },
            query: { pagina, por_pagina: MENSAJES_POR_PAGINA },
          },
        }),
      ),
  });
}

/** Responde un mensaje; uno ya respondido recibe otra respuesta (HU-43, RF-58). */
export function useResponderMensaje() {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: ({ mensajeId, texto }: { mensajeId: number; texto: string }) =>
      unwrap(
        api.POST("/api/v1/muros/mensajes/{mensaje_id}/respuestas", {
          params: { path: { mensaje_id: mensajeId } },
          body: { texto },
        }),
      ),
    onSuccess: () => queryClient.invalidateQueries({ queryKey: CLAVE_MUROS }),
  });
}
