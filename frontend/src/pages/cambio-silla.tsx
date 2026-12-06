import { useEffect, useState } from "react";
import { useNavigate, useParams, useSearchParams } from "react-router";
import { toast } from "sonner";
import { ApiError } from "@/api/client";
import { borrarAccesoCheckin, type AvisoCheckin } from "@/auth/acceso-checkin";
import { esRutaInterna } from "@/auth/roles";
import { useSesion } from "@/auth/sesion";
import { Button } from "@/components/ui/button";
import {
  Dialog,
  DialogBody,
  DialogContent,
  DialogDescription,
  DialogFooter,
  DialogHeader,
  DialogTitle,
} from "@/components/ui/dialog";
import { Glass } from "@/components/ui/glass";
import { Notice } from "@/components/ui/notice";
import { SeatMap } from "@/components/ui/seat-map";
import { fecha, fechaHora, hora } from "@/lib/format";
import { numeroDeSilla } from "@/lib/sillas";
import { useCambiarSilla, useMapaSillas, type MapaSillas } from "./cambio-silla/api";

const NOMBRE_CLASE = { economica: "económica", primera: "primera" } as const;
const OTRA_CLASE = { economica: "Primera clase", primera: "La clase económica" } as const;

/** Errores que dejan al viajero en el mapa para elegir otra silla o solo confirmar. */
const SE_QUEDA = new Set([
  "silla_ocupada",
  "silla_de_otra_clase",
  "cambio_de_silla_usado",
  "tiquete_con_checkin",
  "checkin_cerrado",
  "datos_invalidos",
]);

/** S26 · Cambiar o confirmar la silla (HU-39, RF-53, RF-54): el mapa de la cabina con la silla
 *  actual y la elegida, cuántos cambios quedan, «Cambiar a 9A» y «Confirmar 12C». Se llega desde
 *  el check-in rápido (S24, con el acceso de la consulta si el tiquete salió en ella) o desde la
 *  cuenta (S25, con la sesión), y vuelve a `?volver`. */
export function CambioSillaPage() {
  const tiqueteId = Number(useParams().tiqueteId);
  const [params] = useSearchParams();
  const volverCrudo = params.get("volver");
  const volver = esRutaInterna(volverCrudo) ? volverCrudo : "/check-in";
  const navigate = useNavigate();
  const mapa = useMapaSillas(tiqueteId);
  const cambiar = useCambiarSilla(tiqueteId);
  const [elegida, setElegida] = useState<string | null>(null);
  const [confirmandoCambio, setConfirmandoCambio] = useState(false);

  // Sin acceso válido ni sesión no hay nada que mostrar: de vuelta a S24, sin cerrar la sesión de
  // un cliente (el 403 `acceso_vencido` no es un 401). Si hay sesión, un acceso vencido (el de su
  // propia consulta, de hace más de 30 min) se olvida y se reintenta con la sesión (HU-39, #220).
  const sesion = useSesion();
  const { refetch: releerMapa } = mapa;
  const { reset: reiniciarCambio } = cambiar;
  const errorDeAcceso = [mapa.error, cambiar.error].find(
    (e) => e instanceof ApiError && (e.codigo === "acceso_vencido" || e.status === 401),
  );
  useEffect(() => {
    if (!(errorDeAcceso instanceof ApiError)) return;
    if (errorDeAcceso.codigo === "acceso_vencido" && sesion.isPending) return;
    borrarAccesoCheckin();
    if (errorDeAcceso.codigo === "acceso_vencido" && sesion.data) {
      reiniciarCambio();
      void releerMapa();
      return;
    }
    const aviso: AvisoCheckin = {
      avisoCheckin:
        errorDeAcceso.status === 401
          ? "Busca tu tiquete con tu código de reserva o tu documento para elegir la silla."
          : errorDeAcceso.message,
    };
    navigate("/check-in", { replace: true, state: aviso });
  }, [errorDeAcceso, sesion.isPending, sesion.data, reiniciarCambio, releerMapa, navigate]);

  if (!Number.isInteger(tiqueteId) || tiqueteId <= 0) {
    return <Notice tone="danger">El tiquete no existe.</Notice>;
  }
  if (mapa.isPending || errorDeAcceso) {
    return (
      <p role="status" className="body sta-muted">
        Cargando el mapa de sillas…
      </p>
    );
  }
  if (mapa.isError) {
    return (
      <div className="flex flex-col items-start gap-4">
        <Notice tone="danger">{mapa.error.message}</Notice>
        <Button href={volver}>Volver</Button>
      </div>
    );
  }

  const datos = mapa.data;
  const actual = datos.silla_actual.silla;
  const bloqueo = motivoDeBloqueo(datos);
  const puedeCambiar = bloqueo === null && datos.cambio_disponible;
  const nueva = puedeCambiar && elegida !== actual ? elegida : null;

  function enviar(silla: string, alTerminar: (cambiada: boolean) => void) {
    const numero = numeroDeSilla(datos.vuelo.tipo, silla);
    if (numero === null) return;
    cambiar.mutate(numero, {
      onSuccess: (r) => alTerminar(r.cambiada),
      onError: (error) => {
        setConfirmandoCambio(false);
        // La silla ya no está libre: el mapa se vuelve a leer y hay que elegir otra.
        if (error instanceof ApiError && error.codigo === "silla_ocupada") setElegida(null);
      },
    });
  }

  function confirmarActual() {
    enviar(actual, () => {
      toast.success(`Confirmamos tu silla ${actual}.`);
      navigate(volver);
    });
  }

  function cambiarSilla() {
    if (!nueva) return;
    enviar(nueva, () => {
      setConfirmandoCambio(false);
      toast.success(`Tu silla ahora es la ${nueva}.`);
      navigate(volver);
    });
  }

  const v = datos.vuelo;
  const zona = v.origen.zona_horaria;
  const errorCambio =
    cambiar.error instanceof ApiError && SE_QUEDA.has(cambiar.error.codigo)
      ? [cambiar.error.message, cambiar.error.campos.numero_silla].filter(Boolean).join(" ")
      : cambiar.error?.message;

  return (
    <div className="grid gap-6 lg:grid-cols-2">
      <div className="flex min-w-0 flex-col gap-4">
        <div>
          <h1 className="sta-h1">Elige tu silla</h1>
          <p className="sta-sub">
            {datos.nombres} {datos.apellidos}, {NOMBRE_CLASE[datos.clase]}. {v.codigo}{" "}
            {v.origen.nombre} → {v.destino.nombre}, {fechaHora(v.salida, zona)}.
          </p>
        </div>

        <Glass>
          <dl className="flex flex-wrap gap-6">
            <div className="flex flex-col gap-1">
              <dt className="caption sta-muted">Tu silla</dt>
              <dd className="sta-code">{actual}</dd>
            </div>
            <div className="flex flex-col gap-1">
              <dt className="caption sta-muted">Elegida</dt>
              <dd className="sta-code">{nueva ?? "—"}</dd>
            </div>
          </dl>
          <p className="body mt-3">
            {bloqueo ??
              (datos.cambio_disponible ? (
                <>
                  Te queda <strong>1 cambio</strong>. Confirmar tu silla actual no lo gasta.
                </>
              ) : (
                "Ya usaste el cambio de silla de este vuelo. Puedes confirmar la silla que tienes."
              ))}
          </p>
        </Glass>

        <Glass>
          <SeatMap.Legend />
          <p className="caption sta-muted mt-3">
            {OTRA_CLASE[datos.clase]} aparece atenuada: tu tiquete es de {NOMBRE_CLASE[datos.clase]}
            .
          </p>
        </Glass>

        {errorCambio && <Notice tone="danger">{errorCambio}</Notice>}

        {bloqueo === null && (
          <div className="flex flex-wrap gap-3">
            {nueva && (
              <Button
                variant="primary"
                disabled={cambiar.isPending}
                onClick={() => setConfirmandoCambio(true)}
              >
                Cambiar a {nueva}
              </Button>
            )}
            <Button disabled={cambiar.isPending} onClick={confirmarActual}>
              {cambiar.isPending && !confirmandoCambio ? "Confirmando…" : `Confirmar ${actual}`}
            </Button>
          </div>
        )}
        <div>
          <Button variant="ghost" href={volver}>
            Volver sin cambios
          </Button>
        </div>
      </div>

      <div className="flex min-w-0 justify-center">
        <SeatMap
          tipo={v.tipo}
          current={actual}
          selected={nueva}
          onSelect={puedeCambiar ? setElegida : () => {}}
          taken={datos.ocupadas.map((s) => s.silla)}
          ticketClass={datos.clase}
          maxHeight={560}
        />
      </div>

      {confirmandoCambio && nueva && (
        <Dialog
          open
          onOpenChange={(abierto) => !abierto && !cambiar.isPending && setConfirmandoCambio(false)}
        >
          <DialogContent>
            <DialogHeader>
              <DialogTitle>
                ¿Cambiar tu silla de {actual} a {nueva}?
              </DialogTitle>
              <DialogDescription>
                {v.codigo} {v.origen.nombre} → {v.destino.nombre}, {fecha(v.salida, zona)} a las{" "}
                {hora(v.salida, zona)}.
              </DialogDescription>
            </DialogHeader>
            <DialogBody>
              <Notice tone="info">
                Tienes un solo cambio de silla por vuelo: después no podrás volver a cambiarla.
              </Notice>
            </DialogBody>
            <DialogFooter>
              <Button variant="primary" disabled={cambiar.isPending} onClick={cambiarSilla}>
                {cambiar.isPending ? "Cambiando…" : `Cambiar a ${nueva}`}
              </Button>
              <Button disabled={cambiar.isPending} onClick={() => setConfirmandoCambio(false)}>
                Volver
              </Button>
            </DialogFooter>
          </DialogContent>
        </Dialog>
      )}
    </div>
  );
}

/** Por qué ya no se puede ni confirmar ni cambiar: el check-in hecho o la ventana cerrada. */
function motivoDeBloqueo(m: MapaSillas): string | null {
  if (m.checkin) return "Este viajero ya hizo el check-in: su silla ya no se cambia.";
  if (m.ventana.estado === "cerrada") {
    const zona = m.vuelo.origen.zona_horaria;
    return `El check-in de ${m.vuelo.codigo} cerró el ${fecha(m.ventana.cierra_en, zona)} a las ${hora(m.ventana.cierra_en, zona)}: la silla ya no se cambia.`;
  }
  return null;
}
