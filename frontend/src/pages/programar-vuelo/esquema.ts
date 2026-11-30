import type { FieldPath } from "react-hook-form";
import { z } from "zod";
import { pesos } from "@/lib/format";
import { hoy } from "@/lib/persona";
import type { SerieEntrada, VueloEntrada } from "./api";

export const DIAS = [
  { value: "lun", label: "Lun", nombre: "lunes" },
  { value: "mar", label: "Mar", nombre: "martes" },
  { value: "mie", label: "Mié", nombre: "miércoles" },
  { value: "jue", label: "Jue", nombre: "jueves" },
  { value: "vie", label: "Vie", nombre: "viernes" },
  { value: "sab", label: "Sáb", nombre: "sábado" },
  { value: "dom", label: "Dom", nombre: "domingo" },
] as const;

type Dia = (typeof DIAS)[number]["value"];

/** Último día para programar: 12 meses desde hoy (SUP-37). */
export function maximoHasta(): string {
  const limite = new Date();
  limite.setMonth(limite.getMonth() + 12);
  return limite.toLocaleDateString("sv-SE");
}

const precio = (mensaje: string) =>
  z
    .string()
    .refine((s) => /\d/.test(s), mensaje)
    .transform(pesos)
    .pipe(z.number().min(1, "El precio debe ser mayor que 0."));

/** `when` de una regla cruzada: corre salvo que alguno de sus campos ya tenga error. */
const sinProblemasEn =
  (...campos: string[]) =>
  (payload: { issues: { path?: PropertyKey[] }[] }) =>
    payload.issues.every((iss) => !campos.includes(String(iss.path?.[0])));

export const esquema = z
  .object({
    origen: z.string().min(1, "Elige la ciudad de origen."),
    destino: z.string().min(1, "Elige la ciudad de destino."),
    fecha_salida: z.string(),
    hora_salida: z.string().regex(/^\d{2}:\d{2}$/, "Escribe la hora de salida, por ejemplo 06:00."),
    precio_economica: precio("Escribe el precio de económica, en pesos."),
    precio_primera: precio("Escribe el precio de primera, en pesos."),
    repite: z.boolean(),
    dias: z.array(z.enum(DIAS.map((d) => d.value))),
    desde: z.string(),
    hasta: z.string(),
  })
  // IU-07: cada regla cruzada corre aunque otra tenga error, salvo que alguno de sus propios
  // campos haya fallado. Así, al salir de un campo, su error aparece sin esperar al resto.
  .refine((d) => !(d.origen && d.origen === d.destino), {
    message: "El destino debe ser distinto del origen.",
    path: ["destino"],
    when: sinProblemasEn("origen", "destino"),
  })
  .superRefine(
    (d, ctx) => {
      if (d.repite) return;
      if (!d.fecha_salida)
        ctx.addIssue({
          code: "custom",
          path: ["fecha_salida"],
          message: "Escribe la fecha de salida.",
        });
      else if (d.fecha_salida < hoy())
        ctx.addIssue({
          code: "custom",
          path: ["fecha_salida"],
          message: "La fecha de salida no puede ser pasada.",
        });
    },
    { when: sinProblemasEn("fecha_salida") },
  )
  .superRefine(
    (d, ctx) => {
      if (d.repite && d.dias.length === 0)
        ctx.addIssue({
          code: "custom",
          path: ["dias"],
          message: "Elige al menos un día de la semana.",
        });
    },
    { when: sinProblemasEn("dias") },
  )
  .superRefine(
    (d, ctx) => {
      if (d.repite && !d.desde)
        ctx.addIssue({
          code: "custom",
          path: ["desde"],
          message: "Escribe desde qué fecha se repite.",
        });
    },
    { when: sinProblemasEn("desde") },
  )
  .superRefine(
    (d, ctx) => {
      if (!d.repite) return;
      if (!d.hasta)
        ctx.addIssue({
          code: "custom",
          path: ["hasta"],
          message: "Escribe hasta qué fecha se repite.",
        });
      else if (d.desde && d.hasta < d.desde)
        ctx.addIssue({
          code: "custom",
          path: ["hasta"],
          message: "La fecha final no puede ser anterior a la inicial.",
        });
      else if (d.hasta > maximoHasta())
        ctx.addIssue({ code: "custom", path: ["hasta"], message: "Máximo 12 meses desde hoy." });
    },
    { when: sinProblemasEn("hasta") },
  );

export type Entrada = z.input<typeof esquema>;
export type Datos = z.output<typeof esquema>;

export const VACIO: Entrada = {
  origen: "",
  destino: "",
  fecha_salida: "",
  hora_salida: "",
  precio_economica: "",
  precio_primera: "",
  repite: false,
  dias: [],
  desde: "",
  hasta: "",
};

/** Campo del servidor → campo del formulario. */
export const CAMPOS_API: Record<string, FieldPath<Entrada>> = {
  origen: "origen",
  destino: "destino",
  fecha_salida: "fecha_salida",
  hora_salida: "hora_salida",
  precio_economica: "precio_economica",
  precio_primera: "precio_primera",
  dias_semana: "dias",
  desde: "desde",
  hasta: "hasta",
};

type Base = Omit<VueloEntrada, "fecha_salida">;

const base = (d: Datos): Base => ({
  origen: d.origen,
  destino: d.destino,
  hora_salida: d.hora_salida,
  precio_economica: d.precio_economica,
  precio_primera: d.precio_primera,
});

export const aEntradaApi = (d: Datos): VueloEntrada => ({
  ...base(d),
  fecha_salida: d.fecha_salida,
});

export const aSerieApi = (d: Datos): SerieEntrada => ({
  ...base(d),
  dias_semana: d.dias as Dia[],
  desde: d.desde,
  hasta: d.hasta,
});
