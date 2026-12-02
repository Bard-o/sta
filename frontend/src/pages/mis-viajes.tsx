import { useMemo, useState } from "react";
import { useSearchParams } from "react-router";
import { Button } from "@/components/ui/button";
import { Field } from "@/components/ui/field";
import { Glass } from "@/components/ui/glass";
import { Notice } from "@/components/ui/notice";
import { Pager } from "@/components/ui/pager";
import { Segmented } from "@/components/ui/segmented";
import { useSaldo } from "./compra-pago/api";
import {
  POR_PAGINA,
  useMisViajes,
  type EstadoReserva,
  type TipoViaje,
  type Viaje,
} from "./mis-viajes/api";
import { CancelarCompraDialogo } from "./mis-viajes/cancelar-compra-dialogo";
import { CancelarReservaDialogo } from "./mis-viajes/cancelar-reserva-dialogo";
import {
  ESTADOS_COMPRA,
  ESTADOS_RESERVA,
  leerEstado,
  leerMes,
  leerPagina,
  leerTipo,
  opcionesDeMes,
} from "./mis-viajes/filtros";
import { TarjetaCompra } from "./mis-viajes/tarjeta-compra";
import { TarjetaReserva } from "./mis-viajes/tarjeta-reserva";

const TIPOS: { value: TipoViaje; label: string }[] = [
  { value: "reserva", label: "Reservas" },
  { value: "compra", label: "Compras" },
];

/** S19 Mis viajes (HU-27, HU-34, HU-35, HU-36): las reservas y las compras del cliente, de la más
 *  reciente a la más antigua, con filtro por estado y por mes. Una reserva vigente se paga o se
 *  cancela aquí (HU-27, HU-35); de una compra se cancelan tiquetes (HU-34), se decide, se hace el
 *  check-in o se cambia la silla, y cada viaje tiene su detalle (HU-36). Qué botones salen lo dice
 *  el servidor en `viaje.acciones`. */
export function MisViajesPage() {
  const [params, setParams] = useSearchParams();
  const tipo = leerTipo(params);
  const estado = leerEstado(params, tipo);
  const mes = leerMes(params);
  const pagina = leerPagina(params);
  const reservaAPagar = Number(params.get("pagar")) || null;
  // El diálogo vive aquí y no en la tarjeta: si al recargar la lista la tarjeta sale del
  // filtro, el resultado o el error de la cancelación no se pierde.
  const [cancelando, setCancelando] = useState<Viaje | null>(null);

  const viajes = useMisViajes({ tipo, estado, mes, pagina });
  const saldo = useSaldo();
  const meses = useMemo(() => opcionesDeMes(mes), [mes]);

  function escribir(cambios: Record<string, string>) {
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

  const items = viajes.data?.items ?? [];
  const hayFiltros = estado !== "" || mes !== "";
  const plural = tipo === "reserva" ? "reservas" : "compras";

  return (
    <div className="mx-auto flex w-full max-w-6xl flex-col gap-6">
      <div>
        <h1 className="sta-h1">Mis viajes</h1>
        <p className="sta-sub">
          {tipo === "reserva"
            ? "Las reservas congelan el precio y las sillas hasta que vencen. Paga a todos los viajeros o solo a algunos."
            : "Tus compras con su estado, sus sillas y el código de reserva. Desde aquí cancelas tiquetes, haces el check-in o cambias de silla."}
        </p>
      </div>

      <div className="flex flex-wrap items-end gap-3">
        <Segmented
          label="Tipo de viaje"
          options={TIPOS}
          value={tipo}
          onChange={(valor) =>
            escribir({ tipo: valor === "reserva" ? "" : valor, estado: "", pagina: "", pagar: "" })
          }
        />
        {tipo === "reserva" ? (
          <Segmented<EstadoReserva | "">
            label="Estado de la reserva"
            options={ESTADOS_RESERVA}
            value={estado as EstadoReserva | ""}
            onChange={(valor) => escribir({ estado: valor, pagina: "", pagar: "" })}
          />
        ) : (
          // Seis opciones no caben en un Segmented (máximo cinco): un selector.
          <Field
            label="Estado de la compra"
            options={ESTADOS_COMPRA}
            value={estado}
            onChange={(e) => escribir({ estado: e.target.value, pagina: "", pagar: "" })}
          />
        )}
        <Field
          label="Mes de salida"
          options={meses}
          value={mes}
          onChange={(e) => escribir({ mes: e.target.value, pagina: "", pagar: "" })}
        />
      </div>

      {viajes.isPending && (
        <p role="status" className="body sta-muted">
          Cargando tus {plural}…
        </p>
      )}
      {viajes.isError && <Notice tone="danger">{viajes.error.message}</Notice>}

      {viajes.data && items.length === 0 && (
        <Glass
          title={hayFiltros ? `No hay ${plural} con estos filtros` : `Todavía no tienes ${plural}`}
        >
          <div className="flex flex-col items-start gap-4">
            <p className="body sta-muted">
              {hayFiltros
                ? "Cambia el estado o el mes para ver más."
                : "Busca un vuelo y agrégalo al carrito para reservarlo o comprarlo."}
            </p>
            {hayFiltros ? (
              <Button onClick={() => setParams({ tipo }, { replace: true })}>Quitar filtros</Button>
            ) : (
              <Button variant="primary" icon="search" href="/buscar">
                Buscar vuelos
              </Button>
            )}
          </div>
        </Glass>
      )}

      {/* La tarjeta sale del tipo del propio viaje: al cambiar de pestaña el listado anterior se
          conserva un instante (`placeholderData`) y no debe pintarse con la tarjeta equivocada. */}
      {items.map((viaje) =>
        viaje.tipo === "reserva" ? (
          <TarjetaReserva
            key={viaje.id}
            reserva={viaje}
            saldo={saldo.data?.saldo}
            destacada={viaje.id === reservaAPagar}
            onCancelar={() => setCancelando(viaje)}
          />
        ) : (
          <TarjetaCompra key={viaje.id} compra={viaje} onCancelar={() => setCancelando(viaje)} />
        ),
      )}

      {viajes.data && (
        <Pager
          pagina={viajes.data.pagina}
          total={viajes.data.total}
          porPagina={POR_PAGINA}
          onChange={(p) => escribir({ pagina: p === 1 ? "" : String(p) })}
        />
      )}

      {cancelando?.tipo === "reserva" && (
        <CancelarReservaDialogo reserva={cancelando} onClose={() => setCancelando(null)} />
      )}
      {cancelando?.tipo === "compra" && (
        <CancelarCompraDialogo compra={cancelando} onClose={() => setCancelando(null)} />
      )}
    </div>
  );
}
