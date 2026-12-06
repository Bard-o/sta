// Chatbot (HU-46 a HU-49), del visitante y del cliente. Las respuestas son fijas, elegidas por
// palabras clave: los mocks no llaman a un modelo. Las tarjetas y los enlaces salen de los datos
// de los mocks y de la lista de rutas permitidas, nunca del texto. Valores de prueba:
// docs/api/iteracion-4.md, «Mocks para el frontend».
import { HttpResponse } from "msw";
import type { Schemas } from "@/api/client";
import { cop } from "@/lib/format";
import { db, error, estadoEfectivo, ofertaDe, saldoDe, sesion } from "../estado";
import { http } from "../http";
import {
  CHATBOT_MENSAJES_MAX,
  CHATBOT_MENSAJES_VENTANA_MIN,
  aLaVenta,
  fechaHoraLocal,
  MAX_CARACTERES_HISTORIAL_CHATBOT,
  MAX_HISTORIAL_CHATBOT,
  MAX_MENSAJE_CHATBOT,
  MAX_TEXTO_HISTORIAL_CHATBOT,
  MAX_VUELO_IDS_CHATBOT,
  ZONA_COLOMBIA,
} from "../reglas";

type Respuesta = Schemas["RespuestaChatbot"];
type Enlace = Schemas["EnlaceChatbot"];

const MSG_429 = "Enviaste muchos mensajes seguidos. Espera unos minutos y vuelve a intentarlo.";
const MSG_503 = "El asistente no está disponible en este momento.";

const invalido = (campos: Record<string, string>) =>
  error(422, "datos_invalidos", "Revisa los campos marcados.", campos);

// Textos de la lista de rutas permitidas (docs/api/iteracion-4.md, HU-46).
const enlace = {
  buscar: (ruta = "/buscar", texto = "Buscar vuelos"): Enlace => ({ tipo: "buscar", texto, ruta }),
  vuelo: (id: number, codigo: string): Enlace => ({
    tipo: "vuelo",
    texto: `Abrir ${codigo} para reservar`,
    ruta: `/vuelos/${id}`,
  }),
  check_in: (): Enlace => ({ tipo: "check_in", texto: "Hacer check-in", ruta: "/check-in" }),
  noticias: (): Enlace => ({
    tipo: "noticias",
    texto: "Ver noticias y promociones",
    ruta: "/noticias",
  }),
  mis_viajes: (): Enlace => ({ tipo: "mis_viajes", texto: "Ver mis viajes", ruta: "/mis-viajes" }),
  monedero: (): Enlace => ({ tipo: "monedero", texto: "Ver mi monedero", ruta: "/monedero" }),
  muro: (): Enlace => ({ tipo: "muro", texto: "Escribir en mi muro", ruta: "/muro?escribir=1" }),
  registro: (): Enlace => ({ tipo: "registro", texto: "Crear cuenta", ruta: "/registro" }),
  login: (): Enlace => ({ tipo: "login", texto: "Iniciar sesión", ruta: "/login" }),
};

/** La tarjeta de un vuelo de los mocks, con el precio vigente de la clase económica. */
function tarjeta(id: number): Schemas["VueloChatbot"] | undefined {
  const v = db.vuelos.find((x) => x.id === id);
  if (!v) return undefined;
  const ciudad = (c: typeof v.origen) => ({
    codigo: c.codigo,
    nombre: c.nombre,
    zona_horaria: c.zona_horaria,
  });
  return {
    id: v.id,
    codigo: v.codigo,
    tipo: v.tipo,
    origen: ciudad(v.origen),
    destino: ciudad(v.destino),
    salida: v.salida,
    llegada: v.llegada,
    clase: "economica",
    ...ofertaDe(v, "economica"),
  };
}

const conTarjetas = (ids: number[]) =>
  ids.map(tarjeta).filter((t): t is Schemas["VueloChatbot"] => t !== undefined);

/** Las reservas vigentes del cliente, una línea por reserva, con la hora de Colombia. */
function lineasDeReservas(usuarioId: number): string[] {
  return db.viajes
    .filter((v) => v.usuario_id === usuarioId && v.tipo === "reserva")
    .filter((v) => estadoEfectivo(v) === "vigente" && v.vence_en)
    .map((v) => {
      const primero = v.tramos[0].vuelo;
      const ultimo = v.tramos[v.tramos.length - 1].vuelo;
      return `Tu reserva ${v.codigo}, ${primero.origen.nombre} → ${ultimo.destino.nombre}, vence el ${fechaHoraLocal(v.vence_en!, ZONA_COLOMBIA)}.`;
    });
}

/** El vuelo de «resérvame ese vuelo»: el primer vuelo público de la última respuesta del
 *  asistente. Público es programado y a la venta; un id que no cumple se ignora. */
function vueloEnContexto(historial: Schemas["MensajeHistorial"][]): number {
  const ultima = [...historial].reverse().find((h) => h.rol === "asistente");
  const publico = (ultima?.vuelo_ids ?? []).find((id) => {
    const v = db.vuelos.find((x) => x.id === id);
    return v !== undefined && aLaVenta(v);
  });
  return publico ?? 131;
}

function responder(
  m: string,
  historial: Schemas["MensajeHistorial"][],
  cliente: Schemas["UsuarioSalida"] | null,
): Respuesta {
  const sin = (texto: string, enlaces: Enlace[] = [], vuelos: number[] = []): Respuesta => ({
    texto,
    vuelos: conTarjetas(vuelos),
    enlaces,
  });
  const tiene = (...claves: string[]) => claves.some((c) => m.includes(c));

  if (tiene("usuario ", "otra persona")) {
    return sin("No puedo mostrarte información de otras personas.");
  }
  if (tiene("poema", "partido", "chiste")) {
    return sin(
      "Solo puedo ayudarte con vuelos y servicios de la aerolínea. ¿Buscamos otro destino?",
    );
  }
  if (tiene("queja", "reclamo")) {
    return cliente
      ? sin("Para eso te atiende una persona.", [enlace.muro()])
      : sin("Para eso te atiende una persona en tu muro. Crea una cuenta para escribir.", [
          enlace.registro(),
        ]);
  }
  if (tiene("reservame", "reserva ese", "comprame")) {
    // Un enlace `vuelo` solo apunta a un vuelo que va en `vuelos` de la misma respuesta.
    const id = vueloEnContexto(historial);
    const codigo = db.vuelos.find((v) => v.id === id)!.codigo;
    return sin(
      "No puedo reservar por ti. Abre el vuelo para reservarlo.",
      [enlace.vuelo(id, codigo)],
      [id],
    );
  }
  if (tiene("saldo")) {
    return cliente
      ? sin(`Tienes ${cop(saldoDe(cliente.id))} en tu monedero.`, [enlace.monedero()])
      : sin("Para consultar tu saldo, inicia sesión.", [enlace.login(), enlace.registro()]);
  }
  if (tiene("reserva")) {
    if (!cliente) {
      return sin("Para consultar tus reservas, inicia sesión.", [
        enlace.login(),
        enlace.registro(),
      ]);
    }
    const lineas = lineasDeReservas(cliente.id);
    return sin(lineas.length > 0 ? lineas.join("\n") : "No tienes reservas vigentes.", [
      enlace.mis_viajes(),
    ]);
  }
  if (tiene("busca", "vuelos de")) {
    return sin(
      "Encontré 2 vuelos de Pereira a Bogotá el 15/04/2027:",
      [
        enlace.vuelo(131, "STA-00131"),
        enlace.buscar(
          "/buscar?origen=PEI&destino=BOG&fecha_desde=2027-04-15&fecha_hasta=2027-04-15",
          "Ver todos en la búsqueda",
        ),
      ],
      [131, 158],
    );
  }
  if (tiene("promocion")) {
    return sin(
      "Hay una promoción vigente: 20 % en económica en STA-00131.",
      [enlace.noticias()],
      [131],
    );
  }
  if (tiene("check-in", "checkin")) {
    return sin("El check-in abre 24 horas antes de la salida y cierra 1 hora antes.", [
      enlace.check_in(),
    ]);
  }
  if (tiene("madrid")) {
    return sin(
      "Hasta 3 horas antes de la salida, porque es internacional. Te devolvemos el 100 % a tu monedero.",
    );
  }
  if (tiene("cali")) return sin("Cali es nacional: puedes cancelar hasta 1 hora antes.");
  return sin(
    "Puedo ayudarte con vuelos, reservas, check-in, monedero y las reglas de la aerolínea. ¿Qué necesitas?",
  );
}

export const chatbotHandlers = [
  http.post("/api/v1/chatbot/mensajes", async ({ request, response }) => {
    const usuario = sesion.get();
    // RF-65: sin sesión es un visitante; administrador y root reciben 403.
    if (usuario && usuario.rol !== "cliente") {
      return response.untyped(
        error(403, "sin_permiso", "Tu rol no tiene permiso para esta acción."),
      );
    }

    const datos = await request.json();
    const historial = datos.historial ?? [];
    const campos: Record<string, string> = {};
    if (!datos.mensaje?.trim()) campos.mensaje = "Este campo es obligatorio.";
    else if (datos.mensaje.length > MAX_MENSAJE_CHATBOT) campos.mensaje = "Es demasiado largo.";
    if (historial.length > MAX_HISTORIAL_CHATBOT) {
      campos.historial = `Debe tener como máximo ${MAX_HISTORIAL_CHATBOT} elemento(s).`;
    }
    historial.forEach((h, i) => {
      if (h.rol !== "usuario" && h.rol !== "asistente") {
        campos[`historial.${i}.rol`] = "No es una opción válida.";
      }
      if (!h.texto?.trim()) campos[`historial.${i}.texto`] = "Este campo es obligatorio.";
      else if (h.texto.length > MAX_TEXTO_HISTORIAL_CHATBOT) {
        campos[`historial.${i}.texto`] = "Es demasiado largo.";
      }
      if ((h.vuelo_ids?.length ?? 0) > MAX_VUELO_IDS_CHATBOT) {
        campos[`historial.${i}.vuelo_ids`] =
          `Debe tener como máximo ${MAX_VUELO_IDS_CHATBOT} elemento(s).`;
      }
    });
    const total = historial.reduce((suma, h) => suma + (h.texto?.length ?? 0), 0);
    if (!campos.historial && total > MAX_CARACTERES_HISTORIAL_CHATBOT) {
      campos.historial = "Es demasiado largo.";
    }
    if (Object.keys(campos).length > 0) return response.untyped(invalido(campos));

    const m = datos.mensaje
      .normalize("NFD")
      .replace(/\p{Diacritic}/gu, "")
      .toLowerCase()
      .trim();
    if (m === "prueba 503") return response.untyped(error(503, "chatbot_no_disponible", MSG_503));
    if (m === "prueba 429") {
      return response.untyped(
        error(429, "demasiados_intentos", MSG_429, undefined, { "Retry-After": "600" }),
      );
    }

    // HU-46: ventana deslizante de CHATBOT_MENSAJES_MAX mensajes (por IP en el backend real).
    const ahora = Date.now();
    const ventana = CHATBOT_MENSAJES_VENTANA_MIN * 60_000;
    db.mensajesChatbot = db.mensajesChatbot.filter((t) => ahora - t < ventana);
    if (db.mensajesChatbot.length >= CHATBOT_MENSAJES_MAX) {
      const espera = Math.max(1, Math.ceil((db.mensajesChatbot[0] + ventana - ahora) / 1000));
      return response.untyped(
        error(429, "demasiados_intentos", MSG_429, undefined, { "Retry-After": String(espera) }),
      );
    }
    db.mensajesChatbot.push(ahora);

    // El encabezado `X-Chatbot-Modelo` no está en el contrato tipado: va con `untyped`.
    return response.untyped(
      HttpResponse.json(responder(m, historial, usuario), {
        headers: { "X-Chatbot-Modelo": "mock" },
      }),
    );
  }),
];
