import { screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { MisViajesPage } from "@/pages/mis-viajes";
import { acciones, error, ok, reserva } from "@/pages/mis-viajes/datos-prueba";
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
