// S05 contra la API simulada (src/mocks): el correo semanal de recomendaciones (HU-45) se
// guarda con el mismo endpoint de la suscripción, sin tocar el de noticias. Cada test reinicia
// las cuentas del mock porque el estado dura todo el archivo.
import { screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { getResponse, http, HttpResponse, type RequestHandler } from "msw";
import { RequireRole } from "@/auth/require-role";
import { CUENTAS, CONTRASENA_MOCK } from "@/mocks/datos";
import { handlers } from "@/mocks/handlers";
import { db } from "@/mocks/estado";
import { PerfilPage } from "@/pages/perfil";
import { renderRutas } from "@/test/render";

const rutas = [
  { path: "/login", element: <p>Iniciar sesión</p> },
  {
    element: <RequireRole roles={["cliente", "admin", "root"]} />,
    children: [{ path: "/perfil", element: <PerfilPage /> }],
  },
  { path: "/cliente", element: <p>Inicio del cliente</p> },
  { path: "/root", element: <p>Inicio del root</p> },
  { path: "/verificar-correo", element: <p>Verificación de correo</p> },
];

const RECOMENDACIONES = "Recomendaciones semanales";
const NOTICIAS = "Noticias de vuelos y promociones";
const SUSCRIPCION = "PUT /api/v1/usuarios/me/suscripcion";

let cuerpos: unknown[] = [];

function usarApi(antes: RequestHandler[] = []) {
  cuerpos = [];
  vi.mocked(fetch).mockImplementation(async (input) => {
    const peticion = input as Request;
    if (`${peticion.method} ${new URL(peticion.url).pathname}` === SUSCRIPCION) {
      cuerpos.push(await peticion.clone().json());
    }
    return (
      (await getResponse([...antes, ...handlers], peticion)) ?? new Response(null, { status: 404 })
    );
  });
}

const pedir = (ruta: string, metodo: "GET" | "POST" = "POST", cuerpo?: unknown) =>
  fetch(
    new Request(new URL(ruta, window.location.origin), {
      method: metodo,
      headers: { "Content-Type": "application/json" },
      body: cuerpo === undefined ? undefined : JSON.stringify(cuerpo),
    }),
  );

const entrarComoLaura = () =>
  pedir("/api/v1/auth/login", "POST", { usuario: "lauragomez", contrasena: CONTRASENA_MOCK });

beforeEach(() => {
  sessionStorage.clear();
  db.cuentas = structuredClone(CUENTAS);
  usarApi();
});

describe("S05 · Correo de recomendaciones contra MSW (HU-45)", () => {
  it("HU-45: guarda el cambio sin tocar la suscripción de noticias", async () => {
    await entrarComoLaura();
    renderRutas(rutas, "/perfil");

    const recomendaciones = await screen.findByRole("switch", { name: RECOMENDACIONES });
    const noticias = screen.getByRole("switch", { name: NOTICIAS });
    expect(recomendaciones).toBeChecked();

    await userEvent.click(recomendaciones);

    await waitFor(() => expect(recomendaciones).not.toBeChecked());
    expect(cuerpos[0]).toEqual({ recomendaciones: false });
    expect(noticias).toBeChecked();

    const perfil = (await (await pedir("/api/v1/usuarios/me/perfil", "GET")).json()) as {
      suscrito_noticias: boolean;
      suscrito_recomendaciones: boolean;
    };
    expect(perfil.suscrito_recomendaciones).toBe(false);
    expect(perfil.suscrito_noticias).toBe(true);
  });

  it("HU-45: si el servidor falla, conserva el estado anterior y muestra el mensaje", async () => {
    usarApi([
      http.put(
        "/api/v1/usuarios/me/suscripcion",
        () =>
          HttpResponse.json(
            {
              error: {
                codigo: "error_interno",
                mensaje: "No pudimos guardar tu preferencia. Inténtalo de nuevo.",
              },
            },
            { status: 500 },
          ),
      ),
    ]);
    await entrarComoLaura();
    renderRutas(rutas, "/perfil");

    const recomendaciones = await screen.findByRole("switch", { name: RECOMENDACIONES });
    expect(recomendaciones).toBeChecked();

    await userEvent.click(recomendaciones);

    expect(
      await screen.findByText("No pudimos guardar tu preferencia. Inténtalo de nuevo."),
    ).toBeVisible();
    expect(recomendaciones).toBeChecked();
  });
});
