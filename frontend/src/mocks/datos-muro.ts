// Muro de la API simulada (docs/api/iteracion-3.md, «Mocks para el frontend»). Los clientes de la
// bandeja son Laura (12), Pedro (13), Ana Pérez (15) y Julián Mesa (16); los dos últimos no tienen
// cuenta de prueba. sofiamarin (14) tiene el muro vacío. Las horas entre paréntesis son de Bogotá.
import type { Schemas } from "@/api/client";
import { desdeCarga } from "./tiempo";

export type RespuestaGuardada = {
  id: number;
  texto: string;
  creada_en: string;
  administrador_id: number;
};
export type MensajeGuardado = {
  id: number;
  usuario_id: number;
  tipo: Schemas["MensajeMuroEntrada"]["tipo"];
  texto: string;
  creado_en: string;
  respuestas: RespuestaGuardada[];
};

export const CLIENTES_MURO: Schemas["ClienteMuro"][] = [
  { id: 12, nombre: "Laura Gómez Ríos", nombre_usuario: "lauragomez" },
  { id: 13, nombre: "Pedro Ríos Arango", nombre_usuario: "pedrorios" },
  { id: 14, nombre: "Sofía Marín Restrepo", nombre_usuario: "sofiamarin" },
  { id: 15, nombre: "Ana Pérez", nombre_usuario: "anaperez" },
  { id: 16, nombre: "Julián Mesa", nombre_usuario: "julianmesa" },
];

/** Los administradores que responden: cruiz (3) y mlopez (4). */
export const ADMINS_MURO: Record<number, string> = { 3: "Carlos Ruiz", 4: "María López" };

export const MENSAJES: MensajeGuardado[] = [
  {
    id: 301,
    usuario_id: 12,
    tipo: "reclamo",
    creado_en: "2026-09-29T00:02:00Z", // 28/09 19:02
    texto:
      "Mi vuelo STA-00012 salió con 40 minutos de retraso y nadie avisó. ¿Qué compensación aplica?",
    respuestas: [
      {
        id: 3011,
        administrador_id: 4,
        creada_en: "2026-09-29T13:15:00Z",
        texto:
          "Laura, lamentamos el retraso. Revisamos el caso y te escribimos con la respuesta formal antes del viernes.",
      },
      {
        id: 3012,
        administrador_id: 3,
        creada_en: "2026-09-30T15:40:00Z",
        texto: "Ya quedó registrado el reclamo con el número 2026-118.",
      },
    ],
  },
  {
    id: 302,
    usuario_id: 12,
    tipo: "felicitacion",
    creado_en: "2026-09-30T16:02:00Z",
    texto: "Gracias por la atención del personal en Bogotá.",
    respuestas: [],
  },
  {
    // Un mensaje con HTML: se guarda tal cual y la interfaz lo muestra como texto (RNF-11).
    id: 303,
    usuario_id: 12,
    tipo: "peticion",
    creado_en: "2026-10-01T14:30:00Z",
    texto:
      '<script>alert("hola")</script><img src=x onerror=alert(1)> ¿Pueden revisar si mi pasabordo llegó?',
    respuestas: [],
  },
  {
    id: 304,
    usuario_id: 13,
    tipo: "peticion",
    creado_en: desdeCarga(-5 * 60),
    texto: "¿Puedo llevar a mi hijo de 16 años solo a Madrid?",
    respuestas: [],
  },
  {
    id: 305,
    usuario_id: 15,
    tipo: "queja",
    creado_en: desdeCarga(-26 * 60),
    texto: "No me llegó el pasabordo al correo.",
    respuestas: [],
  },
  {
    id: 306,
    usuario_id: 16,
    tipo: "felicitacion",
    creado_en: "2026-09-27T20:00:00Z",
    texto: "Gracias por la reubicación tan rápida.",
    respuestas: [
      {
        id: 3061,
        administrador_id: 3,
        creada_en: "2026-09-28T13:00:00Z",
        texto: "Con gusto, Julián. ¡Buen viaje!",
      },
    ],
  },
];
