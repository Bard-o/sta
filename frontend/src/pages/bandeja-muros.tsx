import { useState } from "react";
import type { Schemas } from "@/api/client";
import { useBandejaMuros, useMuroDeCliente } from "@/auth/muro-admin";
import { ListaBandeja } from "./bandeja-muros/lista";
import { MuroCliente } from "./bandeja-muros/muro-cliente";
import { useFiltrosBandeja } from "./bandeja-muros/filtros";

type Mensaje = Schemas["MensajeBandeja"];

/** S28 · Bandeja de muros del administrador (HU-42, HU-43): los mensajes de todos los muros,
 *  los filtros y, al elegir uno, el muro completo de su cliente para responderle. */
export function BandejaMurosPage() {
  const filtros = useFiltrosBandeja();
  const bandeja = useBandejaMuros(
    {
      estado: filtros.estado || undefined,
      clienteId: filtros.clienteId,
      desde: filtros.desde,
      hasta: filtros.hasta,
      pagina: filtros.pagina,
    },
    !filtros.periodoInvalido,
  );
  const muro = useMuroDeCliente(filtros.clienteAbierto, filtros.paginaMuro);
  const [mensajeSeleccionado, setMensajeSeleccionado] = useState<number | null>(null);
  const [respondiendoA, setRespondiendoA] = useState<number | null>(null);

  const clienteDelFiltro =
    bandeja.data?.items.find((m) => m.cliente.id === filtros.clienteId)?.cliente ??
    (muro.data?.cliente.id === filtros.clienteId ? muro.data.cliente : undefined);

  function elegir(mensaje: Mensaje) {
    filtros.abrirCliente(mensaje.cliente.id);
    setMensajeSeleccionado(mensaje.id);
    setRespondiendoA(mensaje.id);
  }

  function responder(mensajeId: number) {
    setMensajeSeleccionado(mensajeId);
    setRespondiendoA(mensajeId);
  }

  return (
    <div className="mx-auto flex w-full max-w-6xl flex-col gap-6">
      <div>
        <h1 className="sta-h1">Muros de clientes</h1>
        <p className="sta-sub">
          Los mensajes sin responder aparecen primero. Elige uno para ver el muro de su cliente y
          responderle.
        </p>
      </div>

      <div className="grid gap-6 lg:grid-cols-5 lg:items-start">
        <div className="min-w-0 lg:col-span-2">
          <ListaBandeja
            consulta={bandeja}
            filtros={filtros}
            nombreCliente={clienteDelFiltro?.nombre}
            mensajeSeleccionadoId={mensajeSeleccionado}
            onCambiar={filtros.cambiar}
            onQuitarCliente={filtros.quitarCliente}
            onLimpiar={filtros.limpiar}
            onElegir={elegir}
          />
        </div>
        <div className="min-w-0 lg:col-span-3">
          <MuroCliente
            clienteId={filtros.clienteAbierto}
            consulta={muro}
            respondiendoA={respondiendoA}
            onResponder={responder}
            onCerrar={() => setRespondiendoA(null)}
            onPagina={(pagina) =>
              filtros.cambiar({ pagina_muro: pagina === 1 ? "" : String(pagina) })
            }
          />
        </div>
      </div>
    </div>
  );
}
