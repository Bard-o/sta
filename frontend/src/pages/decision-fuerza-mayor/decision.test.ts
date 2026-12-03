import { ApiError } from "@/api/client";
import type { TiqueteDecision } from "./api";
import {
  aEntrada,
  eleccionDe,
  erroresDelServidor,
  textoMotivo,
  tiempoRestante,
  validar,
} from "./decision";

const vuelo = (id: number, salida = "2027-04-11T03:00:00Z") =>
  ({
    id,
    codigo: `STA-00${id}`,
    tipo: "internacional",
    estado: "programado",
    origen: { codigo: "BOG", nombre: "Bogotá", zona_horaria: "America/Bogota" },
    destino: { codigo: "MAD", nombre: "Madrid", zona_horaria: "Europe/Madrid" },
    salida,
    llegada: salida,
    duracion_minutos: 600,
  }) as unknown as TiqueteDecision["vuelo"];

const ida: TiqueteDecision = {
  tiquete_id: 91110,
  viajero_id: 9111,
  nombres: "Laura",
  apellidos: "Gómez Ríos",
  clase: "primera",
  silla: "2A",
  numero_silla: 6,
  valor_pagado: 6_900_000,
  vuelo: vuelo(201),
  fuerza_mayor: { motivo: "protesta", detalle: null, cancelado_en: "2026-12-02T07:00:00Z" },
  decidir_hasta: "2026-12-04T07:00:00Z",
  regreso: { tiquete_id: 91111, vuelo: vuelo(204), valor_pagado: 3_900_000 },
  alternativas: [
    { vuelo: vuelo(202), disponibles: 6, compatible_con_regreso: true },
    { vuelo: vuelo(205), disponibles: 40, compatible_con_regreso: false },
  ],
};
const sinAlternativas: TiqueteDecision = {
  ...ida,
  tiquete_id: 91210,
  regreso: null,
  alternativas: [],
};

describe("S21 · reglas de la decisión (HU-33)", () => {
  it("RF-20: dice el motivo con su detalle; con «otro», solo el detalle", () => {
    expect(textoMotivo({ motivo: "huelga", detalle: null, cancelado_en: "" })).toBe("huelga");
    expect(textoMotivo({ motivo: "protesta", detalle: "Cerró El Dorado.", cancelado_en: "" })).toBe(
      "protesta. Cerró El Dorado.",
    );
    expect(textoMotivo({ motivo: "otro", detalle: "Ceniza volcánica.", cancelado_en: "" })).toBe(
      "Ceniza volcánica.",
    );
  });

  it("RF-20: el tiempo que queda para decidir, en horas y minutos", () => {
    const ahora = Date.parse("2026-12-02T14:00:00Z");
    expect(tiempoRestante("2026-12-04T07:00:00Z", ahora)).toBe("41 h");
    expect(tiempoRestante("2026-12-02T14:59:30Z", ahora)).toBe("59 min");
    expect(tiempoRestante("2026-12-02T16:30:00Z", ahora)).toBe("2 h 30 min");
    expect(tiempoRestante("2026-12-02T14:00:20Z", ahora)).toBe("menos de 1 min");
  });

  it("sin vuelos alternativos el reembolso ya viene elegido y la reubicación no se puede pedir", () => {
    expect(eleccionDe(sinAlternativas, undefined).opcion).toBe("reembolso");
    expect(
      eleccionDe(sinAlternativas, { opcion: "reubicacion", vueloId: 202, conservarRegreso: null })
        .opcion,
    ).toBeNull();
  });

  it("descarta el vuelo elegido si ya no está entre las alternativas", () => {
    const e = eleccionDe(ida, { opcion: "reubicacion", vueloId: 203, conservarRegreso: true });
    expect(e.vueloId).toBeNull();
  });

  it("pide la opción, el vuelo de la reubicación y si conserva el regreso", () => {
    expect(validar([ida], {})).toEqual({
      91110: {
        opcion: "Elige reembolso o reubicación.",
        regreso: "Indica si conservas el regreso.",
      },
    });
    expect(
      validar([ida], { 91110: { opcion: "reubicacion", vueloId: null, conservarRegreso: false } }),
    ).toEqual({ 91110: { vuelo: "Elige el vuelo de la reubicación." } });
    expect(validar([sinAlternativas], {})).toEqual({});
  });

  it("no deja conservar el regreso con un vuelo que llega después de su salida", () => {
    const e = { opcion: "reubicacion" as const, vueloId: 205, conservarRegreso: true };
    expect(validar([ida], { 91110: e })).toEqual({
      91110: { vuelo: "Este vuelo llega después de la salida de tu regreso." },
    });
    expect(validar([ida], { 91110: { ...e, conservarRegreso: false } })).toEqual({});
  });

  it("envía una decisión por tiquete, con el vuelo solo al reubicar y el regreso solo en la ida", () => {
    expect(
      aEntrada([ida, sinAlternativas], {
        91110: { opcion: "reubicacion", vueloId: 202, conservarRegreso: true },
      }),
    ).toEqual({
      decisiones: [
        { tiquete_id: 91110, opcion: "reubicacion", vuelo_id: 202, conservar_regreso: true },
        { tiquete_id: 91210, opcion: "reembolso", vuelo_id: null, conservar_regreso: null },
      ],
    });
  });

  it("reparte los campos del servidor entre los tiquetes enviados", () => {
    const enviados = aEntrada([sinAlternativas, ida], {
      91110: { opcion: "reubicacion", vueloId: 205, conservarRegreso: true },
    });
    const error = new ApiError(422, {
      codigo: "alternativa_invalida",
      mensaje: "El vuelo elegido no sirve para reubicar el tiquete.",
      campos: { "decisiones.1.vuelo_id": "Este vuelo llega después de la salida de tu regreso." },
    });
    expect(erroresDelServidor(error, enviados)).toEqual({
      91110: { vuelo: "Este vuelo llega después de la salida de tu regreso." },
    });
    expect(erroresDelServidor(new Error("red"), enviados)).toEqual({});
  });
});
