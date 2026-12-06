import {
  esRutaPermitida,
  historialParaEnviar,
  MAX_CARACTERES_HISTORIAL,
  type MensajeChat,
} from "./chatbot";

const msg = (rol: MensajeChat["rol"], texto: string, vuelos: number[] = []): MensajeChat => ({
  rol,
  texto,
  vuelos: vuelos.map((id) => ({ id }) as MensajeChat["vuelos"][number]),
  enlaces: [],
});

describe("esRutaPermitida (lista de rutas del contrato, HU-46)", () => {
  it.each([
    "/buscar",
    "/buscar?origen=PEI&destino=BOG&fecha_desde=2027-04-15&fecha_hasta=2027-04-15",
    "/buscar?clase=economica",
    "/vuelos/131",
    "/check-in",
    "/noticias",
    "/mis-viajes",
    "/monedero",
    "/muro?escribir=1",
    "/registro",
    "/login",
  ])("acepta %s", (ruta) => expect(esRutaPermitida(ruta)).toBe(true));

  it.each([
    "",
    "https://malo.example",
    "//malo.example",
    "/vuelos/0",
    "/vuelos/01",
    "/vuelos/abc",
    "/buscar?origen=<script>",
    "/buscar?otro=1",
    "/muro",
    "/muro?escribir=0",
    "/admin",
    "/login?next=/cliente",
    "javascript:alert(1)",
  ])("rechaza %j", (ruta) => expect(esRutaPermitida(ruta)).toBe(false));
});

describe("historialParaEnviar (HU-46)", () => {
  it("manda las últimas 20 entradas, de la más antigua a la más reciente", () => {
    const todas = Array.from({ length: 25 }, (_, i) =>
      msg(i % 2 ? "asistente" : "usuario", `m${i}`),
    );
    const h = historialParaEnviar(todas);
    expect(h).toHaveLength(20);
    expect(h[0].texto).toBe("m5");
    expect(h.at(-1)?.texto).toBe("m24");
  });

  it("deja fuera las más antiguas cuando los textos pasan de 8.000 caracteres", () => {
    const largo = "x".repeat(2000);
    const h = historialParaEnviar([
      msg("usuario", "vieja"),
      msg("asistente", largo),
      msg("usuario", largo),
      msg("asistente", largo),
      msg("usuario", largo),
    ]);
    expect(h.map((e) => e.texto.length)).toEqual([2000, 2000, 2000, 2000]);
    expect(h.reduce((s, e) => s + e.texto.length, 0)).toBeLessThanOrEqual(MAX_CARACTERES_HISTORIAL);
  });

  it("recorta a 2.000 caracteres el texto de una entrada", () => {
    const [e] = historialParaEnviar([msg("asistente", "y".repeat(2500))]);
    expect(e.texto).toHaveLength(2000);
  });

  it("lleva los ids de las tarjetas solo en las entradas del asistente, hasta 5", () => {
    const h = historialParaEnviar([
      msg("usuario", "busca"),
      msg("asistente", "encontré", [1, 2, 3, 4, 5, 6, 7]),
      msg("asistente", "sin tarjetas"),
    ]);
    expect(h[0]).toEqual({ rol: "usuario", texto: "busca" });
    expect(h[1]).toEqual({ rol: "asistente", texto: "encontré", vuelo_ids: [1, 2, 3, 4, 5] });
    expect(h[2]).toEqual({ rol: "asistente", texto: "sin tarjetas" });
  });
});
