import { useEffect, useRef, type FormEvent, type ReactNode, type Ref } from "react";
import { Link } from "react-router";
import { cop, fecha, hora } from "@/lib/format";
import {
  esRutaPermitida,
  MAX_MENSAJE,
  type EnlaceChatbot,
  type MensajeChat,
  type VueloChatbot,
} from "@/lib/chatbot";
import { Button } from "./button";
import { Icon } from "./icon";
import { Input } from "./input";

const NOMBRE_CLASE = { economica: "económica", primera: "primera clase" } as const;

export interface ChatWindowProps {
  mensajes: MensajeChat[];
  /** El mensaje que se está enviando: se ve como burbuja del usuario con «Escribiendo…» debajo. */
  pendiente?: string | null;
  /** Bloque bajo la conversación: la indisponibilidad del asistente o el error del servidor. */
  aviso?: ReactNode;
  borrador: string;
  onBorrador: (texto: string) => void;
  onEnviar: () => void;
  onCerrar: () => void;
  /** Se llama al seguir un enlace del asistente (en celular, para despejar la pantalla). */
  onNavegar?: () => void;
  inputRef?: Ref<HTMLInputElement>;
}

/** La ventana del chatbot (S30 y S31, IU-03): vidrio `glass-strong` con `shadow-float`, burbuja
 *  del usuario en `invert`, tarjetas de vuelos y enlaces internos. Todo el texto del asistente se
 *  pinta como texto, nunca como HTML (RNF-11); los enlaces son solo los de `enlaces`. */
export function ChatWindow({
  mensajes,
  pendiente,
  aviso,
  borrador,
  onBorrador,
  onEnviar,
  onCerrar,
  onNavegar,
  inputRef,
}: ChatWindowProps) {
  const registro = useRef<HTMLDivElement>(null);
  // Lo último de la conversación siempre a la vista.
  useEffect(() => {
    const el = registro.current;
    if (el) el.scrollTop = el.scrollHeight;
  }, [mensajes, pendiente, aviso]);

  function enviar(e: FormEvent) {
    e.preventDefault();
    onEnviar();
  }

  const vacia = mensajes.length === 0 && !pendiente;
  return (
    <section className="sta-chat" role="dialog" aria-modal="false" aria-label="Información">
      <header className="sta-chat__head">
        <span className="sta-chat__dot" aria-hidden="true">
          <Icon name="info" />
        </span>
        <h2 className="sta-chat__title">Información</h2>
        <Button variant="ghost" size="sm" onClick={onCerrar}>
          Cerrar
        </Button>
      </header>

      <div
        ref={registro}
        className="sta-chat__log"
        role="log"
        aria-live="polite"
        aria-relevant="additions"
        aria-label="Conversación"
        tabIndex={0}
      >
        {vacia && (
          <p className="sta-chat__hint">
            Pregúntame por vuelos, precios, check-in o las reglas de la aerolínea.
          </p>
        )}
        {mensajes.map((m, i) => (
          <Burbuja key={i} mensaje={m} onNavegar={onNavegar} />
        ))}
        {pendiente && (
          <>
            <div className="sta-bubble sta-bubble--user">{pendiente}</div>
            <div className="sta-bubble sta-bubble--assistant" role="status">
              Escribiendo…
            </div>
          </>
        )}
        {aviso}
      </div>

      <form className="sta-chat__form" onSubmit={enviar}>
        <Input
          ref={inputRef}
          aria-label="Escribe tu pregunta"
          placeholder="Escribe tu pregunta"
          autoComplete="off"
          maxLength={MAX_MENSAJE}
          value={borrador}
          onChange={(e) => onBorrador(e.target.value)}
        />
        <Button type="submit" variant="primary" disabled={!borrador.trim() || Boolean(pendiente)}>
          Enviar
        </Button>
      </form>
    </section>
  );
}

function Burbuja({ mensaje: m, onNavegar }: { mensaje: MensajeChat; onNavegar?: () => void }) {
  if (m.rol === "usuario") return <div className="sta-bubble sta-bubble--user">{m.texto}</div>;
  const enlaces = m.enlaces.filter((e) => esRutaPermitida(e.ruta));
  return (
    <div
      className={`sta-bubble sta-bubble--assistant${m.vuelos.length > 0 ? " sta-bubble--wide" : ""}`}
    >
      <p className="sta-bubble__text">{m.texto}</p>
      {m.vuelos.length > 0 && (
        <ul className="sta-chat__flights" aria-label="Vuelos encontrados">
          {m.vuelos.map((v) => (
            <TarjetaDeVuelo key={v.id} vuelo={v} />
          ))}
        </ul>
      )}
      {enlaces.length > 0 && (
        <ul className="sta-bubble__links">
          {enlaces.map((e) => (
            <li key={`${e.tipo}-${e.ruta}`}>
              <Enlace enlace={e} onNavegar={onNavegar} />
            </li>
          ))}
        </ul>
      )}
    </div>
  );
}

function Enlace({ enlace, onNavegar }: { enlace: EnlaceChatbot; onNavegar?: () => void }) {
  return (
    <Link className="sta-link" to={enlace.ruta} onClick={onNavegar}>
      {enlace.texto}
    </Link>
  );
}

/** Un vuelo del asistente: hora local del origen, código y precio vigente de la clase (con el
 *  anterior tachado si hay promoción). */
function TarjetaDeVuelo({ vuelo: v }: { vuelo: VueloChatbot }) {
  const zona = v.origen.zona_horaria;
  const promocion = v.porcentaje_descuento !== null;
  return (
    <li className="sta-chat__flight" aria-label={`Vuelo ${v.codigo}`}>
      <span className="sta-flap">{hora(v.salida, zona)}</span>
      <span className="sta-chat__flight-code">{v.codigo}</span>
      <span className="sta-chat__flight-price">
        {promocion && <span className="sta-chat__flight-old">{cop(v.precio_base)}</span>}
        {cop(v.precio_vigente)}
      </span>
      <p className="sta-chat__flight-meta">
        {v.origen.nombre} → {v.destino.nombre} · {fecha(v.salida, zona)} · {NOMBRE_CLASE[v.clase]} ·{" "}
        {v.disponibles} {v.disponibles === 1 ? "libre" : "libres"}
        {promocion && ` · Promoción −${v.porcentaje_descuento} %`}
      </p>
    </li>
  );
}
