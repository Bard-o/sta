import { fechaHora, ZONA_COLOMBIA } from "@/lib/format";
import { NOMBRE_ACCION } from "./acciones";
import type { RegistroAuditoria } from "./api";

/** Lista de S32: fila de tabla desde lg y tarjeta legible a 360 px (RNF-27). */
export function ListaAuditoria({ registros }: { registros: RegistroAuditoria[] }) {
  return (
    <div className="flex flex-col gap-2">
      <div
        aria-hidden="true"
        className="hidden items-start gap-x-4 px-3 pb-2 lg:flex lg:border-b lg:border-line"
      >
        <span className="overline sta-muted w-40 flex-none uppercase">Fecha y hora</span>
        <span className="overline sta-muted w-32 flex-none uppercase">Usuario</span>
        <span className="overline sta-muted w-48 flex-none uppercase">Acción</span>
        <span className="overline sta-muted w-40 flex-none uppercase">Objeto</span>
        <span className="overline sta-muted min-w-0 flex-1 uppercase">Antes</span>
        <span className="overline sta-muted min-w-0 flex-1 uppercase">Después</span>
      </div>

      <ul role="list" aria-label="Registros de auditoría" className="flex flex-col gap-2 lg:gap-0">
        {registros.map((registro) => (
          <li
            key={registro.id}
            className="flex flex-wrap gap-x-4 gap-y-2 rounded-md border border-line p-3 hover:bg-glass-hover lg:flex-nowrap lg:items-start lg:rounded-none lg:border-x-0 lg:border-t-0 lg:border-line-soft lg:last:border-b-0"
          >
            <div className="w-full lg:w-40 lg:flex-none">
              <span className="sta-flap">
                {fechaHora(registro.creado_en, ZONA_COLOMBIA)}
              </span>
            </div>

            <div className="w-full lg:w-32 lg:flex-none">
              <span className="caption sta-muted lg:sr-only">Usuario</span>
              <span className="body-strong block" title={registro.usuario.nombre}>
                {registro.usuario.nombre_usuario}
              </span>
            </div>

            <div className="w-full lg:w-48 lg:flex-none">
              <span className="caption sta-muted lg:sr-only">Acción</span>
              <span className="body block">{NOMBRE_ACCION[registro.accion]}</span>
            </div>

            <div className="w-full min-w-0 lg:w-40 lg:flex-none">
              <span className="caption sta-muted lg:sr-only">Objeto</span>
              <span className="body block break-words">{registro.objeto}</span>
            </div>

            <div className="w-full min-w-0 lg:flex-1">
              <span className="caption sta-muted lg:sr-only">Antes</span>
              <span className="body block break-words">{registro.resumen_antes ?? "—"}</span>
            </div>

            <div className="w-full min-w-0 lg:flex-1">
              <span className="caption sta-muted lg:sr-only">Después</span>
              <span className="body block break-words">{registro.resumen_despues ?? "—"}</span>
            </div>
          </li>
        ))}
      </ul>
    </div>
  );
}
