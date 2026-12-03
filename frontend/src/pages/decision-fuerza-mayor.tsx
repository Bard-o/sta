import { useState, type ReactNode } from "react";
import { Link, useParams } from "react-router";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import {
  Dialog,
  DialogBody,
  DialogContent,
  DialogDescription,
  DialogFooter,
  DialogHeader,
  DialogTitle,
} from "@/components/ui/dialog";
import { FlightPass } from "@/components/ui/flight-pass";
import { Glass } from "@/components/ui/glass";
import { Notice } from "@/components/ui/notice";
import { Radio } from "@/components/ui/radio";
import { cop, fecha, fechaHora, hora, ZONA_COLOMBIA } from "@/lib/format";
import { datosDelPase } from "./buscar/pase";
import { useCompra } from "./compra-pago/api";
import {
  useDecidir,
  useDecision,
  type Alternativa,
  type DecisionEntrada,
  type TiqueteDecision,
} from "./decision-fuerza-mayor/api";
import {
  aEntrada,
  desenlaces,
  eleccionDe,
  erroresDelServidor,
  resumen,
  textoMotivo,
  tiempoRestante,
  validar,
  type Desenlace,
  type Eleccion,
  type ErroresPorTiquete,
  type ErroresTiquete,
} from "./decision-fuerza-mayor/decision";
import { insigniaDeTiquete, NOMBRE_CLASE } from "./mis-viajes/estados";

const VOLVER = "/mis-viajes?tipo=compra";

const ruta = (v: TiqueteDecision["vuelo"]) => `${v.origen.nombre} → ${v.destino.nombre}`;
const nombre = (t: { nombres: string; apellidos: string }) => `${t.nombres} ${t.apellidos}`;

/** S21 · Decisión por fuerza mayor (HU-33, RF-20, RF-21): por cada tiquete de un vuelo cancelado,
 *  el reembolso al monedero o la reubicación sin costo en un vuelo alternativo. Si el tiquete es
 *  la ida de un trayecto completo, pregunta si se conserva el regreso. Todas las decisiones se
 *  envían juntas: se aplican todas o ninguna (RNF-17). */
export function DecisionFuerzaMayorPage() {
  const compraId = Number(useParams().compraId);
  const decision = useDecision(compraId);
  const decidir = useDecidir(compraId);
  const [elecciones, setElecciones] = useState<Record<number, Eleccion>>({});
  const [errores, setErrores] = useState<ErroresPorTiquete>({});
  const [enviados, setEnviados] = useState<DecisionEntrada | null>(null);
  const [confirmando, setConfirmando] = useState(false);
  const [resultado, setResultado] = useState<{ desenlaces: Desenlace[]; reembolsado: number }>();

  if (resultado) return <Resultado {...resultado} />;

  if (!Number.isInteger(compraId) || compraId <= 0) {
    return <Notice tone="danger">La compra no existe.</Notice>;
  }
  if (decision.isPending) {
    return (
      <p role="status" className="body sta-muted">
        Cargando tus tiquetes…
      </p>
    );
  }
  if (decision.isError) {
    return (
      <div className="flex flex-col items-start gap-4">
        <Notice tone="danger">{decision.error.message}</Notice>
        <Button href={VOLVER}>Volver a Mis viajes</Button>
      </div>
    );
  }

  const datos = decision.data;
  // El aviso del servidor (plazo vencido, vuelo agotado…) se muestra en cualquiera de las vistas.
  const aviso = decidir.error && <Notice tone="danger">{decidir.error.message}</Notice>;

  if (datos.tiquetes.length === 0) {
    return <SinPendientes compraId={compraId} codigo={datos.codigo} aviso={aviso} />;
  }

  const tiquetes = datos.tiquetes;
  const vigentes = tiquetes.map((t) => ({ t, e: eleccionDe(t, elecciones[t.tiquete_id]) }));
  const errorEnviado = decidir.error ? erroresDelServidor(decidir.error, enviados) : {};
  const erroresDe = (id: number): ErroresTiquete => ({ ...errorEnviado[id], ...errores[id] });

  function cambiar(t: TiqueteDecision, cambio: Partial<Eleccion>) {
    // El error del servidor y los de la validación eran de la elección anterior.
    decidir.reset();
    setErrores((previos) => ({ ...previos, [t.tiquete_id]: {} }));
    setElecciones((previas) => ({
      ...previas,
      [t.tiquete_id]: { ...eleccionDe(t, previas[t.tiquete_id]), ...cambio },
    }));
  }

  function revisar() {
    const faltan = validar(tiquetes, elecciones);
    setErrores(faltan);
    if (Object.keys(faltan).length === 0) setConfirmando(true);
  }

  function confirmar() {
    const entrada = aEntrada(tiquetes, elecciones);
    setEnviados(entrada);
    decidir.mutate(entrada, {
      onSuccess: (salida) =>
        setResultado({
          desenlaces: desenlaces(salida, tiquetes, entrada),
          reembolsado: salida.reembolsado,
        }),
      onSettled: () => setConfirmando(false),
    });
  }

  const opciones = new Set(vigentes.map(({ e }) => e.opcion));
  const textoBoton =
    opciones.size === 1 && opciones.has("reembolso")
      ? "Confirmar reembolso"
      : opciones.size === 1 && opciones.has("reubicacion")
        ? "Confirmar reubicación"
        : "Confirmar decisión";

  return (
    <div className="flex flex-col gap-6">
      <AvisosDeCancelacion tiquetes={tiquetes} />

      <div>
        <h1 className="sta-h1">¿Qué prefieres para cada tiquete?</h1>
        <p className="sta-sub">
          Compra {datos.codigo}.{" "}
          {tiquetes.length === 1
            ? `${nombre(tiquetes[0])}, ${NOMBRE_CLASE[tiquetes[0].clase]} clase, pagado ${cop(tiquetes[0].valor_pagado)}.`
            : `${tiquetes.length} tiquetes afectados por la cancelación.`}
        </p>
      </div>

      {aviso}

      {vigentes.map(({ t, e }) => (
        <TiqueteAfectado
          key={t.tiquete_id}
          tiquete={t}
          eleccion={e}
          errores={erroresDe(t.tiquete_id)}
          varios={tiquetes.length > 1}
          deshabilitado={decidir.isPending}
          onCambiar={(cambio) => cambiar(t, cambio)}
        />
      ))}

      <div>
        <Button variant="primary" onClick={revisar} disabled={decidir.isPending}>
          {textoBoton}
        </Button>
      </div>

      {confirmando && (
        <ConfirmarDialogo
          tiquetes={tiquetes}
          elecciones={elecciones}
          enviando={decidir.isPending}
          onConfirmar={confirmar}
          onCerrar={() => setConfirmando(false)}
        />
      )}
    </div>
  );
}

/** Un aviso por vuelo cancelado: cuál, por qué y cuánto queda para decidir (RF-20). */
function AvisosDeCancelacion({ tiquetes }: { tiquetes: TiqueteDecision[] }) {
  const porVuelo = new Map<number, TiqueteDecision>();
  for (const t of tiquetes) {
    const previo = porVuelo.get(t.vuelo.id);
    if (!previo || Date.parse(t.decidir_hasta) < Date.parse(previo.decidir_hasta)) {
      porVuelo.set(t.vuelo.id, t);
    }
  }
  return (
    <div className="flex flex-col gap-2">
      {[...porVuelo.values()].map((t) => (
        <Notice key={t.vuelo.id} tone="danger">
          <strong>
            Tu vuelo {t.vuelo.codigo} {ruta(t.vuelo)} del{" "}
            {fecha(t.vuelo.salida, t.vuelo.origen.zona_horaria)} fue cancelado por fuerza mayor.
          </strong>{" "}
          Motivo: {textoMotivo(t.fuerza_mayor)} Te quedan{" "}
          <strong>{tiempoRestante(t.decidir_hasta)}</strong> para decidir (hasta el{" "}
          {fecha(t.decidir_hasta, ZONA_COLOMBIA)} a las {hora(t.decidir_hasta, ZONA_COLOMBIA)}, hora
          de Colombia); si no eliges, reembolsamos el tiquete a tu monedero.
        </Notice>
      ))}
    </div>
  );
}

function ErrorDeCampo({ children }: { children?: string }) {
  if (!children) return null;
  return (
    <p className="caption text-danger" role="alert">
      {children}
    </p>
  );
}

function TiqueteAfectado({
  tiquete: t,
  eleccion: e,
  errores,
  varios,
  deshabilitado,
  onCambiar,
}: {
  tiquete: TiqueteDecision;
  eleccion: Eleccion;
  errores: ErroresTiquete;
  varios: boolean;
  deshabilitado: boolean;
  onCambiar: (cambio: Partial<Eleccion>) => void;
}) {
  const grupo = `opcion-${t.tiquete_id}`;
  const clase = NOMBRE_CLASE[t.clase];
  const sinAlternativas = t.alternativas.length === 0;
  return (
    <Glass
      as="fieldset"
      aria-label={`Tiquete de ${nombre(t)}`}
      title={varios ? nombre(t) : undefined}
      className="flex min-w-0 flex-col gap-4"
    >
      {varios && (
        <p className="sta-sub">
          {t.vuelo.codigo} {ruta(t.vuelo)} · {clase} clase · silla {t.silla} · pagado{" "}
          {cop(t.valor_pagado)}
        </p>
      )}

      <div className="grid gap-4 md:grid-cols-5">
        <Glass
          as="label"
          variant="inset"
          className="flex items-start gap-3 self-start md:col-span-2"
        >
          <Radio
            name={grupo}
            checked={e.opcion === "reembolso"}
            disabled={deshabilitado}
            onChange={() => onCambiar({ opcion: "reembolso" })}
          />
          <span className="flex flex-col gap-1">
            <span className="title-md">Reembolso</span>
            <span className="body">
              Devolvemos <strong>{cop(t.valor_pagado)}</strong> a tu monedero de inmediato.
            </span>
          </span>
        </Glass>

        <Glass as="div" variant="inset" className="flex min-w-0 flex-col gap-3 md:col-span-3">
          {sinAlternativas ? (
            <div className="flex flex-col gap-1">
              <span className="title-md">Reubicación sin costo</span>
              <Notice tone="info">
                No hay vuelos de la misma ruta, posteriores al cancelado y con cupo en {clase}: solo
                podemos reembolsarte.
              </Notice>
            </div>
          ) : (
            <>
              <label className="flex items-start gap-3">
                <Radio
                  name={grupo}
                  checked={e.opcion === "reubicacion"}
                  disabled={deshabilitado}
                  onChange={() => onCambiar({ opcion: "reubicacion" })}
                />
                <span className="flex flex-col gap-1">
                  <span className="title-md">Reubicación sin costo</span>
                  <span className="caption sta-muted">
                    Vuelos de la misma ruta, posteriores al cancelado y con cupo en {clase}.
                  </span>
                </span>
              </label>
              <div
                role="radiogroup"
                aria-label={`Vuelos alternativos para ${nombre(t)}`}
                className="flex flex-col gap-3"
              >
                {t.alternativas.map((a) => (
                  <AlternativaPase
                    key={a.vuelo.id}
                    alternativa={a}
                    tiquete={t}
                    elegida={e.opcion === "reubicacion" && e.vueloId === a.vuelo.id}
                    conservaRegreso={e.conservarRegreso === true}
                    deshabilitado={deshabilitado}
                    onElegir={() => onCambiar({ opcion: "reubicacion", vueloId: a.vuelo.id })}
                  />
                ))}
              </div>
              <ErrorDeCampo>{errores.vuelo}</ErrorDeCampo>
            </>
          )}
        </Glass>
      </div>
      <ErrorDeCampo>{errores.opcion}</ErrorDeCampo>

      {t.regreso && (
        <Glass as="fieldset" variant="inset" className="flex min-w-0 flex-col gap-2">
          <legend className="sr-only">Regreso</legend>
          <p className="body">
            Este tiquete es la ida de un trayecto completo. ¿Conservas el regreso{" "}
            {t.regreso.vuelo.codigo} {ruta(t.regreso.vuelo)} del{" "}
            {fecha(t.regreso.vuelo.salida, t.regreso.vuelo.origen.zona_horaria)}?
          </p>
          <div className="flex flex-wrap gap-x-6 gap-y-2">
            <label className="flex items-center gap-2 body">
              <Radio
                name={`regreso-${t.tiquete_id}`}
                checked={e.conservarRegreso === true}
                disabled={deshabilitado}
                onChange={() => onCambiar({ conservarRegreso: true })}
              />
              Sí, lo conservo
            </label>
            <label className="flex items-center gap-2 body">
              <Radio
                name={`regreso-${t.tiquete_id}`}
                checked={e.conservarRegreso === false}
                disabled={deshabilitado}
                onChange={() => onCambiar({ conservarRegreso: false })}
              />
              No, reembólsamelo también
            </label>
          </div>
          {e.conservarRegreso === false && (
            <p className="caption sta-muted">
              También te devolvemos el regreso: {cop(t.regreso.valor_pagado)}.
            </p>
          )}
          <ErrorDeCampo>{errores.regreso}</ErrorDeCampo>
        </Glass>
      )}
    </Glass>
  );
}

function AlternativaPase({
  alternativa: a,
  tiquete: t,
  elegida,
  conservaRegreso,
  deshabilitado,
  onElegir,
}: {
  alternativa: Alternativa;
  tiquete: TiqueteDecision;
  elegida: boolean;
  conservaRegreso: boolean;
  deshabilitado: boolean;
  onElegir: () => void;
}) {
  const v = a.vuelo;
  const salida = fechaHora(v.salida, v.origen.zona_horaria);
  const choca = a.compatible_con_regreso === false;
  return (
    <FlightPass
      {...datosDelPase(v)}
      price="Sin costo"
      priceNote={`${a.disponibles} ${a.disponibles === 1 ? "silla libre" : "sillas libres"} en ${NOMBRE_CLASE[t.clase]}`}
      state={elegida ? "selected" : "default"}
      badges={[
        ...(elegida
          ? [{ tone: "success" as const, icon: "check" as const, label: "Elegido" }]
          : []),
        ...(choca
          ? [
              {
                tone: conservaRegreso ? ("danger" as const) : ("neutral" as const),
                label: "Llega después de tu regreso",
              },
            ]
          : []),
      ]}
      action={
        <label className="flex items-center gap-2 label">
          <Radio
            name={`vuelo-${t.tiquete_id}`}
            checked={elegida}
            disabled={deshabilitado}
            aria-label={`Reubicar en ${v.codigo}, salida ${salida}`}
            onChange={onElegir}
          />
          Elegir
        </label>
      }
    />
  );
}

/** Confirmación (IU-07): la decisión no se puede deshacer. */
function ConfirmarDialogo({
  tiquetes,
  elecciones,
  enviando,
  onConfirmar,
  onCerrar,
}: {
  tiquetes: TiqueteDecision[];
  elecciones: Record<number, Eleccion>;
  enviando: boolean;
  onConfirmar: () => void;
  onCerrar: () => void;
}) {
  const { lineas, reembolso } = resumen(tiquetes, elecciones);

  return (
    <Dialog open onOpenChange={(abierto) => !abierto && !enviando && onCerrar()}>
      <DialogContent className="max-h-full overflow-y-auto">
        <DialogHeader>
          <DialogTitle>¿Confirmas tu decisión?</DialogTitle>
          <DialogDescription>Una vez confirmada no se puede cambiar.</DialogDescription>
        </DialogHeader>
        <DialogBody className="flex flex-col gap-3">
          <ul className="flex flex-col gap-2">
            {lineas.map((l) => (
              <li key={l.id} className="body">
                {l.texto}
              </li>
            ))}
          </ul>
          {reembolso > 0 && (
            <div className="flex items-baseline justify-between gap-3 border-t border-line pt-3">
              <span className="body">Reembolso a tu monedero</span>
              <span className="price">{cop(reembolso)}</span>
            </div>
          )}
        </DialogBody>
        <DialogFooter>
          <Button variant="primary" onClick={onConfirmar} disabled={enviando}>
            {enviando ? "Confirmando…" : "Confirmar"}
          </Button>
          <Button variant="secondary" onClick={onCerrar} disabled={enviando}>
            Volver
          </Button>
        </DialogFooter>
      </DialogContent>
    </Dialog>
  );
}

/** Lo que quedó después de decidir: el vuelo nuevo con su silla, o el reembolso con el enlace al
 *  monedero (HU-33). */
function Resultado({ desenlaces, reembolsado }: { desenlaces: Desenlace[]; reembolsado: number }) {
  return (
    <div className="flex flex-col gap-6">
      <div>
        <h1 className="sta-h1">Guardamos tu decisión</h1>
        <p className="sta-sub">Te enviamos el detalle por correo.</p>
      </div>

      {desenlaces.map((d) =>
        d.tipo === "reubicacion" ? (
          <Glass key={d.tiquete.tiquete_id} title={nombre(d.tiquete)}>
            <div className="flex flex-col gap-3">
              <p className="body">
                <Badge tone="success" icon="check">
                  Reubicado
                </Badge>{" "}
                Viaja en el vuelo {d.vuelo.codigo}, silla <strong>{d.silla}</strong>.
              </p>
              <FlightPass
                {...datosDelPase(d.vuelo)}
                price={`Silla ${d.silla}`}
                priceNote={`${NOMBRE_CLASE[d.tiquete.clase]} clase`}
              />
              {d.regresoReembolsado !== null && (
                <p className="body">
                  Reembolsamos el regreso: {cop(d.regresoReembolsado)} a tu monedero.
                </p>
              )}
            </div>
          </Glass>
        ) : (
          <Glass key={d.tiquete.tiquete_id} title={nombre(d.tiquete)}>
            <p className="body">
              <Badge tone="success" icon="check">
                Reembolsado
              </Badge>{" "}
              Devolvimos {cop(d.valor)} del vuelo {d.tiquete.vuelo.codigo} a tu monedero
              {d.regresoReembolsado !== null
                ? `, y ${cop(d.regresoReembolsado)} del regreso.`
                : "."}
            </p>
          </Glass>
        ),
      )}

      {reembolsado > 0 && (
        <Notice tone="info">
          En total acreditamos <strong>{cop(reembolsado)}</strong> a tu monedero.{" "}
          <Link className="sta-link" to="/monedero">
            Ver mi monedero
          </Link>
        </Notice>
      )}

      <div>
        <Button href={VOLVER}>Volver a Mis viajes</Button>
      </div>
    </div>
  );
}

/** Sin tiquetes por decidir: ya se decidió o pasó el plazo y se reembolsó solo (RF-20). Muestra
 *  cómo quedó cada tiquete que pasó por la fuerza mayor. */
function SinPendientes({
  compraId,
  codigo,
  aviso,
}: {
  compraId: number;
  codigo: string;
  aviso: ReactNode;
}) {
  const compra = useCompra(compraId);
  const afectados = (compra.data?.viajeros ?? []).flatMap((v) =>
    v.tiquetes
      .filter((t) => t.decidir_hasta !== null)
      .map((t) => ({ viajero: v, t, vuelo: compra.data!.tramos[t.tramo].vuelo })),
  );
  return (
    <div className="flex flex-col gap-6">
      <div>
        <h1 className="sta-h1">No tienes tiquetes por decidir</h1>
        <p className="sta-sub">Compra {codigo}.</p>
      </div>
      {aviso}
      {compra.isError && <Notice tone="danger">{compra.error.message}</Notice>}
      {afectados.length > 0 && (
        <Glass title="Tiquetes del vuelo cancelado">
          <ul className="flex flex-col gap-3">
            {afectados.map(({ viajero, t, vuelo }) => {
              const insignia = insigniaDeTiquete(t.estado);
              const porPlazo =
                t.estado === "reembolsado" &&
                t.cancelado_en !== null &&
                Date.parse(t.cancelado_en) >= Date.parse(t.decidir_hasta!);
              return (
                <li key={t.id} className="flex flex-col gap-1">
                  <span className="body">
                    {nombre(viajero)} · {vuelo.codigo} {ruta(vuelo)} ·{" "}
                    <Badge tone={insignia.tone} icon={insignia.icon}>
                      {insignia.label}
                    </Badge>
                  </span>
                  {t.valor_reembolsado !== null && (
                    <span className="caption sta-muted">
                      {porPlazo
                        ? `Pasó el plazo de 48 horas para decidir: reembolsamos ${cop(t.valor_reembolsado)} a tu monedero.`
                        : `Reembolsamos ${cop(t.valor_reembolsado)} a tu monedero.`}
                    </span>
                  )}
                </li>
              );
            })}
          </ul>
        </Glass>
      )}
      <div className="flex flex-wrap gap-3">
        <Button href={VOLVER}>Volver a Mis viajes</Button>
        <Button href="/monedero" variant="ghost">
          Ver mi monedero
        </Button>
      </div>
    </div>
  );
}
