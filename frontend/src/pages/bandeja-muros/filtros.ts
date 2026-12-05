import { useSearchParams } from "react-router";

export type EstadoBandeja = "sin_responder" | "respondido";

const enteroPositivo = (valor: string | null): number | null => {
  const n = Number(valor);
  return Number.isInteger(n) && n > 0 ? n : null;
};

const paginaDe = (valor: string | null) => {
  const n = Math.trunc(Number(valor));
  return Number.isFinite(n) && n > 0 ? n : 1;
};

/** Filtros de S28 en la dirección: estado, cliente, fechas, página de la bandeja y página del
 *  muro. `cliente` abre el muro (contrato de la iteración 3) y `cliente_id` filtra la bandeja. */
export function useFiltrosBandeja() {
  const [params, setParams] = useSearchParams();
  const estadoParam = params.get("estado");
  const estado: EstadoBandeja | "" =
    estadoParam === "sin_responder" || estadoParam === "respondido" ? estadoParam : "";
  const clienteId = enteroPositivo(params.get("cliente_id"));
  const clienteAbierto = enteroPositivo(params.get("cliente"));
  const desde = params.get("desde") ?? "";
  const hasta = params.get("hasta") ?? "";
  const pagina = paginaDe(params.get("pagina"));
  const paginaMuro = paginaDe(params.get("pagina_muro"));
  const periodoInvalido = desde !== "" && hasta !== "" && hasta < desde;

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

  /** Elige un mensaje: abre el muro de su cliente y filtra la bandeja por él. */
  function abrirCliente(id: number) {
    cambiar({
      cliente: String(id),
      cliente_id: String(id),
      pagina: "",
      pagina_muro: "",
    });
  }

  function quitarCliente() {
    cambiar({ cliente_id: "", pagina: "" });
  }

  /** Limpia los filtros de la bandeja, pero conserva el muro abierto. */
  function limpiar() {
    cambiar({
      estado: "",
      cliente_id: "",
      desde: "",
      hasta: "",
      pagina: "",
    });
  }

  return {
    estado,
    clienteId,
    clienteAbierto,
    desde,
    hasta,
    pagina,
    paginaMuro,
    periodoInvalido,
    hayFiltros: estado !== "" || clienteId !== null || desde !== "" || hasta !== "",
    cambiar,
    abrirCliente,
    quitarCliente,
    limpiar,
  };
}

export type FiltrosBandejaUrl = ReturnType<typeof useFiltrosBandeja>;
