// S32 contra la API simulada (src/mocks): consulta de auditoría de solo lectura con filtros,
// paginación y los valores anteriores y nuevos (HU-50, RF-26, RNF-16).
import { fireEvent, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { getResponse, http, HttpResponse, type RequestHandler } from "msw";
import { CONTRASENA_MOCK } from "@/mocks/datos";
import { handlers } from "@/mocks/handlers";
import { AuditoriaPage } from "@/pages/auditoria";
import { renderRutas } from "@/test/render";

const rutas = [{ path: "/admin/auditoria", element: <AuditoriaPage /> }];

/** Respuestas de la API simulada; `antes` responde primero (un error que el mock no da). */
function usarApi(antes: RequestHandler[] = []) {
  vi.mocked(fetch).mockImplementation(async (input) => {
    const peticion = input as Request;
    return (
      (await getResponse([...antes, ...handlers], peticion)) ?? new Response(null, { status: 404 })
    );
  });
}

const entrar = () =>
  fetch(
    new Request(new URL("/api/v1/auth/login", window.location.origin), {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ usuario: "cruiz", contrasena: CONTRASENA_MOCK }),
    }),
  );

beforeEach(async () => {
  sessionStorage.clear();
  usarApi();
  await entrar();
});

const abrir = (url = "/admin/auditoria") => renderRutas(rutas, url);
const lista = () => screen.getByRole("list", { name: "Registros de auditoría" });
const filas = () => within(lista()).getAllByRole("listitem");

describe("S32 · Auditoría con la API simulada (HU-50)", () => {
  it("HU-50: muestra los 27 registros paginados, del más reciente al más antiguo y en hora de Colombia", async () => {
    abrir();
    await screen.findByRole("list", { name: "Registros de auditoría" });

    expect(screen.getByText("27 registros")).toBeVisible();
    const registros = filas();
    expect(registros).toHaveLength(20);

    expect(registros[0]).toHaveTextContent("25/11/2026 10:00");
    expect(registros[0]).toHaveTextContent("cruiz");
    expect(registros[0]).toHaveTextContent("Editar vuelo");
    expect(registros[0]).toHaveTextContent("STA-00092");
    expect(registros[0]).toHaveTextContent("Precio primera $ 850.000");
    expect(registros[0]).toHaveTextContent("Precio primera $ 890.000");

    expect(registros[19]).toHaveTextContent("20/09/2026 10:00");
    expect(registros[19]).toHaveTextContent("mlopez");

    expect(await screen.findByRole("option", { name: "cruiz" })).toBeInTheDocument();
    expect(screen.getByRole("option", { name: "Editar vuelo" })).toBeInTheDocument();
  });

  it("HU-50: filtra por administrador y fechas, y guarda los filtros en la URL", async () => {
    const { router } = abrir();
    await screen.findByRole("list", { name: "Registros de auditoría" });

    await userEvent.selectOptions(screen.getByLabelText("Usuario"), "3");
    fireEvent.change(screen.getByLabelText("Desde"), { target: { value: "2026-09-01" } });
    fireEvent.change(screen.getByLabelText("Hasta"), { target: { value: "2026-09-30" } });

    await waitFor(() => expect(filas()).toHaveLength(8));
    const registros = filas();
    expect(registros[0]).toHaveTextContent("30/09/2026 15:10");
    expect(registros[0]).toHaveTextContent("Crear promoción");
    expect(registros[7]).toHaveTextContent("10/09/2026 09:00");
    expect(registros.every((fila) => within(fila).getByText("cruiz"))).toBe(true);

    const params = new URLSearchParams(router.state.location.search);
    expect(params.get("usuario_id")).toBe("3");
    expect(params.get("desde")).toBe("2026-09-01");
    expect(params.get("hasta")).toBe("2026-09-30");
    expect(params.get("pagina")).toBeNull();
  });

  it("HU-50: filtrar por acción muestra la edición de precio con el valor anterior y el nuevo", async () => {
    abrir();
    await screen.findByRole("list", { name: "Registros de auditoría" });

    await userEvent.selectOptions(screen.getByLabelText("Acción"), "vuelo.editar");
    await waitFor(() => expect(filas()).toHaveLength(2));

    const [reciente, anterior] = filas();
    expect(reciente).toHaveTextContent("STA-00092");
    expect(reciente).toHaveTextContent("Precio primera $ 850.000");
    expect(reciente).toHaveTextContent("Precio primera $ 890.000");

    expect(anterior).toHaveTextContent("STA-00031");
    expect(anterior).toHaveTextContent("Precio económica $ 262.500");
    expect(anterior).toHaveTextContent("Precio económica $ 280.000");
  });

  it("HU-50: sin resultados nombra los filtros activos", async () => {
    abrir("/admin/auditoria?usuario_id=4&accion=vuelo.cancelar");

    expect(
      await screen.findByText(
        "No hay registros de auditoría del usuario mlopez con la acción «Cancelar vuelo».",
      ),
    ).toBeVisible();
    expect(screen.queryByRole("list", { name: "Registros de auditoría" })).toBeNull();
  });

  it("HU-50: pagina de 20 en 20 y la página va en la URL", async () => {
    const { router } = abrir();
    await screen.findByRole("list", { name: "Registros de auditoría" });
    expect(filas()).toHaveLength(20);

    await userEvent.click(screen.getByRole("button", { name: "Página 2" }));
    await waitFor(() => expect(filas()).toHaveLength(7));
    expect(filas()[0]).toHaveTextContent("15/09/2026 10:10");
    expect(filas()[6]).toHaveTextContent("02/09/2026 10:20");
    expect(new URLSearchParams(router.state.location.search).get("pagina")).toBe("2");

    await userEvent.click(screen.getByRole("button", { name: "Anterior" }));
    await waitFor(() => expect(filas()).toHaveLength(20));
    expect(new URLSearchParams(router.state.location.search).get("pagina")).toBeNull();
  });

  it("HU-50: muestra el error de la consulta y permite reintentar", async () => {
    usarApi([
      http.get("*/api/v1/auditoria", () =>
        HttpResponse.json(
          { error: { codigo: "error_interno", mensaje: "Falló la consulta de auditoría." } },
          { status: 500 },
        ),
      ),
    ]);
    abrir();

    expect(await screen.findByText("Falló la consulta de auditoría.")).toBeVisible();
    expect(screen.getByRole("button", { name: "Reintentar" })).toBeVisible();
  });

  it("RNF-27 · HU-50: a 360 px cada registro es una tarjeta sin tabla ni desplazamiento horizontal", async () => {
    abrir();
    await screen.findByRole("list", { name: "Registros de auditoría" });

    expect(screen.queryByRole("table")).toBeNull();
    expect(document.querySelector(".sta-board-wrap")).toBeNull();
    expect(
      document.querySelector(
        '[class*="overflow-x"], [class*="overflow-auto"], [class*="overflow-scroll"]',
      ),
    ).toBeNull();

    const tarjetas = filas();
    expect(tarjetas).toHaveLength(20);
    const ocultaEnCelular =
      '[class~="hidden"], [class~="sr-only"], [class~="invisible"], [class*="max-lg:hidden"], [class*="max-lg:sr-only"], [class*="max-lg:invisible"]';
    const primera = within(tarjetas[0]);

    expect(primera.getByText("25/11/2026 10:00")).toHaveClass("sta-flap");
    for (const etiqueta of ["Usuario", "Acción", "Objeto", "Antes", "Después"]) {
      const texto = primera.getByText(etiqueta);
      expect(texto).toBeVisible();
      expect(texto.closest(ocultaEnCelular)).toBeNull();
    }
    expect(primera.getByText("cruiz")).toBeVisible();
    expect(primera.getByText("Editar vuelo")).toBeVisible();
    expect(primera.getByText("STA-00092")).toBeVisible();
    expect(primera.getByText("Precio primera $ 850.000")).toBeVisible();
    expect(primera.getByText("Precio primera $ 890.000")).toBeVisible();
  });

  it("HU-50: la consulta es de solo lectura, sin acciones para editar ni borrar", async () => {
    abrir();
    await screen.findByRole("list", { name: "Registros de auditoría" });

    expect(screen.queryByRole("button", { name: /Editar|Eliminar|Borrar/ })).toBeNull();
    expect(screen.queryByRole("link", { name: /Editar|Eliminar|Borrar/ })).toBeNull();
  });
});
