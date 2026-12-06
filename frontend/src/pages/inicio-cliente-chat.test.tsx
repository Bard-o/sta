// S29 + ventana del chatbot juntas, montadas en AppLayout como en la app: «Abrir información» abre
// la ventana de S30 y S31, y al cerrarla el foco vuelve al botón que la abrió.
import { screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { getResponse } from "msw";
import { AppLayout } from "@/layouts/app-layout";
import { CONTRASENA_MOCK } from "@/mocks/datos";
import { handlers } from "@/mocks/handlers";
import { InicioClientePage } from "@/pages/inicio-cliente";
import { renderRutas } from "@/test/render";

const rutas = [
  {
    element: <AppLayout />,
    children: [
      { path: "/cliente", element: <InicioClientePage /> },
      { path: "/buscar", element: <h1>Buscar vuelos</h1> },
    ],
  },
];

beforeEach(() => {
  sessionStorage.clear();
  vi.mocked(fetch).mockImplementation(
    async (input) =>
      (await getResponse(handlers, input as Request)) ?? new Response(null, { status: 404 }),
  );
});

describe("S29 · «Abrir información» abre la ventana del chatbot", () => {
  it("sin historial, el botón de la invitación abre la ventana y al cerrar el foco vuelve a él", async () => {
    await fetch(
      new Request(new URL("/api/v1/auth/login", window.location.origin), {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ usuario: "sofiamarin", contrasena: CONTRASENA_MOCK }),
      }),
    );
    renderRutas(rutas, "/cliente");

    const abrir = await screen.findByRole("button", { name: "Abrir información" });
    await userEvent.click(abrir);
    expect(await screen.findByRole("dialog", { name: "Información" })).toBeVisible();
    expect(screen.getByLabelText("Escribe tu pregunta")).toHaveFocus();

    await userEvent.keyboard("{Escape}");
    expect(screen.queryByRole("dialog", { name: "Información" })).toBeNull();
    expect(abrir).toHaveFocus();
  });
});
