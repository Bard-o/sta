import { z } from "zod";
import type { Schemas } from "@/api/client";

export type TipoDocumento = Schemas["RegistroClienteEntrada"]["tipo_documento"];
export type Genero = Schemas["RegistroClienteEntrada"]["genero"];

export const TIPOS_DOCUMENTO: { value: TipoDocumento; label: string }[] = [
  { value: "CC", label: "Cédula de ciudadanía" },
  { value: "TI", label: "Tarjeta de identidad" },
  { value: "RC", label: "Registro civil" },
  { value: "CE", label: "Cédula de extranjería" },
  { value: "PA", label: "Pasaporte" },
];

export const GENEROS: { value: Genero; label: string }[] = [
  { value: "femenino", label: "Femenino" },
  { value: "masculino", label: "Masculino" },
  { value: "otro", label: "Otro" },
];

export const nombreTipoDocumento = (tipo: TipoDocumento) =>
  TIPOS_DOCUMENTO.find((t) => t.value === tipo)?.label ?? tipo;

/** Hoy como aaaa-mm-dd en la hora local de quien usa la pantalla. */
export const hoy = () => new Date().toLocaleDateString("sv-SE");

/** SUP-43: la fecha de nacimiento no puede ser de hace más de 120 años. */
export const EDAD_MAXIMA_ANOS = 120;
export const MENSAJE_EDAD_MAXIMA = "Revisa la fecha: la edad máxima es 120 años.";

const esBisiesto = (anio: number) => (anio % 4 === 0 && anio % 100 !== 0) || anio % 400 === 0;

/** Fecha de nacimiento más antigua aceptada, como aaaa-mm-dd: quien nació ese día cumple hoy
 *  exactamente 120 años (SUP-43). Si hoy es 29 de febrero y ese año no fue bisiesto, quien nació
 *  el 28 cumplió 120 ayer, así que la mínima es el 1 de marzo. Usa solo aritmética, sin `Date`,
 *  para no depender de la zona horaria. */
export function fechaMinimaNacimiento(hoyIso: string = hoy()): string {
  const [anio, mes, dia] = hoyIso.split("-").map(Number);
  const anioMinimo = anio - EDAD_MAXIMA_ANOS;
  const ajustar = mes === 2 && dia === 29 && !esBisiesto(anioMinimo);
  const mesMinimo = ajustar ? 3 : mes;
  const diaMinimo = ajustar ? 1 : dia;
  return [
    String(anioMinimo).padStart(4, "0"),
    String(mesMinimo).padStart(2, "0"),
    String(diaMinimo).padStart(2, "0"),
  ].join("-");
}

export const requerido = (mensaje: string, max = 200) =>
  z.string().trim().min(1, mensaje).max(max, `Usa como máximo ${max} caracteres.`);

/** Nombres y apellidos: deben tener letras; no se aceptan solo números o símbolos. */
export const nombrePropio = (mensaje: string) =>
  requerido(mensaje, 100).regex(
    /^($|\p{L}[\p{L} '.-]*$)/u,
    "Usa solo letras, espacios, apóstrofo o guion.",
  );

/** Teléfono opcional: 7 a 20 dígitos, espacios, +, paréntesis o guiones, con al menos 7 dígitos. */
export const telefono = z
  .string()
  .trim()
  .refine((v) => v === "" || (/^[0-9 +()-]{7,20}$/.test(v) && (v.match(/\d/g) ?? []).length >= 7), {
    message: "Escribe un teléfono válido, con al menos 7 números.",
  });

const PAIS_COLOMBIA = "CO";

/** Lugar de nacimiento del catálogo (HU-01, HU-07, HU-12): con Colombia, municipio de la
 *  DIVIPOLA; con otro país, ciudad libre. El departamento se deriva del código del municipio. */
export const lugarNacimiento = z
  .object({
    pais: z.string().trim().min(1, "Elige el país de nacimiento."),
    municipio: z.string().nullable(),
    ciudad: z.string().nullable(),
  })
  .superRefine(
    (lugar, ctx) => {
      if (lugar.pais === PAIS_COLOMBIA) {
        if (!lugar.municipio) {
          ctx.addIssue({
            code: "custom",
            path: ["municipio"],
            message: "Elige el municipio de nacimiento.",
          });
        }
        if (lugar.ciudad?.trim()) {
          ctx.addIssue({
            code: "custom",
            path: ["ciudad"],
            message: "Si naciste en Colombia, elige el municipio y deja la ciudad vacía.",
          });
        }
        return;
      }
      if (lugar.municipio) {
        ctx.addIssue({
          code: "custom",
          path: ["municipio"],
          message: "El municipio solo aplica si el país es Colombia.",
        });
      }
      const ciudad = lugar.ciudad?.trim() ?? "";
      if (!ciudad) {
        ctx.addIssue({
          code: "custom",
          path: ["ciudad"],
          message: "Escribe la ciudad de nacimiento.",
        });
      } else if (ciudad.length > 120) {
        ctx.addIssue({
          code: "custom",
          path: ["ciudad"],
          message: "Usa como máximo 120 caracteres.",
        });
      }
    },
    {
      // IU-07: la regla corre aunque otro campo del formulario tenga error; solo espera a que
      // el país (del que dependen municipio y ciudad) sea válido.
      when: (payload) => payload.issues.every((iss) => iss.path?.[0] !== "pais"),
    },
  )
  .transform((lugar) => ({
    pais: lugar.pais,
    municipio: lugar.pais === PAIS_COLOMBIA ? lugar.municipio : null,
    ciudad: lugar.pais === PAIS_COLOMBIA ? null : (lugar.ciudad?.trim() ?? null),
  }));

/** Campos que comparten el registro (HU-01) y el perfil (HU-07), con sus mensajes (IU-07). */
export const camposPersona = {
  genero: z.string().refine((v): v is Genero => GENEROS.some((g) => g.value === v), {
    message: "Elige tu género.",
  }),
  nombres: nombrePropio("Escribe tus nombres."),
  apellidos: nombrePropio("Escribe tus apellidos."),
  fecha_nacimiento: requerido("Escribe tu fecha de nacimiento.")
    .refine((v) => v <= hoy(), {
      message: "La fecha de nacimiento no puede ser futura.",
    })
    .refine((v) => v === "" || v >= fechaMinimaNacimiento(), { message: MENSAJE_EDAD_MAXIMA }),
  lugar_nacimiento: lugarNacimiento,
  direccion_facturacion: requerido("Escribe tu dirección de facturación."),
  email: z
    .string()
    .trim()
    .max(254)
    .pipe(z.email("Escribe un correo válido, por ejemplo nombre@correo.co.")),
};

/** Años cumplidos el día `fechaIso` por quien nació el `nacimientoIso` (ambos aaaa-mm-dd). Solo
 *  aritmética, sin `Date`, para no depender de la zona horaria (RF-35: la edad se calcula a la
 *  fecha del vuelo). */
export function edadEn(nacimientoIso: string, fechaIso: string): number {
  const [an, mn, dn] = nacimientoIso.split("-").map(Number);
  const [af, mf, df] = fechaIso.split("-").map(Number);
  return af - an - (mf < mn || (mf === mn && df < dn) ? 1 : 0);
}

/** Mayoría de edad: 18 años cumplidos el día del vuelo (RF-35, SUP-11). */
export const MAYORIA_DE_EDAD = 18;
