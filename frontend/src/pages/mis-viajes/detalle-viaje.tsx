import { useId, useState } from "react";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Glass } from "@/components/ui/glass";
import { Notice } from "@/components/ui/notice";
import {
  Table,
  TableBody,
  TableCaption,
  TableCell,
  TableHead,
  TableHeader,
  TableRow,
} from "@/components/ui/table";
import { cop, fechaHora, ZONA_COLOMBIA } from "@/lib/format";
import { useDetalleViaje, type Viaje } from "./api";
import { esTrayectoCompleto } from "./cancelacion";
import { insigniaDeTiquete } from "./estados";

/** El botón «Ver detalle» de una reserva o compra y, abierto, su detalle. El servidor solo se
 *  consulta al abrir. */
export function VerDetalle({ viaje }: { viaje: Viaje }) {
  const [abierto, setAbierto] = useState(false);
  const idDetalle = useId();
  return (
    <div className="flex flex-col items-start gap-3">
      <Button
        variant="ghost"
        size="sm"
        aria-expanded={abierto}
        aria-controls={idDetalle}
        onClick={() => setAbierto((v) => !v)}
      >
        {abierto ? "Ocultar detalle" : "Ver detalle"}{" "}
        <span className="sr-only">
          de la {viaje.tipo} {viaje.codigo}
        </span>
      </Button>
      <div id={idDetalle} className="w-full">
        {abierto && <DetalleViaje viaje={viaje} />}
      </div>
    </div>
  );
}

/** Detalle de HU-36: cada tiquete con su vuelo, viajero, clase, silla, valor pagado y estado, el
 *  código de reserva y los totales. Las horas de los vuelos van en la hora local de su origen. */
function DetalleViaje({ viaje }: { viaje: Viaje }) {
  const detalle = useDetalleViaje(viaje);
  const v = detalle.data ?? viaje;
  const completo = esTrayectoCompleto(v.tramos);
  const esCompra = v.tipo === "compra";
  const tiquetes = v.viajeros.flatMap((viajero) =>
    viajero.tiquetes.map((t) => ({ viajero, t, tramo: v.tramos[t.tramo] })),
  );

  return (
    <Glass as="div" variant="inset" title={`Detalle de la ${v.tipo} ${v.codigo}`}>
      <div className="flex flex-col gap-3">
        <p className="body">
          Código de reserva: <span className="code">{v.codigo}</span>
        </p>
        {detalle.isError && <Notice tone="danger">{detalle.error.message}</Notice>}
        <Table>
          <TableCaption>
            Tiquetes de la {v.tipo} {v.codigo}
          </TableCaption>
          <TableHeader>
            <TableRow>
              <TableHead>Viajero</TableHead>
              <TableHead>Vuelo</TableHead>
              <TableHead>Clase</TableHead>
              <TableHead>Silla</TableHead>
              <TableHead align="right">{esCompra ? "Valor pagado" : "Precio congelado"}</TableHead>
              <TableHead>Estado</TableHead>
            </TableRow>
          </TableHeader>
          <TableBody>
            {tiquetes.map(({ viajero, t, tramo }) => {
              const vuelo = tramo.vuelo;
              const insignia = insigniaDeTiquete(t.estado);
              return (
                <TableRow key={t.id}>
                  <TableCell>
                    {viajero.nombres} {viajero.apellidos}
                  </TableCell>
                  <TableCell>
                    {completo && `${tramo.orden === 0 ? "Ida" : "Regreso"} · `}
                    {vuelo.codigo} · {vuelo.origen.codigo} → {vuelo.destino.codigo} ·{" "}
                    {fechaHora(vuelo.salida, vuelo.origen.zona_horaria)}
                    {tramo.reemplaza_tramo !== null && " (vuelo nuevo)"}
                  </TableCell>
                  <TableCell>{t.clase === "primera" ? "Primera" : "Económica"}</TableCell>
                  <TableCell>{t.silla}</TableCell>
                  <TableCell align="right">{cop(t.precio)}</TableCell>
                  <TableCell>
                    <div className="flex flex-wrap items-center gap-2">
                      <Badge tone={insignia.tone} icon={insignia.icon}>
                        {insignia.label}
                      </Badge>
                      {t.checkin && (
                        <Badge tone="success" icon="check">
                          Check-in hecho
                        </Badge>
                      )}
                      {t.valor_reembolsado ? (
                        <span className="caption sta-muted">
                          {cop(t.valor_reembolsado)} al monedero
                        </span>
                      ) : null}
                    </div>
                  </TableCell>
                </TableRow>
              );
            })}
          </TableBody>
        </Table>
        <div className="flex flex-col gap-1">
          <p className="body-strong">
            {esCompra ? "Total pagado" : "Total de la reserva"} {cop(v.total)}
          </p>
          {v.total_reembolsado > 0 && (
            <p className="body">Reembolsado {cop(v.total_reembolsado)}</p>
          )}
          {v.total_pendiente > 0 && <p className="body">Por pagar {cop(v.total_pendiente)}</p>}
          {v.cancelada_en && (
            <p className="body">Cancelada el {fechaHora(v.cancelada_en, ZONA_COLOMBIA)}</p>
          )}
        </div>
      </div>
    </Glass>
  );
}
