import type { Schemas } from "@/api/client";
import { Badge } from "@/components/ui/badge";
import { Glass } from "@/components/ui/glass";
import { fechaHora, ZONA_COLOMBIA } from "@/lib/format";
import { NOMBRE_TIPO } from "./estado";

type Mensaje = Schemas["MensajeMuro"];

/** Un mensaje del muro con sus respuestas (HU-41, RF-58). El texto se pinta como texto: React lo
 *  escapa, así que un mensaje con HTML o scripts no se ejecuta (RNF-11). */
export function MensajeMuro({ mensaje }: { mensaje: Mensaje }) {
  return (
    <article className="flex flex-col gap-3">
      <Glass as="div">
        <div className="flex flex-wrap items-center justify-between gap-2">
          <p className="caption sta-muted">Tú, {fechaHora(mensaje.creado_en, ZONA_COLOMBIA)}</p>
          <Badge>{NOMBRE_TIPO[mensaje.tipo]}</Badge>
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
    </article>
  );
}
