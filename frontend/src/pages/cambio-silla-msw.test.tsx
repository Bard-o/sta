// S26 contra la API simulada (src/mocks), con los tiquetes de T3K9WE (vuelo STA-00213, nacional):
// 91620 (Marta) puede cambiar, 91640 (Jorge) ya usó el cambio y 91610 (Laura) ya hizo el check-in.
// La silla 9A la toma otro viajero en el primer intento. El estado del mock dura todo el archivo.
import { screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { getResponse, http, HttpResponse, type RequestHandler } from "msw";
import { useLocation } from "react-router";
import { guardarAccesoCheckin, leerAccesoCheckin, type AvisoCheckin } from "@/auth/acceso-checkin";
import { CONTRASENA_MOCK } from "@/mocks/datos";
import { handlers } from "@/mocks/handlers";
import { CambioSillaPage } from "@/pages/cambio-silla";
import type { ConsultaSalida } from "@/pages/check-in/api";
import { renderRutas } from "@/test/render";

function CheckInFalso() {
  const estado = useLocation().state as AvisoCheckin | null;
  return <p>S24 Check-in. {estado?.avisoCheckin}</p>;
}

const rutas = [
  { path: "/check-in/sillas/:tiqueteId", element: <CambioSillaPage /> },
  { path: "/check-in", element: <CheckInFalso /> },
  { path: "/mis-viajes/compras/:compraId/check-in", element: <p>S25 Check-in de la compra</p> },
];
const DESDE_S25 = `?volver=${encodeURIComponent("/mis-viajes/compras/916/check-in")}`;

/** Devuelve el `X-Acceso-Checkin` de cada petición al check-in de un tiquete (`null` si no lo lleva). */
function usarApi(antes: RequestHandler[] = []) {
  const enviados: (string | null)[] = [];
  vi.mocked(fetch).mockImplementation(async (input) => {
    const peticion = input as Request;
    if (peticion.url.includes("/api/v1/checkin/tiquetes/")) {
      enviados.push(peticion.headers.get("X-Acceso-Checkin"));
    }
    return (
      (await getResponse([...antes, ...handlers], peticion)) ?? new Response(null, { status: 404 })
    );
  });
  return enviados;
}

const pedir = (ruta: string, cuerpo: unknown) =>
  fetch(
    new Request(new URL(ruta, window.location.origin), {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(cuerpo),
    }),
  );

const entrarComoLaura = () =>
  pedir("/api/v1/auth/login", { usuario: "lauragomez", contrasena: CONTRASENA_MOCK });

/** Lo que hace S24 al consultar: guarda el acceso con los tiquetes de la consulta. */
async function consultarRapido(codigo: string) {
  const respuesta = await pedir("/api/v1/checkin/consultas", { codigo });
  const r = (await respuesta.json()) as ConsultaSalida;
  guardarAccesoCheckin(
    r.acceso,
    r.vuelos.flatMap((g) => g.tiquetes.map((t) => t.id)),
  );
}

beforeEach(() => {
  sessionStorage.clear();
  usarApi();
});

const silla = (nombre: RegExp) => screen.getByRole("button", { name: nombre });

describe("S26 · Cambio o confirmación de silla con la API simulada (HU-39)", () => {
  it("RF-54: muestra la cabina con la silla actual, las ocupadas y la otra clase atenuada", async () => {
    await entrarComoLaura();
    renderRutas(rutas, `/check-in/sillas/91620${DESDE_S25}`);

    expect(await screen.findByRole("heading", { name: "Elige tu silla" })).toBeVisible();
    expect(
      screen.getByText(/^Marta Ríos Salazar, económica\. STA-00213 Pereira → Bogotá,/),
    ).toBeVisible();
    expect(screen.getAllByRole("button", { name: /^Silla / })).toHaveLength(150);
    expect(silla(/^Silla 18D, tu silla actual$/)).toHaveTextContent("18D");
    expect(silla(/^Silla 1C, de otra clase$/)).toBeDisabled();
    expect(silla(/^Silla 1A, ocupada$/)).toBeDisabled();
    expect(screen.getByText(/Te queda/)).toHaveTextContent(
      "Te queda 1 cambio. Confirmar tu silla actual no lo gasta.",
    );
    expect(
      screen.getByText("Primera clase aparece atenuada: tu tiquete es de económica."),
    ).toBeVisible();
    expect(screen.getByText("La que eliges")).toBeVisible();
  });

  it("HU-39: si otra persona toma la silla elegida, lo informa, refresca el mapa y pide otra", async () => {
    await entrarComoLaura();
    renderRutas(rutas, `/check-in/sillas/91620${DESDE_S25}`);
    await userEvent.click(await screen.findByRole("button", { name: "Silla 9A, libre" }));
    await userEvent.click(screen.getByRole("button", { name: "Cambiar a 9A" }));
    const dialogo = within(
      await screen.findByRole("dialog", { name: "¿Cambiar tu silla de 18D a 9A?" }),
    );
    expect(
      dialogo.getByText(
        "Tienes un solo cambio de silla por vuelo: después no podrás volver a cambiarla.",
      ),
    ).toBeVisible();
    await userEvent.click(dialogo.getByRole("button", { name: "Cambiar a 9A" }));

    expect(
      await screen.findByText("La silla 9A acaba de ser ocupada por otro viajero. Elige otra."),
    ).toBeVisible();
    expect(screen.queryByRole("dialog")).toBeNull();
    expect(await screen.findByRole("button", { name: "Silla 9A, ocupada" })).toBeDisabled();
    expect(screen.queryByRole("button", { name: /^Cambiar a/ })).toBeNull();
  });

  it("HU-39: cambiar pide confirmación, gasta el cambio y vuelve a donde estaba", async () => {
    await entrarComoLaura();
    renderRutas(rutas, `/check-in/sillas/91620${DESDE_S25}`);
    await userEvent.click(await screen.findByRole("button", { name: "Silla 10A, libre" }));
    expect(screen.getByRole("button", { name: "Silla 10A, seleccionada" })).toBeVisible();
    await userEvent.click(screen.getByRole("button", { name: "Cambiar a 10A" }));
    const dialogo = within(await screen.findByRole("dialog"));
    await userEvent.click(dialogo.getByRole("button", { name: "Cambiar a 10A" }));

    expect(await screen.findByText("S25 Check-in de la compra")).toBeVisible();
  });

  it("HU-39: con el cambio usado solo se puede confirmar, y confirmar no gasta nada", async () => {
    await entrarComoLaura();
    renderRutas(rutas, `/check-in/sillas/91640${DESDE_S25}`);
    expect(
      await screen.findByText(
        "Ya usaste el cambio de silla de este vuelo. Puedes confirmar la silla que tienes.",
      ),
    ).toBeVisible();
    await userEvent.click(silla(/^Silla 25A, libre$/));
    expect(screen.queryByRole("button", { name: /^Cambiar a/ })).toBeNull();

    await userEvent.click(screen.getByRole("button", { name: "Confirmar 19C" }));
    expect(await screen.findByText("S25 Check-in de la compra")).toBeVisible();
  });

  it("con el check-in hecho no deja cambiar ni confirmar", async () => {
    await entrarComoLaura();
    renderRutas(rutas, `/check-in/sillas/91610${DESDE_S25}`);
    expect(
      await screen.findByText("Este viajero ya hizo el check-in: su silla ya no se cambia."),
    ).toBeVisible();
    expect(screen.queryByRole("button", { name: /^Confirmar/ })).toBeNull();
    expect(screen.queryByRole("button", { name: /^Cambiar a/ })).toBeNull();
  });

  it.each([
    [
      "silla_de_otra_clase",
      422,
      "La silla no es de la clase de tu tiquete.",
      { numero_silla: "Elige una silla de tu clase." },
      "La silla no es de la clase de tu tiquete. Elige una silla de tu clase.",
    ],
    [
      "cambio_de_silla_usado",
      409,
      "Ya usaste el cambio de silla de este vuelo. Puedes confirmar la silla que tienes.",
      undefined,
      "Ya usaste el cambio de silla de este vuelo. Puedes confirmar la silla que tienes.",
    ],
    [
      "tiquete_con_checkin",
      409,
      "Este viajero ya hizo el check-in: su silla ya no se cambia.",
      undefined,
      "Este viajero ya hizo el check-in: su silla ya no se cambia.",
    ],
  ])("muestra `%s` con el texto del contrato", async (codigo, status, mensaje, campos, texto) => {
    await entrarComoLaura();
    usarApi([
      http.post("*/api/v1/checkin/tiquetes/:id/silla", () =>
        HttpResponse.json({ error: { codigo, mensaje, campos } }, { status }),
      ),
    ]);
    renderRutas(rutas, `/check-in/sillas/91630${DESDE_S25}`);
    await userEvent.click(await screen.findByRole("button", { name: "Silla 27A, libre" }));
    await userEvent.click(screen.getByRole("button", { name: "Cambiar a 27A" }));
    await userEvent.click(
      within(await screen.findByRole("dialog")).getByRole("button", { name: "Cambiar a 27A" }),
    );
    expect(await screen.findByText(texto)).toBeVisible();
    expect(screen.getByRole("heading", { name: "Elige tu silla" })).toBeVisible();
  });

  it("funciona sin sesión con el acceso del check-in rápido, también al recargar S26", async () => {
    await consultarRapido("T3K9WE");
    renderRutas(rutas, `/check-in/sillas/91650?volver=${encodeURIComponent("/check-in")}`);

    expect(await screen.findByRole("button", { name: "Silla 19D, tu silla actual" })).toBeVisible();
    await userEvent.click(screen.getByRole("button", { name: "Confirmar 19D" }));
    expect(await screen.findByText(/^S24 Check-in\./)).toBeVisible();
  });

  it("con el acceso vencido lo borra y vuelve a S24 con el aviso", async () => {
    guardarAccesoCheckin("vencido", [91620]);
    renderRutas(rutas, "/check-in/sillas/91620");
    expect(
      await screen.findByText(
        "S24 Check-in. Tu consulta de check-in venció. Vuelve a buscar con tu código de reserva o tu documento.",
      ),
    ).toBeVisible();
    expect(leerAccesoCheckin()).toBeNull();
  });

  it("sin sesión ni acceso lleva a S24", async () => {
    renderRutas(rutas, "/check-in/sillas/91620");
    expect(await screen.findByText(/^S24 Check-in\. Busca tu tiquete/)).toBeVisible();
  });

  it("`?volver` solo acepta rutas internas; si no, vuelve a /check-in", async () => {
    await entrarComoLaura();
    renderRutas(rutas, `/check-in/sillas/91620?volver=${encodeURIComponent("//malo.example")}`);
    await waitFor(() =>
      expect(screen.getByRole("link", { name: "Volver sin cambios" })).toHaveAttribute(
        "href",
        "/check-in",
      ),
    );
  });

  it("HU-39, HU-38: con sesión y el acceso de otra consulta en la pestaña, S26 abierta desde S25 usa la sesión", async () => {
    // Convención de acceso de docs/api/iteracion-3.md (§ HU-39): «el cliente con sesión usa los
    // mismos endpoints sin encabezado». Si llega el encabezado, el servidor lo prioriza y con
    // otro tiquete responde 404, así que S26 no lo manda para un tiquete ajeno a la consulta (#220).
    const enviados = usarApi();
    await consultarRapido("M2Z6RD");
    await entrarComoLaura();
    renderRutas(rutas, `/check-in/sillas/91640${DESDE_S25}`);

    expect(
      await screen.findByText(
        "Ya usaste el cambio de silla de este vuelo. Puedes confirmar la silla que tienes.",
      ),
    ).toBeVisible();
    await userEvent.click(screen.getByRole("button", { name: "Confirmar 19C" }));
    expect(await screen.findByText("S25 Check-in de la compra")).toBeVisible();
    expect(enviados.length).toBeGreaterThan(0);
    expect(enviados.every((acceso) => acceso === null)).toBe(true);
  });

  it("HU-39, HU-37: un cliente con sesión que consulta tiquetes ajenos en el check-in rápido usa el acceso", async () => {
    const enviados = usarApi();
    await pedir("/api/v1/auth/login", { usuario: "pedrorios", contrasena: CONTRASENA_MOCK });
    await consultarRapido("T3K9WE");
    renderRutas(rutas, `/check-in/sillas/91650?volver=${encodeURIComponent("/check-in")}`);

    expect(await screen.findByRole("button", { name: "Silla 19D, tu silla actual" })).toBeVisible();
    expect(enviados.length).toBeGreaterThan(0);
    expect(enviados.every((acceso) => acceso !== null && /^acceso-/.test(acceso))).toBe(true);
  });

  it("HU-39: sin sesión, el acceso de otra consulta no se manda y lleva a S24", async () => {
    const enviados = usarApi();
    await consultarRapido("M2Z6RD");
    renderRutas(rutas, "/check-in/sillas/91620");
    expect(await screen.findByText(/^S24 Check-in\. Busca tu tiquete/)).toBeVisible();
    expect(enviados.length).toBeGreaterThan(0);
    expect(enviados.every((acceso) => acceso === null)).toBe(true);
  });

  it("HU-39, HU-38: con sesión y el acceso vencido de su propia consulta, S26 reintenta con la sesión y no pasa por S24", async () => {
    // Un cliente consultó su compra en S24 y, más de 30 min después, abre S26 desde S25: el 403
    // `acceso_vencido` borra el acceso y se reintenta con la sesión, sin el aviso de S24 (#220).
    const enviados = usarApi();
    await entrarComoLaura();
    guardarAccesoCheckin("vencido", [91640]);
    renderRutas(rutas, `/check-in/sillas/91640${DESDE_S25}`);

    expect(
      await screen.findByText(
        "Ya usaste el cambio de silla de este vuelo. Puedes confirmar la silla que tienes.",
      ),
    ).toBeVisible();
    expect(screen.queryByText(/^S24 Check-in\./)).not.toBeInTheDocument();
    expect(enviados).toEqual(["vencido", null]);
    expect(leerAccesoCheckin()).toBeNull();
  });
});
