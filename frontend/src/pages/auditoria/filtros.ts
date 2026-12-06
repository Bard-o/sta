import { useSearchParams } from "react-router";
import { esAccion, type AccionAuditada } from "./acciones";

const enteroPositivo = (valor: string | null): number | null => {
  const n = Number(valor);
  return Number.isInteger(n) && n > 0 ? n : null;
};

const paginaDe = (valor: string | null) => {
  const n = Math.trunc(Number(valor));
  return Number.isFinite(n) && n > 0 ? n : 1;
};

/** Filtros de S32 en la dirección (HU-50): usuario, acción, días de Colombia y página. */
export function useFiltrosAuditoria() {
  const [params, setParams] = useSearchParams();
  const usuarioId = enteroPositivo(params.get("usuario_id"));
  const accionParam = params.get("accion");
  const accion: AccionAuditada | "" = esAccion(accionParam) ? accionParam : "";
  const desde = params.get("desde") ?? "";
  const hasta = params.get("hasta") ?? "";
  const pagina = paginaDe(params.get("pagina"));
  const periodoInvalido = desde !== "" && hasta !== "" && hasta < desde;

  /** Pone (o quita, si va vacío) parámetros de la dirección. */
  function cambiar(cambios: Record<string, string>) {
    setParams(
      (previos) => {
        const siguiente = new URLSearchParams(previos);
        for (const [clave, valor] of Object.entries(cambios)) {
          if (valor) siguiente.set(clave, valor);
          else siguiente.delete(clave);
        }
        return siguiente;
      },
      { replace: true },
    );
  }

  function limpiar() {
    setParams({}, { replace: true });
  }

  return {
    usuarioId,
    accion,
    desde,
    hasta,
    pagina,
    periodoInvalido,
    hayFiltros: usuarioId !== null || accion !== "" || desde !== "" || hasta !== "",
    cambiar,
    limpiar,
  };
}

export type FiltrosAuditoriaUrl = ReturnType<typeof useFiltrosAuditoria>;
