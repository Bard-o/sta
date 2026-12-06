import { useId } from "react";
import { Link } from "react-router";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { FlightPass } from "@/components/ui/flight-pass";
import { Notice } from "@/components/ui/notice";
import { cop, fecha, fechaHora, hora, ZONA_COLOMBIA } from "@/lib/format";
import { datosDelPase } from "../buscar/pase";
import type { Viaje } from "./api";
import { esTrayectoCompleto } from "./cancelacion";
import { VerDetalle } from "./detalle-viaje";
import { insigniaDeTiquete, insigniaDeViaje, NOMBRE_CLASE } from "./estados";
import { textoRestante, useAhora } from "./tiempo";

type Tiquete = Viaje["viajeros"][number]["tiquetes"][number];

const CERRADAS: Viaje["estado"][] = ["cancelada", "reembolsada", "realizada"];

/** Una compra de S19 (HU-27, HU-34, HU-36): un pasabordo por vuelo, los viajeros con su silla, su
 *  clase y su estado, y lo que se puede hacer ahora. Las acciones (decidir, hacer el check-in,
 *  cambiar de silla, cancelar) salen de `compra.acciones`: el servidor las calcula, aquí no se
 *  recalculan. Fuera de la ventana, el check-in sale deshabilitado con la apertura o el cierre que
 *  da el servidor (HU-38). Ida y regreso se distinguen por `orden`, no por la posición: una
 *  reubicación agrega el vuelo nuevo al final con el `orden` del que reemplaza (HU-33). */
export function TarjetaCompra({ compra, onCancelar }: { compra: Viaje; onCancelar: () => void }) {
  const ahora = useAhora();
  const idCheckin = useId();
  const { acciones } = compra;
  const checkinFuera = acciones.checkin
    ? null
    : acciones.checkin_abre_en
      ? `El check-in abre el ${fecha(acciones.checkin_abre_en, ZONA_COLOMBIA)} a las ${hora(acciones.checkin_abre_en, ZONA_COLOMBIA)} (hora de Colombia).`
      : acciones.checkin_cierra_en
        ? `El check-in cerró el ${fecha(acciones.checkin_cierra_en, ZONA_COLOMBIA)} a las ${hora(acciones.checkin_cierra_en, ZONA_COLOMBIA)} (hora de Colombia).`
        : null;
  const completo = esTrayectoCompleto(compra.tramos);
  const reemplazados = new Set(compra.tramos.map((t) => t.reemplaza_tramo));
  // Los pasabordos van en orden de viaje: la ida y luego el regreso, y con una reubicación el vuelo
  // nuevo junto al que reemplaza. `i` sigue siendo la posición en `tramos`, que es lo que citan los
  // tiquetes (`t.tramo`) y `reemplaza_tramo`.
  const tramos = compra.tramos
    .map((tramo, i) => ({ ...tramo, i }))
    .sort((a, b) => a.orden - b.orden || a.i - b.i);
  // El servidor dice si la compra permite cambiar de silla (`acciones.cambiar_silla`) pero no de
  // cuál tiquete: el tiquete no trae si ya usó su cambio. Solo cuando hay un único tiquete que
  // pueda ser, el enlace está respaldado sin ambigüedad.
  const candidatosASilla = compra.viajeros.flatMap((v) =>
    v.tiquetes.filter(
      (t) =>
        t.estado === "comprado" &&
        !t.checkin &&
        compra.tramos[t.tramo].vuelo.estado === "programado",
    ),
  );
  const sillaACambiar =
    acciones.cambiar_silla && candidatosASilla.length === 1 ? candidatosASilla[0].id : null;
  const cerrada = CERRADAS.includes(compra.estado);
  const vigente = compra.estado === "activa" || compra.estado === "reubicada";
  const reembolso =
    compra.total_reembolsado > 0
      ? ` Reembolsamos ${cop(compra.total_reembolsado)} a tu monedero.`
      : "";
  const decidirHasta = acciones.decidir ? acciones.decidir_hasta : null;
  const insigniaCompra = insigniaDeViaje(compra.estado);

  const nota =
    (compra.estado === "cancelada" || compra.estado === "reembolsada") && compra.cancelada_en
      ? `${compra.estado === "cancelada" ? "Cancelada" : "Reembolsada"} el ${fechaHora(compra.cancelada_en, ZONA_COLOMBIA)}.${reembolso}`
      : compra.pagada_en
        ? `Pagada el ${fechaHora(compra.pagada_en, ZONA_COLOMBIA)}.${reembolso}`
        : reembolso.trim() || undefined;

  return (
    <div className="flex flex-col gap-3" role="group" aria-label={`Compra ${compra.codigo}`}>
      {tramos.map(({ vuelo, orden, reemplaza_tramo, i }, posicion) => {
        const primero = posicion === 0;
        const subtotal = compra.viajeros
          .flatMap((v) => v.tiquetes.filter((t) => t.tramo === i))
          .reduce((suma, t) => suma + t.precio, 0);
        const badges = [
          ...(primero
            ? [
                {
                  tone: insigniaCompra.tone,
                  icon: insigniaCompra.icon,
                  label: insigniaCompra.label,
                },
              ]
            : []),
          ...(primero && acciones.decidir
            ? [{ tone: "info" as const, icon: "alert" as const, label: "Pendiente de decisión" }]
            : []),
          ...(vuelo.estado === "cancelado"
            ? [{ tone: "danger" as const, icon: "x" as const, label: "Vuelo cancelado" }]
            : []),
        ];
        return (
          <FlightPass
            key={vuelo.id}
            {...datosDelPase(vuelo)}
            code={primero ? `COMPRA ${compra.codigo}` : vuelo.codigo}
            price={cop(primero ? compra.total : subtotal)}
            priceNote={
              primero && completo
                ? "Ida y regreso"
                : reemplaza_tramo !== null
                  ? "Vuelo nuevo"
                  : orden === 1
                    ? "Regreso"
                    : undefined
            }
            badges={badges}
            state={cerrada || reemplazados.has(i) ? "soldout" : "default"}
            note={primero && nota ? <span>{nota}</span> : undefined}
            action={primero ? <Acciones compra={compra} onCancelar={onCancelar} /> : undefined}
          />
        );
      })}

      <ul className="flex flex-col gap-2 px-1">
        {compra.viajeros.map((v) => (
          <li key={v.id} className="flex flex-wrap items-center gap-x-3 gap-y-1">
            <span className="body">
              {`${v.nombres} ${v.apellidos}: ${v.tiquetes
                .map((t) => `${t.silla}, ${NOMBRE_CLASE[t.clase]}, ${cop(t.precio)}`)
                .join(" · ")}`}
            </span>
            {v.tiquetes.map((t) => (
              <EstadoDelTiquete
                key={t.id}
                tiquete={t}
                puedeCambiarSilla={t.id === sillaACambiar}
                nombre={`${v.nombres} ${v.apellidos}`}
              />
            ))}
          </li>
        ))}
      </ul>

      {decidirHasta && (
        <Notice tone="info">
          Un vuelo de esta compra se canceló. Te quedan {textoRestante(decidirHasta, ahora)} para
          decidir entre reembolso o reubicación (hasta el {fecha(decidirHasta, ZONA_COLOMBIA)} a las{" "}
          {hora(decidirHasta, ZONA_COLOMBIA)}).
        </Notice>
      )}
      {checkinFuera && (
        <div className="flex flex-wrap items-center gap-2 px-1">
          <Button variant="secondary" size="sm" disabled aria-describedby={idCheckin}>
            Hacer check-in <span className="sr-only">de la compra {compra.codigo}</span>
          </Button>
          <span id={idCheckin} className="caption sta-muted">
            {checkinFuera}
          </span>
        </div>
      )}
      {vigente && !acciones.cancelar && !acciones.decidir && (
        <div className="flex flex-wrap items-center gap-2 px-1">
          <Button variant="ghost" size="sm" disabled>
            Cancelar tiquetes <span className="sr-only">de la compra {compra.codigo}</span>
          </Button>
          <span className="caption sta-muted">
            No hay tiquetes que puedas cancelar: se cancela hasta 1 hora antes de la salida (3 horas
            si es internacional) y no después del check-in.
          </span>
        </div>
      )}
      <div className="px-1">
        <VerDetalle viaje={compra} />
      </div>
    </div>
  );
}

/** Los botones del talón: uno solo `primary` por fila (Decidir; si no hay nada que decidir, el
 *  check-in) y Cancelar en `ghost`. */
function Acciones({ compra, onCancelar }: { compra: Viaje; onCancelar: () => void }) {
  const { acciones } = compra;
  if (!acciones.decidir && !acciones.checkin && !acciones.cancelar) return null;
  return (
    <div className="flex flex-col items-stretch gap-2">
      {acciones.decidir && (
        <Button variant="primary" size="sm" href={`/mis-viajes/compras/${compra.id}/decision`}>
          Decidir <span className="sr-only">sobre la compra {compra.codigo}</span>
        </Button>
      )}
      {acciones.checkin && (
        <Button
          variant={acciones.decidir ? "secondary" : "primary"}
          size="sm"
          href={`/mis-viajes/compras/${compra.id}/check-in`}
        >
          Hacer check-in <span className="sr-only">de la compra {compra.codigo}</span>
        </Button>
      )}
      {acciones.cancelar && (
        <Button variant="ghost" size="sm" onClick={onCancelar}>
          Cancelar tiquetes <span className="sr-only">de la compra {compra.codigo}</span>
        </Button>
      )}
    </div>
  );
}

/** Lo que le pasa a un tiquete de la lista: check-in hecho, su estado si no es «Comprado» y el
 *  enlace para cambiar de silla. Cada uno es un elemento aparte: no se mezcla con el texto de la
 *  silla y la clase. */
function EstadoDelTiquete({
  tiquete: t,
  puedeCambiarSilla,
  nombre,
}: {
  tiquete: Tiquete;
  puedeCambiarSilla: boolean;
  nombre: string;
}) {
  const insignia = insigniaDeTiquete(t.estado);
  return (
    <>
      {t.checkin && (
        <Badge tone="success" icon="check">
          Check-in hecho
          <span className="sr-only"> en la silla {t.silla}</span>
        </Badge>
      )}
      {t.estado !== "comprado" && (
        <Badge tone={insignia.tone} icon={insignia.icon}>
          {insignia.label}
          <span className="sr-only"> en la silla {t.silla}</span>
        </Badge>
      )}
      {puedeCambiarSilla && (
        <Link
          className="sta-link caption"
          to={`/check-in/sillas/${t.id}?volver=${encodeURIComponent("/mis-viajes?tipo=compra")}`}
        >
          Cambiar silla {t.silla} <span className="sr-only">de {nombre}</span>
        </Link>
      )}
    </>
  );
}
