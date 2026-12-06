// Mis viajes contra la API simulada (src/mocks): los mismos handlers que usa el desarrollo con
// VITE_API_MOCK=true, sin red ni service worker. El estado del mock dura todo el archivo, así que
// cada prueba usa viajes distintos y no depende de las otras.
import { screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { getResponse } from "msw";
import { CONTRASENA_MOCK } from "@/mocks/datos";
import { handlers } from "@/mocks/handlers";
import { MisViajesPage } from "@/pages/mis-viajes";
import { renderRutas } from "@/test/render";

const rutas = [
  { path: "/mis-viajes", element: <MisViajesPage /> },
  { path: "/mis-viajes/compras/:compraId/decision", element: <p>S21 Decisión</p> },
];

beforeEach(async () => {
  // La sesión del mock vive en sessionStorage; setup.ts solo limpia localStorage.
  sessionStorage.clear();
  vi.mocked(fetch).mockImplementation(async (input) => {
    const peticion = input as Request;
    return (await getResponse(handlers, peticion)) ?? new Response(null, { status: 404 });
  });
  await fetch(
    new Request(new URL("/api/v1/auth/login", window.location.origin), {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ usuario: "lauragomez", contrasena: CONTRASENA_MOCK }),
    }),
  );
});

const tarjeta = async (nombre: string) =>
  within(await screen.findByRole("group", { name: nombre }));

describe("S19 · Mis viajes con la API simulada", () => {
  it("con la API simulada: cancela a Laura y a Tomás en la ida de M2Z6RD y reembolsa $ 8.400.000 (HU-34)", async () => {
    renderRutas(rutas, "/mis-viajes?tipo=compra");
    const compra = await tarjeta("Compra M2Z6RD");

    await userEvent.click(await compra.findByRole("button", { name: /^Cancelar tiquetes/ }));
    const dialogo = within(
      await screen.findByRole("dialog", { name: /¿Cancelar tiquetes de la compra M2Z6RD\?/ }),
    );
    const ida = within(await dialogo.findByRole("group", { name: /^Ida/ }));
    await userEvent.click(ida.getByRole("checkbox", { name: /^Laura/ }));
    await userEvent.click(ida.getByRole("checkbox", { name: /^Tomás/ }));
    expect(dialogo.getByText("$ 8.400.000")).toBeVisible();
    await userEvent.click(dialogo.getByRole("button", { name: "Cancelar 2 tiquetes" }));

    await waitFor(() => expect(screen.queryByRole("dialog")).toBeNull());
    expect(
      await (
        await tarjeta("Compra M2Z6RD")
      ).findByText(/Reembolsamos \$ 8\.400\.000 a tu monedero\./),
    ).toBeVisible();
  });

  it("con la API simulada: la compra T3K9WE muestra a Laura con el check-in y no la deja cancelar (HU-34)", async () => {
    renderRutas(rutas, "/mis-viajes?tipo=compra");
    const compra = await tarjeta("Compra T3K9WE");

    await userEvent.click(await compra.findByRole("button", { name: /^Cancelar tiquetes/ }));

    const dialogo = within(
      await screen.findByRole("dialog", { name: /¿Cancelar tiquetes de la compra T3K9WE\?/ }),
    );
    const laura = await dialogo.findByRole("checkbox", { name: /^Laura Gómez Ríos/ });
    expect(laura).toBeDisabled();
    expect(
      dialogo.getByText("Ya hizo el check-in: su tiquete no se puede cancelar."),
    ).toBeVisible();
  });

  it("con la API simulada: cancela la reserva H4N8WQ (HU-35)", async () => {
    renderRutas(rutas, "/mis-viajes?tipo=reserva");
    const reserva = await tarjeta("Reserva H4N8WQ");

    await userEvent.click(await reserva.findByRole("button", { name: /^Cancelar reserva/ }));
    const dialogo = within(
      await screen.findByRole("dialog", { name: /¿Cancelar la reserva H4N8WQ\?/ }),
    );
    await userEvent.click(dialogo.getByRole("button", { name: "Cancelar reserva" }));

    await waitFor(() => expect(screen.queryByRole("dialog")).toBeNull());
    expect(await (await tarjeta("Reserva H4N8WQ")).findByText("Cancelada")).toBeVisible();
  });

  it("con la API simulada: filtrar compras realizadas muestra R7L2DQ (HU-36)", async () => {
    renderRutas(rutas, "/mis-viajes?tipo=compra");
    await screen.findByRole("group", { name: "Compra M2Z6RD" });

    await userEvent.selectOptions(screen.getByLabelText("Estado de la compra"), "realizada");

    expect(await screen.findByRole("group", { name: "Compra R7L2DQ" })).toBeVisible();
    await waitFor(() => expect(screen.queryByRole("group", { name: "Compra M2Z6RD" })).toBeNull());
  });

  it("con la API simulada: cada compra muestra su estado y las acciones que le da el servidor (HU-36)", async () => {
    renderRutas(rutas, "/mis-viajes?tipo=compra");

    const decision = await tarjeta("Compra F7M4YR");
    expect(await decision.findAllByText("Pendiente de decisión")).not.toHaveLength(0);
    expect(decision.getByRole("link", { name: /^Decidir/ })).toHaveAttribute(
      "href",
      "/mis-viajes/compras/911/decision",
    );
    expect(
      (await tarjeta("Compra T3K9WE")).getByRole("link", { name: /^Hacer check-in/ }),
    ).toBeVisible();
    expect((await tarjeta("Compra Q8W2RT")).getByText("Cancelada")).toBeVisible();
    expect((await tarjeta("Compra R7L2DQ")).getByText("Realizada")).toBeVisible();
    expect((await tarjeta("Compra U2B6KM")).getByText("Reubicada")).toBeVisible();
    expect((await tarjeta("Compra H9K5PN")).getByText("Reembolsada")).toBeVisible();
    const sinCancelar = await tarjeta("Compra Q4W8ZT");
    expect(sinCancelar.getByRole("button", { name: /^Cancelar tiquetes/ })).toBeDisabled();
    expect(sinCancelar.getByText(/No hay tiquetes que puedas cancelar/)).toBeVisible();
    // HU-38: el check-in cerrado sale deshabilitado con su cierre.
    expect(sinCancelar.getByRole("button", { name: /^Hacer check-in/ })).toBeDisabled();
    expect(
      sinCancelar.getByText(
        /^El check-in cerró el \d{2}\/\d{2}\/\d{4} a las \d{2}:\d{2} \(hora de Colombia\)\.$/,
      ),
    ).toBeVisible();
    // HU-38: el check-in por abrir sale deshabilitado con su apertura.
    const porAbrir = await tarjeta("Compra V6N4JA");
    expect(porAbrir.getByRole("button", { name: /^Hacer check-in/ })).toBeDisabled();
    expect(
      porAbrir.getByText(
        /^El check-in abre el \d{2}\/\d{2}\/\d{4} a las \d{2}:\d{2} \(hora de Colombia\)\.$/,
      ),
    ).toBeVisible();
    // HU-38: sin tiquetes por embarcar no hay opción de check-in.
    expect(
      (await tarjeta("Compra R7L2DQ")).queryByRole("button", { name: /Hacer check-in/ }),
    ).toBeNull();
  });
});
