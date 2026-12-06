import { useEffect, useRef, useState } from "react";
import { Link } from "react-router";
import { useMutation } from "@tanstack/react-query";
import { api, ApiError, unwrap } from "@/api/client";
import { useSesion } from "@/auth/sesion";
import { ChatWindow } from "@/components/ui/chat-window";
import { Notice } from "@/components/ui/notice";
import {
  guardarConversacion,
  historialParaEnviar,
  identidadDe,
  leerConversacion,
  type MensajeChat,
} from "@/lib/chatbot";

export interface ChatbotVentanaProps {
  abierto: boolean;
  onCerrar: () => void;
}

/** La ventana del chatbot de visitantes y clientes (S30 y S31). La conversación es de una
 *  identidad: al cambiar (iniciar o cerrar sesión, o vencer la sesión) la ventana se monta de nuevo
 *  y descarta la de la anterior (RNF-15). */
export function ChatbotVentana(props: ChatbotVentanaProps) {
  const { data: usuario } = useSesion();
  const identidad = identidadDe(usuario);
  return (
    <Conversacion key={identidad} identidad={identidad} cliente={Boolean(usuario)} {...props} />
  );
}

function Conversacion({
  identidad,
  cliente,
  abierto,
  onCerrar,
}: ChatbotVentanaProps & { identidad: string; cliente: boolean }) {
  // La conversación vive en la pestaña (sessionStorage) y se manda al servidor en cada mensaje: él
  // no guarda nada.
  const [mensajes, setMensajes] = useState<MensajeChat[]>(() => leerConversacion(identidad));
  const [borrador, setBorrador] = useState("");
  const inputRef = useRef<HTMLInputElement>(null);

  useEffect(() => guardarConversacion(identidad, mensajes), [identidad, mensajes]);

  const enviar = useMutation({
    mutationFn: (mensaje: string) =>
      unwrap(
        api.POST("/api/v1/chatbot/mensajes", {
          body: { mensaje, historial: historialParaEnviar(mensajes) },
        }),
      ),
  });

  // Al abrir, el foco va al campo; al cerrar vuelve a quien abrió la ventana (el botón
  // «Información» u otro, como «Abrir información» de S29).
  useEffect(() => {
    if (!abierto) return;
    const quienAbrio = document.activeElement as HTMLElement | null;
    inputRef.current?.focus();
    return () => {
      if (quienAbrio && document.contains(quienAbrio)) quienAbrio.focus();
      else document.querySelector<HTMLElement>(".sta-chatfab")?.focus();
    };
  }, [abierto]);

  // Escape cierra la ventana desde cualquier punto de la página.
  useEffect(() => {
    if (!abierto) return;
    const alTeclear = (e: KeyboardEvent) => {
      if (e.key === "Escape") onCerrar();
    };
    document.addEventListener("keydown", alTeclear);
    return () => document.removeEventListener("keydown", alTeclear);
  }, [abierto, onCerrar]);

  if (!abierto) return null;

  function enviarMensaje() {
    const mensaje = borrador.trim();
    // Una sola petición a la vez: el botón también queda deshabilitado, pero Enter no lo respeta.
    if (!mensaje || enviar.isPending) return;
    setBorrador("");
    enviar.mutate(mensaje, {
      onSuccess: (r) =>
        setMensajes((previos) => [
          ...previos,
          { rol: "usuario", texto: mensaje, vuelos: [], enlaces: [] },
          { rol: "asistente", texto: r.texto, vuelos: r.vuelos, enlaces: r.enlaces },
        ]),
      // El mensaje no entró a la conversación: vuelve al campo para reenviarlo.
      onError: () => setBorrador(mensaje),
    });
  }

  // En celular la ventana ocupa la pantalla: al seguir un enlace se cierra para ver la página.
  const alNavegar = () => {
    if (window.matchMedia?.("(max-width: 720px)").matches) onCerrar();
  };

  return (
    <ChatWindow
      mensajes={mensajes}
      pendiente={enviar.isPending ? enviar.variables : null}
      aviso={
        enviar.error && (
          <AvisoDelAsistente error={enviar.error} cliente={cliente} onNavegar={alNavegar} />
        )
      }
      borrador={borrador}
      onBorrador={setBorrador}
      onEnviar={enviarMensaje}
      onCerrar={onCerrar}
      onNavegar={alNavegar}
      inputRef={inputRef}
    />
  );
}

/** `503 chatbot_no_disponible` (RF-71): el bloque fijo con las alternativas, que el formato único de
 *  error no trae. Cualquier otro error (`429`, `422`) muestra el `mensaje` del servidor. */
function AvisoDelAsistente({
  error,
  cliente,
  onNavegar,
}: {
  error: Error;
  cliente: boolean;
  onNavegar: () => void;
}) {
  if (!(error instanceof ApiError) || error.codigo !== "chatbot_no_disponible") {
    return <Notice tone="danger">{error.message}</Notice>;
  }
  return (
    <Notice tone="danger">
      El asistente no está disponible en este momento. Puedes{" "}
      <Link className="sta-link" to="/buscar" onClick={onNavegar}>
        buscar vuelos
      </Link>{" "}
      o{" "}
      {cliente ? (
        <Link className="sta-link" to="/muro" onClick={onNavegar}>
          escribir en tu muro
        </Link>
      ) : (
        <Link className="sta-link" to="/registro" onClick={onNavegar}>
          crear una cuenta
        </Link>
      )}
      .
    </Notice>
  );
}
