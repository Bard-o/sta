// API del muro del cliente (HU-41): sus mensajes con respuestas y la publicación de uno nuevo.
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { api, unwrap, type Schemas } from "@/api/client";

export const CLAVE_MURO = ["muro"] as const;
export const MENSAJES_POR_PAGINA = 20;

/** Mensajes del cliente con sus respuestas, del más reciente al más antiguo (HU-41). */
export function useMuro(pagina = 1) {
  const query = { pagina, por_pagina: MENSAJES_POR_PAGINA };
  return useQuery({
    queryKey: [...CLAVE_MURO, query],
    placeholderData: (anterior) => anterior,
    queryFn: () => unwrap(api.GET("/api/v1/muro", { params: { query } })),
  });
}

/** Publica un mensaje nuevo y vuelve a leer el muro para que aparezca en la lista (HU-41). */
export function usePublicarMensaje() {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: (datos: Schemas["MensajeMuroEntrada"]) =>
      unwrap(api.POST("/api/v1/muro/mensajes", { body: datos })),
    onSuccess: () => queryClient.invalidateQueries({ queryKey: CLAVE_MURO }),
  });
}
