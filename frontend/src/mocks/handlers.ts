// Todos los handlers de la API simulada. Los usan el navegador (browser.ts) y los tests.
import { auditoriaHandlers } from "./handlers/auditoria";
import { busquedaHandlers } from "./handlers/busqueda";
import { cancelacionesHandlers } from "./handlers/cancelaciones";
import { carritoHandlers } from "./handlers/carrito";
import { chatbotHandlers } from "./handlers/chatbot";
import { checkinHandlers } from "./handlers/checkin";
import { lugaresHandlers } from "./handlers/lugares";
import { monederoHandlers } from "./handlers/monedero";
import { muroHandlers } from "./handlers/muro";
import { noticiasHandlers } from "./handlers/noticias";
import { recomendacionesHandlers } from "./handlers/recomendaciones";
import { reservasHandlers } from "./handlers/reservas";
import { usuariosHandlers } from "./handlers/usuarios";
import { vuelosHandlers } from "./handlers/vuelos";

export const handlers = [
  ...usuariosHandlers,
  ...vuelosHandlers,
  ...noticiasHandlers,
  ...lugaresHandlers,
  ...busquedaHandlers,
  ...carritoHandlers,
  ...reservasHandlers,
  ...monederoHandlers,
  ...cancelacionesHandlers,
  ...checkinHandlers,
  ...muroHandlers,
  ...recomendacionesHandlers,
  ...chatbotHandlers,
  ...auditoriaHandlers,
];
