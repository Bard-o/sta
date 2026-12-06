import { ApiError } from "@/api/client";
import { Button } from "@/components/ui/button";
import { Field } from "@/components/ui/field";
import { Notice } from "@/components/ui/notice";
import { Pager } from "@/components/ui/pager";
import { fechaCalendario } from "@/lib/format";
import { ACCIONES, NOMBRE_ACCION } from "./auditoria/acciones";
import {
  POR_PAGINA,
  useAuditoria,
  useUsuariosAuditoria,
  type UsuarioAuditoria,
} from "./auditoria/api";
import { useFiltrosAuditoria, type FiltrosAuditoriaUrl } from "./auditoria/filtros";
import { ListaAuditoria } from "./auditoria/lista";

/** Texto del estado vacío: nombra los filtros activos (HU-50). */
function textoVacio(filtros: FiltrosAuditoriaUrl, nombreUsuario?: string): string {
  if (!filtros.hayFiltros) return "Todavía no hay registros de auditoría.";
  const partes: string[] = [];
  if (filtros.usuarioId !== null) {
    partes.push(`del usuario ${nombreUsuario ?? `#${filtros.usuarioId}`}`);
  }
  if (filtros.accion) partes.push(`con la acción «${NOMBRE_ACCION[filtros.accion]}»`);
  if (filtros.desde) partes.push(`desde el ${fechaCalendario(filtros.desde)}`);
  if (filtros.hasta) partes.push(`hasta el ${fechaCalendario(filtros.hasta)}`);
  return partes.length > 0
    ? `No hay registros de auditoría ${partes.join(" ")}.`
    : "No hay registros de auditoría con estos filtros.";
}

/** S32 · Auditoría (HU-50, RF-26, RNF-16): consulta de solo lectura con filtros combinables,
 *  paginación y los valores anteriores y nuevos de cada acción administrativa. */
export function AuditoriaPage() {
  const filtros = useFiltrosAuditoria();
  const usuarios = useUsuariosAuditoria();
  const consulta = useAuditoria(
    {
      usuarioId: filtros.usuarioId,
      accion: filtros.accion,
      desde: filtros.desde,
      hasta: filtros.hasta,
      pagina: filtros.pagina,
    },
    !filtros.periodoInvalido,
  );

  const errorRango =
    consulta.error instanceof ApiError && consulta.error.codigo === "rango_invalido"
      ? consulta.error.campos.hasta
      : undefined;
  const errorFechas = filtros.periodoInvalido
    ? "La fecha final no puede ser anterior a la inicial."
    : errorRango;
  const errorGeneral = consulta.error && !errorRango ? consulta.error.message : null;
  const registros = consulta.data?.items ?? [];
  const listaUsuarios: UsuarioAuditoria[] = usuarios.data ?? [];
  const usuarioElegido = listaUsuarios.find((usuario) => usuario.id === filtros.usuarioId);

  const opcionesUsuario = [
    { value: "", label: "Todos" },
    ...listaUsuarios.map((usuario) => ({
      value: String(usuario.id),
      label: usuario.nombre_usuario,
    })),
  ];
  if (filtros.usuarioId !== null && !usuarioElegido) {
    opcionesUsuario.push({
      value: String(filtros.usuarioId),
      label: `Usuario #${filtros.usuarioId}`,
    });
  }

  const opcionesAccion = [
    { value: "", label: "Todas" },
    ...ACCIONES.map((accion) => ({ value: accion, label: NOMBRE_ACCION[accion] })),
  ];

  return (
    <div className="mx-auto flex w-full max-w-6xl flex-col gap-6">
      <div>
        <h1 className="sta-h1">Auditoría</h1>
        <p className="sta-sub">
          Registro de acciones administrativas. Nadie puede modificarlo ni borrarlo.
        </p>
      </div>

      <form
        role="search"
        aria-label="Filtrar auditoría"
        className="grid gap-3 sm:grid-cols-2 lg:grid-cols-4"
        onSubmit={(evento) => evento.preventDefault()}
      >
        <Field
          label="Usuario"
          options={opcionesUsuario}
          value={filtros.usuarioId === null ? "" : String(filtros.usuarioId)}
          onChange={(evento) => filtros.cambiar({ usuario_id: evento.target.value, pagina: "" })}
        />
        <Field
          label="Acción"
          options={opcionesAccion}
          value={filtros.accion}
          onChange={(evento) => filtros.cambiar({ accion: evento.target.value, pagina: "" })}
        />
        <Field
          label="Desde"
          type="date"
          value={filtros.desde}
          onChange={(evento) => filtros.cambiar({ desde: evento.target.value, pagina: "" })}
        />
        <Field
          label="Hasta"
          type="date"
          value={filtros.hasta}
          min={filtros.desde || undefined}
          error={errorFechas}
          onChange={(evento) => filtros.cambiar({ hasta: evento.target.value, pagina: "" })}
        />
      </form>

      {filtros.hayFiltros && (
        <div>
          <Button variant="ghost" size="sm" onClick={filtros.limpiar}>
            Limpiar filtros
          </Button>
        </div>
      )}

      {!filtros.periodoInvalido && consulta.isPending && (
        <p role="status" className="body sta-muted">
          Cargando registros…
        </p>
      )}

      {!filtros.periodoInvalido && errorGeneral && (
        <Notice tone="danger">
          {errorGeneral}{" "}
          <Button size="sm" variant="ghost" onClick={() => void consulta.refetch()}>
            Reintentar
          </Button>
        </Notice>
      )}

      {!filtros.periodoInvalido && consulta.data && (
        <p className="caption sta-muted">
          {consulta.data.total === 1 ? "1 registro" : `${consulta.data.total} registros`}
        </p>
      )}

      {!filtros.periodoInvalido && consulta.data && registros.length === 0 && (
        <p className="body sta-muted">{textoVacio(filtros, usuarioElegido?.nombre_usuario)}</p>
      )}

      {!filtros.periodoInvalido && registros.length > 0 && (
        <ListaAuditoria registros={registros} />
      )}

      {!filtros.periodoInvalido && consulta.data && (
        <Pager
          pagina={consulta.data.pagina}
          total={consulta.data.total}
          porPagina={POR_PAGINA}
          onChange={(pagina) => filtros.cambiar({ pagina: pagina === 1 ? "" : String(pagina) })}
        />
      )}
    </div>
  );
}
