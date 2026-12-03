import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { api, unwrap, type Schemas } from "@/api/client";
import { compraKey, MONEDERO_KEY } from "../compra-pago/api";
import { MIS_VIAJES_KEY } from "../mis-viajes/api";

export type DecisionCompra = Schemas["DecisionCompra"];
export type TiqueteDecision = Schemas["TiqueteDecision"];
export type Alternativa = Schemas["AlternativaReubicacion"];
export type DecisionEntrada = Schemas["DecisionEntrada"];
export type DecisionSalida = Schemas["DecisionSalida"];
export type FuerzaMayor = Schemas["FuerzaMayorVuelo"];

// Cuelga de `MIS_VIAJES_KEY`: decidir refresca la lista de Mis viajes y esta vista a la vez.
export const decisionKey = (compraId: number) => [...MIS_VIAJES_KEY, "decision", compraId] as const;

/** Los tiquetes de la compra pendientes de decisión dentro del plazo, con sus vuelos alternativos
 *  (HU-33). Sin pendientes llega `tiquetes: []`. Un 404 no se reintenta: la compra no existe o es
 *  de otro cliente. */
export function useDecision(compraId: number) {
  return useQuery({
    queryKey: decisionKey(compraId),
    enabled: Number.isInteger(compraId) && compraId > 0,
    retry: false,
    queryFn: () =>
      unwrap(
        api.GET("/api/v1/compras/{compra_id}/decision", {
          params: { path: { compra_id: compraId } },
        }),
      ),
  });
}

/** Aplica todas las decisiones de una vez o ninguna (RNF-17). Pase lo que pase se vuelven a leer
 *  los pendientes, la compra, Mis viajes y el saldo: un `clase_agotada` o una
 *  `alternativa_invalida` refresca los vuelos alternativos, y un `plazo_vencido` deja ver el
 *  tiquete reembolsado. */
export function useDecidir(compraId: number) {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: (entrada: DecisionEntrada) =>
      unwrap(
        api.POST("/api/v1/compras/{compra_id}/decision", {
          params: { path: { compra_id: compraId } },
          body: entrada,
        }),
      ),
    onSettled: () => {
      void queryClient.invalidateQueries({ queryKey: MIS_VIAJES_KEY });
      void queryClient.invalidateQueries({ queryKey: MONEDERO_KEY });
      void queryClient.invalidateQueries({ queryKey: compraKey(compraId) });
    },
  });
}
