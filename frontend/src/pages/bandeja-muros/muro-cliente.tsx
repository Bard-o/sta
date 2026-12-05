import type { UseQueryResult } from "@tanstack/react-query";
import type { Schemas } from "@/api/client";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Glass } from "@/components/ui/glass";
import { Notice } from "@/components/ui/notice";
import { Pager } from "@/components/ui/pager";
import { fechaHora, ZONA_COLOMBIA } from "@/lib/format";
import { NOMBRE_TIPO } from "@/pages/muro/estado";
import { NOMBRE_ESTADO, TONO_ESTADO } from "./estado";
import { FormularioRespuesta } from "./formulario-respuesta";

type Mensaje = Schemas["MensajeMuro"];

/** S28 · Panel derecho: el muro completo de un cliente, con sus respuestas y el formulario de
 *  HU-43. El contrato entrega el muro del más reciente al más antiguo; no se reordena aquí. */
export function MuroCliente({
  clienteId,
  consulta,
  respondiendoA,
  onResponder,
  onCerrar,
  onPagina,
}: {
  clienteId: number | null;
  consulta: UseQueryResult<Schemas["MuroDeCliente"]>;
  respondiendoA: number | null;
  onResponder: (mensajeId: number) => void;
  onCerrar: () => void;
  onPagina: (pagina: number) => void;
}) {
  if (clienteId === null) {
    return (
      <Glass as="div" variant="inset">
        <p className="body-strong">Elige un mensaje de la bandeja.</p>
        <p className="body sta-muted mt-1">
          Verás el muro completo de ese cliente y podrás responderle.
        </p>
      </Glass>
    );
  }

  if (consulta.isPending) {
    return (
      <p role="status" className="body sta-muted">
        Cargando el muro…
      </p>
    );
  }

  if (consulta.isError) return <Notice tone="danger">{consulta.error.message}</Notice>;
  if (!consulta.data) return null;

  const { cliente, items, pagina, total, por_pagina } = consulta.data;

  return (
    <section aria-labelledby="muro-cliente" className="flex min-w-0 flex-col gap-4">
      <h2 id="muro-cliente" className="title-md">
        Muro de {cliente.nombre}
      </h2>

      {items.length === 0 ? (
        <Glass as="div" variant="inset">
          <p className="body">Este cliente no tiene mensajes.</p>
        </Glass>
      ) : (
        <div className="flex flex-col gap-4">
          {items.map((mensaje) => (
            <MensajeHilo
              key={mensaje.id}
              mensaje={mensaje}
              respondiendo={respondiendoA === mensaje.id}
              onResponder={onResponder}
              onCerrar={onCerrar}
            />
          ))}
        </div>
      )}

      <Pager pagina={pagina} total={total} porPagina={por_pagina} onChange={onPagina} />
    </section>
  );
}

function MensajeHilo({
  mensaje,
  respondiendo,
  onResponder,
  onCerrar,
}: {
  mensaje: Mensaje;
  respondiendo: boolean;
  onResponder: (mensajeId: number) => void;
  onCerrar: () => void;
}) {
  return (
    <article id={`mensaje-${mensaje.id}`} className="flex flex-col gap-3">
      <Glass as="div">
        <div className="flex flex-wrap items-center gap-2">
          <p className="caption sta-muted">{fechaHora(mensaje.creado_en, ZONA_COLOMBIA)}</p>
          <Badge>{NOMBRE_TIPO[mensaje.tipo]}</Badge>
          <Badge tone={TONO_ESTADO[mensaje.estado]}>{NOMBRE_ESTADO[mensaje.estado]}</Badge>
        </div>
        <p className="body mt-3 break-words whitespace-pre-line">{mensaje.texto}</p>
      </Glass>

      {mensaje.respuestas.length > 0 && (
        <div className="ml-6 flex flex-col gap-3 sm:ml-10">
          {mensaje.respuestas.map((respuesta) => (
            <Glass as="div" variant="inset" key={respuesta.id}>
              <p className="body-strong">
                Respondido por {respuesta.administrador.nombre} el{" "}
                {fechaHora(respuesta.creada_en, ZONA_COLOMBIA)}
              </p>
              <p className="body mt-2 break-words whitespace-pre-line">{respuesta.texto}</p>
            </Glass>
          ))}
        </div>
      )}

      {respondiendo ? (
        <FormularioRespuesta mensajeId={mensaje.id} onCerrar={onCerrar} />
      ) : (
        <div>
          <Button variant="secondary" size="sm" onClick={() => onResponder(mensaje.id)}>
            Responder
          </Button>
        </div>
      )}
    </article>
  );
}
