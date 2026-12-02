import { toast } from "sonner";
import { ApiError } from "@/api/client";
import { Button } from "@/components/ui/button";
import {
  Dialog,
  DialogBody,
  DialogContent,
  DialogDescription,
  DialogFooter,
  DialogHeader,
  DialogNotice,
  DialogTitle,
} from "@/components/ui/dialog";
import { Notice } from "@/components/ui/notice";
import { fechaHora } from "@/lib/format";
import { useCancelarReserva, type Viaje } from "./api";

/** Confirmación de HU-35: cancelar una reserva vigente libera sus sillas, sin cobro ni reembolso
 *  porque no se pagó. Una reserva pagada en parte conserva a los viajeros que ya se pagaron. */
export function CancelarReservaDialogo({
  reserva,
  onClose,
}: {
  reserva: Viaje;
  onClose: () => void;
}) {
  const cancelar = useCancelarReserva();
  const ida = reserva.tramos.find((t) => t.orden === 0) ?? reserva.tramos[0];
  const pendientes = reserva.viajeros.filter((v) =>
    v.tiquetes.some((t) => t.estado === "reservado"),
  ).length;
  const error = cancelar.error;
  // Ya no hay nada que confirmar: la reserva venció, se canceló o se pagó mientras tanto.
  const noVigente = error instanceof ApiError && error.codigo === "reserva_no_vigente";

  function cerrar() {
    cancelar.reset();
    onClose();
  }

  function confirmar() {
    cancelar.mutate(reserva.id, {
      onSuccess: () => {
        toast.success(`Cancelamos la reserva ${reserva.codigo}. Sus sillas quedaron libres.`);
        cerrar();
      },
    });
  }

  return (
    <Dialog open onOpenChange={(abierto) => !abierto && cerrar()}>
      <DialogContent>
        <DialogHeader>
          <DialogTitle>¿Cancelar la reserva {reserva.codigo}?</DialogTitle>
          {ida && (
            <DialogDescription>
              {ida.vuelo.origen.nombre} → {ida.vuelo.destino.nombre},{" "}
              {fechaHora(ida.vuelo.salida, ida.vuelo.origen.zona_horaria)}.
            </DialogDescription>
          )}
        </DialogHeader>
        <DialogBody>
          <DialogNotice>
            Se liberan las sillas de {pendientes} {pendientes === 1 ? "viajero" : "viajeros"} y la
            reserva queda cancelada. No hay cobro ni reembolso porque no la pagaste.
          </DialogNotice>
          {reserva.compra_id !== null && (
            <p className="caption sta-muted">Los viajeros que ya pagaste siguen en su compra.</p>
          )}
          {error && <Notice tone="danger">{error.message}</Notice>}
        </DialogBody>
        <DialogFooter>
          {!noVigente && (
            <Button variant="danger" disabled={cancelar.isPending} onClick={confirmar}>
              {cancelar.isPending ? "Cancelando…" : "Cancelar reserva"}
            </Button>
          )}
          <Button variant="secondary" onClick={cerrar}>
            Volver
          </Button>
        </DialogFooter>
      </DialogContent>
    </Dialog>
  );
}
