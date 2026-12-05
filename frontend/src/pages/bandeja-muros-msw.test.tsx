// S28 contra la API simulada (src/mocks): bandeja de muros y respuestas del administrador
// (HU-42, HU-43). El estado del mock dura todo el archivo; cada test lo reinicia.
import { fireEvent, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { getResponse, http, HttpResponse, type RequestHandler } from "msw";
import { RequireRole } from "@/auth/require-role";
import { CONTRASENA_MOCK } from "@/mocks/datos";
import { MENSAJES } from "@/mocks/datos-muro";
import { handlers } from "@/mocks/handlers";
import { db } from "@/mocks/estado";
import { BandejaMurosPage } from "@/pages/bandeja-muros";
import { renderRutas } from "@/test/render";

const rutas = [
  { path: "/login", element: <p>Iniciar sesión</p> },
  {
    element: <RequireRole roles={["admin"]} />,
    children: [{ path: "/admin/muros", element: <BandejaMurosPage /> }],
  },
  { path: "/cliente", element: <p>Inicio del cliente</p> },
  { path: "/root", element: <p>Inicio del root</p> },
];

function usarApi(antes: RequestHandler[] = []) {
  vi.mocked(fetch).mockImplementation(async (input) => {
    const peticion = input as Request;
    return (
      (await getResponse([...antes, ...handlers], peticion)) ?? new Response(null, { status: 404 })
    );
  });
}

const pedir = (ruta: string, cuerpo: unknown) =>
  fetch(
    new Request(new URL(ruta, window.location.origin), {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(cuerpo),
    }),
  );

const entrar = (usuario: string) =>
  pedir("/api/v1/auth/login", { usuario, contrasena: CONTRASENA_MOCK });

const lista = () => screen.getByRole("list", { name: "Mensajes de la bandeja" });
const filas = () => within(lista()).getAllByRole("listitem");
const muroDe = (cliente: string) => screen.findByRole("heading", { name: `Muro de ${cliente}` });

beforeEach(() => {
  sessionStorage.clear();
  db.mensajes = structuredClone(MENSAJES);
  usarApi();
});

describe("S28 · Bandeja de muros y respuesta (HU-42, HU-43)", () => {
  it("HU-42: muestra los pendientes primero, la cantidad, el cliente, el extracto y el estado", async () => {
    await entrar("cruiz");
    renderRutas(rutas, "/admin/muros");

    expect(await screen.findByRole("heading", { name: "Muros de clientes" })).toBeVisible();
    expect(await screen.findByRole("button", { name: "Sin responder (4)" })).toBeVisible();
    expect(await screen.findByText("Elige un mensaje de la bandeja.")).toBeVisible();

    await screen.findByRole("list", { name: "Mensajes de la bandeja" });
    const mensajes = filas();
    expect(mensajes).toHaveLength(6);

    expect(mensajes[0]).toHaveTextContent("Pedro Ríos Arango");
    expect(mensajes[0]).toHaveTextContent("¿Puedo llevar a mi hijo de 16 años solo a Madrid?");
    expect(mensajes[0]).toHaveTextContent("Sin responder");
    expect(mensajes[0]).toHaveTextContent("Hace 5 h");

    expect(mensajes[1]).toHaveTextContent("Ana Pérez");
    expect(mensajes[1]).toHaveTextContent("No me llegó el pasabordo al correo.");
    expect(mensajes[1]).toHaveTextContent("Sin responder");

    expect(mensajes[2]).toHaveTextContent("Laura Gómez Ríos");
    expect(mensajes[2]).toHaveTextContent("¿Pueden revisar si mi pasabordo llegó?");
    expect(mensajes[2]).toHaveTextContent("Sin responder");

    expect(mensajes[3]).toHaveTextContent("Laura Gómez Ríos");
    expect(mensajes[3]).toHaveTextContent("Gracias por la atención del personal en Bogotá.");

    expect(mensajes[4]).toHaveTextContent("Laura Gómez Ríos");
    expect(mensajes[4]).toHaveTextContent("Respondido");

    expect(mensajes[5]).toHaveTextContent("Julián Mesa");
    expect(mensajes[5]).toHaveTextContent("Gracias por la reubicación tan rápida.");
    expect(mensajes[5]).toHaveTextContent("Respondido");
  });

  it("HU-42: filtra por estado y por cliente, y actualiza la cantidad de pendientes", async () => {
    await entrar("cruiz");
    renderRutas(rutas, "/admin/muros");

    await screen.findByRole("list", { name: "Mensajes de la bandeja" });
    await userEvent.click(screen.getByRole("button", { name: "Sin responder (4)" }));
    await waitFor(() => expect(filas()).toHaveLength(4));
    expect(screen.queryByText("Gracias por la reubicación tan rápida.")).toBeNull();

    await userEvent.click(screen.getByRole("button", { name: "Respondidos" }));
    await waitFor(() => expect(filas()).toHaveLength(2));
    expect(filas()[0]).toHaveTextContent("Laura Gómez Ríos");
    expect(filas()[1]).toHaveTextContent("Julián Mesa");

    await userEvent.click(screen.getByRole("button", { name: "Todos" }));
    await waitFor(() => expect(filas()).toHaveLength(6));
    await userEvent.click(screen.getByRole("button", { name: /Ana Pérez/ }));
    await muroDe("Ana Pérez");
    await screen.findByText("Cliente: Ana Pérez");
    await waitFor(() => expect(filas()).toHaveLength(1));
    expect(filas()[0]).toHaveTextContent("No me llegó el pasabordo al correo.");
    expect(screen.getByRole("button", { name: "Sin responder (1)" })).toBeVisible();

    await userEvent.click(screen.getByRole("button", { name: "Quitar filtro" }));
    await waitFor(() => expect(filas()).toHaveLength(6));
  });

  it("HU-42: filtra por fecha y bloquea un rango invertido antes de pedirlo", async () => {
    await entrar("cruiz");
    renderRutas(rutas, "/admin/muros");

    await screen.findByRole("list", { name: "Mensajes de la bandeja" });
    fireEvent.change(screen.getByLabelText("Desde"), { target: { value: "2026-10-01" } });
    fireEvent.change(screen.getByLabelText("Hasta"), { target: { value: "2026-10-01" } });

    await waitFor(() => expect(filas()).toHaveLength(1));
    expect(filas()[0]).toHaveTextContent("¿Pueden revisar si mi pasabordo llegó?");

    fireEvent.change(screen.getByLabelText("Desde"), { target: { value: "2026-10-02" } });
    await screen.findByText("La fecha final no puede ser anterior a la inicial.");
    expect(screen.queryByRole("list", { name: "Mensajes de la bandeja" })).toBeNull();

    const pedidos = vi
      .mocked(fetch)
      .mock.calls.map(([entrada]) => (entrada as Request).url)
      .filter((url) => url.includes("/api/v1/muros/mensajes"));
    expect(pedidos.length).toBeGreaterThan(0);
    expect(
      pedidos.some((url) => url.includes("desde=2026-10-02") && url.includes("hasta=2026-10-01")),
    ).toBe(false);
  });

  it("HU-42: un rango inválido del servidor se muestra en el campo `hasta`", async () => {
    usarApi([
      http.get("*/api/v1/muros/mensajes", () =>
        HttpResponse.json(
          {
            error: {
              codigo: "rango_invalido",
              mensaje: "Revisa los rangos marcados.",
              campos: { hasta: "La fecha final no puede ser anterior a la inicial." },
            },
          },
          { status: 422 },
        ),
      ),
    ]);
    await entrar("cruiz");
    renderRutas(rutas, "/admin/muros?desde=2026-12-01&hasta=2026-12-02");

    expect(
      await screen.findByText("La fecha final no puede ser anterior a la inicial."),
    ).toBeVisible();
    expect(screen.queryByRole("list", { name: "Mensajes de la bandeja" })).toBeNull();
  });

  it("HU-43: muestra cada respuesta firmada, también cuando respondieron dos administradores", async () => {
    await entrar("cruiz");
    renderRutas(rutas, "/admin/muros?cliente=12");

    await muroDe("Laura Gómez Ríos");
    const mensaje = document.getElementById("mensaje-301");
    expect(mensaje).not.toBeNull();
    expect(
      within(mensaje!).getByText("Respondido por María López el 29/09/2026 08:15"),
    ).toBeVisible();
    expect(
      within(mensaje!).getByText("Respondido por Carlos Ruiz el 30/09/2026 10:40"),
    ).toBeVisible();
    expect(
      within(mensaje!).getByText(
        "Laura, lamentamos el retraso. Revisamos el caso y te escribimos con la respuesta formal antes del viernes.",
      ),
    ).toBeVisible();
    expect(
      within(mensaje!).getByText("Ya quedó registrado el reclamo con el número 2026-118."),
    ).toBeVisible();
  });

  it("HU-43: al responder, la respuesta aparece firmada, el mensaje pasa a Respondido y baja el contador", async () => {
    await entrar("cruiz");
    renderRutas(rutas, "/admin/muros?cliente=13");

    await muroDe("Pedro Ríos Arango");
    await userEvent.click(await screen.findByRole("button", { name: "Responder" }));

    await userEvent.type(
      await screen.findByLabelText("Tu respuesta, firmada como Carlos Ruiz"),
      "Con una autorización de los padres puede viajar solo.",
    );
    await userEvent.click(screen.getByRole("button", { name: "Responder" }));

    expect(
      await screen.findByText("Con una autorización de los padres puede viajar solo."),
    ).toBeVisible();
    expect(
      screen.getByText(/^Respondido por Carlos Ruiz el \d{2}\/\d{2}\/\d{4} \d{2}:\d{2}$/),
    ).toBeVisible();
    expect(within(document.getElementById("mensaje-304")!).getByText("Respondido")).toBeVisible();
    expect(await screen.findByRole("button", { name: "Sin responder (3)" })).toBeVisible();

    await waitFor(() => expect(filas()).toHaveLength(6));
    expect(screen.getByRole("button", { name: /Pedro Ríos Arango/ })).toHaveTextContent(
      "Respondido",
    );
  });

  it("HU-43: una respuesta vacía no se envía", async () => {
    await entrar("cruiz");
    renderRutas(rutas, "/admin/muros?cliente=13");

    await muroDe("Pedro Ríos Arango");
    await userEvent.click(await screen.findByRole("button", { name: "Responder" }));
    await userEvent.click(screen.getByRole("button", { name: "Responder" }));

    expect(await screen.findByText("Este campo es obligatorio.")).toBeVisible();
    const envios = vi
      .mocked(fetch)
      .mock.calls.map(([entrada]) => (entrada as Request).url)
      .filter((url) => url.includes("/respuestas"));
    expect(envios).toHaveLength(0);
  });

  it("HU-43: un mensaje ya respondido recibe otra respuesta sin perder las anteriores", async () => {
    await entrar("cruiz");
    renderRutas(rutas, "/admin/muros?cliente=12");

    await muroDe("Laura Gómez Ríos");
    const mensaje = document.getElementById("mensaje-301")!;
    await userEvent.click(within(mensaje).getByRole("button", { name: "Responder" }));
    await userEvent.type(
      screen.getByLabelText("Tu respuesta, firmada como Carlos Ruiz"),
      "Tercera respuesta del equipo.",
    );
    await userEvent.click(within(mensaje).getByRole("button", { name: "Responder" }));

    expect(await screen.findByText("Tercera respuesta del equipo.")).toBeVisible();
    expect(
      within(mensaje).getByText("Respondido por María López el 29/09/2026 08:15"),
    ).toBeVisible();
    expect(
      within(mensaje).getByText("Respondido por Carlos Ruiz el 30/09/2026 10:40"),
    ).toBeVisible();
    expect(within(mensaje).getAllByText(/^Respondido por /)).toHaveLength(3);
  });

  it("RNF-11: el HTML de un mensaje se muestra como texto y no se interpreta", async () => {
    await entrar("cruiz");
    renderRutas(rutas, "/admin/muros?cliente=12");

    await muroDe("Laura Gómez Ríos");
    const mensaje = document.getElementById("mensaje-303")!;
    expect(
      within(mensaje).getByText(
        '<script>alert("hola")</script><img src=x onerror=alert(1)> ¿Pueden revisar si mi pasabordo llegó?',
      ),
    ).toBeVisible();
    expect(mensaje.querySelector("script")).toBeNull();
    expect(mensaje.querySelector("img")).toBeNull();
  });

  it("HU-42: un cliente sin mensajes muestra el muro vacío", async () => {
    await entrar("cruiz");
    renderRutas(rutas, "/admin/muros?cliente=14");

    await muroDe("Sofía Marín Restrepo");
    expect(screen.getByText("Este cliente no tiene mensajes.")).toBeVisible();
  });

  it("HU-42: un cliente inexistente muestra el error del contrato", async () => {
    await entrar("cruiz");
    renderRutas(rutas, "/admin/muros?cliente=999");

    expect(await screen.findByText("El cliente no existe.")).toBeVisible();
  });

  it("HU-43: los errores de la respuesta se muestran junto al campo o como aviso", async () => {
    usarApi([
      http.post("*/api/v1/muros/mensajes/:id/respuestas", () =>
        HttpResponse.json(
          {
            error: {
              codigo: "datos_invalidos",
              mensaje: "Revisa los campos marcados.",
              campos: { texto: "Es demasiado largo." },
            },
          },
          { status: 422 },
        ),
      ),
    ]);
    await entrar("cruiz");
    renderRutas(rutas, "/admin/muros?cliente=13");

    await muroDe("Pedro Ríos Arango");
    await userEvent.click(await screen.findByRole("button", { name: "Responder" }));
    await userEvent.type(
      screen.getByLabelText("Tu respuesta, firmada como Carlos Ruiz"),
      "Una respuesta.",
    );
    await userEvent.click(screen.getByRole("button", { name: "Responder" }));

    expect(await screen.findByText("Es demasiado largo.")).toBeVisible();
  });

  it("HU-43: un mensaje inexistente muestra el aviso del contrato", async () => {
    usarApi([
      http.post("*/api/v1/muros/mensajes/:id/respuestas", () =>
        HttpResponse.json(
          { error: { codigo: "no_encontrado", mensaje: "El mensaje no existe." } },
          { status: 404 },
        ),
      ),
    ]);
    await entrar("cruiz");
    renderRutas(rutas, "/admin/muros?cliente=13");

    await muroDe("Pedro Ríos Arango");
    await userEvent.click(await screen.findByRole("button", { name: "Responder" }));
    await userEvent.type(
      screen.getByLabelText("Tu respuesta, firmada como Carlos Ruiz"),
      "Una respuesta.",
    );
    await userEvent.click(screen.getByRole("button", { name: "Responder" }));

    expect(await screen.findByText("El mensaje no existe.")).toBeVisible();
  });

  it("solo los administradores entran a Muros: el cliente y el root vuelven a su inicio", async () => {
    renderRutas(rutas, "/admin/muros");
    expect(await screen.findByText("Iniciar sesión")).toBeVisible();

    await entrar("lauragomez");
    renderRutas(rutas, "/admin/muros");
    expect(await screen.findByText("Inicio del cliente")).toBeVisible();

    await entrar("root");
    renderRutas(rutas, "/admin/muros");
    expect(await screen.findByText("Inicio del root")).toBeVisible();
  });
});
