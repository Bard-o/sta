import { useMutation, useQueryClient } from "@tanstack/react-query";
import { api, ApiError, unwrap, type Schemas } from "@/api/client";
import { leerAccesoCheckin } from "@/auth/acceso-checkin";
import { MIS_VIAJES_KEY } from "../mis-viajes/api";

export type ConsultaEntrada = Schemas["ConsultaCheckinEntrada"];
export type ConsultaSalida = Schemas["ConsultaCheckinSalida"];
export type VueloConTiquetes = Schemas["VueloCheckinTiquetes"];
export type TiqueteCheckin = Schemas["TiqueteCheckin"];
export type Pasabordo = Schemas["Pasabordo"];

/** El `429 demasiados_intentos` con los segundos de `Retry-After` (RNF-13). */
export class ConsultaBloqueada extends ApiError {
  readonly hasta: number;
  constructor(error: ApiError, segundos: number) {
    super(error.status, { codigo: error.codigo, mensaje: error.message, campos: error.campos });
    this.hasta = Date.now() + segundos * 1000;
  }
}

/** Busca los tiquetes por el código de reserva o por el documento (HU-37, RF-50). La consulta
 *  entrega el acceso de 30 minutos para confirmar y cambiar la silla. */
export function useConsultaCheckin() {
  return useMutation({
    mutationFn: async (entrada: ConsultaEntrada) => {
      const r = await api.POST("/api/v1/checkin/consultas", { body: entrada });
      try {
        return await unwrap(Promise.resolve(r));
      } catch (error) {
        const segundos = Number(r.response.headers.get("Retry-After"));
        if (error instanceof ApiError && error.status === 429 && segundos > 0) {
          throw new ConsultaBloqueada(error, segundos);
        }
        throw error;
      }
    },
  });
}

/** Hace el check-in de los viajeros elegidos con el acceso de la consulta: todos o ninguno
 *  (RNF-17). Cada uno recibe su pasabordo por correo y la respuesta trae los mismos datos. */
export function useConfirmarCheckin() {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: (tiqueteIds: number[]) =>
      unwrap(
        api.POST("/api/v1/checkin/confirmaciones", {
          params: { header: { "X-Acceso-Checkin": leerAccesoCheckin() ?? "" } },
          body: { tiquete_ids: tiqueteIds },
        }),
      ),
    onSettled: () => {
      void queryClient.invalidateQueries({ queryKey: ["checkin"] });
      void queryClient.invalidateQueries({ queryKey: MIS_VIAJES_KEY });
    },
  });
}
