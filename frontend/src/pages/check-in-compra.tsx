import { useState } from "react";
import { Link, useParams } from "react-router";
import { ApiError } from "@/api/client";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Checkbox } from "@/components/ui/checkbox";
import { FlightPass } from "@/components/ui/flight-pass";
import { Notice } from "@/components/ui/notice";
import { duracion, fecha, hora } from "@/lib/format";
import { cn } from "@/lib/utils";
import {
  useCheckinCompra,
  useHacerCheckinCompra,
  useReenviarPasabordo,
  type Pasabordo,
  type VueloConTiquetes,
} from "./check-in-compra/api";

type Ventana = VueloConTiquetes["ventana"];

const ESTADO_VENTANA = {
  abierta: "Check-in abierto",
  por_abrir: "Check-in por abrir",
  cerrada: "Check-in cerrado",
} as const;

const momento = (iso: string, zona: string) => `${fecha(iso, zona)} a las ${hora(iso, zona)}`;

/** «Cierra el 17/10/2026 a las 05:00», «Abre el …» o «Cerró el …», en la hora del origen. */
function textoVentana(v: Ventana, zona: string) {
  if (v.estado === "abierta") return `Cierra el ${momento(v.cierra_en, zona)}`;
  if (v.estado === "por_abrir") return `Abre el ${momento(v.abre_en, zona)}`;
  return `Cerró el ${momento(v.cierra_en, zona)}`;
}

/** S25 · Check-in desde la cuenta (HU-38, HU-40, RF-49, RF-51, RF-52): por cada vuelo de la
 *  compra, la ventana, los viajeros con su silla y su estado, la selección de uno, varios
 *  o todos y el check-in en una sola operación. «Cambiar silla» lleva a S26 y vuelve aquí;
 *  «Reenviar pasabordo» solo sale en quien ya tiene check-in. */
export function CheckInCompraPage() {
  const compraId = Number(useParams().compraId);
  const consulta = useCheckinCompra(compraId);

  if (!Number.isInteger(compraId) || compraId <= 0) {
    return <NoExiste />;
  }
  if (consulta.isPending) {
    return (
      <p role="status" className="body sta-muted">
        Cargando los viajeros…
      </p>
    );
  }
  if (consulta.isError) {
    return consulta.error instanceof ApiError && consulta.error.status === 404 ? (
      <NoExiste />
    ) : (
      <Notice tone="danger">{consulta.error.message}</Notice>
    );
  }

  const datos = consulta.data;
  return (
    <div className="flex flex-col gap-6">
      <div>
        <h1 className="sta-h1">Check-in de tu compra {datos.codigo}</h1>
        <p className="sta-sub">
          Haz el check-in de todos a la vez o uno por uno. Cada viajero recibe su pasabordo en su
          propio correo.
        </p>
      </div>
      {datos.vuelos.length === 0 && (
        <Notice tone="info">Esta compra no tiene tiquetes para hacer el check-in.</Notice>
      )}
      {datos.vuelos.map((g) => (
        <VueloDeLaCompra key={g.vuelo.id} compraId={compraId} grupo={g} />
      ))}
      <div>
        <Button variant="ghost" href="/mis-viajes">
          Volver a mis viajes
        </Button>
      </div>
    </div>
  );
}

function NoExiste() {
  return (
    <div className="flex flex-col items-start gap-4">
      <Notice tone="danger">La compra no existe o no es tuya.</Notice>
      <Button href="/mis-viajes">Ir a mis viajes</Button>
    </div>
  );
}

/** Un vuelo de la compra: su pase con el estado de la ventana y los viajeros. */
function VueloDeLaCompra({ compraId, grupo: g }: { compraId: number; grupo: VueloConTiquetes }) {
  const hacer = useHacerCheckinCompra(compraId);
  const reenviar = useReenviarPasabordo();
  const [elegidos, setElegidos] = useState<Set<number>>(new Set());
  const [hechos, setHechos] = useState<Pasabordo[]>([]);
  const [reenviado, setReenviado] = useState<string | null>(null);

  const v = g.vuelo;
  const zo = v.origen.zona_horaria;
  const zd = v.destino.zona_horaria;
  const abierta = g.ventana.estado === "abierta";
  const pendientes = g.tiquetes.filter((t) => !t.checkin);
  // Solo cuentan los que siguen pendientes: la lista se vuelve a leer tras cada operación.
  const seleccion = pendientes.filter((t) => elegidos.has(t.id)).map((t) => t.id);
  const n = seleccion.length;
  const puedeElegirTodos = abierta && pendientes.length > 0 && !hacer.isPending;
  const todos = abierta && pendientes.length > 0 && n === pendientes.length;
  const volver = `?volver=${encodeURIComponent(`/mis-viajes/compras/${compraId}/check-in`)}`;

  function limpiarAvisos() {
    hacer.reset();
    reenviar.reset();
    setHechos([]);
    setReenviado(null);
  }

  function alternar(id: number) {
    limpiarAvisos();
    setElegidos((previos) => {
      const siguiente = new Set(previos);
      if (siguiente.has(id)) siguiente.delete(id);
      else siguiente.add(id);
      return siguiente;
    });
  }

  function alternarTodos() {
    limpiarAvisos();
    setElegidos(todos ? new Set() : new Set(pendientes.map((t) => t.id)));
  }

  function hacerCheckin() {
    limpiarAvisos();
    hacer.mutate(seleccion, {
      onSuccess: (r) => {
        setHechos(r.pasabordos);
        setElegidos(new Set());
      },
    });
  }

  function reenviarPasabordo(id: number, nombre: string) {
    limpiarAvisos();
    reenviar.mutate(id, {
      onSuccess: (r) =>
        setReenviado(`Reenviamos el pasabordo de ${nombre} a ${r.correo_enmascarado}.`),
    });
  }

  const errorHacer =
    hacer.error instanceof ApiError
      ? [hacer.error.message, hacer.error.campos.tiquete_ids].filter(Boolean).join(" ")
      : hacer.error?.message;

  return (
    <section aria-label={`Vuelo ${v.codigo}`} className="flex min-w-0 flex-col gap-4">
      <FlightPass
        code={v.codigo}
        from={{ iata: v.origen.codigo, city: v.origen.nombre, time: hora(v.salida, zo) }}
        to={{ iata: v.destino.codigo, city: v.destino.nombre, time: hora(v.llegada, zd) }}
        duration={duracion(v.duracion_minutos)}
        date={fecha(v.salida, zo)}
        price={ESTADO_VENTANA[g.ventana.estado]}
        priceNote={textoVentana(g.ventana, zo)}
        state={abierta ? "selected" : "default"}
      />

      <div className="flex flex-col gap-2">
        {/* Encabezado: en celular solo «Elegir a todos»; desde lg, los títulos de columna. Las
            columnas son las mismas de cada fila. */}
        <div className="flex items-center gap-x-3 px-3 pb-2 lg:gap-x-4 lg:border-b lg:border-line">
          <label
            className={cn(
              "flex min-w-0 flex-1 items-center gap-3 lg:flex-none lg:gap-4",
              puedeElegirTodos && "cursor-pointer",
            )}
          >
            <Checkbox
              aria-label="Elegir a todos los pendientes"
              checked={todos}
              disabled={!puedeElegirTodos}
              onChange={alternarTodos}
            />
            {pendientes.length > 0 && (
              <span className="label lg:sr-only">Elegir a todos los pendientes</span>
            )}
          </label>
          <span
            aria-hidden="true"
            className="overline sta-muted hidden uppercase lg:block lg:w-56 lg:flex-none"
          >
            Viajero
          </span>
          <div aria-hidden="true" className="hidden lg:flex lg:flex-1 lg:items-center lg:gap-x-4">
            <span className="overline sta-muted uppercase lg:w-16">Silla</span>
            <span className="overline sta-muted uppercase lg:flex-1">Estado</span>
            <span className="lg:w-44" />
          </div>
        </div>
        <ul
          role="list"
          aria-label={`Viajeros de ${v.codigo}`}
          className="flex flex-col gap-2 lg:gap-0"
        >
          {g.tiquetes.map((t) => {
            const nombre = `${t.nombres} ${t.apellidos}`;
            const elegido = !t.checkin && elegidos.has(t.id);
            const puedeElegir = abierta && !t.checkin && !hacer.isPending;
            return (
              <li
                key={t.id}
                className={cn(
                  "flex flex-wrap items-center gap-x-3 gap-y-2 rounded-md border border-line p-3",
                  "lg:flex-nowrap lg:gap-x-4 lg:rounded-none lg:border-x-0 lg:border-t-0 lg:border-line-soft lg:last:border-b-0",
                  elegido ? "bg-accent-wash" : "hover:bg-glass-hover",
                )}
              >
                <label
                  className={cn(
                    "flex min-w-0 flex-1 items-center gap-3 lg:flex-none lg:gap-4",
                    puedeElegir && "cursor-pointer",
                  )}
                >
                  <Checkbox
                    checked={elegido}
                    disabled={!puedeElegir}
                    onChange={() => alternar(t.id)}
                  />
                  <span className="body min-w-0 flex-1 break-words lg:w-56 lg:flex-none">
                    {nombre}
                  </span>
                </label>
                <div className="flex w-full flex-wrap items-center gap-x-3 gap-y-2 lg:w-auto lg:flex-1 lg:flex-nowrap lg:gap-x-4">
                  <span className="flex items-center gap-2 lg:w-16">
                    <span className="caption sta-muted lg:sr-only">Silla</span>
                    <span className="sta-flap">{t.silla}</span>
                  </span>
                  <span className="lg:flex-1">
                    {t.checkin ? (
                      <Badge tone="success" icon="check">
                        Check-in hecho
                      </Badge>
                    ) : (
                      <Badge>Pendiente</Badge>
                    )}
                  </span>
                  <span className="ml-auto lg:ml-0 lg:w-44">
                    {t.checkin ? (
                      <button
                        type="button"
                        className="sta-link"
                        aria-label={`Reenviar pasabordo de ${nombre}`}
                        disabled={reenviar.isPending}
                        onClick={() => reenviarPasabordo(t.id, nombre)}
                      >
                        Reenviar pasabordo
                      </button>
                    ) : (
                      g.ventana.estado !== "cerrada" && (
                        <Link
                          className="sta-link"
                          aria-label={`Cambiar silla de ${nombre}`}
                          to={`/check-in/sillas/${t.id}${volver}`}
                        >
                          Cambiar silla
                        </Link>
                      )
                    )}
                  </span>
                </div>
              </li>
            );
          })}
        </ul>
      </div>

      {hechos.length > 0 && (
        <Notice tone="info">
          <p>
            Listo:{" "}
            {hechos.length === 1
              ? "hicimos el check-in de 1 viajero"
              : `hicimos el check-in de ${hechos.length} viajeros`}
            . Cada uno recibe su pasabordo en PDF en su correo:
          </p>
          <ul className="mt-1 list-disc pl-5">
            {hechos.map((p) => (
              <li key={p.tiquete_id}>
                {p.nombres} {p.apellidos}, silla {p.silla}: {p.correo_enmascarado}
              </li>
            ))}
          </ul>
        </Notice>
      )}
      {reenviado && <Notice tone="info">{reenviado}</Notice>}
      {reenviar.error && <Notice tone="danger">{reenviar.error.message}</Notice>}
      {errorHacer && <Notice tone="danger">{errorHacer}</Notice>}

      {pendientes.length > 0 && (
        <div className="flex flex-wrap items-center gap-3">
          <Button
            variant="primary"
            disabled={!abierta || n === 0 || hacer.isPending}
            onClick={hacerCheckin}
          >
            {hacer.isPending
              ? "Haciendo el check-in…"
              : n === 0
                ? "Hacer check-in"
                : `Hacer check-in de ${n} ${n === 1 ? "viajero" : "viajeros"}`}
          </Button>
          <span className="caption sta-muted">
            {abierta
              ? "Después no podrás cambiar la silla ni cancelar."
              : g.ventana.estado === "por_abrir"
                ? `El check-in abre el ${momento(g.ventana.abre_en, zo)} (hora de ${v.origen.nombre}).`
                : `El check-in cerró el ${momento(g.ventana.cierra_en, zo)} (hora de ${v.origen.nombre}).`}
          </span>
        </div>
      )}
    </section>
  );
}
