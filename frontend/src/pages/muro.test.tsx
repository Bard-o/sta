import { cleanup, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { Link } from "react-router";
import type { Schemas } from "@/api/client";
import { RequireRole } from "@/auth/require-role";
import { MuroPage } from "@/pages/muro";
import { ADMIN, responderApi, sesionDe, SIN_SESION } from "@/test/api";
import { renderRutas } from "@/test/render";

type Mensaje = Schemas["MensajeMuro"];
type Respuesta = Mensaje["respuestas"][number];
type Pagina = Schemas["PaginaMensajesMuro"];

const MURO = "GET /api/v1/muro";
const PUBLICAR = "POST /api/v1/muro/mensajes";

const respuesta = (cambios: Partial<Respuesta> = {}): Respuesta => ({
  id: 3011,
  texto: "Laura, lamentamos el retraso. Revisamos el caso y te escribimos con la respuesta formal.",
  creada_en: "2026-09-29T13:15:00Z",
  administrador: { id: 4, nombre: "María López" },
  ...cambios,
});

const mensaje = (cambios: Partial<Mensaje> = {}): Mensaje => ({
  id: 301,
  tipo: "reclamo",
  texto: "Mi vuelo STA-00012 salió con 40 minutos de retraso.",
  creado_en: "2026-09-29T00:02:00Z",
  estado: "sin_responder",
  respuestas: [],
  ...cambios,
});

const MENSAJE_CON_RESPUESTAS = mensaje({
  estado: "respondido",
  respuestas: [
    respuesta(),
    respuesta({
      id: 3012,
      texto: "Ya quedó registrado el reclamo con el número 2026-118.",
      creada_en: "2026-09-30T15:40:00Z",
      administrador: { id: 3, nombre: "Carlos Ruiz" },
    }),
  ],
});

const pagina = (items: Mensaje[], extra: Partial<Pagina> = {}): Pagina => ({
  items,
  total: items.length,
  pagina: 1,
  por_pagina: 20,
  ...extra,
});

const ok = (body: unknown) => ({ status: 200, body });

type Rutas = Parameters<typeof responderApi>[0];

const base = (extra: Rutas = {}): Rutas => ({
  [MURO]: ok(pagina([MENSAJE_CON_RESPUESTAS])),
  ...extra,
});

const abrir = (url = "/muro") => renderRutas([{ path: "/muro", element: <MuroPage /> }], url);

const area = () => screen.getByLabelText("Mensaje") as HTMLTextAreaElement;

const peticiones = () =>
  vi
    .mocked(fetch)
    .mock.calls.map(([r]) => r as Request)
    .filter((r) => r.method === "POST");

const consultas = () =>
  vi
    .mocked(fetch)
    .mock.calls.map(([r]) => new URL((r as Request).url))
    .filter((u) => u.pathname === "/api/v1/muro");
const ultima = () => consultas().at(-1)!;

describe("S27 · Muro del cliente (HU-41)", () => {
  it("HU-41: muestra fecha, hora y tipo de cada mensaje, y quién respondió cada respuesta", async () => {
    responderApi(base());
    abrir();

    const articulo = (
      await screen.findByText("Mi vuelo STA-00012 salió con 40 minutos de retraso.")
    ).closest("article")!;
    expect(within(articulo).getByText("Tú, 28/09/2026 19:02")).toBeVisible();
    expect(within(articulo).getByText("Reclamo")).toBeVisible();
    expect(
      within(articulo).getByText("Respondido por María López el 29/09/2026 08:15"),
    ).toBeVisible();
    expect(
      within(articulo).getByText("Respondido por Carlos Ruiz el 30/09/2026 10:40"),
    ).toBeVisible();
  });

  it("HU-41: un mensaje vacío o de solo espacios no se publica y el error queda junto al campo", async () => {
    responderApi(base());
    abrir();
    await screen.findByText("Tú, 28/09/2026 19:02");

    const publicar = screen.getByRole("button", { name: "Publicar en mi muro" });
    await userEvent.click(publicar);

    expect(await screen.findByText("Este campo es obligatorio.")).toBeVisible();
    expect(area()).toHaveAttribute("aria-invalid", "true");
    expect(peticiones()).toHaveLength(0);

    await userEvent.type(area(), "   ");
    await userEvent.click(publicar);
    await waitFor(() => expect(peticiones()).toHaveLength(0));
  });

  it("HU-41: al publicar, el mensaje aparece en la lista y el formulario se limpia", async () => {
    let mensajes = [MENSAJE_CON_RESPUESTAS];
    const nuevo = mensaje({
      id: 400,
      tipo: "queja",
      texto: "No me llegó el pasabordo al correo.",
      creado_en: "2026-10-02T14:00:00Z",
    });
    responderApi({
      [MURO]: () => ok(pagina(mensajes)),
      [PUBLICAR]: () => {
        mensajes = [nuevo, ...mensajes];
        return { status: 201, body: nuevo };
      },
    });
    abrir();
    await screen.findByText("Tú, 28/09/2026 19:02");

    await userEvent.click(screen.getByRole("button", { name: "Queja" }));
    await userEvent.type(area(), "No me llegó el pasabordo al correo.");
    await userEvent.click(screen.getByRole("button", { name: "Publicar en mi muro" }));

    expect(await screen.findByText("No me llegó el pasabordo al correo.")).toBeVisible();
    expect(area()).toHaveValue("");
    const [post] = peticiones();
    expect(await post.clone().json()).toMatchObject({
      tipo: "queja",
      texto: "No me llegó el pasabordo al correo.",
    });
  });

  it("HU-41: no hay opciones para editar ni borrar y el formulario lo advierte", async () => {
    responderApi(base());
    abrir();
    await screen.findByText("Tú, 28/09/2026 19:02");

    expect(
      screen.getByText("Una vez publicado, el mensaje no se puede editar ni borrar."),
    ).toBeVisible();
    expect(screen.queryByRole("button", { name: /editar|eliminar|borrar/i })).toBeNull();
    expect(screen.queryByRole("link", { name: /editar|eliminar|borrar/i })).toBeNull();
  });

  it("HU-41 · RNF-11: <script> y <img onerror> se muestran como texto y no se ejecutan", async () => {
    const alerta = vi.spyOn(window, "alert").mockImplementation(() => {});
    const conScript = mensaje({
      id: 303,
      tipo: "peticion",
      texto: '<script>alert("hola")</script>',
      creado_en: "2026-10-01T14:30:00Z",
    });
    const conImagen = mensaje({
      id: 304,
      tipo: "peticion",
      texto: "<img src=x onerror=alert(1)>",
      creado_en: "2026-10-01T14:31:00Z",
    });
    responderApi({ [MURO]: ok(pagina([conScript, conImagen])) });
    abrir();

    expect(await screen.findByText('<script>alert("hola")</script>')).toBeVisible();
    expect(screen.getByText("<img src=x onerror=alert(1)>")).toBeVisible();
    expect(document.querySelector("script")).toBeNull();
    expect(document.querySelector("img")).toBeNull();
    expect(alerta).not.toHaveBeenCalled();
    alerta.mockRestore();
  });

  it("HU-41: un muro sin mensajes muestra el estado vacío e invita a escribir", async () => {
    responderApi({ [MURO]: ok(pagina([])) });
    abrir();

    expect(await screen.findByText("Todavía no tienes mensajes.")).toBeVisible();
    expect(screen.getByText(/Escribe el primero/)).toBeVisible();
    expect(area()).toBeVisible();
  });

  it("HU-41: el 422 del servidor se muestra junto al campo", async () => {
    responderApi(
      base({
        [PUBLICAR]: {
          status: 422,
          body: {
            error: {
              codigo: "datos_invalidos",
              mensaje: "Revisa los campos marcados.",
              campos: { texto: "Es demasiado largo." },
            },
          },
        },
      }),
    );
    abrir();
    await screen.findByText("Tú, 28/09/2026 19:02");

    await userEvent.type(area(), "Un mensaje válido");
    await userEvent.click(screen.getByRole("button", { name: "Publicar en mi muro" }));

    expect(await screen.findByText("Es demasiado largo.")).toBeVisible();
    expect(area()).toHaveAttribute("aria-invalid", "true");
  });

  it("HU-41: si falla la carga del muro, muestra el aviso sin romper la pantalla", async () => {
    responderApi({
      [MURO]: {
        status: 500,
        body: {
          error: { codigo: "error_interno", mensaje: "No pudimos cargar tu muro." },
        },
      },
    });
    abrir();

    expect(await screen.findByText("No pudimos cargar tu muro.")).toBeVisible();
    expect(area()).toBeVisible();
  });

  it("HU-41: publica el texto sin recortar espacios", async () => {
    let mensajes: Mensaje[] = [];
    const nuevo = mensaje({
      id: 400,
      tipo: "queja",
      texto: "  Hola  ",
      creado_en: "2026-10-02T14:00:00Z",
    });
    responderApi({
      [MURO]: () => ok(pagina(mensajes)),
      [PUBLICAR]: () => {
        mensajes = [nuevo];
        return { status: 201, body: nuevo };
      },
    });
    abrir();
    await screen.findByText("Todavía no tienes mensajes.");

    await userEvent.type(area(), "  Hola  ");
    await userEvent.click(screen.getByRole("button", { name: "Publicar en mi muro" }));

    const parrafo = await screen.findByText("Hola", { selector: "p" });
    expect(parrafo.textContent).toBe("  Hola  ");
    const [post] = peticiones();
    expect(await post.clone().json()).toMatchObject({ texto: "  Hola  " });
  });

  it("HU-41: respeta el orden del servidor (más reciente primero)", async () => {
    const reciente = mensaje({
      id: 303,
      texto: "Mensaje más reciente",
      creado_en: "2026-10-01T14:30:00Z",
    });
    const antiguo = mensaje({
      id: 301,
      texto: "Mensaje más antiguo",
      creado_en: "2026-09-29T00:02:00Z",
    });
    responderApi({ [MURO]: ok(pagina([reciente, antiguo])) });
    abrir();

    await screen.findByText("Mensaje más reciente");
    const region = screen.getByRole("region", { name: "Tus mensajes" });
    const articulos = within(region).getAllByRole("article");
    expect(within(articulos[0]).getByText("Mensaje más reciente")).toBeVisible();
    expect(within(articulos[1]).getByText("Mensaje más antiguo")).toBeVisible();
  });

  it("HU-41: sin sesión lleva al login y un administrador no ve el muro", async () => {
    const rutas = [
      {
        element: <RequireRole roles={["cliente"]} />,
        children: [{ path: "/muro", element: <MuroPage /> }],
      },
      { path: "/login", element: <p>Iniciar sesión</p> },
      { path: "/admin", element: <p>Inicio del administrador</p> },
    ];

    responderApi({ "GET /api/v1/auth/me": SIN_SESION });
    const { router } = renderRutas(rutas, "/muro");
    expect(await screen.findByText("Iniciar sesión")).toBeVisible();
    expect(router.state.location.pathname).toBe("/login");
    expect(decodeURIComponent(router.state.location.search)).toBe("?next=/muro");

    cleanup();
    responderApi({ "GET /api/v1/auth/me": sesionDe(ADMIN) });
    renderRutas(rutas, "/muro");
    expect(await screen.findByText("Inicio del administrador")).toBeVisible();
  });

  it("HU-41: un mensaje sigue visible al volver a montar la pantalla", async () => {
    responderApi({ [MURO]: ok(pagina([MENSAJE_CON_RESPUESTAS])) });
    abrir();
    expect(await screen.findByText("Tú, 28/09/2026 19:02")).toBeVisible();

    cleanup();
    abrir();
    expect(await screen.findByText("Tú, 28/09/2026 19:02")).toBeVisible();
  });

  it("HU-41: pagina el muro de 20 en 20", async () => {
    responderApi({
      [MURO]: (url: URL) =>
        ok(
          pagina([MENSAJE_CON_RESPUESTAS], {
            total: 45,
            pagina: Math.max(1, Number(url.searchParams.get("pagina") ?? 1)),
          }),
        ),
    });
    abrir();
    await screen.findByText("Tú, 28/09/2026 19:02");

    await userEvent.click(screen.getByRole("button", { name: "Siguiente" }));

    await waitFor(() => expect(ultima().searchParams.get("pagina")).toBe("2"));
    expect(ultima().searchParams.get("por_pagina")).toBe("20");
  });
});

describe("S27 · Escalamiento desde el chatbot (HU-49)", () => {
  it("HU-49: /muro?escribir=1 abre el muro con el campo del mensaje enfocado", async () => {
    responderApi(base());
    abrir("/muro?escribir=1");

    await screen.findByText("Tú, 28/09/2026 19:02");
    expect(area()).toHaveFocus();
  });

  it("HU-49: /muro?escribir=1 lleva la vista hasta el campo del mensaje", async () => {
    const desplazar = vi.spyOn(Element.prototype, "scrollIntoView");
    responderApi(base());
    abrir("/muro?escribir=1");

    await screen.findByText("Tú, 28/09/2026 19:02");
    expect(desplazar).toHaveBeenCalledWith({ block: "center" });
    expect(desplazar.mock.instances.at(-1)).toBe(area());
    desplazar.mockRestore();
  });

  it("HU-49: el desplazamiento ocurre después de cargar los mensajes", async () => {
    const mensajesVisibles: boolean[] = [];
    const desplazar = vi.spyOn(Element.prototype, "scrollIntoView").mockImplementation(() => {
      mensajesVisibles.push(screen.queryByText("Tú, 28/09/2026 19:02") !== null);
    });
    responderApi(base());
    abrir("/muro?escribir=1");

    await screen.findByText("Tú, 28/09/2026 19:02");
    await waitFor(() => expect(desplazar).toHaveBeenCalled());
    expect(mensajesVisibles).toEqual([true]);
    desplazar.mockRestore();
  });

  it("HU-49: sin el parámetro, el muro no roba el foco", async () => {
    responderApi(base());
    abrir();

    await screen.findByText("Tú, 28/09/2026 19:02");
    expect(area()).not.toHaveFocus();
  });

  it("HU-49: el enlace del chatbot abre el muro listo para escribir", async () => {
    responderApi(base());
    const { router } = renderRutas(
      [
        { path: "/chat", element: <Link to="/muro?escribir=1">Escribir en mi muro</Link> },
        { path: "/muro", element: <MuroPage /> },
      ],
      "/chat",
    );

    await userEvent.click(screen.getByRole("link", { name: "Escribir en mi muro" }));

    expect(router.state.location.pathname).toBe("/muro");
    expect(router.state.location.search).toBe("?escribir=1");
    await screen.findByText("Tú, 28/09/2026 19:02");
    expect(area()).toHaveFocus();
  });
});
