import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { api, unwrap, type Schemas } from "@/api/client";
import { compraKey, MONEDERO_KEY } from "../compra-pago/api";
import { rangoDelMes } from "./filtros";

export type Viaje = Schemas["Viaje"];
export type VistaCancelacion = Schemas["CancelacionCompraVistaPrevia"];
export type TiqueteCancelable = Schemas["TiqueteCancelable"];
export type TipoViaje = "reserva" | "compra";
export type EstadoReserva = "vigente" | "pagada" | "vencida" | "cancelada";
export type EstadoCompra = "activa" | "cancelada" | "realizada" | "reembolsada" | "reubicada";
export type EstadoViaje = EstadoReserva | EstadoCompra;

export const POR_PAGINA = 20;
export const MIS_VIAJES_KEY = ["mis-viajes"] as const;
// Todas las llaves cuelgan de `MIS_VIAJES_KEY`: invalidarla refresca el listado, los detalles
// abiertos y la vista previa del diálogo de cancelación.
export const detalleKey = (tipo: TipoViaje, id: number) =>
  [...MIS_VIAJES_KEY, "detalle", tipo, id] as const;
export const cancelacionKey = (compraId: number) =>
  [...MIS_VIAJES_KEY, "cancelacion", compraId] as const;

/** Las reservas o las compras del cliente (S19), de la más reciente a la más antigua, con filtro
 *  por estado (HU-36) y por mes. El mes
 *  filtra por el día de salida del primer tramo, en hora de Colombia. */
export function useMisViajes(p: {
  tipo: TipoViaje;
  estado: EstadoViaje | "";
  mes: string;
  pagina: number;
}) {
  const { desde, hasta } = rangoDelMes(p.mes);
  const query = {
    tipo: p.tipo,
    estado: p.estado || undefined,
    desde,
    hasta,
    pagina: p.pagina,
    por_pagina: POR_PAGINA,
  };
  return useQuery({
    queryKey: [...MIS_VIAJES_KEY, query],
    placeholderData: (anterior) => anterior,
    queryFn: () => unwrap(api.GET("/api/v1/mis-viajes", { params: { query } })),
  });
}

/** Paga una reserva vigente, completa o por viajero, al precio congelado (HU-27, RF-38). El
 *  código no cambia. Pase lo que pase se vuelve a leer la lista y el saldo: una reserva que dejó
 *  de estar vigente (`reserva_no_vigente`) o un saldo que cambió se reflejan al instante. */
export function usePagarReserva(reservaId: number) {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: (viajeroIds: number[]) =>
      unwrap(
        api.POST("/api/v1/reservas/{reserva_id}/pagar", {
          params: { path: { reserva_id: reservaId } },
          body: { viajero_ids: viajeroIds },
        }),
      ),
    onSettled: () => {
      void queryClient.invalidateQueries({ queryKey: MIS_VIAJES_KEY });
      void queryClient.invalidateQueries({ queryKey: MONEDERO_KEY });
    },
  });
}

/** Cancela una reserva vigente (HU-35): se liberan sus sillas y no hay cobro ni reembolso
 *  (RF-44). Pase lo que pase se vuelve a leer la lista: una reserva que dejó de estar vigente
 *  (`reserva_no_vigente`) se refleja al instante. */
export function useCancelarReserva() {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: (reservaId: number) =>
      unwrap(
        api.POST("/api/v1/reservas/{reserva_id}/cancelar", {
          params: { path: { reserva_id: reservaId } },
        }),
      ),
    onSettled: () => {
      void queryClient.invalidateQueries({ queryKey: MIS_VIAJES_KEY });
    },
  });
}

/** Qué tiquetes de la compra se pueden cancelar hoy y por cuánto (HU-34). Solo se pide con el
 *  diálogo abierto: cada apertura vuelve a leerla, porque el plazo y el check-in cambian. */
export function useVistaCancelacion(compraId: number) {
  return useQuery({
    queryKey: cancelacionKey(compraId),
    queryFn: () =>
      unwrap(
        api.GET("/api/v1/compras/{compra_id}/cancelacion", {
          params: { path: { compra_id: compraId } },
        }),
      ),
  });
}

/** Cancela tiquetes de una compra y reembolsa su valor al monedero (HU-34, RF-43). Se envían solo
 *  los elegidos: el servidor agrega los regresos (SUP-14). Pase lo que pase se vuelve a leer la
 *  lista, el saldo y la vista previa: un `fuera_de_plazo` o un `tiquete_con_checkin` deja la fila
 *  deshabilitada con su motivo. */
export function useCancelarCompra(compraId: number) {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: (tiqueteIds: number[]) =>
      unwrap(
        api.POST("/api/v1/compras/{compra_id}/cancelar", {
          params: { path: { compra_id: compraId } },
          body: { tiquete_ids: tiqueteIds },
        }),
      ),
    onSettled: () => {
      void queryClient.invalidateQueries({ queryKey: MIS_VIAJES_KEY });
      void queryClient.invalidateQueries({ queryKey: MONEDERO_KEY });
      void queryClient.invalidateQueries({ queryKey: compraKey(compraId) });
    },
  });
}

/** El detalle de una reserva o de una compra (HU-36), recién leído del servidor. Pinta de una vez
 *  con lo que ya trajo el listado (`placeholderData`) y se completa cuando llega la respuesta. */
export function useDetalleViaje(viaje: Viaje) {
  return useQuery({
    queryKey: detalleKey(viaje.tipo, viaje.id),
    placeholderData: viaje,
    queryFn: () =>
      viaje.tipo === "compra"
        ? unwrap(
            api.GET("/api/v1/compras/{compra_id}", { params: { path: { compra_id: viaje.id } } }),
          )
        : unwrap(
            api.GET("/api/v1/reservas/{reserva_id}", {
              params: { path: { reserva_id: viaje.id } },
            }),
          ),
  });
}
