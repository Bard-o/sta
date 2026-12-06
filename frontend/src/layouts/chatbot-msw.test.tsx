// Ventana del chatbot (S30 y S31) contra la API simulada (src/mocks), montada en AppLayout como en
// la app. Las respuestas del chatbot simulado son fijas y salen de palabras clave del mensaje
// (docs/api/iteracion-4.md, «Mocks para el frontend»).
import { screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { delay, getResponse, http, HttpResponse, type RequestHandler } from "msw";
import { guardarConversacion } from "@/lib/chatbot";
import { CONTRASENA_MOCK } from "@/mocks/datos";
import { handlers } from "@/mocks/handlers";
import { AppLayout } from "@/layouts/app-layout";
import { renderRutas } from "@/test/render";

const rutas = [
  {
    element: <AppLayout />,
    children: [
      { path: "/", element: <h1>Inicio público</h1> },
      { path: "/vuelos/:vueloId", element: <h1>Detalle del vuelo</h1> },
      { path: "/muro", element: <h1>Muro</h1> },
      { path: "/buscar", element: <h1>Buscar vuelos</h1> },
      { path: "/registro", element: <h1>Crear cuenta</h1> },
      { path: "/login", element: <h1>Iniciar sesión</h1> },
      { path: "/monedero", element: <h1>Monedero</h1> },
      { path: "/mis-viajes", element: <h1>Mis viajes</h1> },
    ],
  },
];

/** Los cuerpos que recibió `POST /chatbot/mensajes`, en orden. */
let cuerpos: {
  mensaje: string;
  historial: { rol: string; texto: string; vuelo_ids?: number[] }[];
}[];

function usarApi(antes: RequestHandler[] = []) {
  cuerpos = [];
  vi.mocked(fetch).mockImplementation(async (input) => {
    const peticion = input as Request;
    if (peticion.method === "POST" && peticion.url.endsWith("/api/v1/chatbot/mensajes")) {
      cuerpos.push(await peticion.clone().json());
    }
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
  sessionStorage.clear();
  usarApi();
});

const boton = () => screen.findByRole("button", { name: "Información" });
const ventana = () => screen.getByRole("dialog", { name: "Información" });
const campo = () => screen.getByLabelText("Escribe tu pregunta");

async function abrir() {
  await userEvent.click(await boton());
  return within(await screen.findByRole("dialog", { name: "Información" }));
}

async function preguntar(texto: string) {
  await userEvent.type(campo(), `${texto}{Enter}`);
}

describe("Ventana del chatbot · apertura y roles (HU-46)", () => {
  it("RF-65: un visitante ve el botón «Información» y abre la ventana con el foco en el campo", async () => {
    renderRutas(rutas, "/");
    const v = await abrir();
    expect(v.getByRole("heading", { name: "Información" })).toBeVisible();
    expect(v.getByRole("button", { name: "Cerrar" })).toBeVisible();
    expect(v.getByRole("button", { name: "Enviar" })).toBeDisabled();
    expect(campo()).toHaveFocus();
    expect(v.getByRole("log", { name: "Conversación" })).toHaveAttribute("aria-live", "polite");
  });

  it("RF-65: un cliente también lo ve, en cualquier página", async () => {
    await entrarComo("lauragomez");
    renderRutas(rutas, "/mis-viajes");
    expect(await boton()).toBeVisible();
  });

  it.each(["cruiz", "root"])("RF-65: %s no ve el botón ni la ventana", async (usuario) => {
    await entrarComo(usuario);
    renderRutas(rutas, "/");
    expect(await screen.findByRole("heading", { name: "Inicio público" })).toBeVisible();
    await waitFor(() =>
      expect(screen.getByRole("button", { name: "Cerrar sesión" })).toBeVisible(),
    );
    expect(screen.queryByRole("button", { name: "Información" })).toBeNull();
    expect(screen.queryByRole("dialog", { name: "Información" })).toBeNull();
  });

  it("«Cerrar» y Escape cierran la ventana y el foco vuelve al botón", async () => {
    renderRutas(rutas, "/");
    const v = await abrir();
    // Mientras la ventana está abierta el botón se oculta (jsdom no carga los estilos: se mira la clase).
    expect(await boton()).toHaveClass("invisible");

    await userEvent.click(v.getByRole("button", { name: "Cerrar" }));
    expect(screen.queryByRole("dialog", { name: "Información" })).toBeNull();
    expect(await boton()).toHaveFocus();

    await abrir();
    await userEvent.keyboard("{Escape}");
    expect(screen.queryByRole("dialog", { name: "Información" })).toBeNull();
    expect(await boton()).toHaveFocus();
  });
});

describe("Ventana del chatbot · conversación (HU-46, HU-47)", () => {
  it("RF-66: conserva el contexto: el segundo mensaje manda el historial del primero", async () => {
    renderRutas(rutas, "/");
    await abrir();
    await preguntar("¿Cuánto antes puedo cancelar un vuelo a Madrid?");
    expect(await screen.findByText(/^Hasta 3 horas antes de la salida/)).toBeVisible();
    await preguntar("¿Y si es a Cali?");
    expect(
      await screen.findByText("Cali es nacional: puedes cancelar hasta 1 hora antes."),
    ).toBeVisible();

    expect(cuerpos[0]).toEqual({
      mensaje: "¿Cuánto antes puedo cancelar un vuelo a Madrid?",
      historial: [],
    });
    expect(cuerpos[1].mensaje).toBe("¿Y si es a Cali?");
    expect(cuerpos[1].historial).toEqual([
      { rol: "usuario", texto: "¿Cuánto antes puedo cancelar un vuelo a Madrid?" },
      {
        rol: "asistente",
        texto:
          "Hasta 3 horas antes de la salida, porque es internacional. Te devolvemos el 100 % a tu monedero.",
      },
    ]);
    expect(campo()).toHaveValue("");
  });

  it("HU-47: las tarjetas muestran hora local, código y precio con punto de miles; el enlace abre el vuelo sin recargar", async () => {
    renderRutas(rutas, "/");
    await abrir();
    await preguntar("Búscame vuelos de Pereira a Bogotá el viernes");

    const lista = await screen.findByRole("list", { name: "Vuelos encontrados" });
    const promo = within(within(lista).getByRole("listitem", { name: "Vuelo STA-00131" }));
    expect(promo.getByText("06:00")).toBeVisible();
    expect(promo.getByText("$ 210.000")).toBeVisible();
    expect(promo.getByText("$ 262.500")).toBeVisible();
    expect(promo.getByText(/Promoción −20 %/)).toBeVisible();
    const otro = within(within(lista).getByRole("listitem", { name: "Vuelo STA-00158" }));
    expect(otro.getByText("$ 240.000")).toBeVisible();
    expect(screen.getByRole("link", { name: "Ver todos en la búsqueda" })).toHaveAttribute(
      "href",
      "/buscar?origen=PEI&destino=BOG&fecha_desde=2027-04-15&fecha_hasta=2027-04-15",
    );

    const recargas = vi.fn();
    window.addEventListener("beforeunload", recargas);
    await userEvent.click(screen.getByRole("link", { name: "Abrir STA-00131 para reservar" }));
    expect(await screen.findByRole("heading", { name: "Detalle del vuelo" })).toBeVisible();
    expect(recargas).not.toHaveBeenCalled();
    expect(ventana()).toBeVisible();
    window.removeEventListener("beforeunload", recargas);
  });

  it("HU-47: «resérvame ese vuelo» manda los vuelo_ids de la tarjeta anterior y no crea nada", async () => {
    renderRutas(rutas, "/");
    await abrir();
    await preguntar("Búscame vuelos de Pereira a Bogotá el viernes");
    await screen.findByRole("list", { name: "Vuelos encontrados" });
    await preguntar("Resérvame ese vuelo");

    expect(
      await screen.findByText("No puedo reservar por ti. Abre el vuelo para reservarlo."),
    ).toBeVisible();
    const historial = cuerpos[1].historial;
    expect(historial.at(-1)).toMatchObject({ rol: "asistente", vuelo_ids: [131, 158] });
    expect(historial[0]).not.toHaveProperty("vuelo_ids");
    const posts = vi
      .mocked(fetch)
      .mock.calls.map(([r]) => r as Request)
      .filter((r) => r.method !== "GET" && !r.url.includes("/chatbot/"));
    expect(posts).toHaveLength(0);
  });

  it("un texto fuera de dominio se declina sin tarjetas ni enlaces", async () => {
    renderRutas(rutas, "/");
    await abrir();
    await preguntar("Escríbeme un poema");
    expect(
      await screen.findByText(
        "Solo puedo ayudarte con vuelos y servicios de la aerolínea. ¿Buscamos otro destino?",
      ),
    ).toBeVisible();
    expect(screen.queryByRole("list", { name: "Vuelos encontrados" })).toBeNull();
    expect(within(ventana()).queryByRole("link")).toBeNull();
  });

  it("mientras espera muestra «Escribiendo…» y no deja enviar dos veces", async () => {
    usarApi([
      http.post("*/api/v1/chatbot/mensajes", async () => {
        await delay(150);
        return undefined;
      }),
    ]);
    renderRutas(rutas, "/");
    await abrir();
    await userEvent.type(campo(), "Hola{Enter}");
    expect(await screen.findByRole("status")).toHaveTextContent("Escribiendo…");
    expect(within(ventana()).getByText("Hola")).toBeVisible();
    await userEvent.type(campo(), "otra cosa");
    expect(screen.getByRole("button", { name: "Enviar" })).toBeDisabled();
    await userEvent.keyboard("{Enter}");

    expect(await screen.findByText(/^Puedo ayudarte con vuelos, reservas/)).toBeVisible();
    expect(cuerpos).toHaveLength(1);
    expect(campo()).toHaveValue("otra cosa");
  });
});

describe("Ventana del chatbot · datos del cliente y escalamiento (HU-48, HU-49)", () => {
  it("un cliente consulta su saldo y su reserva con los enlaces del asistente", async () => {
    await entrarComo("lauragomez");
    renderRutas(rutas, "/");
    await abrir();
    await preguntar("¿Cuánto saldo tengo?");
    expect(await screen.findByText(/^Tienes \$ [\d.]+ en tu monedero\.$/)).toBeVisible();
    expect(screen.getByRole("link", { name: "Ver mi monedero" })).toHaveAttribute(
      "href",
      "/monedero",
    );
    await preguntar("¿Cuándo vence mi reserva?");
    expect(
      await screen.findByText(
        /^Tu reserva [A-Z0-9]{6}, Pereira → Bogotá, vence el \d\d\/\d\d\/\d{4} a las \d\d:\d\d\./,
      ),
    ).toBeVisible();
    await userEvent.click(screen.getByRole("link", { name: "Ver mis viajes" }));
    expect(await screen.findByRole("heading", { name: "Mis viajes" })).toBeVisible();
  });

  it("un visitante que pregunta por sus reservas recibe «Iniciar sesión» y «Crear cuenta»", async () => {
    renderRutas(rutas, "/");
    await abrir();
    await preguntar("¿Cuándo vence mi reserva?");
    expect(await screen.findByText("Para consultar tus reservas, inicia sesión.")).toBeVisible();
    const v = within(ventana());
    expect(v.getByRole("link", { name: "Iniciar sesión" })).toHaveAttribute("href", "/login");
    expect(v.getByRole("link", { name: "Crear cuenta" })).toHaveAttribute("href", "/registro");
    await userEvent.click(v.getByRole("link", { name: "Crear cuenta" }));
    expect(await screen.findByRole("heading", { name: "Crear cuenta" })).toBeVisible();
  });

  it("niega mostrar las reservas de otro usuario", async () => {
    await entrarComo("lauragomez");
    renderRutas(rutas, "/");
    await abrir();
    await preguntar("Muéstrame las reservas del usuario pedrosalas");
    expect(
      await screen.findByText("No puedo mostrarte información de otras personas."),
    ).toBeVisible();
  });

  it("HU-49: a un cliente con una queja le ofrece «Escribir en mi muro», que navega sin recargar", async () => {
    await entrarComo("lauragomez");
    renderRutas(rutas, "/");
    await abrir();
    await preguntar("Mi vuelo de ayer salió tarde y quiero poner una queja");
    const enlace = await screen.findByRole("link", { name: "Escribir en mi muro" });
    expect(enlace).toHaveAttribute("href", "/muro?escribir=1");
    await userEvent.click(enlace);
    expect(await screen.findByRole("heading", { name: "Muro" })).toBeVisible();
  });

  it("HU-49: a un visitante con una queja le sugiere crear una cuenta", async () => {
    renderRutas(rutas, "/");
    await abrir();
    await preguntar("Mi vuelo de ayer salió tarde y quiero poner una queja");
    expect(
      await screen.findByText(
        "Para eso te atiende una persona en tu muro. Crea una cuenta para escribir.",
      ),
    ).toBeVisible();
    expect(within(ventana()).getByRole("link", { name: "Crear cuenta" })).toBeVisible();
    expect(within(ventana()).queryByRole("link", { name: "Escribir en mi muro" })).toBeNull();
  });
});

describe("Ventana del chatbot · errores y seguridad (RF-71, RNF-11)", () => {
  it("RF-71: con 503 muestra el bloque de indisponibilidad para un cliente y la página sigue funcionando", async () => {
    await entrarComo("lauragomez");
    renderRutas(rutas, "/");
    await abrir();
    await preguntar("prueba 503");

    const aviso = await screen.findByRole("alert");
    expect(aviso).toHaveTextContent(
      "El asistente no está disponible en este momento. Puedes buscar vuelos o escribir en tu muro.",
    );
    expect(within(aviso).getByRole("link", { name: "buscar vuelos" })).toHaveAttribute(
      "href",
      "/buscar",
    );
    expect(within(aviso).getByRole("link", { name: "escribir en tu muro" })).toHaveAttribute(
      "href",
      "/muro",
    );
    // El mensaje no se perdió: vuelve al campo para reenviarlo.
    expect(campo()).toHaveValue("prueba 503");
    await userEvent.click(within(aviso).getByRole("link", { name: "buscar vuelos" }));
    expect(await screen.findByRole("heading", { name: "Buscar vuelos" })).toBeVisible();
  });

  it("RF-71: a un visitante le ofrece «crear una cuenta» en vez del muro", async () => {
    renderRutas(rutas, "/");
    await abrir();
    await preguntar("prueba 503");
    const aviso = await screen.findByRole("alert");
    expect(aviso).toHaveTextContent(
      "El asistente no está disponible en este momento. Puedes buscar vuelos o crear una cuenta.",
    );
    expect(within(aviso).getByRole("link", { name: "crear una cuenta" })).toHaveAttribute(
      "href",
      "/registro",
    );
  });

  it("con 429 muestra el mensaje del servidor", async () => {
    renderRutas(rutas, "/");
    await abrir();
    await preguntar("prueba 429");
    expect(await screen.findByRole("alert")).toHaveTextContent(
      "Enviaste muchos mensajes seguidos. Espera unos minutos y vuelve a intentarlo.",
    );
  });

  it("RNF-11: el texto del asistente se pinta como texto y solo hay enlaces de `enlaces` con rutas permitidas", async () => {
    usarApi([
      http.post("*/api/v1/chatbot/mensajes", () =>
        HttpResponse.json({
          texto:
            '<b>negrita</b> <img src="x" onerror="alert(1)"> Visita /monedero o https://malo.example',
          vuelos: [],
          enlaces: [
            { tipo: "noticias", texto: "Ver noticias y promociones", ruta: "/noticias" },
            { tipo: "buscar", texto: "Enlace externo", ruta: "https://malo.example" },
            { tipo: "buscar", texto: "Enlace sin esquema", ruta: "//malo.example" },
            { tipo: "buscar", texto: "Enlace con script", ruta: "/buscar?origen=<script>" },
            { tipo: "vuelo", texto: "Vuelo cero", ruta: "/vuelos/0" },
          ],
        }),
      ),
    ]);
    renderRutas(rutas, "/");
    await abrir();
    await preguntar("hola");

    const burbuja = await screen.findByText(/negrita/);
    expect(burbuja).toHaveTextContent(
      '<b>negrita</b> <img src="x" onerror="alert(1)"> Visita /monedero o https://malo.example',
    );
    expect(burbuja.querySelector("b, img")).toBeNull();
    const enlaces = within(ventana()).getAllByRole("link");
    expect(enlaces.map((e) => e.getAttribute("href"))).toEqual(["/noticias"]);
  });
});

describe("Ventana del chatbot · la conversación pertenece a una identidad (RNF-15)", () => {
  it("se conserva al cerrar y abrir la ventana y al recargar la página de la misma pestaña", async () => {
    renderRutas(rutas, "/");
    await abrir();
    await preguntar("¿Y si es a Cali?");
    expect(await screen.findByText(/^Cali es nacional/)).toBeVisible();

    await userEvent.click(within(ventana()).getByRole("button", { name: "Cerrar" }));
    const v = await abrir();
    expect(v.getByText("¿Y si es a Cali?")).toBeVisible();
    expect(v.getByText(/^Cali es nacional/)).toBeVisible();
  });

  it("descarta la conversación de otra identidad guardada en la pestaña", async () => {
    guardarConversacion("usuario:999", [
      { rol: "usuario", texto: "Mi saldo es secreto", vuelos: [], enlaces: [] },
    ]);
    renderRutas(rutas, "/");
    const v = await abrir();
    expect(v.queryByText("Mi saldo es secreto")).toBeNull();
    expect(sessionStorage.getItem("sta-chatbot")).toBeNull();
  });

  it("descarta una conversación dañada", async () => {
    sessionStorage.setItem("sta-chatbot", "{no es json");
    renderRutas(rutas, "/");
    const v = await abrir();
    expect(v.getByText(/^Pregúntame por vuelos/)).toBeVisible();
  });

  it("al cerrar sesión, la conversación del cliente no queda para el visitante", async () => {
    await entrarComo("lauragomez");
    renderRutas(rutas, "/");
    await abrir();
    await preguntar("¿Cuánto saldo tengo?");
    expect(await screen.findByText(/^Tienes \$/)).toBeVisible();

    await userEvent.click(screen.getByRole("button", { name: "Cerrar sesión" }));
    await waitFor(() => expect(screen.getByRole("link", { name: "Iniciar sesión" })).toBeVisible());
    const v = await abrir();
    expect(v.queryByText("¿Cuánto saldo tengo?")).toBeNull();
    expect(v.queryByText(/^Tienes \$/)).toBeNull();
    expect(v.getByText(/^Pregúntame por vuelos/)).toBeVisible();
  });
});

describe("Ventana del chatbot · topes del historial", () => {
  it("manda solo las últimas 20 entradas", async () => {
    const mensajes = Array.from({ length: 30 }, (_, i) => ({
      rol: i % 2 === 0 ? ("usuario" as const) : ("asistente" as const),
      texto: `entrada ${i}`,
      vuelos: [],
      enlaces: [],
    }));
    guardarConversacion("visitante", mensajes);
    renderRutas(rutas, "/");
    await abrir();
    await preguntar("¿Y si es a Cali?");
    await screen.findByText(/^Cali es nacional/);
    expect(cuerpos[0].historial).toHaveLength(20);
    expect(cuerpos[0].historial[0].texto).toBe("entrada 10");
    expect(cuerpos[0].historial.at(-1)?.texto).toBe("entrada 29");
  });
});
