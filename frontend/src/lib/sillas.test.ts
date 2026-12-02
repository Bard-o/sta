import {
  distribucion,
  nombreDeSilla,
  numeroDeSilla,
  primeraSilla,
  totalDeSillas,
  type TipoVuelo,
} from "./sillas";

describe("Apéndice A: numeración de sillas", () => {
  it("RF-54: un vuelo nacional tiene 150 sillas y uno internacional 250", () => {
    expect(totalDeSillas("nacional")).toBe(150);
    expect(totalDeSillas("internacional")).toBe(250);
  });

  it("RF-54: la primera clase ocupa las primeras 25 (nacional) o 50 (internacional) sillas", () => {
    const [nacional] = distribucion("nacional");
    const [internacional] = distribucion("internacional");
    expect((nacional.hasta - nacional.desde + 1) * 5).toBe(25);
    expect((internacional.hasta - internacional.desde + 1) * 5).toBe(50);
  });

  it.each([
    ["nacional", "primera", 1, "1A"],
    ["nacional", "primera", 25, "5E"],
    ["nacional", "economica", 26, "6A"],
    ["nacional", "economica", 27, "6B"],
    ["nacional", "economica", 150, "30E"],
    ["internacional", "primera", 3, "1C"],
    ["internacional", "primera", 50, "10E"],
    ["internacional", "economica", 51, "11A"],
    ["internacional", "economica", 58, "11H"],
    ["internacional", "economica", 250, "30K"],
  ] as const)("%s, %s: la silla %i es %s", (tipo, clase, numero, nombre) => {
    expect(nombreDeSilla(tipo, clase, numero)).toBe(nombre);
  });

  it("la económica internacional omite la I", () => {
    const letras = Array.from({ length: 10 }, (_, i) =>
      nombreDeSilla("internacional", "economica", 51 + i).replace("11", ""),
    );
    expect(letras.join("")).toBe("ABCDEFGHJK");
  });

  it("numeroDeSilla es la inversa de nombreDeSilla para todas las sillas", () => {
    for (const tipo of ["nacional", "internacional"] as TipoVuelo[]) {
      const total = totalDeSillas(tipo);
      for (let n = 1; n <= total; n++) {
        const [primera] = distribucion(tipo);
        const clase = n < primeraSilla(tipo, "economica") ? primera.clase : "economica";
        expect(numeroDeSilla(tipo, nombreDeSilla(tipo, clase, n))).toBe(n);
      }
    }
  });

  it("numeroDeSilla rechaza nombres que no existen", () => {
    expect(numeroDeSilla("nacional", "6F")).toBeNull();
    expect(numeroDeSilla("nacional", "31A")).toBeNull();
    expect(numeroDeSilla("internacional", "11I")).toBeNull();
    expect(numeroDeSilla("internacional", "1F")).toBeNull();
    expect(numeroDeSilla("nacional", "seis")).toBeNull();
  });
});
