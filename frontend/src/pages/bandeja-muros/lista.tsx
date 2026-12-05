import type { UseQueryResult } from "@tanstack/react-query";
import { ApiError, type Schemas } from "@/api/client";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Field } from "@/components/ui/field";
import { Glass } from "@/components/ui/glass";
import { Notice } from "@/components/ui/notice";
import { Pager } from "@/components/ui/pager";
import { Segmented, type SegmentedOption } from "@/components/ui/segmented";
import { hace } from "@/lib/format";
import { cn } from "@/lib/utils";
import { NOMBRE_ESTADO, TONO_ESTADO } from "./estado";
import type { EstadoBandeja, FiltrosBandejaUrl } from "./filtros";

type Mensaje = Schemas["MensajeBandeja"];
type EstadoTab = EstadoBandeja | "";

/** S28 · Panel izquierdo: la bandeja ordenada por el servidor (pendientes primero), sus filtros y
 *  el acceso al muro de cada cliente (HU-42). */
export function ListaBandeja({
  consulta,
  filtros,
  nombreCliente,
  mensajeSeleccionadoId,
  onCambiar,
  onQuitarCliente,
  onLimpiar,
  onElegir,
}: {
  consulta: UseQueryResult<Schemas["PaginaBandejaMuros"]>;
  filtros: FiltrosBandejaUrl;
  nombreCliente?: string;
  mensajeSeleccionadoId: number | null;
  onCambiar: (cambios: Record<string, string>) => void;
  onQuitarCliente: () => void;
  onLimpiar: () => void;
  onElegir: (mensaje: Mensaje) => void;
}) {
  const pendientes = consulta.data?.sin_responder;
  const opciones: SegmentedOption<EstadoTab>[] = [
    { value: "", label: "Todos" },
    {
      value: "sin_responder",
      label: pendientes === undefined ? "Sin responder" : `Sin responder (${pendientes})`,
    },
    { value: "respondido", label: "Respondidos" },
  ];
  const errorRango =
    consulta.error instanceof ApiError && consulta.error.codigo === "rango_invalido"
      ? consulta.error.campos.hasta
      : undefined;
  const errorFechas = filtros.periodoInvalido
    ? "La fecha final no puede ser anterior a la inicial."
    : errorRango;
  const mostrarLista = !filtros.periodoInvalido && !consulta.isError && Boolean(consulta.data);
  const items = consulta.data?.items ?? [];

  return (
    <section aria-label="Bandeja de mensajes" className="flex min-w-0 flex-col gap-4">
      <Segmented<EstadoTab>
        label="Estado de los mensajes"
        options={opciones}
        value={filtros.estado}
        onChange={(estado) => onCambiar({ estado, pagina: "" })}
      />

      <form
        role="search"
        aria-label="Filtrar mensajes"
        className="grid gap-3 sm:grid-cols-2"
        onSubmit={(e) => e.preventDefault()}
      >
        {filtros.clienteId !== null && (
          <div className="flex flex-wrap items-center gap-2 sm:col-span-2">
            <Badge tone="info">Cliente: {nombreCliente ?? `#${filtros.clienteId}`}</Badge>
            <Button variant="ghost" size="sm" iconAfter="x" onClick={onQuitarCliente}>
              Quitar filtro
            </Button>
          </div>
        )}
        <Field
          label="Desde"
          type="date"
          value={filtros.desde}
          onChange={(e) => onCambiar({ desde: e.target.value, pagina: "" })}
        />
        <Field
          label="Hasta"
          type="date"
          value={filtros.hasta}
          min={filtros.desde || undefined}
          error={errorFechas}
          onChange={(e) => onCambiar({ hasta: e.target.value, pagina: "" })}
        />
      </form>

      {filtros.hayFiltros && (
        <div>
          <Button variant="ghost" size="sm" onClick={onLimpiar}>
            Limpiar filtros
          </Button>
        </div>
      )}

      <p className="caption sta-muted">
        Elige un mensaje para abrir el muro de su cliente y filtrar la bandeja por él.
      </p>

      {!filtros.periodoInvalido && consulta.isPending && (
        <p role="status" className="body sta-muted">
          Cargando la bandeja…
        </p>
      )}
      {!filtros.periodoInvalido && consulta.isError && !errorRango && (
        <Notice tone="danger">{consulta.error.message}</Notice>
      )}

      {mostrarLista && items.length === 0 && (
        <p className="body sta-muted">
          {filtros.hayFiltros
            ? "No hay mensajes con estos filtros."
            : "Todavía no hay mensajes en los muros."}
        </p>
      )}

      {mostrarLista && items.length > 0 && (
        <ul aria-label="Mensajes de la bandeja" className="flex flex-col gap-3">
          {items.map((mensaje) => {
            const seleccionado = mensajeSeleccionadoId === mensaje.id;
            return (
              <li key={mensaje.id}>
                <Glass
                  as="button"
                  onClick={() => onElegir(mensaje)}
                  aria-current={seleccionado ? "true" : undefined}
                  className={cn(
                    "w-full cursor-pointer text-left hover:bg-glass-hover focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-focus",
                    seleccionado && "border-accent",
                  )}
                >
                  <span className="flex flex-wrap items-start justify-between gap-2">
                    <span className="body-strong">{mensaje.cliente.nombre}</span>
                    <span className="caption sta-muted whitespace-nowrap">
                      {hace(mensaje.creado_en)}
                    </span>
                  </span>
                  <span
                    className="body sta-muted mt-2 line-clamp-2 break-words"
                    title={mensaje.texto}
                  >
                    {mensaje.texto}
                  </span>
                  <span className="mt-3 flex flex-wrap items-center gap-2">
                    <Badge tone={TONO_ESTADO[mensaje.estado]}>
                      {NOMBRE_ESTADO[mensaje.estado]}
                    </Badge>
                  </span>
                </Glass>
              </li>
            );
          })}
        </ul>
      )}

      {mostrarLista && consulta.data && (
        <Pager
          pagina={consulta.data.pagina}
          total={consulta.data.total}
          porPagina={consulta.data.por_pagina}
          onChange={(pagina) => onCambiar({ pagina: pagina === 1 ? "" : String(pagina) })}
        />
      )}
    </section>
  );
}
