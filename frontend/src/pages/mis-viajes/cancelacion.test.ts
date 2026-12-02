import { calcularSeleccion } from "./cancelacion";
import { vistaM2Z6RD } from "./datos-prueba";

const elegir = (...ids: number[]) => new Set(ids);

describe("calcularSeleccion (HU-34)", () => {
  it("sin elegir nada no se cancela ni se reembolsa nada", () => {
    const s = calcularSeleccion(vistaM2Z6RD(), elegir());

    expect(s.aCancelar.size).toBe(0);
    expect(s.total).toBe(0);
    expect(s.enviar).toEqual([]);
    expect(s.menoresSolos).toBeNull();
  });

  it("cancelar una ida arrastra el regreso de ese viajero y suma los dos valores", () => {
    const s = calcularSeleccion(vistaM2Z6RD(), elegir(91410));

    expect([...s.aCancelar].sort()).toEqual([91410, 91411]);
    expect([...s.arrastrados]).toEqual([91411]);
    expect(s.total).toBe(4_200_000);
    expect(s.cancelaIda).toBe(true);
    expect(s.enviar).toEqual([91410]);
  });

  it("cancelar a un adulto y a un menor en la ida envía solo los elegidos y reembolsa todo", () => {
    const s = calcularSeleccion(vistaM2Z6RD(), elegir(91430, 91410));

    expect(s.total).toBe(8_400_000);
    expect(s.enviar).toEqual([91410, 91430]);
    expect(s.menoresSolos).toBeNull();
  });

  it("deja a un menor sin adulto en dos vuelos: lo bloquea con el texto del contrato", () => {
    const s = calcularSeleccion(vistaM2Z6RD(), elegir(91410, 91420));

    expect(s.menoresSolos).toContain("Tomás Gómez Ríos es menor de edad y se quedaría");
    expect(s.menoresSolos).toContain("los vuelos STA-00208 y STA-00209");
    expect(s.menoresSolos).toMatch(
      /Cancela también a los menores o deja a un adulto en el vuelo\.$/,
    );
  });

  it("nombra a varios menores y a un solo vuelo en plural y singular", () => {
    const vista = vistaM2Z6RD();
    vista.tiquetes = vista.tiquetes.map((t) =>
      t.tiquete_id === 91420 || t.tiquete_id === 91421 ? { ...t, menor: true } : t,
    );

    // Solo Laura (adulta) viaja con Marta y Tomás (menores): al cancelarla quedan solos.
    const s = calcularSeleccion(vista, elegir(91410));

    expect(s.menoresSolos).toContain("Marta Ríos Salazar y Tomás Gómez Ríos son menores de edad");
    expect(s.menoresSolos).toContain(
      "se quedarían sin un adulto en los vuelos STA-00208 y STA-00209",
    );
  });

  it("cancelar solo el regreso de un viajero no toca su ida", () => {
    const s = calcularSeleccion(vistaM2Z6RD(), elegir(91421));

    expect([...s.aCancelar]).toEqual([91421]);
    expect(s.cancelaIda).toBe(false);
    expect(s.total).toBe(1_750_000);
    expect(s.enviar).toEqual([91421]);
  });

  it("un elegido que dejó de ser cancelable se ignora al enviar y al sumar", () => {
    const vista = vistaM2Z6RD();
    vista.tiquetes = vista.tiquetes.map((t) =>
      t.tiquete_id === 91410
        ? { ...t, cancelable: false, motivo_no_cancelable: "checkin" as const }
        : t,
    );

    const s = calcularSeleccion(vista, elegir(91410, 91420));

    expect(s.enviar).toEqual([91420]);
    expect(s.total).toBe(4_200_000);
  });

  it("al regreso ya elegido se suma la ida: el regreso entra solo por arrastre y no se envía", () => {
    const s = calcularSeleccion(vistaM2Z6RD(), elegir(91411, 91410));

    expect(s.enviar).toEqual([91410]);
    expect(s.total).toBe(4_200_000);
  });

  it("cuenta con qué adultos sigue viajando el menor que no se cancela", () => {
    const s = calcularSeleccion(vistaM2Z6RD(), elegir(91410));

    expect(s.acompanantes.get(91430)).toEqual(["Marta"]);
    expect(s.acompanantes.get(91431)).toEqual(["Marta"]);
  });

  it("no deja elegir una ida cuyo regreso ya tiene check-in y dice por qué", () => {
    const vista = vistaM2Z6RD();
    vista.tiquetes = vista.tiquetes.map((t) =>
      t.tiquete_id === 91411
        ? { ...t, cancelable: false, motivo_no_cancelable: "checkin" as const }
        : t,
    );

    const s = calcularSeleccion(vista, elegir(91410, 91420));

    expect(s.bloqueadosPorRegreso.get(91410)).toBe(
      "No se puede cancelar: el regreso ya tiene check-in.",
    );
    expect(s.bloqueadosPorRegreso.has(91420)).toBe(false);
    // Solo Marta cuenta: Laura no se envía, no suma y no arrastra su regreso.
    expect(s.enviar).toEqual([91420]);
    expect(s.aCancelar.has(91411)).toBe(false);
    expect(s.total).toBe(4_200_000);
  });

  it("explica el motivo cuando el regreso está fuera de plazo o pendiente de decisión", () => {
    const vista = vistaM2Z6RD();
    vista.tiquetes = vista.tiquetes.map((t) => {
      if (t.tiquete_id === 91411)
        return { ...t, cancelable: false, motivo_no_cancelable: "fuera_de_plazo" as const };
      if (t.tiquete_id === 91421)
        return { ...t, cancelable: false, motivo_no_cancelable: "pendiente_decision" as const };
      return t;
    });

    const s = calcularSeleccion(vista, elegir(91410, 91420));

    expect(s.bloqueadosPorRegreso.get(91410)).toBe(
      "No se puede cancelar: el plazo para cancelar el regreso ya cerró.",
    );
    expect(s.bloqueadosPorRegreso.get(91420)).toBe(
      "No se puede cancelar: el regreso está pendiente de decisión.",
    );
    expect(s.enviar).toEqual([]);
    expect(s.total).toBe(0);
  });
});
