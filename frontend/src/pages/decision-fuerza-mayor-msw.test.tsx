// S21 contra la API simulada (src/mocks): las compras 911 (con alternativas y regreso), 912 (sin
// alternativas) y 913 (plazo vencido) de docs/api/iteracion-3.md › Mocks para el frontend. El
// estado del mock dura todo el archivo: las pruebas que deciden van al final.
import { screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { getResponse, http, HttpResponse, type RequestHandler } from "msw";
import { CONTRASENA_MOCK } from "@/mocks/datos";
import { handlers } from "@/mocks/handlers";
import { DecisionFuerzaMayorPage } from "@/pages/decision-fuerza-mayor";
import { renderRutas } from "@/test/render";

const rutas = [
  { path: "/mis-viajes/compras/:compraId/decision", element: <DecisionFuerzaMayorPage /> },
  { path: "/mis-viajes", element: <p>S19 Mis viajes</p> },
  { path: "/monedero", element: <p>S22 Monedero</p> },
];

/** Respuestas de la API simulada; `antes` responde primero (un error que el mock no da). */
function usarApi(antes: RequestHandler[] = []) {
  vi.mocked(fetch).mockImplementation(async (input) => {
    const peticion = input as Request;
    return (
      (await getResponse([...antes, ...handlers], peticion)) ?? new Response(null, { status: 404 })
    );
  });
}

beforeEach(async () => {
  sessionStorage.clear();
  usarApi();
  await fetch(
    new Request(new URL("/api/v1/auth/login", window.location.origin), {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ usuario: "lauragomez", contrasena: CONTRASENA_MOCK }),
    }),
  );
});

const abrir = (compraId: number) => renderRutas(rutas, `/mis-viajes/compras/${compraId}/decision`);

const tiquete = async (nombre: string) =>
  within(await screen.findByRole("group", { name: `Tiquete de ${nombre}` }));

describe("S21 · Decisión por fuerza mayor con la API simulada (HU-33)", () => {
  it("HU-33: avisa qué vuelo se canceló, el motivo y cuánto queda para decidir", async () => {
    abrir(911);
    const aviso = await screen.findByText(
      /Tu vuelo STA-00201 Bogotá → Madrid del \d\d\/\d\d\/\d{4} fue cancelado por fuerza mayor\./,
    );
    const caja = aviso.closest(".sta-notice") as HTMLElement;
    expect(caja).toHaveTextContent(
      "Motivo: protesta. El aeropuerto El Dorado suspendió operaciones internacionales esa noche.",
    );
    expect(caja).toHaveTextContent(/Te quedan 4[01] h( \d+ min)? para decidir/);
    expect(caja).toHaveTextContent("si no eliges, reembolsamos el tiquete a tu monedero");
    expect(
      screen.getByText(/Laura Gómez Ríos, primera clase, pagado \$ 6\.900\.000\./),
    ).toBeVisible();
  });

  it("HU-33: ofrece el reembolso exacto o la reubicación en los vuelos alternativos con cupo", async () => {
    abrir(911);
    const laura = await tiquete("Laura Gómez Ríos");
    expect(laura.getByRole("radio", { name: /Reembolso/ })).not.toBeChecked();
    expect(laura.getByText("$ 6.900.000", { selector: "strong" })).toBeVisible();
    const alternativas = within(
      laura.getByRole("radiogroup", { name: "Vuelos alternativos para Laura Gómez Ríos" }),
    );
    expect(alternativas.getAllByRole("article").map((a) => a.getAttribute("aria-label"))).toEqual([
      "Vuelo STA-00202 Bogotá a Madrid",
      "Vuelo STA-00203 Bogotá a Madrid",
      "Vuelo STA-00205 Bogotá a Madrid",
    ]);
    expect(alternativas.getByText("6 sillas libres en primera")).toBeVisible();
    expect(alternativas.getByText("21 sillas libres en primera")).toBeVisible();
    expect(alternativas.getByText("Llega después de tu regreso")).toBeVisible();
  });

  it("HU-33: en la ida de un trayecto completo pregunta si conserva el regreso, y pide lo que falta", async () => {
    abrir(911);
    const laura = await tiquete("Laura Gómez Ríos");
    expect(laura.getByText(/¿Conservas el regreso STA-00204 Madrid → Cartagena del/)).toBeVisible();

    await userEvent.click(screen.getByRole("button", { name: "Confirmar decisión" }));
    expect(laura.getByText("Elige reembolso o reubicación.")).toBeVisible();
    expect(laura.getByText("Indica si conservas el regreso.")).toBeVisible();
    expect(screen.queryByRole("dialog")).toBeNull();

    await userEvent.click(laura.getByRole("radio", { name: /^Reubicar en STA-00205/ }));
    await userEvent.click(laura.getByRole("radio", { name: "Sí, lo conservo" }));
    await userEvent.click(screen.getByRole("button", { name: "Confirmar reubicación" }));
    expect(laura.getByText("Este vuelo llega después de la salida de tu regreso.")).toBeVisible();
    expect(screen.queryByRole("dialog")).toBeNull();
  });

  it("HU-33: sin vuelos alternativos solo ofrece el reembolso y lo explica", async () => {
    abrir(912);
    const laura = await tiquete("Laura Gómez Ríos");
    expect(
      laura.getByText(
        /No hay vuelos de la misma ruta, posteriores al cancelado y con cupo en económica: solo podemos reembolsarte\./,
      ),
    ).toBeVisible();
    expect(laura.getByRole("radio", { name: /Reembolso/ })).toBeChecked();
    expect(laura.queryByRole("radio", { name: /Reubicación/ })).toBeNull();
    expect(screen.getByRole("button", { name: "Confirmar reembolso" })).toBeEnabled();
  });

  it("HU-33: pasado el plazo ya no deja decidir y el tiquete figura «Reembolsado»", async () => {
    abrir(913);
    expect(
      await screen.findByRole("heading", { name: "No tienes tiquetes por decidir" }),
    ).toBeVisible();
    expect(await screen.findByText("Reembolsado")).toBeVisible();
    expect(
      screen.getByText(
        "Pasó el plazo de 48 horas para decidir: reembolsamos $ 350.000 a tu monedero.",
      ),
    ).toBeVisible();
    expect(screen.queryByRole("radio")).toBeNull();
    expect(screen.queryByRole("button", { name: /^Confirmar/ })).toBeNull();
  });

  it("una compra que no existe o es de otro cliente muestra el error", async () => {
    abrir(99999);
    expect(await screen.findByRole("alert")).toHaveTextContent("La compra no existe.");
    expect(screen.getByRole("link", { name: "Volver a Mis viajes" })).toBeVisible();
  });

  it.each([
    [
      "alternativa_invalida",
      422,
      "El vuelo elegido no sirve para reubicar el tiquete.",
      { "decisiones.0.vuelo_id": "Elige uno de los vuelos alternativos que te ofrecemos." },
    ],
    ["clase_agotada", 409, "El vuelo STA-00202 ya no tiene sillas en primera.", undefined],
  ])(
    "muestra `%s` del servidor y vuelve a pedir los vuelos alternativos",
    async (codigo, status, mensaje, campos) => {
      let lecturas = 0;
      usarApi([
        http.get("*/api/v1/compras/:id/decision", () => {
          lecturas += 1;
          return undefined; // sigue al mock
        }),
        http.post("*/api/v1/compras/:id/decision", () =>
          HttpResponse.json({ error: { codigo, mensaje, campos } }, { status }),
        ),
      ]);
      abrir(911);
      const laura = await tiquete("Laura Gómez Ríos");
      await userEvent.click(laura.getByRole("radio", { name: /^Reubicar en STA-00202/ }));
      await userEvent.click(laura.getByRole("radio", { name: "Sí, lo conservo" }));
      await userEvent.click(screen.getByRole("button", { name: "Confirmar reubicación" }));
      const dialogo = within(
        await screen.findByRole("dialog", { name: "¿Confirmas tu decisión?" }),
      );
      await userEvent.click(dialogo.getByRole("button", { name: "Confirmar" }));

      await waitFor(() => expect(screen.queryByRole("dialog")).toBeNull());
      expect(await screen.findByText(mensaje)).toBeVisible();
      if (campos) expect(laura.getByText(Object.values(campos)[0])).toBeVisible();
      await waitFor(() => expect(lecturas).toBe(2));
      // Sigue en la pantalla para elegir otro vuelo.
      expect(laura.getByRole("radio", { name: /^Reubicar en STA-00203/ })).toBeEnabled();
    },
  );

  it("HU-33: reembolsa el tiquete sin alternativas y lleva al monedero", async () => {
    abrir(912);
    await tiquete("Laura Gómez Ríos");
    await userEvent.click(screen.getByRole("button", { name: "Confirmar reembolso" }));
    const dialogo = within(await screen.findByRole("dialog", { name: "¿Confirmas tu decisión?" }));
    expect(
      dialogo.getByText("Laura Gómez Ríos: reembolso de $ 480.000 a tu monedero."),
    ).toBeVisible();
    await userEvent.click(dialogo.getByRole("button", { name: "Confirmar" }));

    expect(await screen.findByRole("heading", { name: "Guardamos tu decisión" })).toBeVisible();
    expect(screen.getByText("Reembolsado")).toBeVisible();
    expect(
      screen.getByText(/Devolvimos \$ 480\.000 del vuelo STA-00206 a tu monedero\./),
    ).toBeVisible();
    expect(screen.getByRole("link", { name: "Ver mi monedero" })).toHaveAttribute(
      "href",
      "/monedero",
    );
  });

  it("HU-33: reubica la ida conservando el regreso y muestra el vuelo nuevo con su silla", async () => {
    abrir(911);
    const laura = await tiquete("Laura Gómez Ríos");
    await userEvent.click(laura.getByRole("radio", { name: /^Reubicar en STA-00202/ }));
    expect(laura.getByRole("radio", { name: /Reubicación sin costo/ })).toBeChecked();
    await userEvent.click(laura.getByRole("radio", { name: "Sí, lo conservo" }));
    await userEvent.click(screen.getByRole("button", { name: "Confirmar reubicación" }));

    const dialogo = within(await screen.findByRole("dialog", { name: "¿Confirmas tu decisión?" }));
    expect(
      dialogo.getByText(
        /^Laura Gómez Ríos: reubicación en STA-00202, salida \d\d\/\d\d\/\d{4} \d\d:\d\d; conservas el regreso STA-00204\.$/,
      ),
    ).toBeVisible();
    await userEvent.click(dialogo.getByRole("button", { name: "Confirmar" }));

    expect(await screen.findByRole("heading", { name: "Guardamos tu decisión" })).toBeVisible();
    expect(screen.getByText(/Viaja en el vuelo STA-00202, silla/)).toHaveTextContent(
      /silla \d{1,2}[A-K]\.$/,
    );
    expect(screen.getByRole("article", { name: "Vuelo STA-00202 Bogotá a Madrid" })).toBeVisible();
    expect(screen.queryByText(/acreditamos/)).toBeNull();
  });
});
