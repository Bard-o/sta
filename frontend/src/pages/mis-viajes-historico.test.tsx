import { screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { MisViajesPage } from "@/pages/mis-viajes";
import {
  acciones,
  ciudad,
  compra,
  enMinutos,
  ok,
  reserva,
  SIN_ACCIONES,
  VENCIDA,
  viajero,
  VUELO_131,
} from "@/pages/mis-viajes/datos-prueba";
import { responderApi } from "@/test/api";
import { renderRutas } from "@/test/render";

const MIS_VIAJES = "GET /api/v1/mis-viajes";
const MONEDERO = "GET /api/v1/monedero";

const rutas = [
  { path: "/mis-viajes", element: <MisViajesPage /> },
  { path: "/mis-viajes/compras/:compraId/decision", element: <p>S21 Decisión</p> },
  { path: "/mis-viajes/compras/:compraId/check-in", element: <p>S25 Check-in</p> },
  { path: "/check-in/sillas/:tiqueteId", element: <p>S26 Sillas</p> },
];

const abrir = (url: string) => renderRutas(rutas, url);
const consultas = () =>
  vi
    .mocked(fetch)
    .mock.calls.map(([r]) => new URL((r as Request).url))
    .filter((u) => u.pathname === "/api/v1/mis-viajes");
const ultima = () => consultas().at(-1)!.searchParams;
const saldo = { status: 200, body: { saldo: 1_000_000 } };
const tarjeta = async (nombre: string) =>
  within(await screen.findByRole("group", { name: nombre }));
const llamadas = (metodo: string, ruta: string) =>
  vi
    .mocked(fetch)
    .mock.calls.map(([r]) => r as Request)
    .filter((r) => r.method === metodo && new URL(r.url).pathname === ruta);

describe("S19 · Mis viajes: histórico y filtros (HU-36)", () => {
  it("HU-36: filtra las compras por estado: activas, canceladas, realizadas, reembolsadas y reubicadas", async () => {
    responderApi({ [MIS_VIAJES]: ok([compra()]), [MONEDERO]: saldo });
    abrir("/mis-viajes?tipo=compra");
    const estado = await screen.findByLabelText("Estado de la compra");

    expect(
      within(estado)
        .getAllByRole("option")
        .map((o) => o.textContent),
    ).toEqual(["Todas", "Activas", "Canceladas", "Realizadas", "Reembolsadas", "Reubicadas"]);
    expect(screen.queryByRole("button", { name: "Vigentes" })).toBeNull();
    for (const valor of ["activa", "cancelada", "realizada", "reembolsada", "reubicada"]) {
      await userEvent.selectOptions(estado, valor);
      await waitFor(() => expect(ultima().get("estado")).toBe(valor));
      expect(ultima().get("tipo")).toBe("compra");
    }
  });

  it("HU-36: filtra las reservas por vigentes, pagadas, vencidas y canceladas", async () => {
    responderApi({ [MIS_VIAJES]: ok([reserva()]), [MONEDERO]: saldo });
    abrir("/mis-viajes?tipo=reserva");
    await screen.findByText("RES H4N8WQ");

    for (const [chip, valor] of [
      ["Vigentes", "vigente"],
      ["Pagadas", "pagada"],
      ["Vencidas", "vencida"],
      ["Canceladas", "cancelada"],
    ]) {
      await userEvent.click(screen.getByRole("button", { name: chip }));
      await waitFor(() => expect(ultima().get("estado")).toBe(valor));
      expect(ultima().get("tipo")).toBe("reserva");
    }
  });

  it("HU-36: filtrar por vencidas muestra solo las reservas vencidas", async () => {
    responderApi({
      [MIS_VIAJES]: (url: URL) =>
        ok(url.searchParams.get("estado") === "vencida" ? [VENCIDA] : [reserva(), VENCIDA]),
      [MONEDERO]: saldo,
    });
    abrir("/mis-viajes?tipo=reserva");
    await screen.findByRole("group", { name: "Reserva H4N8WQ" });

    await userEvent.click(screen.getByRole("button", { name: "Vencidas" }));

    await waitFor(() => expect(screen.queryByRole("group", { name: "Reserva H4N8WQ" })).toBeNull());
    expect(screen.getByRole("group", { name: "Reserva B3M9TA" })).toBeVisible();
  });

  it("HU-36: filtra por fecha con el mes de salida en compras también", async () => {
    responderApi({ [MIS_VIAJES]: ok([compra()]), [MONEDERO]: saldo });
    abrir("/mis-viajes?tipo=compra");
    await screen.findByText("COMPRA R5T2LM");

    await userEvent.selectOptions(screen.getByLabelText("Mes de salida"), "2027-04");

    await waitFor(() => expect(ultima().get("desde")).toBe("2027-04-01"));
    expect(ultima().get("hasta")).toBe("2027-04-30");
    expect(ultima().get("tipo")).toBe("compra");
  });

  it("HU-36: el estado de la dirección se lee si es del tipo y se ignora si no lo es", async () => {
    responderApi({ [MIS_VIAJES]: ok([compra()]), [MONEDERO]: saldo });
    abrir("/mis-viajes?tipo=compra&estado=reubicada");

    expect(await screen.findByLabelText("Estado de la compra")).toHaveValue("reubicada");
    expect(ultima().get("estado")).toBe("reubicada");
  });

  it("HU-36: un estado que no es de compras (vencida) no filtra las compras", async () => {
    responderApi({ [MIS_VIAJES]: ok([compra()]), [MONEDERO]: saldo });
    abrir("/mis-viajes?tipo=compra&estado=vencida");

    expect(await screen.findByLabelText("Estado de la compra")).toHaveValue("");
    expect(ultima().has("estado")).toBe(false);
  });
});

describe("S19 · Mis viajes: estado, detalle y acciones de cada compra (HU-36)", () => {
  it("HU-36: una compra cancelada muestra la fecha de cancelación y el valor reembolsado", async () => {
    responderApi({
      [MIS_VIAJES]: ok([
        compra({
          id: 918,
          codigo: "Q8W2RT",
          estado: "cancelada",
          cancelada_en: "2026-09-21T15:15:00Z",
          total: 185_000,
          total_reembolsado: 185_000,
          viajeros: [
            viajero(9181, "Camilo", "Ríos", [
              [
                0,
                "9A",
                185_000,
                "cancelado",
                { cancelado_en: "2026-09-21T15:15:00Z", valor_reembolsado: 185_000 },
              ],
            ]),
          ],
        }),
      ]),
      [MONEDERO]: saldo,
    });
    abrir("/mis-viajes?tipo=compra");

    const c = await tarjeta("Compra Q8W2RT");
    expect(await c.findByText("Cancelada")).toBeVisible();
    expect(
      c.getByText("Cancelada el 21/09/2026 10:15. Reembolsamos $ 185.000 a tu monedero."),
    ).toBeVisible();
    expect(c.getByText("Cancelado")).toBeVisible();
    expect(c.queryByRole("button", { name: /^Cancelar tiquetes/ })).toBeNull();
  });

  it("HU-36: el detalle de una compra muestra vuelos, viajeros, clase, sillas, valores pagados y código de reserva", async () => {
    responderApi({
      [MIS_VIAJES]: ok([compra()]),
      [MONEDERO]: saldo,
      "GET /api/v1/compras/71": { status: 200, body: compra() },
    });
    abrir("/mis-viajes?tipo=compra");
    const c = await tarjeta("Compra R5T2LM");
    expect(llamadas("GET", "/api/v1/compras/71")).toHaveLength(0);

    const boton = await c.findByRole("button", { name: /^Ver detalle/ });
    expect(boton).toHaveAttribute("aria-expanded", "false");
    await userEvent.click(boton);

    const tabla = within(await c.findByRole("table", { name: /Tiquetes de la compra R5T2LM/ }));
    const fila = within(tabla.getByRole("row", { name: /Camilo Ríos/ }));
    expect(fila.getByText("STA-00131 · PEI → BOG · 15/04/2027 06:00")).toBeVisible();
    expect(fila.getByText("Económica")).toBeVisible();
    expect(fila.getByText("12A")).toBeVisible();
    expect(fila.getByText("$ 262.500")).toBeVisible();
    expect(fila.getByText("Comprado")).toBeVisible();
    expect(c.getByText(/Código de reserva:/)).toHaveTextContent("Código de reserva: R5T2LM");
    expect(c.getByText("Total pagado $ 525.000")).toBeVisible();
    await waitFor(() => expect(llamadas("GET", "/api/v1/compras/71")).toHaveLength(1));

    const ocultar = c.getByRole("button", { name: /^Ocultar detalle/ });
    expect(ocultar).toHaveAttribute("aria-expanded", "true");
    await userEvent.click(ocultar);
    expect(c.queryByRole("table")).toBeNull();
    expect(c.getByRole("button", { name: /^Ver detalle/ })).toHaveAttribute(
      "aria-expanded",
      "false",
    );
  });

  it("HU-36: el detalle de una reserva sale de GET /reservas/{id}", async () => {
    responderApi({
      [MIS_VIAJES]: ok([reserva()]),
      [MONEDERO]: saldo,
      "GET /api/v1/reservas/41": { status: 200, body: reserva() },
    });
    abrir("/mis-viajes?tipo=reserva");
    const r = await tarjeta("Reserva H4N8WQ");

    await userEvent.click(await r.findByRole("button", { name: /^Ver detalle/ }));

    const tabla = within(await r.findByRole("table", { name: /Tiquetes de la reserva H4N8WQ/ }));
    expect(tabla.getAllByText("Reservado")).toHaveLength(3);
    expect(r.getByText("Por pagar $ 787.500")).toBeVisible();
    await waitFor(() => expect(llamadas("GET", "/api/v1/reservas/41")).toHaveLength(1));
  });

  it("HU-36: una compra reubicada muestra el vuelo cancelado y el nuevo", async () => {
    const cancelado = {
      ...VUELO_131,
      id: 211,
      codigo: "STA-00211",
      estado: "cancelado" as const,
      destino: ciudad("MDE", "Medellín"),
    };
    const nuevo = {
      ...cancelado,
      id: 212,
      codigo: "STA-00212",
      estado: "programado" as const,
      salida: "2027-04-17T11:00:00Z",
      llegada: "2027-04-17T11:45:00Z",
    };
    responderApi({
      [MIS_VIAJES]: ok([
        compra({
          id: 920,
          codigo: "U2B6KM",
          estado: "reubicada",
          total: 320_000,
          tramos: [
            { vuelo: cancelado, orden: 0, reemplaza_tramo: null },
            { vuelo: nuevo, orden: 0, reemplaza_tramo: 0 },
          ],
          viajeros: [
            viajero(9201, "Camilo", "Ríos", [
              [0, "9A", 320_000, "reubicado"],
              [1, "10C", 320_000, "comprado", { tiquete_original_id: 92010 }],
            ]),
          ],
        }),
      ]),
      [MONEDERO]: saldo,
    });
    abrir("/mis-viajes?tipo=compra");

    const c = await tarjeta("Compra U2B6KM");
    expect(await c.findByText("Reubicada")).toBeVisible();
    expect(c.getByText("Vuelo cancelado")).toBeVisible();
    expect(c.getByText("Vuelo nuevo")).toBeVisible();
    expect(c.queryByText("Ida y regreso")).toBeNull();
    expect(c.queryByText("Regreso")).toBeNull();
    const [cabecera] = c.getAllByRole("article");
    expect(within(cabecera).getByText("$ 320.000")).toBeVisible();
    expect(c.getByText("Reubicado")).toBeVisible();
    expect(c.getAllByRole("article")).toHaveLength(2);
  });

  it("HU-33: un tiquete pendiente de decisión muestra el plazo restante y lleva a S21", async () => {
    responderApi({
      [MIS_VIAJES]: ok([
        compra({
          id: 911,
          codigo: "F7M4YR",
          acciones: acciones({ decidir: true, decidir_hasta: enMinutos(41 * 60) }),
        }),
      ]),
      [MONEDERO]: saldo,
    });
    abrir("/mis-viajes?tipo=compra");

    const c = await tarjeta("Compra F7M4YR");
    expect(await c.findByText("Pendiente de decisión")).toBeVisible();
    expect(
      c.getByText(/Te quedan 1 d 17 h para decidir entre reembolso o reubicación/),
    ).toBeVisible();
    // Un solo botón primario: Decidir.
    expect(c.queryByRole("link", { name: /Hacer check-in/ })).toBeNull();

    await userEvent.click(c.getByRole("link", { name: /^Decidir/ }));

    expect(await screen.findByText("S21 Decisión")).toBeVisible();
  });

  it("HU-38: el check-in sale de acciones.checkin y lleva a S25", async () => {
    responderApi({
      [MIS_VIAJES]: (url: URL) =>
        ok([
          compra({
            acciones: url.searchParams.get("estado") ? SIN_ACCIONES : acciones({ checkin: true }),
          }),
        ]),
      [MONEDERO]: saldo,
    });
    const { router } = abrir("/mis-viajes?tipo=compra");

    const c = await tarjeta("Compra R5T2LM");
    const enlace = await c.findByRole("link", { name: /^Hacer check-in/ });
    expect(enlace).toHaveAttribute("href", "/mis-viajes/compras/71/check-in");
    expect(c.queryByRole("button", { name: /Hacer check-in/ })).toBeNull();
    expect(c.queryByText(/El check-in (abre|cerró) el/)).toBeNull();
    await userEvent.click(enlace);

    expect(await screen.findByText("S25 Check-in")).toBeVisible();
    expect(router.state.location.pathname).toBe("/mis-viajes/compras/71/check-in");
  });

  it("HU-38: con el check-in por abrir, «Hacer check-in» aparece deshabilitado con la fecha y hora de apertura", async () => {
    responderApi({
      [MIS_VIAJES]: ok([
        compra({ acciones: acciones({ checkin_abre_en: "2027-04-14T11:00:00Z" }) }),
      ]),
      [MONEDERO]: saldo,
    });
    abrir("/mis-viajes?tipo=compra");

    const c = await tarjeta("Compra R5T2LM");
    const boton = await c.findByRole("button", { name: /^Hacer check-in/ });
    const texto = "El check-in abre el 14/04/2027 a las 06:00 (hora de Colombia).";
    expect(boton).toBeDisabled();
    expect(boton).toHaveAccessibleDescription(texto);
    expect(c.getByText(texto)).toBeVisible();
    expect(c.queryByRole("link", { name: /Hacer check-in/ })).toBeNull();
  });

  it("HU-38: con el check-in cerrado, «Hacer check-in» aparece deshabilitado con la fecha y hora de cierre", async () => {
    responderApi({
      [MIS_VIAJES]: ok([
        compra({ acciones: acciones({ checkin_cierra_en: "2026-12-05T17:09:00Z" }) }),
      ]),
      [MONEDERO]: saldo,
    });
    abrir("/mis-viajes?tipo=compra");

    const c = await tarjeta("Compra R5T2LM");
    const boton = await c.findByRole("button", { name: /^Hacer check-in/ });
    const texto = "El check-in cerró el 05/12/2026 a las 12:09 (hora de Colombia).";
    expect(boton).toBeDisabled();
    expect(boton).toHaveAccessibleDescription(texto);
    expect(c.getByText(texto)).toBeVisible();
    expect(c.queryByRole("link", { name: /Hacer check-in/ })).toBeNull();
  });

  it("HU-38: si todos los viajeros ya hicieron el check-in no se ofrece la opción", async () => {
    responderApi({
      [MIS_VIAJES]: ok([
        compra({
          acciones: SIN_ACCIONES,
          viajeros: [
            viajero(7101, "Camilo", "Ríos", [[0, "12A", 262_500, "comprado", { checkin: true }]]),
          ],
        }),
      ]),
      [MONEDERO]: saldo,
    });
    abrir("/mis-viajes?tipo=compra");

    const c = await tarjeta("Compra R5T2LM");
    expect(await c.findByText("Check-in hecho")).toBeVisible();
    expect(c.queryByRole("button", { name: /Hacer check-in/ })).toBeNull();
    expect(c.queryByRole("link", { name: /Hacer check-in/ })).toBeNull();
    expect(c.queryByText(/El check-in (abre|cerró)/)).toBeNull();
  });

  it("HU-39: cambiar silla sale de acciones.cambiar_silla y lleva a S26 con el regreso a Mis viajes", async () => {
    responderApi({
      [MIS_VIAJES]: ok([
        compra({
          acciones: acciones({ cambiar_silla: true }),
          viajeros: [
            viajero(7101, "Camilo", "Ríos", [[0, "12A", 262_500, "comprado"]]),
            viajero(7102, "Lucía", "Ríos", [[0, "12B", 262_500, "comprado", { checkin: true }]]),
          ],
        }),
      ]),
      [MONEDERO]: saldo,
    });
    abrir("/mis-viajes?tipo=compra");

    const c = await tarjeta("Compra R5T2LM");
    const enlace = await c.findByRole("link", { name: /^Cambiar silla 12A/ });
    expect(enlace).toHaveAttribute(
      "href",
      "/check-in/sillas/71010?volver=%2Fmis-viajes%3Ftipo%3Dcompra",
    );
    expect(c.queryByRole("link", { name: /Cambiar silla 12B/ })).toBeNull();
    expect(c.getByText("Check-in hecho")).toBeVisible();

    await userEvent.click(enlace);

    expect(await screen.findByText("S26 Sillas")).toBeVisible();
  });

  it("las acciones salen del servidor: sin acciones no hay botones aunque haya tiquetes comprados", async () => {
    responderApi({
      [MIS_VIAJES]: ok([compra({ estado: "realizada", acciones: SIN_ACCIONES })]),
      [MONEDERO]: saldo,
    });
    abrir("/mis-viajes?tipo=compra");

    const c = await tarjeta("Compra R5T2LM");
    expect(await c.findByText("Realizada")).toBeVisible();
    expect(c.queryByRole("link", { name: /Decidir|Hacer check-in|Cambiar silla/ })).toBeNull();
    expect(c.queryByRole("button", { name: /Hacer check-in/ })).toBeNull();
    expect(c.queryByRole("button", { name: /Cancelar tiquetes/ })).toBeNull();
  });

  it("HU-39: con varios tiquetes que podrían cambiar de silla no se ofrece el enlace a ninguno", async () => {
    // El tiquete no dice cuál ya usó su cambio: con más de un candidato el enlace sería una
    // suposición del cliente.
    responderApi({
      [MIS_VIAJES]: ok([compra({ acciones: acciones({ cambiar_silla: true }) })]),
      [MONEDERO]: saldo,
    });
    abrir("/mis-viajes?tipo=compra");

    const c = await tarjeta("Compra R5T2LM");
    await c.findByText("COMPRA R5T2LM");
    expect(c.queryByRole("link", { name: /Cambiar silla/ })).toBeNull();
  });

  it("HU-33: en un trayecto completo con la ida reubicada, los pasabordos van en orden de viaje", async () => {
    const ida = { ...VUELO_131, id: 301, codigo: "STA-00301", estado: "cancelado" as const };
    const regreso = {
      ...VUELO_131,
      id: 302,
      codigo: "STA-00302",
      origen: ciudad("BOG", "Bogotá"),
      destino: ciudad("PEI", "Pereira"),
      salida: "2027-04-20T11:00:00Z",
      llegada: "2027-04-20T11:55:00Z",
    };
    const nueva = { ...VUELO_131, id: 303, codigo: "STA-00303", salida: "2027-04-16T11:00:00Z" };
    responderApi({
      [MIS_VIAJES]: ok([
        compra({
          id: 930,
          codigo: "W9R3KD",
          estado: "reubicada",
          // El vuelo alternativo va al final de `tramos` y hereda el orden de la ida.
          tramos: [
            { vuelo: ida, orden: 0, reemplaza_tramo: null },
            { vuelo: regreso, orden: 1, reemplaza_tramo: null },
            { vuelo: nueva, orden: 0, reemplaza_tramo: 0 },
          ],
          viajeros: [
            viajero(9301, "Camilo", "Ríos", [
              [0, "9A", 300_000, "reubicado"],
              [1, "9B", 250_000, "comprado"],
              [2, "10A", 300_000, "comprado", { tiquete_original_id: 93010 }],
            ]),
          ],
        }),
      ]),
      [MONEDERO]: saldo,
    });
    abrir("/mis-viajes?tipo=compra");

    const c = await tarjeta("Compra W9R3KD");
    await c.findByText("COMPRA W9R3KD");
    const pases = c.getAllByRole("article");
    expect(pases).toHaveLength(3);
    const codigos = pases.map((p) => p.querySelector(".sta-pass__code")?.textContent);
    expect(codigos).toEqual(["COMPRA W9R3KD", "STA-00303", "STA-00302"]);
    expect(within(pases[0]).getByText("Ida y regreso")).toBeVisible();
    expect(within(pases[1]).getByText("Vuelo nuevo")).toBeVisible();
    expect(within(pases[2]).getByText("Regreso")).toBeVisible();
  });

  it("al cambiar de pestaña no pinta las reservas anteriores con la tarjeta de compras", async () => {
    // Mientras llegan las compras, el listado anterior se conserva (placeholderData): cada viaje
    // se pinta con la tarjeta de su propio tipo.
    responderApi({ [MIS_VIAJES]: ok([reserva()]), [MONEDERO]: saldo });
    const base = vi.mocked(fetch).getMockImplementation()!;
    let liberar: () => void = () => {};
    const espera = new Promise<void>((resolver) => (liberar = resolver));
    vi.mocked(fetch).mockImplementation(async (input, init) => {
      const url = new URL((input as Request).url);
      if (url.pathname === "/api/v1/mis-viajes" && url.searchParams.get("tipo") === "compra") {
        await espera;
        return new Response(
          JSON.stringify({ items: [compra()], total: 1, pagina: 1, por_pagina: 20 }),
          {
            status: 200,
            headers: { "Content-Type": "application/json" },
          },
        );
      }
      return base(input, init);
    });
    abrir("/mis-viajes?tipo=reserva");
    await screen.findByRole("group", { name: "Reserva H4N8WQ" });

    await userEvent.click(screen.getByRole("button", { name: "Compras" }));

    expect(screen.queryByRole("group", { name: "Compra H4N8WQ" })).toBeNull();
    liberar();
    expect(await screen.findByRole("group", { name: "Compra R5T2LM" })).toBeVisible();
  });
});
