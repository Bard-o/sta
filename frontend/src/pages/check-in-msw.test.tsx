// S24 contra la API simulada (src/mocks): T3K9WE (STA-00213, ventana abierta; Laura ya hizo el
// check-in), M2Z6RD (por abrir), Q4W8ZT (cerrada), ZZZZZZ (sin tiquetes) y BLQ429 (bloqueo por
// intentos). El estado del mock dura todo el archivo: el check-in se hace al final.
import { screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { getResponse, http, HttpResponse, type RequestHandler } from "msw";
import {
  encabezadoCheckin,
  guardarAccesoCheckin,
  leerAccesoCheckin,
  type AvisoCheckin,
} from "@/auth/acceso-checkin";
import { handlers } from "@/mocks/handlers";
import { CheckInPage } from "@/pages/check-in";
import { guardarConsulta } from "@/pages/check-in/consulta-guardada";
import { renderRutas } from "@/test/render";

const rutas = [
  { path: "/check-in", element: <CheckInPage /> },
  { path: "/check-in/sillas/:tiqueteId", element: <p>S26 Sillas</p> },
];

function usarApi(antes: RequestHandler[] = []) {
  vi.mocked(fetch).mockImplementation(async (input) => {
    const peticion = input as Request;
    return (
      (await getResponse([...antes, ...handlers], peticion)) ?? new Response(null, { status: 404 })
    );
  });
}

beforeEach(() => {
  sessionStorage.clear();
  usarApi();
});

async function buscarCodigo(codigo: string) {
  renderRutas(rutas, "/check-in");
  await userEvent.type(screen.getByLabelText("Código de reserva"), codigo);
  await userEvent.click(screen.getByRole("button", { name: "Buscar" }));
}

const vuelo = async (codigo: string) =>
  within(await screen.findByRole("region", { name: `Vuelo ${codigo}` }));

describe("S24 · Check-in rápido con la API simulada (HU-37)", () => {
  it("RF-50: con el código lista los viajeros de la compra; RF-49: dice hasta cuándo está abierto", async () => {
    await buscarCodigo("t3k9we");
    const grupo = await vuelo("STA-00213");
    expect(
      grupo.getByText(
        /^STA-00213 Pereira → Bogotá, \d\d\/\d\d\/\d{4} \d\d:\d\d\. Check-in abierto hasta el \d\d\/\d\d\/\d{4} a las \d\d:\d\d\./,
      ),
    ).toBeVisible();
    for (const nombre of [
      "Laura Gómez Ríos",
      "Marta Ríos Salazar",
      "Tomás Gómez Ríos",
      "Jorge Gómez Arango",
      "Lucía Ríos Mejía",
    ]) {
      expect(grupo.getByRole("checkbox", { name: nombre })).toBeVisible();
    }
    expect(grupo.getByRole("checkbox", { name: "Laura Gómez Ríos" })).toBeDisabled();
    expect(grupo.getByText("Check-in hecho")).toBeVisible();
    expect(grupo.getAllByText(/Reserva T3K9WE/)).toHaveLength(5);
    expect(screen.getByText("Después no podrás cambiar la silla ni cancelar.")).toBeVisible();
    expect(screen.getByRole("button", { name: "Hacer check-in" })).toBeDisabled();
    expect(leerAccesoCheckin()).toMatch(/^acceso-/);
    // HU-37: S24 guarda el acceso con los tiquetes de la consulta.
    expect(encabezadoCheckin(91620)).toEqual({ "X-Acceso-Checkin": leerAccesoCheckin() });
    expect(encabezadoCheckin(91410)).toEqual({});
  });

  it("HU-37: cada viajero pendiente puede ir a S26 y volver", async () => {
    await buscarCodigo("T3K9WE");
    const grupo = await vuelo("STA-00213");
    const enlaces = grupo.getAllByRole("link", { name: "Cambiar o confirmar silla" });
    expect(enlaces).toHaveLength(4); // Laura ya hizo el check-in
    expect(enlaces[0]).toHaveAttribute("href", "/check-in/sillas/91620?volver=%2Fcheck-in");
    await userEvent.click(enlaces[0]);
    expect(await screen.findByText("S26 Sillas")).toBeVisible();
  });

  it("al volver de S26 repite la última consulta y muestra los viajeros", async () => {
    guardarConsulta({ codigo: "T3K9WE" });
    renderRutas(rutas, "/check-in");
    expect(await vuelo("STA-00213")).toBeTruthy();
    expect(screen.getByLabelText("Código de reserva")).toHaveValue("T3K9WE");
  });

  it("RF-50: con el documento solo trae los tiquetes propios en ventana y sin el código de reserva", async () => {
    renderRutas(rutas, "/check-in");
    await userEvent.click(screen.getByRole("button", { name: "Documento" }));
    await userEvent.selectOptions(screen.getByLabelText("Tipo de documento"), "CC");
    await userEvent.type(screen.getByLabelText("Número de documento"), "1088345921");
    await userEvent.click(screen.getByRole("button", { name: "Buscar" }));

    const grupo = await vuelo("STA-00213");
    expect(grupo.getAllByRole("checkbox")).toHaveLength(1);
    expect(grupo.getByRole("checkbox", { name: "Laura Gómez Ríos" })).toBeVisible();
    expect(grupo.queryByText(/Reserva/)).toBeNull();
  });

  it.each([
    ["M2Z6RD", "STA-00208", /El check-in abre el \d\d\/\d\d\/\d{4} a las \d\d:\d\d\./],
    ["Q4W8ZT", "STA-00210", /El check-in cerró el \d\d\/\d\d\/\d{4} a las \d\d:\d\d\./],
  ])(
    "RF-49: fuera de la ventana (%s) dice cuándo abre o que ya cerró",
    async (codigo, v, texto) => {
      await buscarCodigo(codigo);
      const grupo = await vuelo(v);
      expect(grupo.getByText(texto)).toBeVisible();
      for (const casilla of grupo.getAllByRole("checkbox")) expect(casilla).toBeDisabled();
      expect(screen.queryByRole("button", { name: /^Hacer check-in/ })).toBeNull();
    },
  );

  it("HU-37: un código inexistente muestra «No se encontraron tiquetes para check-in»", async () => {
    await buscarCodigo("ZZZZZZ");
    expect(await screen.findByRole("alert")).toHaveTextContent(
      "No se encontraron tiquetes para check-in.",
    );
  });

  it("pide el código antes de buscar", async () => {
    renderRutas(rutas, "/check-in");
    await userEvent.click(screen.getByRole("button", { name: "Buscar" }));
    expect(screen.getByText("Escribe tu código de reserva.")).toBeVisible();
    expect(fetch).not.toHaveBeenCalled();
  });

  it("RNF-13: el bloqueo por intentos dice cuánto hay que esperar y deshabilita la búsqueda", async () => {
    await buscarCodigo("BLQ429");
    const aviso = await screen.findByRole("alert");
    expect(aviso).toHaveTextContent(
      "Hiciste demasiadas consultas de check-in. Intenta de nuevo en 10 minutos.",
    );
    expect(aviso).toHaveTextContent(/Podrás buscar de nuevo a las \d\d:\d\d\./);
    expect(screen.getByRole("button", { name: "Buscar" })).toBeDisabled();
  });

  it("muestra el aviso de S26 cuando el acceso venció y no busca solo", async () => {
    guardarConsulta({ codigo: "T3K9WE" });
    const { router } = renderRutas(rutas, "/check-in/sillas/91620");
    const aviso: AvisoCheckin = { avisoCheckin: "Tu consulta de check-in venció." };
    await router.navigate("/check-in", { state: aviso });

    expect(await screen.findByText("Tu consulta de check-in venció.")).toBeVisible();
    expect(screen.getByLabelText("Código de reserva")).toHaveValue("T3K9WE");
    expect(fetch).not.toHaveBeenCalled();
  });

  it.each([
    ["tiquete_con_checkin", 409, "Un viajero ya hizo el check-in."],
    ["checkin_cerrado", 409, "El check-in de STA-00213 cerró el 02/12/2026 08:40."],
  ])("muestra `%s` al confirmar y vuelve a leer la lista", async (codigo, status, mensaje) => {
    usarApi([
      http.post("*/api/v1/checkin/confirmaciones", () =>
        HttpResponse.json({ error: { codigo, mensaje } }, { status }),
      ),
    ]);
    await buscarCodigo("T3K9WE");
    const grupo = await vuelo("STA-00213");
    await userEvent.click(grupo.getByRole("checkbox", { name: "Marta Ríos Salazar" }));
    await userEvent.click(screen.getByRole("button", { name: "Hacer check-in de 1" }));
    expect(await screen.findByText(mensaje)).toBeVisible();
    expect(await vuelo("STA-00213")).toBeTruthy();
  });

  it("con el acceso vencido al confirmar, lo borra y pide buscar de nuevo", async () => {
    await buscarCodigo("T3K9WE");
    const grupo = await vuelo("STA-00213");
    await userEvent.click(grupo.getByRole("checkbox", { name: "Marta Ríos Salazar" }));
    guardarAccesoCheckin("vencido", [91620]);
    await userEvent.click(screen.getByRole("button", { name: "Hacer check-in de 1" }));
    expect(
      await screen.findByText(
        "Tu consulta de check-in venció. Vuelve a buscar con tu código de reserva o tu documento.",
      ),
    ).toBeVisible();
    await waitFor(() =>
      expect(screen.queryByRole("region", { name: "Vuelo STA-00213" })).toBeNull(),
    );
    expect(leerAccesoCheckin()).toBeNull();
  });

  it("RF-51, RF-52: hace el check-in de los elegidos y muestra el pasabordo enviado al correo", async () => {
    await buscarCodigo("T3K9WE");
    const grupo = await vuelo("STA-00213");
    await userEvent.click(grupo.getByRole("checkbox", { name: "Tomás Gómez Ríos" }));
    await userEvent.click(grupo.getByRole("checkbox", { name: "Lucía Ríos Mejía" }));
    await userEvent.click(screen.getByRole("button", { name: "Hacer check-in de 2" }));

    expect(
      await screen.findByRole("heading", { name: "Pasabordos enviados al correo" }),
    ).toBeVisible();
    const tomas = within(screen.getByRole("article", { name: "Pasabordo de Tomás Gómez Ríos" }));
    expect(tomas.getByText(/^, TI \d+$/)).toBeVisible();
    expect(tomas.getByText("PEI")).toBeVisible();
    expect(tomas.getByText("BOG")).toBeVisible();
    expect(tomas.getByText("STA-00213")).toBeVisible();
    expect(tomas.getByText("18E")).toBeVisible();
    expect(tomas.getByText("Económica")).toBeVisible();
    expect(tomas.getByText("T3K9WE")).toBeVisible();
    expect(
      tomas.getByRole("img", { name: /^Código QR del pasabordo: T3K9WE\|TI\|\d+\|STA-00213$/ }),
    ).toBeVisible();
    expect(tomas.getByText(/Sin puerta de embarque asignada\./)).toBeVisible();
    expect(screen.getByRole("article", { name: "Pasabordo de Lucía Ríos Mejía" })).toBeVisible();

    // La lista se vuelve a leer con el check-in hecho.
    await waitFor(async () =>
      expect((await vuelo("STA-00213")).getAllByText("Check-in hecho")).toHaveLength(3),
    );
  });
});
