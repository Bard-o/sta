import type { FieldPath } from "react-hook-form";
import { z } from "zod";
import type { FuerzaMayorEntrada, VueloAdmin } from "./api";

/** Catálogo de motivos de RF-20, en el orden del contrato (docs/api/iteracion-3.md › HU-32). */
export type Motivo =
  | "desastre_natural"
  | "protesta"
  | "huelga"
  | "obstruccion_pista"
  | "otro";

export const MOTIVOS: { value: Motivo; label: string }[] = [
  { value: "desastre_natural", label: "Desastre natural" },
  { value: "protesta", label: "Protesta" },
  { value: "huelga", label: "Huelga" },
  { value: "obstruccion_pista", label: "Obstrucción de pista" },
  { value: "otro", label: "Otro" },
];

const VALORES = MOTIVOS.map((m) => m.value);

const MOTIVO_OBLIGATORIO = "Elige el motivo de la cancelación.";
const DETALLE_OBLIGATORIO = "Describe el motivo para los pasajeros.";

export const esquema = z
  .object({
    motivo: z
      .string()
      .refine((valor) => VALORES.includes(valor as Motivo), { message: MOTIVO_OBLIGATORIO }),
    detalle: z.string().max(500, "El detalle no puede pasar de 500 caracteres."),
  })
  .superRefine((datos, ctx) => {
    if (datos.motivo === "otro" && !datos.detalle.trim()) {
      ctx.addIssue({ code: "custom", path: ["detalle"], message: DETALLE_OBLIGATORIO });
    }
  });

export type Entrada = z.input<typeof esquema>;
export type Datos = z.output<typeof esquema>;

/** Valores iniciales del formulario del diálogo S10. */
export const VACIO: Entrada = { motivo: "", detalle: "" };

/** Campo del servidor → campo del formulario. */
export const CAMPOS_API: Record<string, FieldPath<Entrada>> = {
  motivo: "motivo",
  detalle: "detalle",
};

/** El cuerpo del POST, con el detalle vacío como `null` (el contrato lo deja opcional). */
export const aEntradaApi = (datos: Datos): FuerzaMayorEntrada => ({
  motivo: datos.motivo as Motivo,
  detalle: datos.detalle.trim() || null,
});

/**
 * La opción de fuerza mayor solo se ofrece para un vuelo programado que todavía no salió y que
 * tiene tiquetes vendidos (HU-32). Los vuelos sin ventas usan la cancelación normal de HU-16.
 */
export function puedeCancelarsePorFuerzaMayor(
  vuelo: Pick<VueloAdmin, "estado" | "tiquetes_vendidos" | "salida">,
  ahora = Date.now(),
): boolean {
  return (
    vuelo.estado === "programado" &&
    vuelo.tiquetes_vendidos > 0 &&
    Date.parse(vuelo.salida) > ahora
  );
}
