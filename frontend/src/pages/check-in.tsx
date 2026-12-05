import { useCallback, useEffect, useState, type FormEvent } from "react";
import { Link, useLocation } from "react-router";
import { ApiError } from "@/api/client";
import {
  borrarAccesoCheckin,
  guardarAccesoCheckin,
  type AvisoCheckin,
} from "@/auth/acceso-checkin";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Checkbox } from "@/components/ui/checkbox";
import { Field } from "@/components/ui/field";
import { Glass } from "@/components/ui/glass";
import { Notice } from "@/components/ui/notice";
import { Segmented } from "@/components/ui/segmented";
import { fecha, fechaHora, hora } from "@/lib/format";
import { TIPOS_DOCUMENTO, type TipoDocumento } from "@/lib/persona";
import {
  ConsultaBloqueada,
  useConfirmarCheckin,
  useConsultaCheckin,
  type ConsultaEntrada,
  type Pasabordo,
  type VueloConTiquetes,
} from "./check-in/api";
import { borrarConsulta, guardarConsulta, leerConsulta } from "./check-in/consulta-guardada";
import { TarjetaPasabordo } from "./check-in/pasabordo";

type Modo = "codigo" | "documento";
type Errores = Partial<Record<"codigo" | "tipo_documento" | "numero_documento", string>>;

const MODOS = [
  { value: "codigo" as const, label: "Código de reserva" },
  { value: "documento" as const, label: "Documento" },
];

const VOLVER_AQUI = `?volver=${encodeURIComponent("/check-in")}`;

/** S24 · Check-in rápido (HU-37, RF-49, RF-50, RF-52, RNF-13): con el código de reserva o el
 *  documento, sin iniciar sesión. Lista los viajeros por vuelo con la ventana de check-in, deja
 *  cambiar o confirmar la silla (S26) y muestra el pasabordo que llegó al correo. */
export function CheckInPage() {
  const aviso = (useLocation().state as AvisoCheckin | null)?.avisoCheckin;
  // La última consulta de esta pestaña: llena el formulario y se repite al volver de S26.
  const [guardada] = useState(leerConsulta);
  const consulta = useConsultaCheckin();
  const confirmar = useConfirmarCheckin();
  const [modo, setModo] = useState<Modo>(
    guardada && guardada.codigo == null ? "documento" : "codigo",
  );
  const [codigo, setCodigo] = useState(guardada?.codigo ?? "");
  const [tipo, setTipo] = useState<TipoDocumento>(guardada?.tipo_documento ?? "CC");
  const [numero, setNumero] = useState(guardada?.numero_documento ?? "");
  const [errores, setErrores] = useState<Errores>({});
  const [elegidos, setElegidos] = useState<Set<number>>(new Set());
  const [pasabordos, setPasabordos] = useState<Pasabordo[]>([]);
  const [bloqueadoHasta, setBloqueadoHasta] = useState<number | null>(null);

  const { mutate: consultar } = consulta;
  const buscar = useCallback(
    (entrada: ConsultaEntrada) => {
      consultar(entrada, {
        onSuccess: (r) => {
          guardarAccesoCheckin(
            r.acceso,
            r.vuelos.flatMap((g) => g.tiquetes.map((t) => t.id)),
          );
          guardarConsulta(entrada);
          // Solo quedan elegidos los que siguen pendientes y con la ventana abierta.
          const disponibles = new Set(
            r.vuelos
              .flatMap((g) => (g.ventana.estado === "abierta" ? g.tiquetes : []))
              .filter((t) => !t.checkin)
              .map((t) => t.id),
          );
          setElegidos((previos) => new Set([...previos].filter((id) => disponibles.has(id))));
        },
        onError: (error) => {
          if (error instanceof ConsultaBloqueada) setBloqueadoHasta(error.hasta);
          if (error instanceof ApiError) setErrores(error.campos as Errores);
        },
      });
    },
    [consultar],
  );

  // Al volver de S26 se repite la última consulta para ver las sillas al día. Si el acceso venció,
  // S26 deja el aviso y el formulario lleno, sin buscar solo.
  useEffect(() => {
    if (guardada && !aviso) buscar(guardada);
  }, [guardada, aviso, buscar]);

  useEffect(() => {
    if (bloqueadoHasta === null) return;
    const espera = setTimeout(
      () => setBloqueadoHasta(null),
      Math.max(0, bloqueadoHasta - Date.now()),
    );
    return () => clearTimeout(espera);
  }, [bloqueadoHasta]);

  function enviar(e: FormEvent) {
    e.preventDefault();
    confirmar.reset();
    setPasabordos([]);
    const faltan: Errores = {};
    const limpio = codigo.trim().toUpperCase();
    if (modo === "codigo" && !limpio) faltan.codigo = "Escribe tu código de reserva.";
    if (modo === "documento" && !numero.trim()) {
      faltan.numero_documento = "Escribe el número de documento.";
    }
    setErrores(faltan);
    if (Object.keys(faltan).length > 0) return;
    setElegidos(new Set());
    buscar(
      modo === "codigo"
        ? { codigo: limpio }
        : { tipo_documento: tipo, numero_documento: numero.trim() },
    );
  }

  function hacerCheckin() {
    confirmar.mutate([...elegidos], {
      onSuccess: (r) => {
        setPasabordos(r.pasabordos);
        setElegidos(new Set());
        const ultima = leerConsulta();
        if (ultima) buscar(ultima);
      },
      onError: (error) => {
        if (error instanceof ApiError && error.codigo === "acceso_vencido") {
          borrarAccesoCheckin();
          consulta.reset();
          setElegidos(new Set());
          return;
        }
        // La ventana o el check-in cambiaron: la lista se vuelve a leer.
        const ultima = leerConsulta();
        if (ultima) buscar(ultima);
      },
    });
  }

  function alternar(id: number) {
    confirmar.reset();
    setElegidos((previos) => {
      const siguiente = new Set(previos);
      if (siguiente.has(id)) siguiente.delete(id);
      else siguiente.add(id);
      return siguiente;
    });
  }

  function cambiarModo(m: Modo) {
    setModo(m);
    setErrores({});
    consulta.reset();
    confirmar.reset();
    borrarConsulta();
    setElegidos(new Set());
    setPasabordos([]);
  }

  const vuelos = consulta.data?.vuelos ?? [];
  const n = elegidos.size;
  const errorConsulta = consulta.error;
  const bloqueado = bloqueadoHasta !== null;
  const errorConfirmar =
    confirmar.error instanceof ApiError
      ? [confirmar.error.message, confirmar.error.campos.tiquete_ids].filter(Boolean).join(" ")
      : confirmar.error?.message;

  return (
    <div className={pasabordos.length > 0 ? "grid gap-6 lg:grid-cols-2" : "flex flex-col gap-6"}>
      <div className="flex min-w-0 flex-col gap-5">
        <div>
          <h1 className="sta-h1">Check-in</h1>
          <p className="sta-sub">Abre 24 horas antes y cierra 1 hora antes de la salida.</p>
        </div>

        {aviso && !consulta.data && <Notice tone="danger">{aviso}</Notice>}

        <form className="flex flex-col gap-4" onSubmit={enviar} noValidate>
          <Segmented label="Buscar por" options={MODOS} value={modo} onChange={cambiarModo} />
          <div className="flex flex-wrap items-end gap-3">
            {modo === "codigo" ? (
              <Field
                label="Código de reserva"
                value={codigo}
                maxLength={6}
                autoComplete="off"
                className="min-w-0 flex-1 sm:max-w-xs"
                error={errores.codigo}
                onChange={(e) => setCodigo(e.target.value.toUpperCase())}
              />
            ) : (
              <>
                <Field
                  label="Tipo de documento"
                  value={tipo}
                  options={TIPOS_DOCUMENTO}
                  className="min-w-0 flex-1 sm:max-w-xs"
                  error={errores.tipo_documento}
                  onChange={(e) => setTipo(e.target.value as TipoDocumento)}
                />
                <Field
                  label="Número de documento"
                  value={numero}
                  autoComplete="off"
                  inputMode="text"
                  className="min-w-0 flex-1 sm:max-w-xs"
                  error={errores.numero_documento}
                  onChange={(e) => setNumero(e.target.value)}
                />
              </>
            )}
            <Button type="submit" variant="primary" disabled={consulta.isPending || bloqueado}>
              {consulta.isPending ? "Buscando…" : "Buscar"}
            </Button>
          </div>
        </form>

        {errorConsulta instanceof ApiError &&
        errorConsulta.codigo === "sin_tiquetes_para_checkin" ? (
          <Notice tone="danger">
            <strong>No se encontraron tiquetes para check-in.</strong> Revisa el código o el
            documento. Con el documento solo aparecen los tiquetes con el check-in abierto.
          </Notice>
        ) : errorConsulta instanceof ConsultaBloqueada ? (
          <Notice tone="danger">
            {errorConsulta.message} Podrás buscar de nuevo a las{" "}
            {hora(new Date(errorConsulta.hasta))}.
          </Notice>
        ) : (
          errorConsulta &&
          Object.keys(errores).length === 0 && (
            <Notice tone="danger">{errorConsulta.message}</Notice>
          )
        )}

        {confirmar.error instanceof ApiError && confirmar.error.codigo === "acceso_vencido" && (
          <Notice tone="danger">{confirmar.error.message}</Notice>
        )}

        {vuelos.map((g) => (
          <GrupoDeVuelo
            key={g.vuelo.id}
            grupo={g}
            elegidos={elegidos}
            deshabilitado={confirmar.isPending}
            onAlternar={alternar}
          />
        ))}

        {errorConfirmar &&
          !(confirmar.error instanceof ApiError && confirmar.error.codigo === "acceso_vencido") && (
            <Notice tone="danger">{errorConfirmar}</Notice>
          )}

        {vuelos.some(
          (g) => g.ventana.estado === "abierta" && g.tiquetes.some((t) => !t.checkin),
        ) && (
          <div className="flex flex-wrap items-center gap-3">
            <Button
              variant="primary"
              disabled={n === 0 || confirmar.isPending}
              onClick={hacerCheckin}
            >
              {confirmar.isPending
                ? "Haciendo el check-in…"
                : n === 0
                  ? "Hacer check-in"
                  : `Hacer check-in de ${n}`}
            </Button>
            <span className="caption sta-muted">
              Después no podrás cambiar la silla ni cancelar.
            </span>
          </div>
        )}
      </div>

      {pasabordos.length > 0 && (
        <section className="flex min-w-0 flex-col gap-4" aria-labelledby="pasabordos-titulo">
          <h2 id="pasabordos-titulo" className="title-md">
            {pasabordos.length === 1
              ? "Pasabordo enviado al correo"
              : "Pasabordos enviados al correo"}
          </h2>
          <Notice tone="info">
            {pasabordos.length === 1
              ? "Le enviamos el pasabordo en PDF al correo del viajero."
              : "Cada viajero recibe su pasabordo en PDF en su correo."}
          </Notice>
          {pasabordos.map((p) => (
            <TarjetaPasabordo key={p.tiquete_id} p={p} />
          ))}
        </section>
      )}
    </div>
  );
}

/** Un vuelo de la consulta: la ventana de check-in (RF-49) y sus viajeros con la silla. */
function GrupoDeVuelo({
  grupo: g,
  elegidos,
  deshabilitado,
  onAlternar,
}: {
  grupo: VueloConTiquetes;
  elegidos: Set<number>;
  deshabilitado: boolean;
  onAlternar: (id: number) => void;
}) {
  const v = g.vuelo;
  const zona = v.origen.zona_horaria;
  const abierta = g.ventana.estado === "abierta";
  const momento = (iso: string) => `el ${fecha(iso, zona)} a las ${hora(iso, zona)}`;
  const ventana =
    g.ventana.estado === "abierta"
      ? `Check-in abierto hasta ${momento(g.ventana.cierra_en)}.`
      : g.ventana.estado === "por_abrir"
        ? `El check-in abre ${momento(g.ventana.abre_en)}.`
        : `El check-in cerró ${momento(g.ventana.cierra_en)}.`;
  return (
    <Glass as="section" aria-label={`Vuelo ${v.codigo}`} className="flex min-w-0 flex-col gap-3">
      <Notice tone={abierta ? "info" : "danger"}>
        {v.codigo} {v.origen.nombre} → {v.destino.nombre}, {fechaHora(v.salida, zona)}. {ventana}{" "}
        <span className="sta-muted">(Hora de {v.origen.nombre}.)</span>
      </Notice>
      <ul className="flex flex-col divide-y divide-line">
        {g.tiquetes.map((t) => {
          const nombre = `${t.nombres} ${t.apellidos}`;
          const elegible = abierta && !t.checkin;
          return (
            <li key={t.id} className="flex items-start gap-3 py-3">
              <Checkbox
                aria-label={nombre}
                checked={elegidos.has(t.id)}
                disabled={!elegible || deshabilitado}
                onChange={() => onAlternar(t.id)}
              />
              <div className="flex min-w-0 flex-col gap-1">
                <span className="body-strong">
                  {nombre}{" "}
                  {t.checkin && (
                    <Badge tone="success" icon="check">
                      Check-in hecho
                    </Badge>
                  )}
                </span>
                <span className="caption sta-muted">
                  {t.tipo_documento} {t.documento_enmascarado} · Silla {t.silla}
                  {t.codigo_reserva && ` · Reserva ${t.codigo_reserva}`}
                  {!t.checkin && g.ventana.estado !== "cerrada" && (
                    <>
                      {" · "}
                      <Link className="sta-link" to={`/check-in/sillas/${t.id}${VOLVER_AQUI}`}>
                        Cambiar o confirmar silla
                      </Link>
                    </>
                  )}
                </span>
              </div>
            </li>
          );
        })}
      </ul>
    </Glass>
  );
}
