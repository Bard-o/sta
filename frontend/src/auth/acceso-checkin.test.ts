import {
  borrarAccesoCheckin,
  encabezadoCheckin,
  guardarAccesoCheckin,
  leerAccesoCheckin,
} from "@/auth/acceso-checkin";

beforeEach(() => sessionStorage.clear());

describe("Acceso del check-in rápido (HU-39)", () => {
  it("HU-39: manda el acceso solo para los tiquetes de su consulta", () => {
    // Convención de acceso (docs/api/iteracion-3.md): «Si llega el encabezado, manda el
    // encabezado» y con otro tiquete responde 404, así que para uno ajeno decide la sesión (#220).
    guardarAccesoCheckin("a", [1, 2]);
    expect(encabezadoCheckin(1)).toEqual({ "X-Acceso-Checkin": "a" });
    expect(encabezadoCheckin(3)).toEqual({});
  });

  it("sin acceso guardado no manda encabezado: manda la sesión", () => {
    expect(leerAccesoCheckin()).toBeNull();
    expect(encabezadoCheckin(1)).toEqual({});
  });

  it("un valor viejo o dañado se ignora", () => {
    sessionStorage.setItem("sta-checkin-acceso", "eyJ.viejo");
    expect(leerAccesoCheckin()).toBeNull();
    expect(encabezadoCheckin(1)).toEqual({});
    sessionStorage.setItem("sta-checkin-acceso", JSON.stringify({ acceso: "a", tiquete_ids: "1" }));
    expect(encabezadoCheckin(1)).toEqual({});
  });

  it("borrarAccesoCheckin lo olvida", () => {
    guardarAccesoCheckin("a", [1]);
    borrarAccesoCheckin();
    expect(leerAccesoCheckin()).toBeNull();
    expect(encabezadoCheckin(1)).toEqual({});
  });
});
