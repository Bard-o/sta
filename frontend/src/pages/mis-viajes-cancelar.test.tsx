import { screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { MisViajesPage } from "@/pages/mis-viajes";
import {
  acciones,
  compra,
  compraM2Z6RD,
  error,
  ok,
  reserva,
  VUELO_210,
  vistaM2Z6RD,
} from "@/pages/mis-viajes/datos-prueba";
import { responderApi } from "@/test/api";
import { renderRutas } from "@/test/render";

const MIS_VIAJES = "GET /api/v1/mis-viajes";
const MONEDERO = "GET /api/v1/monedero";
const CANCELAR_RESERVA = "POST /api/v1/reservas/41/cancelar";

const rutas = [
  { path: "/mis-viajes", element: <MisViajesPage /> },
  { path: "/mis-viajes/compras/:compraId/decision", element: <p>S21 Decisión</p> },
];

const abrir = (url = "/mis-viajes?tipo=reserva") => renderRutas(rutas, url);
const saldo = { status: 200, body: { saldo: 1_000_000 } };

/** Las peticiones hechas con ese método a esa ruta. */
const llamadas = (metodo: string, ruta: string) =>
  vi
    .mocked(fetch)
    .mock.calls.map(([r]) => r as Request)
    .filter((r) => r.method === metodo && new URL(r.url).pathname === ruta);

const dialogoDeReserva = () =>
  screen.findByRole("dialog", { name: /¿Cancelar la reserva H4N8WQ\?/ });

describe("S19 · Cancelar una reserva (HU-35)", () => {
  it("HU-35: Cancelar reserva pide confirmación y la reserva queda Cancelada", async () => {
    let actual = reserva();
    responderApi({
      [MIS_VIAJES]: () => ok([actual]),
      [MONEDERO]: saldo,
      [CANCELAR_RESERVA]: () => {
        actual = reserva({
          estado: "cancelada",
          cancelada_en: "2027-04-02T15:00:00Z",
          vence_en: null,
          total_pendiente: 0,
        });
        return { status: 200, body: actual };
      },
    });
    abrir();

    await userEvent.click(await screen.findByRole("button", { name: /^Cancelar reserva/ }));
    const dialogo = within(await dialogoDeReserva());
    expect(dialogo.getByText(/No hay cobro ni reembolso porque no la pagaste/)).toBeVisible();
    expect(dialogo.getByText(/Se liberan las sillas de 3 viajeros/)).toBeVisible();
    expect(llamadas("POST", "/api/v1/reservas/41/cancelar")).toHaveLength(0);

    await userEvent.click(dialogo.getByRole("button", { name: "Cancelar reserva" }));

    await waitFor(() => expect(screen.queryByRole("dialog")).toBeNull());
    expect(llamadas("POST", "/api/v1/reservas/41/cancelar")).toHaveLength(1);
    const tarjeta = within(await screen.findByRole("group", { name: "Reserva H4N8WQ" }));
    expect(await tarjeta.findByText("Cancelada")).toBeVisible();
    expect(tarjeta.getByText("Cancelada el 02/04/2027 10:00.")).toBeVisible();
    expect(screen.queryByRole("button", { name: /Cancelar reserva/ })).toBeNull();
    expect(screen.queryByRole("button", { name: /Pagar/ })).toBeNull();
  });

  it("HU-35: Volver no cancela la reserva", async () => {
    responderApi({ [MIS_VIAJES]: ok([reserva()]), [MONEDERO]: saldo });
    abrir();

    await userEvent.click(await screen.findByRole("button", { name: /^Cancelar reserva/ }));
    await userEvent.click(within(await dialogoDeReserva()).getByRole("button", { name: "Volver" }));

    await waitFor(() => expect(screen.queryByRole("dialog")).toBeNull());
    expect(llamadas("POST", "/api/v1/reservas/41/cancelar")).toHaveLength(0);
    expect(screen.getByText("Vigente")).toBeVisible();
  });

  it("HU-35: el reserva_no_vigente del servidor se muestra con su mensaje", async () => {
    let actual = reserva();
    responderApi({
      [MIS_VIAJES]: () => ok([actual]),
      [MONEDERO]: saldo,
      [CANCELAR_RESERVA]: () => {
        actual = reserva({
          estado: "vencida",
          vence_en: "2027-04-01T14:02:00Z",
          total_pendiente: 0,
        });
        return error(
          409,
          "reserva_no_vigente",
          "La reserva ya no está vigente: venció, se canceló o ya está pagada.",
        );
      },
    });
    abrir();

    await userEvent.click(await screen.findByRole("button", { name: /^Cancelar reserva/ }));
    const dialogo = within(await dialogoDeReserva());
    await userEvent.click(dialogo.getByRole("button", { name: "Cancelar reserva" }));

    expect(await dialogo.findByText(/La reserva ya no está vigente/)).toBeVisible();
    expect(dialogo.queryByRole("button", { name: "Cancelar reserva" })).toBeNull();
    expect(dialogo.getByRole("button", { name: "Volver" })).toBeVisible();
    await waitFor(() => expect(screen.getByText("Vencida")).toBeInTheDocument());
  });

  it("HU-35: una reserva sin acciones.cancelar no ofrece cancelar", async () => {
    responderApi({
      [MIS_VIAJES]: ok([reserva({ acciones: acciones({ pagar: true }) })]),
      [MONEDERO]: saldo,
    });
    abrir();

    expect(await screen.findByRole("button", { name: /Pagar 3 viajeros/ })).toBeVisible();
    expect(screen.queryByRole("button", { name: /Cancelar reserva/ })).toBeNull();
  });

  it("HU-35: cancelar una reserva pagada en parte avisa que la compra sigue", async () => {
    responderApi({ [MIS_VIAJES]: ok([reserva({ compra_id: 917 })]), [MONEDERO]: saldo });
    abrir();

    await userEvent.click(await screen.findByRole("button", { name: /^Cancelar reserva/ }));

    expect(
      within(await dialogoDeReserva()).getByText(
        "Los viajeros que ya pagaste siguen en su compra.",
      ),
    ).toBeVisible();
  });
});

const VISTA = "GET /api/v1/compras/914/cancelacion";
const CANCELAR_COMPRA = "POST /api/v1/compras/914/cancelar";

const abrirCompras = () => abrir("/mis-viajes?tipo=compra");
const dialogoDeCompra = () =>
  screen.findByRole("dialog", { name: /¿Cancelar tiquetes de la compra M2Z6RD\?/ });
const abrirDialogo = async () => {
  await userEvent.click(
    await screen.findByRole("button", { name: "Cancelar tiquetes de la compra M2Z6RD" }),
  );
  return within(await dialogoDeCompra());
};
// El nombre de la casilla es el de toda su fila (incluye el motivo): se ancla al nombre.
const casilla = (dialogo: ReturnType<typeof within>, grupo: RegExp, nombre: string) =>
  within(dialogo.getByRole("group", { name: grupo })).getByRole("checkbox", {
    name: new RegExp(`^${nombre}`),
  });
const botonCancelar = (dialogo: ReturnType<typeof within>, nombre: string | RegExp) =>
  dialogo.getByRole("button", { name: nombre });

describe("S20 · Cancelar tiquetes de una compra (HU-34)", () => {
  it("HU-34: el diálogo dice hasta cuándo se puede cancelar en hora local y el total cambia al marcar o desmarcar", async () => {
    responderApi({
      [MIS_VIAJES]: ok([compraM2Z6RD()]),
      [MONEDERO]: saldo,
      [VISTA]: { status: 200, body: vistaM2Z6RD() },
    });
    abrirCompras();

    const dialogo = await abrirDialogo();

    expect(await dialogo.findByText(/Puedes cancelar hasta el/)).toHaveTextContent(
      "Puedes cancelar hasta el 23/04/2027 a las 19:00 (hora de Bogotá).",
    );
    expect(
      dialogo.getByText(
        "Trayecto completo: Bogotá → Madrid (23/04/2027 22:00) y Madrid → Cartagena (01/05/2027 17:00).",
      ),
    ).toBeVisible();
    expect(dialogo.getByText("$ 0")).toBeVisible();
    expect(botonCancelar(dialogo, "Cancelar tiquetes")).toBeDisabled();

    await userEvent.click(casilla(dialogo, /^Ida/, "Laura"));
    expect(dialogo.getByText("$ 4.200.000")).toBeVisible();
    expect(botonCancelar(dialogo, "Cancelar 1 tiquete")).toBeEnabled();

    await userEvent.click(casilla(dialogo, /^Ida/, "Tomás"));
    expect(dialogo.getByText("$ 8.400.000")).toBeVisible();
    expect(botonCancelar(dialogo, "Cancelar 2 tiquetes")).toBeEnabled();

    await userEvent.click(casilla(dialogo, /^Ida/, "Tomás"));
    await userEvent.click(casilla(dialogo, /^Ida/, "Laura"));
    expect(dialogo.getByText("$ 0")).toBeVisible();
  });

  it("HU-34: al cancelar la ida avisa que también se cancela el regreso", async () => {
    responderApi({
      [MIS_VIAJES]: ok([compraM2Z6RD()]),
      [MONEDERO]: saldo,
      [VISTA]: { status: 200, body: vistaM2Z6RD() },
    });
    abrirCompras();
    const dialogo = await abrirDialogo();
    await dialogo.findByRole("group", { name: /^Ida/ });
    expect(dialogo.queryByText(/Estás cancelando la ida/)).toBeNull();

    await userEvent.click(casilla(dialogo, /^Ida/, "Laura"));

    expect(
      dialogo.getByText("Estás cancelando la ida: también se cancela el regreso de esos viajeros."),
    ).toBeVisible();
    const regreso = casilla(dialogo, /^Regreso/, "Laura");
    expect(regreso).toBeChecked();
    expect(regreso).toBeDisabled();
    expect(dialogo.getByText("Se cancela con la ida.")).toBeVisible();
  });

  it("HU-34: se puede cancelar solo el regreso", async () => {
    responderApi({
      [MIS_VIAJES]: ok([compraM2Z6RD()]),
      [MONEDERO]: saldo,
      [VISTA]: { status: 200, body: vistaM2Z6RD() },
      [CANCELAR_COMPRA]: {
        status: 200,
        body: { compra: compraM2Z6RD(), tiquetes_cancelados: [91421], reembolsado: 1_750_000 },
      },
    });
    abrirCompras();
    const dialogo = await abrirDialogo();
    await dialogo.findByRole("group", { name: /^Regreso/ });

    await userEvent.click(casilla(dialogo, /^Regreso/, "Marta"));

    expect(dialogo.queryByText(/Estás cancelando la ida/)).toBeNull();
    expect(dialogo.getByText("$ 1.750.000")).toBeVisible();
    await userEvent.click(botonCancelar(dialogo, "Cancelar 1 tiquete"));
    await waitFor(() => expect(llamadas("POST", "/api/v1/compras/914/cancelar")).toHaveLength(1));
    expect(await llamadas("POST", "/api/v1/compras/914/cancelar")[0].clone().json()).toEqual({
      tiquete_ids: [91421],
    });
  });

  it("HU-34: cancelar envía los elegidos, reembolsa y recarga el listado y el monedero", async () => {
    let actual = compraM2Z6RD();
    responderApi({
      [MIS_VIAJES]: () => ok([actual]),
      [MONEDERO]: saldo,
      [VISTA]: { status: 200, body: vistaM2Z6RD() },
      [CANCELAR_COMPRA]: () => {
        actual = compraM2Z6RD({ total_reembolsado: 8_400_000 });
        return {
          status: 200,
          body: {
            compra: actual,
            tiquetes_cancelados: [91410, 91411, 91430, 91431],
            reembolsado: 8_400_000,
          },
        };
      },
    });
    abrirCompras();
    const dialogo = await abrirDialogo();
    await dialogo.findByRole("group", { name: /^Ida/ });
    await userEvent.click(casilla(dialogo, /^Ida/, "Laura"));
    await userEvent.click(casilla(dialogo, /^Ida/, "Tomás"));
    const monederoAntes = llamadas("GET", "/api/v1/monedero").length;

    await userEvent.click(botonCancelar(dialogo, "Cancelar 2 tiquetes"));

    await waitFor(() => expect(screen.queryByRole("dialog")).toBeNull());
    expect(await llamadas("POST", "/api/v1/compras/914/cancelar")[0].clone().json()).toEqual({
      tiquete_ids: [91410, 91430],
    });
    const tarjeta = within(await screen.findByRole("group", { name: "Compra M2Z6RD" }));
    expect(await tarjeta.findByText(/Reembolsamos \$ 8\.400\.000 a tu monedero\./)).toBeVisible();
    await waitFor(() =>
      expect(llamadas("GET", "/api/v1/monedero").length).toBeGreaterThan(monederoAntes),
    );
  });

  it("HU-34: no deja cancelar al último adulto sin los menores y explica por qué", async () => {
    responderApi({
      [MIS_VIAJES]: ok([compraM2Z6RD()]),
      [MONEDERO]: saldo,
      [VISTA]: { status: 200, body: vistaM2Z6RD() },
    });
    abrirCompras();
    const dialogo = await abrirDialogo();
    await dialogo.findByRole("group", { name: /^Ida/ });

    await userEvent.click(casilla(dialogo, /^Ida/, "Laura"));
    // Con solo Laura cancelada, Tomás sigue con Marta en los dos vuelos.
    expect(dialogo.getAllByText("Sigue viajando con Marta.")).toHaveLength(2);

    await userEvent.click(casilla(dialogo, /^Ida/, "Marta"));

    const aviso = dialogo.getByText(/Tomás Gómez Ríos es menor de edad y se quedaría/);
    expect(aviso).toHaveTextContent(
      "Tomás Gómez Ríos es menor de edad y se quedaría sin un adulto en los vuelos STA-00208 y STA-00209. Cancela también a los menores o deja a un adulto en el vuelo.",
    );
    expect(botonCancelar(dialogo, /^Cancelar \d+ tiquetes?$/)).toBeDisabled();
    expect(llamadas("POST", "/api/v1/compras/914/cancelar")).toHaveLength(0);

    await userEvent.click(casilla(dialogo, /^Ida/, "Tomás"));

    expect(dialogo.queryByText(/es menor de edad y se quedaría/)).toBeNull();
    expect(botonCancelar(dialogo, "Cancelar 3 tiquetes")).toBeEnabled();
  });

  it("HU-34: el menor_sin_adulto del servidor se muestra", async () => {
    // La vista previa no marca menores: el cliente no bloquea y responde el servidor.
    const vista = vistaM2Z6RD();
    vista.tiquetes = vista.tiquetes.map((t) => ({ ...t, menor: false }));
    responderApi({
      [MIS_VIAJES]: ok([compraM2Z6RD()]),
      [MONEDERO]: saldo,
      [VISTA]: { status: 200, body: vista },
      [CANCELAR_COMPRA]: error(
        422,
        "menor_sin_adulto",
        "Un menor de edad debe viajar con al menos un adulto en el mismo vuelo.",
        { tiquete_ids: "Cancela también a los menores o deja a un adulto en el vuelo." },
      ),
    });
    abrirCompras();
    const dialogo = await abrirDialogo();
    await dialogo.findByRole("group", { name: /^Ida/ });
    await userEvent.click(casilla(dialogo, /^Ida/, "Laura"));

    await userEvent.click(botonCancelar(dialogo, "Cancelar 1 tiquete"));

    expect(
      await dialogo.findByText(
        "Un menor de edad debe viajar con al menos un adulto en el mismo vuelo. Cancela también a los menores o deja a un adulto en el vuelo.",
      ),
    ).toBeVisible();
    expect(dialogo.getByRole("button", { name: "Volver" })).toBeVisible();
  });

  it("HU-34: fuera de plazo, con check-in o pendiente de decisión, la casilla aparece deshabilitada con el motivo", async () => {
    const base = vistaM2Z6RD().tiquetes[0];
    const tiquete = (
      id: number,
      nombres: string,
      motivo: "checkin" | "fuera_de_plazo" | "pendiente_decision",
      cancelar_hasta = "2027-04-15T10:00:00Z",
    ) => ({
      ...base,
      tiquete_id: id,
      viajero_id: id,
      nombres,
      apellidos: "Gómez Ríos",
      menor: false,
      tramo: 0,
      arrastra: [],
      cancelable: false,
      motivo_no_cancelable: motivo,
      cancelar_hasta,
    });
    responderApi({
      [MIS_VIAJES]: ok([compraM2Z6RD()]),
      [MONEDERO]: saldo,
      [VISTA]: {
        status: 200,
        body: vistaM2Z6RD({
          tramos: [{ vuelo: VUELO_210, orden: 0, reemplaza_tramo: null }],
          cancelar_hasta: null,
          tiquetes: [
            tiquete(1, "Laura", "checkin"),
            tiquete(2, "Jorge", "fuera_de_plazo"),
            tiquete(3, "Ana", "pendiente_decision"),
          ],
        }),
      },
    });
    abrirCompras();
    const dialogo = await abrirDialogo();

    expect(
      await dialogo.findByText("Ya hizo el check-in: su tiquete no se puede cancelar."),
    ).toBeVisible();
    expect(dialogo.getByText("La cancelación cerró el 15/04/2027 a las 05:00.")).toBeVisible();
    expect(
      dialogo.getByText(/Su vuelo se canceló: elige entre reembolso o reubicación\./),
    ).toBeVisible();
    expect(dialogo.getByRole("link", { name: "Decidir" })).toHaveAttribute(
      "href",
      "/mis-viajes/compras/914/decision",
    );
    for (const caja of dialogo.getAllByRole("checkbox")) expect(caja).toBeDisabled();
    expect(
      dialogo.getByText("Ningún tiquete de esta compra se puede cancelar ahora."),
    ).toBeVisible();
    expect(dialogo.queryByRole("button", { name: /^Cancelar/ })).toBeNull();
    expect(dialogo.getByRole("button", { name: "Volver" })).toBeVisible();
  });

  it("HU-34: el fuera_de_plazo del servidor se muestra y la vista previa se actualiza", async () => {
    let vistas = 0;
    responderApi({
      [MIS_VIAJES]: ok([compraM2Z6RD()]),
      [MONEDERO]: saldo,
      [VISTA]: () => {
        vistas += 1;
        if (vistas === 1) return { status: 200, body: vistaM2Z6RD() };
        const vista = vistaM2Z6RD();
        vista.tiquetes = vista.tiquetes.map((t) =>
          t.tiquete_id === 91410
            ? { ...t, cancelable: false, motivo_no_cancelable: "fuera_de_plazo" as const }
            : t,
        );
        return { status: 200, body: vista };
      },
      [CANCELAR_COMPRA]: error(
        409,
        "fuera_de_plazo",
        "La cancelación de STA-00208 cerró el 23/04/2027 a las 19:00: se cancela hasta 1 hora antes de la salida (3 horas si es internacional).",
      ),
    });
    abrirCompras();
    const dialogo = await abrirDialogo();
    await dialogo.findByRole("group", { name: /^Ida/ });
    await userEvent.click(casilla(dialogo, /^Ida/, "Laura"));

    await userEvent.click(botonCancelar(dialogo, "Cancelar 1 tiquete"));

    expect(
      await dialogo.findByText(/La cancelación de STA-00208 cerró el 23\/04\/2027/),
    ).toBeVisible();
    await waitFor(() => expect(casilla(dialogo, /^Ida/, "Laura")).toBeDisabled());
    expect(dialogo.getByText("La cancelación cerró el 23/04/2027 a las 19:00.")).toBeVisible();
  });

  it("HU-34: el tiquete_con_checkin del servidor se muestra", async () => {
    let vistas = 0;
    responderApi({
      [MIS_VIAJES]: ok([compraM2Z6RD()]),
      [MONEDERO]: saldo,
      [VISTA]: () => {
        vistas += 1;
        const vista = vistaM2Z6RD();
        if (vistas > 1) {
          vista.tiquetes = vista.tiquetes.map((t) =>
            t.tiquete_id === 91410
              ? { ...t, cancelable: false, motivo_no_cancelable: "checkin" as const }
              : t,
          );
        }
        return { status: 200, body: vista };
      },
      [CANCELAR_COMPRA]: error(
        409,
        "tiquete_con_checkin",
        "Un viajero ya hizo el check-in: su tiquete no se puede cancelar.",
      ),
    });
    abrirCompras();
    const dialogo = await abrirDialogo();
    await dialogo.findByRole("group", { name: /^Ida/ });
    await userEvent.click(casilla(dialogo, /^Ida/, "Laura"));

    await userEvent.click(botonCancelar(dialogo, "Cancelar 1 tiquete"));

    expect(
      await dialogo.findAllByText(
        "Un viajero ya hizo el check-in: su tiquete no se puede cancelar.",
      ),
    ).not.toHaveLength(0);
    await waitFor(() => expect(casilla(dialogo, /^Ida/, "Laura")).toBeDisabled());
  });

  it("HU-34: una compra vigente sin tiquetes cancelables muestra la opción deshabilitada con el motivo", async () => {
    responderApi({ [MIS_VIAJES]: ok([compra()]), [MONEDERO]: saldo });
    abrirCompras();

    const boton = await screen.findByRole("button", { name: /Cancelar tiquetes/ });

    expect(boton).toBeDisabled();
    expect(screen.getByText(/No hay tiquetes que puedas cancelar:/)).toBeVisible();
    expect(llamadas("GET", "/api/v1/compras/71/cancelacion")).toHaveLength(0);
  });

  it("HU-34: Volver cierra el diálogo sin cancelar", async () => {
    responderApi({
      [MIS_VIAJES]: ok([compraM2Z6RD()]),
      [MONEDERO]: saldo,
      [VISTA]: { status: 200, body: vistaM2Z6RD() },
    });
    abrirCompras();
    const dialogo = await abrirDialogo();
    await dialogo.findByRole("group", { name: /^Ida/ });
    await userEvent.click(casilla(dialogo, /^Ida/, "Laura"));

    await userEvent.click(dialogo.getByRole("button", { name: "Volver" }));

    await waitFor(() => expect(screen.queryByRole("dialog")).toBeNull());
    expect(llamadas("POST", "/api/v1/compras/914/cancelar")).toHaveLength(0);
  });

  it("HU-34: una ida cuyo regreso tiene check-in aparece deshabilitada con el motivo y no suma", async () => {
    const vista = vistaM2Z6RD();
    vista.tiquetes = vista.tiquetes.map((t) =>
      t.tiquete_id === 91411
        ? { ...t, cancelable: false, motivo_no_cancelable: "checkin" as const }
        : t,
    );
    responderApi({
      [MIS_VIAJES]: ok([compraM2Z6RD()]),
      [MONEDERO]: saldo,
      [VISTA]: { status: 200, body: vista },
    });
    abrirCompras();
    const dialogo = await abrirDialogo();
    await dialogo.findByRole("group", { name: /^Ida/ });

    const laura = casilla(dialogo, /^Ida/, "Laura");
    expect(laura).toBeDisabled();
    expect(laura).not.toBeChecked();
    expect(dialogo.getByText("No se puede cancelar: el regreso ya tiene check-in.")).toBeVisible();
    await userEvent.click(casilla(dialogo, /^Ida/, "Marta"));
    expect(dialogo.getByText("$ 4.200.000")).toBeVisible();
    expect(botonCancelar(dialogo, "Cancelar 1 tiquete")).toBeEnabled();
  });

  it("HU-34: el botón cuenta los tiquetes elegidos y el reembolso suma también sus regresos", async () => {
    responderApi({
      [MIS_VIAJES]: ok([compraM2Z6RD()]),
      [MONEDERO]: saldo,
      [VISTA]: { status: 200, body: vistaM2Z6RD() },
    });
    abrirCompras();
    const dialogo = await abrirDialogo();
    await dialogo.findByRole("group", { name: /^Ida/ });

    await userEvent.click(casilla(dialogo, /^Ida/, "Laura"));
    await userEvent.click(casilla(dialogo, /^Ida/, "Tomás"));

    expect(botonCancelar(dialogo, "Cancelar 2 tiquetes")).toBeEnabled();
    expect(dialogo.getByText("$ 8.400.000")).toBeVisible();
  });

  it("HU-34: el error del servidor se quita al cambiar la selección", async () => {
    responderApi({
      [MIS_VIAJES]: ok([compraM2Z6RD()]),
      [MONEDERO]: saldo,
      [VISTA]: { status: 200, body: vistaM2Z6RD() },
      [CANCELAR_COMPRA]: error(
        409,
        "tiquete_con_checkin",
        "Un viajero ya hizo el check-in: su tiquete no se puede cancelar.",
      ),
    });
    abrirCompras();
    const dialogo = await abrirDialogo();
    await dialogo.findByRole("group", { name: /^Ida/ });
    await userEvent.click(casilla(dialogo, /^Ida/, "Laura"));
    await userEvent.click(botonCancelar(dialogo, "Cancelar 1 tiquete"));
    expect(
      await dialogo.findByText("Un viajero ya hizo el check-in: su tiquete no se puede cancelar."),
    ).toBeVisible();

    await userEvent.click(casilla(dialogo, /^Ida/, "Marta"));

    await waitFor(() =>
      expect(
        dialogo.queryByText("Un viajero ya hizo el check-in: su tiquete no se puede cancelar."),
      ).toBeNull(),
    );
  });
});
