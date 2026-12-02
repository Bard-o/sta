import type { Tone } from "@/components/ui/badge";
import type { IconName } from "@/components/ui/icon-paths";
import type { Viaje } from "./api";

type Insignia = { tone: Tone; icon?: IconName; label: string };
type EstadoTiquete = Viaje["viajeros"][number]["tiquetes"][number]["estado"];

export const NOMBRE_CLASE = { economica: "económica", primera: "primera" } as const;

const DE_VIAJE: Record<Viaje["estado"], Insignia> = {
  pendiente: { tone: "neutral", label: "Pendiente" },
  vigente: { tone: "info", icon: "tag", label: "Vigente" },
  pagada: { tone: "success", icon: "check", label: "Pagada" },
  vencida: { tone: "danger", icon: "x", label: "Vencida" },
  activa: { tone: "success", icon: "check", label: "Activa" },
  cancelada: { tone: "danger", icon: "x", label: "Cancelada" },
  realizada: { tone: "neutral", icon: "check", label: "Realizada" },
  reembolsada: { tone: "success", icon: "check", label: "Reembolsada" },
  reubicada: { tone: "info", icon: "arrow-right", label: "Reubicada" },
};

const DE_TIQUETE: Record<EstadoTiquete, Insignia> = {
  bloqueado: { tone: "neutral", label: "Bloqueado" },
  reservado: { tone: "info", icon: "tag", label: "Reservado" },
  comprado: { tone: "success", icon: "check", label: "Comprado" },
  pendiente_decision: { tone: "info", icon: "alert", label: "Pendiente de decisión" },
  cancelado: { tone: "danger", icon: "x", label: "Cancelado" },
  vencido: { tone: "danger", icon: "x", label: "Vencido" },
  reembolsado: { tone: "success", icon: "check", label: "Reembolsado" },
  reubicado: { tone: "neutral", icon: "arrow-right", label: "Reubicado" },
};

/** La insignia con palabra de cada estado de reserva o de compra (HU-36): el color nunca va solo. */
export const insigniaDeViaje = (estado: Viaje["estado"]): Insignia => DE_VIAJE[estado];

/** La insignia de cada estado de tiquete. */
export const insigniaDeTiquete = (estado: EstadoTiquete): Insignia => DE_TIQUETE[estado];
