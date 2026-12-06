import { useSesion } from "@/auth/sesion";
import { Button } from "@/components/ui/button";
import { FlightPass } from "@/components/ui/flight-pass";
import { Glass } from "@/components/ui/glass";
import { Notice } from "@/components/ui/notice";
import { cop, fecha, hora } from "@/lib/format";
import { useAbrirChat } from "@/layouts/chat-abrir";
import { useRecomendaciones, type Recomendacion } from "./inicio-cliente/api";

const NOMBRE_CLASE = { economica: "Económica", primera: "Primera clase" } as const;

/** S29 · Inicio del cliente con recomendaciones (HU-44, RF-62, RF-64, SUP-33): hasta 4 vuelos
 *  elegidos con lo que busca, reserva y compra, cada uno con su motivo. Sin historial (o sin
 *  vuelos que cumplan), la invitación a buscar o a preguntarle al asistente. */
export function InicioClientePage() {
  const { data: usuario } = useSesion();
  const recomendaciones = useRecomendaciones();
  if (!usuario) return null;
  // «Hola, Laura»: el primer nombre; sin nombres (registro sin completar), el usuario.
  const nombre = usuario.nombres?.trim().split(/\s+/)[0] || usuario.nombre_usuario;

  return (
    <div className="flex flex-col gap-6">
      <div>
        <h1 className="sta-h1">Hola, {nombre}</h1>
        <p className="sta-sub">Vuelos elegidos a partir de lo que buscas, reservas y compras.</p>
      </div>

      {recomendaciones.isPending ? (
        <p role="status" className="body sta-muted">
          Buscando vuelos para ti…
        </p>
      ) : recomendaciones.isError ? (
        <Notice tone="danger">{recomendaciones.error.message}</Notice>
      ) : recomendaciones.data.estado === "con_recomendaciones" ? (
        <ul className="grid list-none gap-4 p-0 lg:grid-cols-2" aria-label="Vuelos para ti">
          {recomendaciones.data.recomendaciones.map((r) => (
            <li key={r.vuelo.id} className="min-w-0">
              <TarjetaRecomendada r={r} />
            </li>
          ))}
        </ul>
      ) : (
        <Invitacion />
      )}
    </div>
  );
}

/** Un vuelo recomendado: el pase con su precio vigente (con el anterior tachado si tiene
 *  promoción, como en la búsqueda) y el motivo. Las horas, en la hora local del origen. */
function TarjetaRecomendada({ r }: { r: Recomendacion }) {
  const v = r.vuelo;
  const zona = v.origen.zona_horaria;
  const promocion = r.porcentaje_descuento !== null;
  return (
    <FlightPass
      code={v.codigo}
      from={{ iata: v.origen.codigo, city: v.origen.nombre, time: hora(v.salida, zona) }}
      to={{ iata: v.destino.codigo, city: v.destino.nombre, time: "" }}
      duration=""
      date={fecha(v.salida, zona)}
      price={cop(r.precio_vigente)}
      oldPrice={promocion ? cop(r.precio_base) : undefined}
      priceNote={`Para ti · ${NOMBRE_CLASE[r.clase]}`}
      badges={
        promocion
          ? [{ tone: "accent", icon: "tag", label: `Promoción −${r.porcentaje_descuento} %` }]
          : []
      }
      note={r.motivo}
      action={
        <Button variant="secondary" size="sm" href={`/vuelos/${v.id}`}>
          Ver vuelo <span className="sr-only">{v.codigo}</span>
        </Button>
      }
    />
  );
}

/** Sin historial suficiente (SUP-34) o sin vuelos que cumplan: la misma invitación (RF-64). */
function Invitacion() {
  const abrirChat = useAbrirChat();
  return (
    <Glass>
      <div className="flex flex-col gap-4">
        <Notice tone="info">
          Aún no tenemos recomendaciones para ti. Busca vuelos o pregúntale al asistente de
          información y aprenderemos qué te gusta.
        </Notice>
        <div className="flex flex-wrap gap-3">
          <Button variant="primary" href="/buscar">
            Buscar vuelos
          </Button>
          <Button onClick={abrirChat}>Abrir información</Button>
        </div>
      </div>
    </Glass>
  );
}
