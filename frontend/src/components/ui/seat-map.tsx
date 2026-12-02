import { Fragment, useState, type ReactNode } from "react";
import { cn } from "@/lib/utils";
import { distribucion, type Cabina, type ClaseSilla, type TipoVuelo } from "@/lib/sillas";

export interface SeatMapProps {
  /** Silla actual del viajero («12C»). No se puede volver a elegir. */
  current?: string;
  /** Silla elegida. Con `onSelect` el padre la controla; sin él, el mapa guarda la elección. */
  selected?: string | null;
  onSelect?: (code: string) => void;
  /** Sillas ocupadas, por nombre («3A»). */
  taken?: string[];
  /** Clase del tiquete: la otra clase se atenúa y no se puede elegir. */
  ticketClass?: ClaseSilla;
  /** Distribución del Apéndice A: nacional (AB|CDE) o internacional (AB|C|DE y ABC|DEFG|HJK). */
  tipo?: TipoVuelo;
  /** Última fila de primera clase, si se quiere otra que la del tipo de vuelo. */
  firstRows?: number;
  /** Última fila de la cabina, si se quiere otra que la del tipo de vuelo. */
  rows?: number;
  /** Primera y última fila que se dibujan; el resto queda fuera del mapa. */
  fromRow?: number;
  toRow?: number;
  /** Alto máximo en px de la zona con las filas; si no caben, se desplaza dentro del mapa. */
  maxHeight?: number;
  footer?: ReactNode;
  className?: string;
}

const NOMBRE_CLASE: Record<ClaseSilla, string> = {
  primera: "Primera clase",
  economica: "Económica",
};

/** Disposición de las columnas según los grupos de letras: «2-3», «2-1-2», «3-4-3». */
const columnas = (grupos: string[]) => `sta-cabin__cols--${grupos.map((g) => g.length).join("-")}`;

/** Letras de un grupo de columnas con un hueco por cada pasillo, alineadas con las filas. */
function Letras({ grupos }: { grupos: string[] }) {
  return (
    <div className={cn("sta-cabin__letters", columnas(grupos))} aria-hidden="true">
      <span />
      {grupos.map((grupo, i) => (
        <Fragment key={grupo}>
          {i > 0 && <span />}
          {[...grupo].map((letra) => (
            <span key={letra}>{letra}</span>
          ))}
        </Fragment>
      ))}
    </div>
  );
}

/** Mapa de la cabina vista desde arriba (IU-04): filas, letras, pasillos y la separación entre
 *  primera clase y económica. Cada silla es un botón; las ocupadas y las de la otra clase quedan
 *  deshabilitadas. */
export function SeatMap({
  current,
  selected: selectedProp,
  onSelect,
  taken = [],
  ticketClass,
  tipo = "nacional",
  firstRows,
  rows,
  fromRow,
  toRow,
  maxHeight,
  footer,
  className,
}: SeatMapProps) {
  const [propia, setPropia] = useState<string | null>(selectedProp ?? null);
  const selected = onSelect ? (selectedProp ?? null) : propia;
  const ocupadas = new Set(taken);

  const cabinas: Cabina[] = distribucion(tipo).map((c) => ({
    ...c,
    hasta: c.clase === "primera" ? (firstRows ?? c.hasta) : (rows ?? c.hasta),
    desde: c.clase === "economica" && firstRows !== undefined ? firstRows + 1 : c.desde,
  }));
  const desde = fromRow ?? cabinas[0].desde;
  const hasta = toRow ?? cabinas[cabinas.length - 1].hasta;
  const visibles = cabinas.filter((c) => c.hasta >= desde && c.desde <= hasta);
  // Si las dos clases tienen las mismas letras (nacional), un solo encabezado arriba basta.
  const mismaDisposicion = visibles.every(
    (c) => c.grupos.join("|") === visibles[0].grupos.join("|"),
  );

  function elegir(codigo: string) {
    if (onSelect) onSelect(codigo);
    else setPropia(codigo);
  }

  function fila(cabina: Cabina, n: number) {
    const otraClase = ticketClass !== undefined && ticketClass !== cabina.clase;
    return (
      <div
        key={n}
        className={cn("sta-cabin__row", columnas(cabina.grupos), otraClase && "sta-cabin__dim")}
      >
        <span className="sta-cabin__num">{n}</span>
        {cabina.grupos.map((grupo, i) => (
          <Fragment key={grupo}>
            {i > 0 && <span />}
            {[...grupo].map((letra) => {
              const codigo = `${n}${letra}`;
              const esActual = codigo === current;
              const esElegida = codigo === selected;
              const estaOcupada = ocupadas.has(codigo);
              const estado = esActual
                ? "tu silla actual"
                : esElegida
                  ? "seleccionada"
                  : estaOcupada
                    ? "ocupada"
                    : otraClase
                      ? "de otra clase"
                      : "libre";
              const nombre = `Silla ${codigo}, ${estado}`;
              return (
                <button
                  key={codigo}
                  type="button"
                  className={cn(
                    "sta-seat",
                    estaOcupada && "sta-seat--taken",
                    esActual && "sta-seat--current",
                    esElegida && "sta-seat--selected",
                  )}
                  disabled={estaOcupada || otraClase}
                  aria-label={nombre}
                  aria-pressed={esElegida ? true : undefined}
                  title={nombre}
                  onClick={() => {
                    if (!esActual) elegir(codigo);
                  }}
                >
                  {esActual || esElegida ? codigo : ""}
                </button>
              );
            })}
          </Fragment>
        ))}
      </div>
    );
  }

  return (
    <div className={cn("sta-cabin", className)} role="group" aria-label="Mapa de sillas">
      {mismaDisposicion && <Letras grupos={visibles[0].grupos} />}
      <div
        className="sta-cabin__scroll"
        style={maxHeight ? { maxHeight } : undefined}
        // Un contenedor con scroll debe poder recibir el foco para desplazarlo con el teclado.
        tabIndex={maxHeight ? 0 : undefined}
        role={maxHeight ? "region" : undefined}
        aria-label={maxHeight ? "Filas de la cabina" : undefined}
      >
        {visibles.map((cabina, k) => {
          const primera = Math.max(desde, cabina.desde);
          const ultima = Math.min(hasta, cabina.hasta);
          return (
            <Fragment key={cabina.clase}>
              <div
                className={cn(
                  "sta-cabin__class",
                  k === 0 ? "sta-cabin__class--first" : "sta-cabin__class--split",
                )}
              >
                {NOMBRE_CLASE[cabina.clase]} · filas {cabina.desde} a {cabina.hasta}
              </div>
              {!mismaDisposicion && <Letras grupos={cabina.grupos} />}
              {Array.from({ length: ultima - primera + 1 }, (_, i) => fila(cabina, primera + i))}
            </Fragment>
          );
        })}
      </div>
      {footer && <div className="sta-cabin__foot">{footer}</div>}
    </div>
  );
}

/** Las cuatro convenciones del mapa (IU-04); póngala al lado del mapa. */
function Leyenda() {
  const item = (clase: string, texto: string) => (
    <div className="sta-legend__item">
      <span className={cn("sta-seat", clase)} aria-hidden="true" />
      {texto}
    </div>
  );
  return (
    <div className="sta-legend">
      {item("", "Libre")}
      {item("sta-seat--taken", "Ocupada")}
      {item("sta-seat--current", "Tu silla actual")}
      {item("sta-seat--selected", "La que eliges")}
    </div>
  );
}

SeatMap.Legend = Leyenda;
