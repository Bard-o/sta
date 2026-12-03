import { Glass } from "@/components/ui/glass";
import { Icon } from "@/components/ui/icon";
import { duracion, fecha, hora } from "@/lib/format";
import type { Pasabordo } from "./api";

/** El pasabordo que llegó al correo (RF-52): nombre, documento, vuelo, origen, destino, horas
 *  locales, duración, clase, silla, código de reserva y QR. Sin puerta de embarque. */
export function TarjetaPasabordo({ p }: { p: Pasabordo }) {
  const v = p.vuelo;
  const zo = v.origen.zona_horaria;
  const zd = v.destino.zona_horaria;
  return (
    <Glass as="article" aria-label={`Pasabordo de ${p.nombres} ${p.apellidos}`}>
      <div className="flex flex-col gap-4">
        <div className="flex items-baseline justify-between gap-3">
          <span className="title-md">AVIANCO</span>
          <span className="overline sta-muted">PASABORDO</span>
        </div>
        <div>
          <p className="caption sta-muted">Viajero</p>
          <p className="body">
            <strong>
              {p.nombres} {p.apellidos}
            </strong>
            , {p.tipo_documento} {p.numero_documento}
          </p>
        </div>
        <div className="flex items-center justify-between gap-3">
          <div className="flex flex-col">
            <span className="display-lg">{v.origen.codigo}</span>
            <span className="caption sta-muted">{v.origen.nombre}</span>
            <span className="title-md">{hora(v.salida, zo)}</span>
          </div>
          <div className="flex flex-col items-center gap-1 sta-muted">
            <Icon name="plane" />
            <span className="caption">{duracion(v.duracion_minutos)}</span>
          </div>
          <div className="flex flex-col items-end text-right">
            <span className="display-lg">{v.destino.codigo}</span>
            <span className="caption sta-muted">{v.destino.nombre}</span>
            <span className="title-md">{hora(v.llegada, zd)}</span>
          </div>
        </div>
        <div className="flex flex-wrap items-start justify-between gap-4">
          <dl className="grid grid-cols-2 gap-x-6 gap-y-2">
            <div>
              <dt className="caption sta-muted">Vuelo</dt>
              <dd className="sta-code">{v.codigo}</dd>
            </div>
            <div>
              <dt className="caption sta-muted">Silla</dt>
              <dd className="sta-code">{p.silla}</dd>
            </div>
            <div>
              <dt className="caption sta-muted">Clase</dt>
              <dd className="body">{p.clase === "primera" ? "Primera" : "Económica"}</dd>
            </div>
            <div>
              <dt className="caption sta-muted">Reserva</dt>
              <dd className="sta-code">{p.codigo_reserva}</dd>
            </div>
          </dl>
          <img
            src={p.qr_imagen}
            alt={`Código QR del pasabordo: ${p.qr}`}
            className="size-28 shrink-0 rounded-sm bg-surface p-1"
          />
        </div>
        <p className="caption sta-muted">
          Salida el {fecha(v.salida, zo)} (hora de {v.origen.nombre}), llegada el{" "}
          {fecha(v.llegada, zd)} (hora de {v.destino.nombre}). Sin puerta de embarque asignada.
          Enviado a {p.correo_enmascarado}.
        </p>
      </div>
    </Glass>
  );
}
