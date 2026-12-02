import { screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { MisViajesPage } from "@/pages/mis-viajes";
import { compra, ok, reserva, VENCIDA } from "@/pages/mis-viajes/datos-prueba";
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
