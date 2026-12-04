import { zodResolver } from "@hookform/resolvers/zod";
import { useState } from "react";
import { useForm } from "react-hook-form";
import { toast } from "sonner";
import { ApiError } from "@/api/client";
import { Button } from "@/components/ui/button";
import { CampoArea, CampoLista } from "@/components/ui/campos";
import {
  Dialog,
  DialogBody,
  DialogContent,
  DialogDescription,
  DialogFooter,
  DialogHeader,
  DialogTitle,
} from "@/components/ui/dialog";
import { Form } from "@/components/ui/form";
import { Notice } from "@/components/ui/notice";
import { fechaHora } from "@/lib/format";
import {
  useCancelarFuerzaMayor,
  useFuerzaMayorVistaPrevia,
  type FuerzaMayorSalida,
  type VueloAdmin,
} from "./api";
import {
  aEntradaApi,
  CAMPOS_API,
  esquema,
  MOTIVOS,
  VACIO,
  type Datos,
  type Entrada,
} from "./fuerza-mayor";

const MENSAJE_RED = "No pudimos comunicarnos con el servidor. Intenta de nuevo.";

/** Texto del aviso de éxito con los conteos que devuelve el servidor. */
function mensajeExito(codigo: string, salida: FuerzaMayorSalida): string {
  const tiquetes = salida.tiquetes_afectados;
  const reservas = salida.reservas_anuladas;
  const pendientes = `${tiquetes} ${
    tiquetes === 1 ? "tiquete queda pendiente" : "tiquetes quedan pendientes"
  } de decisión`;
  const anuladas =
    reservas === 0
      ? ""
      : ` y anulamos ${reservas} ${reservas === 1 ? "reserva" : "reservas"}`;
  return `Cancelamos el vuelo ${codigo} por fuerza mayor. ${pendientes}${anuladas}.`;
}

/** S10 · Cancelación por fuerza mayor (HU-32): vista previa y confirmación del diálogo. */
export function FuerzaMayorDialogo({
  vuelo,
  onClose,
}: {
  vuelo: VueloAdmin | null;
  onClose: () => void;
}) {
  return (
    <Dialog open={vuelo !== null} onOpenChange={(abierto) => !abierto && onClose()}>
      <DialogContent>
        {vuelo && <Contenido key={vuelo.id} vuelo={vuelo} onClose={onClose} />}
      </DialogContent>
    </Dialog>
  );
}

function Contenido({ vuelo, onClose }: { vuelo: VueloAdmin; onClose: () => void }) {
  const vista = useFuerzaMayorVistaPrevia(vuelo.id);
  const cancelar = useCancelarFuerzaMayor(vuelo.id);
  const [errorGeneral, setErrorGeneral] = useState<string | null>(null);
  const form = useForm<Entrada, unknown, Datos>({
    resolver: zodResolver(esquema),
    mode: "onTouched",
    defaultValues: VACIO,
  });

  const enviar = form.handleSubmit(async (datos) => {
    setErrorGeneral(null);
    form.clearErrors();
    try {
      const salida = await cancelar.mutateAsync(aEntradaApi(datos));
      toast.success(mensajeExito(vuelo.codigo, salida));
      onClose();
    } catch (error) {
      if (!(error instanceof ApiError)) {
        setErrorGeneral(MENSAJE_RED);
        return;
      }
      let mostrado = false;
      // IU-07: el error del servidor se muestra junto al campo que lo causó.
      for (const [campo, mensaje] of Object.entries(error.campos)) {
        const destino = CAMPOS_API[campo];
        if (destino) {
          form.setError(destino, { message: mensaje });
          mostrado = true;
        }
      }
      if (!mostrado) setErrorGeneral(error.message);
    }
  });

  return (
    <>
      <DialogHeader>
        <DialogTitle>Cancelar por fuerza mayor el vuelo {vuelo.codigo}</DialogTitle>
        <DialogDescription>
          {vuelo.origen.nombre} → {vuelo.destino.nombre},{" "}
          {fechaHora(vuelo.salida, vuelo.origen.zona_horaria)}.
        </DialogDescription>
      </DialogHeader>

      {vista.isPending && (
        <DialogBody>
          <p role="status" className="body sta-muted">
            Cargando la vista previa…
          </p>
        </DialogBody>
      )}

      {vista.isError && (
        <DialogBody>
          <Notice tone="danger">{vista.error.message}</Notice>
        </DialogBody>
      )}

      {!vista.data && (
        <DialogFooter>
          <Button variant="secondary" onClick={onClose}>
            Volver
          </Button>
        </DialogFooter>
      )}

      {vista.data && (
        <Form {...form}>
          <form onSubmit={enviar} noValidate>
            <DialogBody className="flex flex-col gap-4">
              <CampoLista<Entrada>
                name="motivo"
                label="Motivo"
                opciones={MOTIVOS}
                placeholder="Elige el motivo"
              />
              <CampoArea<Entrada>
                name="detalle"
                label="Detalle para los pasajeros"
                ayuda="Opcional, hasta 500 caracteres. Lo verán los pasajeros."
                maxLength={500}
              />

              <div className="grid gap-3 sm:grid-cols-2">
                <div className="sta-stat">
                  <span className="sta-stat__value">{vista.data.tiquetes_afectados}</span>
                  <span className="sta-stat__foot">
                    {vista.data.tiquetes_afectados === 1
                      ? "tiquete pasa a «pendiente de decisión»"
                      : "tiquetes pasan a «pendiente de decisión»"}
                  </span>
                </div>
                <div className="sta-stat">
                  <span className="sta-stat__value">{vista.data.reservas_anuladas}</span>
                  <span className="sta-stat__foot">
                    {vista.data.reservas_anuladas === 1
                      ? "reserva sin pagar se anula"
                      : "reservas sin pagar se anulan"}
                  </span>
                </div>
              </div>

              <Notice tone="info">
                Cada cliente tendrá {vista.data.plazo_horas}{" "}
                {vista.data.plazo_horas === 1 ? "hora" : "horas"} para elegir entre reembolso al
                monedero y reubicación sin costo. Si no elige, se reembolsa automáticamente.
              </Notice>

              {errorGeneral && <Notice tone="danger">{errorGeneral}</Notice>}
            </DialogBody>

            <DialogFooter>
              <Button type="submit" variant="danger" disabled={cancelar.isPending}>
                {cancelar.isPending ? "Cancelando…" : "Confirmar cancelación"}
              </Button>
              <Button variant="secondary" onClick={onClose} disabled={cancelar.isPending}>
                Volver
              </Button>
            </DialogFooter>
          </form>
        </Form>
      )}
    </>
  );
}
