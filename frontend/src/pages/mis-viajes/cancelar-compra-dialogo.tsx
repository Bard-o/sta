import { useState } from "react";
import { Link } from "react-router";
import { toast } from "sonner";
import { ApiError } from "@/api/client";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Checkbox } from "@/components/ui/checkbox";
import {
  Dialog,
  DialogBody,
  DialogContent,
  DialogDescription,
  DialogFooter,
  DialogHeader,
  DialogTitle,
} from "@/components/ui/dialog";
import { Notice } from "@/components/ui/notice";
import { cop, fecha, fechaHora, hora } from "@/lib/format";
import {
  useCancelarCompra,
  useVistaCancelacion,
  type TiqueteCancelable,
  type Viaje,
  type VistaCancelacion,
} from "./api";
import {
  calcularSeleccion,
  esTrayectoCompleto,
  tramosDeLaVista,
  tramosVigentes,
  type GrupoDeTramo,
  type Seleccion,
} from "./cancelacion";

/** El servidor da `mensaje` para todo; en un menor sin adulto, además, `campos.tiquete_ids` dice
 *  cómo corregirlo. */
function mensajeDeCancelacion(error: Error) {
  if (
    error instanceof ApiError &&
    (error.codigo === "menor_sin_adulto" || error.codigo === "datos_invalidos")
  ) {
    return [error.message, error.campos.tiquete_ids].filter(Boolean).join(" ");
  }
  return error.message;
}

const hasta = (iso: string, zona: string) => `${fecha(iso, zona)} a las ${hora(iso, zona)}`;

/** S20 · Cancelar tiquetes de una compra (HU-34): hasta cuándo se puede, qué se cancela con cada
 *  elección y cuánto se reembolsa al monedero. Todo sale de la vista previa del servidor; el
 *  cliente solo elige tiquetes. Cancelar una ida cancela también su regreso (SUP-14) y un menor
 *  no puede quedar sin un adulto en un vuelo. */
export function CancelarCompraDialogo({ compra, onClose }: { compra: Viaje; onClose: () => void }) {
  const vista = useVistaCancelacion(compra.id);
  const cancelar = useCancelarCompra(compra.id);
  const [elegidos, setElegidos] = useState<Set<number>>(new Set());
  const datos = vista.data;
  const sel = datos ? calcularSeleccion(datos, elegidos) : null;
  const grupos = datos ? tramosDeLaVista(datos) : [];
  const completo = esTrayectoCompleto(grupos);

  function cerrar() {
    cancelar.reset();
    onClose();
  }

  function alternar(id: number) {
    // El error del servidor era de la selección anterior.
    cancelar.reset();
    setElegidos((previos) => {
      const siguiente = new Set(previos);
      if (siguiente.has(id)) siguiente.delete(id);
      else siguiente.add(id);
      return siguiente;
    });
  }

  function confirmar() {
    if (!sel) return;
    cancelar.mutate(sel.enviar, {
      onSuccess: ({ tiquetes_cancelados, reembolsado }) => {
        const k = tiquetes_cancelados.length;
        toast.success(
          `Cancelamos ${k} ${k === 1 ? "tiquete" : "tiquetes"} de la compra ${compra.codigo} y reembolsamos ${cop(reembolsado)} a tu monedero.`,
        );
        cerrar();
      },
    });
  }

  // Como en el wireframe, el botón cuenta los tiquetes que el cliente eligió; el reembolso sí suma
  // los regresos que se cancelan con ellos.
  const n = sel?.enviar.length ?? 0;
  const sinCancelable = datos !== undefined && datos.cancelar_hasta === null;

  return (
    <Dialog open onOpenChange={(abierto) => !abierto && cerrar()}>
      <DialogContent className="max-h-full overflow-y-auto">
        <DialogHeader>
          <DialogTitle>¿Cancelar tiquetes de la compra {compra.codigo}?</DialogTitle>
          {datos && <DialogDescription>{descripcion(datos.tramos)}</DialogDescription>}
        </DialogHeader>
        <DialogBody className="flex flex-col gap-3">
          {vista.isPending && (
            <p role="status" className="body sta-muted">
              Cargando los tiquetes…
            </p>
          )}
          {vista.isError && <Notice tone="danger">{vista.error.message}</Notice>}

          {datos &&
            sel &&
            (sinCancelable ? (
              <Notice tone="danger">Ningún tiquete de esta compra se puede cancelar ahora.</Notice>
            ) : (
              <Notice tone="info">{plazo(datos)}</Notice>
            ))}

          {datos &&
            sel &&
            grupos.map((g) => (
              <fieldset key={g.indice} className="flex min-w-0 flex-col gap-2">
                <legend className="label mb-1">{titulo(g, completo)}</legend>
                {g.tiquetes.map((t) => (
                  <FilaDeTiquete
                    key={t.tiquete_id}
                    tiquete={t}
                    grupo={g}
                    sel={sel}
                    compraId={compra.id}
                    deshabilitada={cancelar.isPending}
                    onAlternar={() => alternar(t.tiquete_id)}
                  />
                ))}
              </fieldset>
            ))}

          {sel?.cancelaIda && (
            <Notice tone="danger">
              Estás cancelando la ida: también se cancela el regreso de esos viajeros.
            </Notice>
          )}
          {sel?.menoresSolos && <Notice tone="danger">{sel.menoresSolos}</Notice>}
          {cancelar.error && <Notice tone="danger">{mensajeDeCancelacion(cancelar.error)}</Notice>}

          {sel && (
            <div className="flex items-baseline justify-between gap-3 border-t border-line pt-3">
              <span className="body">Reembolso a tu monedero</span>
              <span className="price">{cop(sel.total)}</span>
            </div>
          )}
        </DialogBody>
        <DialogFooter>
          {!sinCancelable && (
            <Button
              variant="danger"
              disabled={!sel || n === 0 || sel.menoresSolos !== null || cancelar.isPending}
              onClick={confirmar}
            >
              {cancelar.isPending
                ? "Cancelando…"
                : n === 0
                  ? "Cancelar tiquetes"
                  : `Cancelar ${n} ${n === 1 ? "tiquete" : "tiquetes"}`}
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

/** «Trayecto completo: Bogotá → Madrid (23/04/2027 22:00) y Madrid → Cartagena (…).» o
 *  «Pereira → Bogotá (15/04/2027 06:00).», solo con los vuelos que siguen vigentes. */
function descripcion(tramos: VistaCancelacion["tramos"]) {
  const vigentes = tramosVigentes(tramos).map(
    ({ vuelo: v }) =>
      `${v.origen.nombre} → ${v.destino.nombre} (${fechaHora(v.salida, v.origen.zona_horaria)})`,
  );
  return vigentes.length > 1
    ? `Trayecto completo: ${vigentes.join(" y ")}.`
    : `${vigentes.join("")}.`;
}

/** «Puedes cancelar hasta el 23/04/2027 a las 19:00 (hora de Bogotá).»: en la hora local del
 *  origen del vuelo, que es la que cuenta el plazo. */
function plazo(datos: VistaCancelacion) {
  const limite = datos.cancelar_hasta!;
  const t = datos.tiquetes.find((x) => x.cancelable && x.cancelar_hasta === limite);
  const origen = datos.tramos[t?.tramo ?? 0].vuelo.origen;
  return (
    <>
      Puedes cancelar hasta el <strong>{hasta(limite, origen.zona_horaria)}</strong> (hora de{" "}
      {origen.nombre}).
    </>
  );
}

function titulo(g: GrupoDeTramo, completo: boolean) {
  const ruta = `${g.vuelo.codigo} ${g.vuelo.origen.nombre} → ${g.vuelo.destino.nombre}`;
  return completo ? `${g.orden === 0 ? "Ida" : "Regreso"} · ${ruta}` : ruta;
}

function FilaDeTiquete({
  tiquete: t,
  grupo,
  sel,
  compraId,
  deshabilitada,
  onAlternar,
}: {
  tiquete: TiqueteCancelable;
  grupo: GrupoDeTramo;
  sel: Seleccion;
  compraId: number;
  deshabilitada: boolean;
  onAlternar: () => void;
}) {
  const arrastrado = sel.arrastrados.has(t.tiquete_id);
  const bloqueo = sel.bloqueadosPorRegreso.get(t.tiquete_id);
  const acompanantes = sel.acompanantes.get(t.tiquete_id);
  const zona = grupo.vuelo.origen.zona_horaria;
  return (
    <label className="flex items-start gap-2">
      <Checkbox
        checked={sel.aCancelar.has(t.tiquete_id)}
        disabled={!t.cancelable || bloqueo !== undefined || arrastrado || deshabilitada}
        onChange={onAlternar}
      />
      <span className="flex flex-col">
        <span className="body">
          {t.nombres} {t.apellidos} · {t.silla} · {cop(t.valor)}{" "}
          {t.menor && <Badge tone="neutral">Menor</Badge>}
        </span>
        {t.motivo_no_cancelable === "checkin" ? (
          <span className="caption sta-muted">
            Ya hizo el check-in: su tiquete no se puede cancelar.
          </span>
        ) : t.motivo_no_cancelable === "fuera_de_plazo" ? (
          <span className="caption sta-muted">
            La cancelación cerró el {hasta(t.cancelar_hasta, zona)}.
          </span>
        ) : t.motivo_no_cancelable === "pendiente_decision" ? (
          <span className="caption sta-muted">
            Su vuelo se canceló: elige entre reembolso o reubicación.{" "}
            <Link className="sta-link" to={`/mis-viajes/compras/${compraId}/decision`}>
              Decidir
            </Link>
          </span>
        ) : bloqueo ? (
          <span className="caption sta-muted">{bloqueo}</span>
        ) : arrastrado ? (
          <span className="caption sta-muted">Se cancela con la ida.</span>
        ) : acompanantes && acompanantes.length > 0 ? (
          <span className="caption sta-muted">Sigue viajando con {acompanantes.join(", ")}.</span>
        ) : null}
      </span>
    </label>
  );
}
