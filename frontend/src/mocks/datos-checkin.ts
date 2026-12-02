// Check-in de la API simulada (docs/api/iteracion-3.md, «Mocks para el frontend»). Los viajes de
// T3K9WE (vuelo 213, con el check-in abierto) viven en datos-viajes-3.ts.
import { desdeCarga } from "./tiempo";

export type CheckinGuardado = { tiquete_id: number; en: string };
export type AccesoGuardado = { token: string; tiquete_ids: number[]; vence_en: string };
export type SillaGuardada = { vuelo_id: number; numero_silla: number };

/** Laura (91610) ya hizo el check-in hace una hora. */
export const CHECKINS: CheckinGuardado[] = [{ tiquete_id: 91610, en: desdeCarga(-60) }];

/** Jorge (91640) ya usó el único cambio de silla del vuelo (RF-53). */
export const CAMBIOS_SILLA: number[] = [91640];

/** La 41 (9A) se ve libre en el mapa, pero otro viajero la toma antes de que se confirme el cambio:
 *  el primer POST hacia ella responde 409 `silla_ocupada` y desde ahí aparece ocupada. */
export const SILLAS_DISPUTADAS: SillaGuardada[] = [{ vuelo_id: 213, numero_silla: 41 }];

/** Sillas ocupadas del vuelo 213 por tiquetes que no están en los viajes de la cuenta. A estas se
 *  suman los tiquetes activos de `db.viajes` (los cinco de T3K9WE y los de otras compras). */
export const SILLAS_OCUPADAS: Record<number, number[]> = {
  // Primera: 1A, 1B, 2D, 3C, 3D y 3E. Económica: el resto de la lista hasta las 22 vendidas.
  213: [1, 2, 9, 13, 14, 15, 26, 27, 33, 34, 40, 47, 48, 51, 54, 55, 61, 62, 68, 74, 76, 77, 85],
};
