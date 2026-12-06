// S29 contra la API simulada (src/mocks): sofiamarin no tiene historial, lauragomez tiene 1
// recomendación y pedrorios 4 (STA-00131 con promoción). `sin_vuelos` y el error del servidor no
// tienen usuario de prueba: se piden con un handler antepuesto.
import { screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { delay, getResponse, http, HttpResponse, type RequestHandler } from "msw";
import { AbrirChatContext } from "@/layouts/chat-abrir";
import { CONTRASENA_MOCK } from "@/mocks/datos";
import { handlers } from "@/mocks/handlers";
import { InicioClientePage } from "@/pages/inicio-cliente";
import { renderRutas } from "@/test/render";

const abrirChat = vi.fn();

const rutas = [
  {
    path: "/cliente",
    element: (
      <AbrirChatContext.Provider value={abrirChat}>
        <InicioClientePage />
      </AbrirChatContext.Provider>
    ),
  },
  { path: "/vuelos/:vueloId", element: <p>Detalle del vuelo</p> },
  { path: "/buscar", element: <p>Buscar vuelos</p> },
];

function usarApi(antes: RequestHandler[] = []) {
  vi.mocked(fetch).mockImplementation(async (input) => {
    const peticion = input as Request;
    return (
      (await getResponse([...antes, ...handlers], peticion)) ?? new Response(null, { status: 404 })
    );
  });
}

const entrarComo = (usuario: string) =>
  fetch(
    new Request(new URL("/api/v1/auth/login", window.location.origin), {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ usuario, contrasena: CONTRASENA_MOCK }),
    }),
  );

beforeEach(() => {
  abrirChat.mockClear();
  usarApi();
});

describe("S29 · Inicio del cliente con la API simulada (HU-44)", () => {
  it("RF-64: sin historial muestra la invitación y no las recomendaciones", async () => {
    await entrarComo("sofiamarin");
    renderRutas(rutas, "/cliente");

    expect(await screen.findByText(/^Aún no tenemos recomendaciones para ti\./)).toBeVisible();
    expect(screen.getByRole("link", { name: "Buscar vuelos" })).toHaveAttribute("href", "/buscar");
    expect(screen.queryByRole("list", { name: "Vuelos para ti" })).toBeNull();
    expect(screen.queryByText(/^Para ti ·/)).toBeNull();

    await userEvent.click(screen.getByRole("button", { name: "Abrir información" }));
    expect(abrirChat).toHaveBeenCalledTimes(1);
  });

  it("estado `sin_vuelos`: la misma invitación", async () => {
    usarApi([
      http.get("*/api/v1/recomendaciones", () =>
        HttpResponse.json({ estado: "sin_vuelos", recomendaciones: [] }),
      ),
    ]);
    await entrarComo("lauragomez");
    renderRutas(rutas, "/cliente");
    expect(await screen.findByText(/^Aún no tenemos recomendaciones para ti\./)).toBeVisible();
    expect(screen.getByRole("button", { name: "Abrir información" })).toBeVisible();
  });

  it("RF-62: con 1 recomendación muestra su tarjeta con el motivo y «Ver vuelo» abre el vuelo", async () => {
    await entrarComo("lauragomez");
    renderRutas(rutas, "/cliente");

    expect(await screen.findByRole("heading", { name: "Hola, Laura" })).toBeVisible();
    expect(
      screen.getByText("Vuelos elegidos a partir de lo que buscas, reservas y compras."),
    ).toBeVisible();
    const tarjetas = await screen.findAllByRole("article");
    expect(tarjetas).toHaveLength(1);
    const t = within(tarjetas[0]);
    expect(tarjetas[0]).toHaveAccessibleName("Vuelo STA-00142 Pereira a Medellín");
    expect(t.getByText("PEI")).toBeVisible();
    expect(t.getByText("MDE")).toBeVisible();
    expect(t.getByText("07:40")).toBeVisible();
    expect(t.getByText("15/04/2027")).toBeVisible();
    expect(t.getByText("$ 185.000")).toBeVisible();
    expect(t.getByText("Para ti · Económica")).toBeVisible();
    expect(t.getByText("Porque sueles volar a Medellín.")).toBeVisible();
    expect(t.queryByText(/Promoción/)).toBeNull();
    expect(screen.queryByText(/^Aún no tenemos recomendaciones/)).toBeNull();

    expect(t.getByRole("link", { name: "Ver vuelo STA-00142" })).toHaveAttribute(
      "href",
      "/vuelos/142",
    );
    await userEvent.click(t.getByRole("link", { name: "Ver vuelo STA-00142" }));
    expect(await screen.findByText("Detalle del vuelo")).toBeVisible();
  });

  it("RF-62: con 4 recomendaciones, la de la promoción muestra el precio con descuento", async () => {
    await entrarComo("pedrorios");
    renderRutas(rutas, "/cliente");

    const lista = await screen.findByRole("list", { name: "Vuelos para ti" });
    expect(within(lista).getAllByRole("article")).toHaveLength(4);
    const promo = within(
      within(lista).getByRole("article", { name: "Vuelo STA-00131 Pereira a Bogotá" }),
    );
    expect(promo.getByText("$ 210.000")).toBeVisible();
    expect(promo.getByText("$ 262.500")).toBeVisible();
    expect(promo.getByText("Promoción −20 %")).toBeVisible();
    expect(
      promo.getByText("Porque buscas precios bajos y este vuelo está en promoción."),
    ).toBeVisible();

    const primera = within(
      within(lista).getByRole("article", { name: "Vuelo STA-00160 Pereira a Cartagena" }),
    );
    expect(primera.getByText("$ 950.000")).toBeVisible();
    expect(primera.getByText("Para ti · Primera clase")).toBeVisible();
    // La salida va en la hora local del origen: Nueva York sale a las 23:10 de Pereira.
    expect(
      within(
        within(lista).getByRole("article", { name: "Vuelo STA-00104 Pereira a Nueva York" }),
      ).getByText("23:10"),
    ).toBeVisible();
  });

  it("mientras carga muestra un estado de carga", async () => {
    usarApi([
      http.get("*/api/v1/recomendaciones", async () => {
        await delay(150);
        return undefined;
      }),
    ]);
    await entrarComo("lauragomez");
    renderRutas(rutas, "/cliente");
    expect(await screen.findByRole("status")).toHaveTextContent("Buscando vuelos para ti…");
    expect(screen.queryByText(/^Aún no tenemos recomendaciones/)).toBeNull();
    expect(await screen.findAllByRole("article")).toHaveLength(1);
  });

  it("si la consulta falla, avisa con el mensaje del servidor y no pinta la invitación", async () => {
    usarApi([
      http.get("*/api/v1/recomendaciones", () =>
        HttpResponse.json(
          { error: { codigo: "error_interno", mensaje: "No pudimos armar tus recomendaciones." } },
          { status: 500 },
        ),
      ),
    ]);
    await entrarComo("lauragomez");
    renderRutas(rutas, "/cliente");
    expect(await screen.findByRole("alert")).toHaveTextContent(
      "No pudimos armar tus recomendaciones.",
    );
    expect(screen.queryByText(/^Aún no tenemos recomendaciones/)).toBeNull();
  });
});
