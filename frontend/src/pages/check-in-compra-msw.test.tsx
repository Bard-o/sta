// S25 contra la API simulada (src/mocks), con la sesión de Laura: la compra 916 (T3K9WE, STA-00213)
// tiene la ventana abierta y Laura ya hizo el check-in; la 921 tiene la ventana por abrir. El
// estado del mock dura todo el archivo: el check-in se hace al final.
import { screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { getResponse, http, HttpResponse, type RequestHandler } from "msw";
import { CONTRASENA_MOCK } from "@/mocks/datos";
import { handlers } from "@/mocks/handlers";
import { CheckInCompraPage } from "@/pages/check-in-compra";
import { renderRutas } from "@/test/render";

const rutas = [
  { path: "/mis-viajes/compras/:compraId/check-in", element: <CheckInCompraPage /> },
  { path: "/check-in/sillas/:tiqueteId", element: <p>S26 Sillas</p> },
  { path: "/mis-viajes", element: <p>Mis viajes</p> },
];

function usarApi(antes: RequestHandler[] = []) {
  vi.mocked(fetch).mockImplementation(async (input) => {
    const peticion = input as Request;
    return (
      (await getResponse([...antes, ...handlers], peticion)) ?? new Response(null, { status: 404 })
    );
  });
}

const entrarComoLaura = () =>
  fetch(
    new Request(new URL("/api/v1/auth/login", window.location.origin), {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ usuario: "lauragomez", contrasena: CONTRASENA_MOCK }),
    }),
  );

beforeEach(async () => {
  sessionStorage.clear();
  usarApi();
  await entrarComoLaura();
});

async function abrir(compraId: number) {
  renderRutas(rutas, `/mis-viajes/compras/${compraId}/check-in`);
  expect(await screen.findByRole("heading", { name: /^Check-in de tu compra / })).toBeVisible();
}

const fila = (nombre: string) => screen.getByRole("checkbox", { name: nombre }).closest("li")!;

describe("S25 · Check-in desde la cuenta con la API simulada (HU-38, HU-40)", () => {
  it("HU-38: muestra el vuelo con la ventana y los viajeros con su silla y su estado", async () => {
    await abrir(916);
    expect(screen.getByRole("heading", { name: "Check-in de tu compra T3K9WE" })).toBeVisible();
    const pase = screen.getByRole("article", { name: "Vuelo STA-00213 Pereira a Bogotá" });
    expect(within(pase).getByText("Check-in abierto")).toBeVisible();
    expect(within(pase).getByText(/^Cierra el \d\d\/\d\d\/\d{4} a las \d\d:\d\d$/)).toBeVisible();

    const laura = within(fila("Laura Gómez Ríos"));
    expect(laura.getByText("Check-in hecho")).toBeVisible();
    expect(laura.getByRole("checkbox")).toBeDisabled();
    expect(
      laura.getByRole("button", { name: "Reenviar pasabordo de Laura Gómez Ríos" }),
    ).toBeVisible();
    expect(laura.queryByRole("link", { name: /Cambiar silla/ })).toBeNull();

    const marta = within(fila("Marta Ríos Salazar"));
    expect(marta.getByText("Pendiente")).toBeVisible();
    expect(marta.getByText("18D")).toBeVisible();
    expect(marta.queryByRole("button", { name: /Reenviar/ })).toBeNull();
    expect(
      marta.getByRole("link", { name: "Cambiar silla de Marta Ríos Salazar" }),
    ).toHaveAttribute(
      "href",
      `/check-in/sillas/91620?volver=${encodeURIComponent("/mis-viajes/compras/916/check-in")}`,
    );
    expect(screen.getByRole("button", { name: "Hacer check-in" })).toBeDisabled();
  });

  // jsdom no calcula el layout: este test fija la estructura. Las medidas a 360, 768, 1280 y
  // 1920 px van en el PR.
  it("RNF-27 · HU-38: a 360 px cada viajero es una tarjeta con su silla, su estado y su acción, sin tabla con desplazamiento horizontal", async () => {
    await abrir(916);
    expect(screen.queryByRole("table")).toBeNull();
    expect(document.querySelector(".sta-board-wrap")).toBeNull();
    expect(
      document.querySelector(
        '[class*="overflow-x"], [class*="overflow-auto"], [class*="overflow-scroll"]',
      ),
    ).toBeNull();
    const lista = screen.getByRole("list", { name: "Viajeros de STA-00213" });
    const tarjetas = within(lista).getAllByRole("listitem");
    expect(tarjetas).toHaveLength(5);
    // vitest corre sin CSS: `toBeVisible()` no ve `hidden` ni `max-lg:*`. Por eso se comprueba que
    // ningún elemento ni ancestro dentro de la tarjeta lleve una clase que lo oculte en celular.
    // `lg:hidden` y `lg:sr-only` (solo en escritorio) no cuentan.
    const ocultaEnCelular =
      '[class~="hidden"], [class~="sr-only"], [class~="invisible"], [class*="max-lg:hidden"], [class*="max-lg:sr-only"], [class*="max-lg:invisible"]';
    for (const tarjeta of tarjetas) {
      const t = within(tarjeta);
      const casilla = t.getByRole("checkbox");
      const silla = t.getByText(/^\d+[A-Z]$/);
      const estado = t.getByText(/^(Pendiente|Check-in hecho)$/);
      const accion =
        t.queryByRole("link", { name: /^Cambiar silla de / }) ??
        t.queryByRole("button", { name: /^Reenviar pasabordo de / });
      expect(silla).toHaveClass("sta-flap");
      expect(accion).not.toBeNull();
      for (const el of [casilla, silla, estado, accion!]) {
        expect(el).toBeVisible();
        const oculto = el.closest(ocultaEnCelular);
        expect(oculto === null || !tarjeta.contains(oculto)).toBe(true);
      }
    }
    // «Elegir a todos» queda fuera de la lista y sigue al alcance en celular.
    expect(
      screen.getByRole("checkbox", { name: "Elegir a todos los pendientes" }).closest("ul"),
    ).toBeNull();
  });

  it("HU-38: elegir a todos marca solo a los pendientes y el botón los cuenta", async () => {
    await abrir(916);
    await userEvent.click(screen.getByRole("checkbox", { name: "Elegir a todos los pendientes" }));
    expect(screen.getByRole("button", { name: "Hacer check-in de 4 viajeros" })).toBeEnabled();
    expect(screen.getByRole("checkbox", { name: "Laura Gómez Ríos" })).not.toBeChecked();
    await userEvent.click(screen.getByRole("checkbox", { name: "Jorge Gómez Arango" }));
    expect(screen.getByRole("button", { name: "Hacer check-in de 3 viajeros" })).toBeVisible();
    await userEvent.click(screen.getByRole("checkbox", { name: "Elegir a todos los pendientes" }));
    await userEvent.click(screen.getByRole("checkbox", { name: "Elegir a todos los pendientes" }));
    expect(screen.getByRole("button", { name: "Hacer check-in" })).toBeDisabled();
  });

  it("HU-38: «Cambiar silla» lleva a S26", async () => {
    await abrir(916);
    await userEvent.click(screen.getByRole("link", { name: "Cambiar silla de Tomás Gómez Ríos" }));
    expect(await screen.findByText("S26 Sillas")).toBeVisible();
  });

  it("RF-49: fuera de la ventana el botón sale deshabilitado con la hora de apertura", async () => {
    await abrir(921);
    expect(screen.getByText("Check-in por abrir")).toBeVisible();
    expect(screen.getByRole("button", { name: "Hacer check-in" })).toBeDisabled();
    expect(
      screen.getByText(/^El check-in abre el \d\d\/\d\d\/\d{4} a las \d\d:\d\d \(hora de .+\)\.$/),
    ).toBeVisible();
    for (const casilla of screen.getAllByRole("checkbox")) expect(casilla).toBeDisabled();
  });

  it("una compra que no existe o no es de quien entró", async () => {
    renderRutas(rutas, "/mis-viajes/compras/999999/check-in");
    expect(await screen.findByText("La compra no existe o no es tuya.")).toBeVisible();
  });

  it("HU-40: reenvía el pasabordo y confirma el correo", async () => {
    await abrir(916);
    await userEvent.click(
      screen.getByRole("button", { name: "Reenviar pasabordo de Laura Gómez Ríos" }),
    );
    expect(
      await screen.findByText(/^Reenviamos el pasabordo de Laura Gómez Ríos a .+@.+\.$/),
    ).toBeVisible();
  });

  it("HU-40: muestra `sin_checkin` si el servidor no tiene pasabordo para reenviar", async () => {
    usarApi([
      http.post("*/api/v1/checkin/tiquetes/:id/reenviar", () =>
        HttpResponse.json(
          {
            error: {
              codigo: "sin_checkin",
              mensaje: "Este tiquete todavía no tiene check-in: no hay pasabordo para reenviar.",
            },
          },
          { status: 409 },
        ),
      ),
    ]);
    await abrir(916);
    await userEvent.click(
      screen.getByRole("button", { name: "Reenviar pasabordo de Laura Gómez Ríos" }),
    );
    expect(
      await screen.findByText(
        "Este tiquete todavía no tiene check-in: no hay pasabordo para reenviar.",
      ),
    ).toBeVisible();
  });

  it.each([
    ["checkin_cerrado", "El check-in de STA-00213 cerró el 02/12/2026 08:40."],
    ["tiquete_con_checkin", "Un viajero ya hizo el check-in."],
  ])("muestra `%s` al hacer el check-in", async (codigo, mensaje) => {
    usarApi([
      http.post("*/api/v1/checkin/compras/:id", () =>
        HttpResponse.json({ error: { codigo, mensaje } }, { status: 409 }),
      ),
    ]);
    await abrir(916);
    await userEvent.click(screen.getByRole("checkbox", { name: "Marta Ríos Salazar" }));
    await userEvent.click(screen.getByRole("button", { name: "Hacer check-in de 1 viajero" }));
    expect(await screen.findByText(mensaje)).toBeVisible();
  });

  it("RF-51: hace el check-in de varios en una sola operación y confirma el correo de cada uno", async () => {
    await abrir(916);
    await userEvent.click(screen.getByRole("checkbox", { name: "Marta Ríos Salazar" }));
    await userEvent.click(screen.getByRole("checkbox", { name: "Lucía Ríos Mejía" }));
    await userEvent.click(screen.getByRole("button", { name: "Hacer check-in de 2 viajeros" }));

    expect(
      await screen.findByText(
        /^Listo: hicimos el check-in de 2 viajeros\. Cada uno recibe su pasabordo en PDF en su correo:$/,
      ),
    ).toBeVisible();
    expect(screen.getByText(/^Marta Ríos Salazar, silla 18D: .+@.+$/)).toBeVisible();
    expect(screen.getByText(/^Lucía Ríos Mejía, silla 19D: .+@.+$/)).toBeVisible();
    const posts = vi
      .mocked(fetch)
      .mock.calls.map(([r]) => r as Request)
      .filter((r) => r.method === "POST" && r.url.endsWith("/checkin/compras/916"));
    expect(posts).toHaveLength(1);

    await waitFor(() =>
      expect(within(fila("Marta Ríos Salazar")).getByText("Check-in hecho")).toBeVisible(),
    );
    expect(screen.getByRole("checkbox", { name: "Marta Ríos Salazar" })).toBeDisabled();
    expect(
      screen.getByRole("button", { name: "Reenviar pasabordo de Lucía Ríos Mejía" }),
    ).toBeVisible();
  });
});
