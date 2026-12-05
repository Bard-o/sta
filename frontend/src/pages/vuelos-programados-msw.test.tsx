// S10 contra la API simulada (src/mocks): STA-00135 tiene 42 tiquetes y 1 reserva; STA-00012 y
// STA-00044 responden vuelo_cerrado. El estado del mock dura todo el archivo: la prueba que
// confirma la cancelación va al final.
import { screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { getResponse, http, HttpResponse, type RequestHandler } from "msw";
import { Toaster } from "@/components/ui/sonner";
import { CONTRASENA_MOCK } from "@/mocks/datos";
import { handlers } from "@/mocks/handlers";
import { VuelosProgramadosPage } from "@/pages/vuelos-programados";
import { renderRutas } from "@/test/render";

const rutas = [
  {
    path: "/admin/vuelos",
    element: (
      <>
        <VuelosProgramadosPage />
        <Toaster />
      </>
    ),
  },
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

const entrarComoAdmin = () =>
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
  await entrarComoAdmin();
});

const abrir = () => renderRutas(rutas, "/admin/vuelos?q=STA-00135");

const fila = (codigo: string) => screen.getByRole("row", { name: new RegExp(codigo) });

async function abrirDialogo() {
  await screen.findByRole("row", { name: /STA-00135/ });
  await userEvent.click(within(fila("STA-00135")).getByRole("button", { name: /Fuerza mayor/ }));
  return within(await screen.findByRole("dialog"));
}

async function abrirConVistaPrevia() {
  const dialogo = await abrirDialogo();
  await dialogo.findByLabelText("Motivo");
  return dialogo;
}

const botonConfirmar = (dialogo: ReturnType<typeof within>) =>
  dialogo.getByRole("button", { name: "Confirmar cancelación" });

describe("S10 · Cancelación por fuerza mayor con la API simulada (HU-32)", () => {
  it("HU-32: antes de confirmar muestra el vuelo, los afectados y el plazo de 48 horas", async () => {
    abrir();
    const dialogo = await abrirDialogo();

    expect(dialogo.getByText("Cancelar por fuerza mayor el vuelo STA-00135")).toBeVisible();
    expect(dialogo.getByText(/Pereira → Cartagena, 18\/04\/2027 10:00\./)).toBeVisible();

    const tiquetes = (await dialogo.findByText("42")).closest(".sta-stat") as HTMLElement;
    expect(tiquetes).toHaveTextContent(/42\s*tiquetes pasan a «pendiente de decisión»/);
    const reservas = dialogo.getByText("1").closest(".sta-stat") as HTMLElement;
    expect(reservas).toHaveTextContent(/1\s*reserva sin pagar se anula/);

    expect(
      dialogo.getByText(/Cada cliente tendrá 48 horas para elegir entre reembolso al monedero/),
    ).toBeVisible();
  });

  it("sin motivo no se puede confirmar y no hace el POST", async () => {
    abrir();
    const dialogo = await abrirConVistaPrevia();

    await userEvent.click(botonConfirmar(dialogo));

    expect(await dialogo.findByText("Elige el motivo de la cancelación.")).toBeVisible();
    const envios = vi
      .mocked(fetch)
      .mock.calls.filter(
        ([r]) => (r as Request).method === "POST" && (r as Request).url.includes("fuerza-mayor"),
      );
    expect(envios).toHaveLength(0);
  });

  it("muestra el `campos.motivo` del servidor junto al motivo", async () => {
    usarApi([
      http.post("*/api/v1/vuelos/:id/fuerza-mayor", () =>
        HttpResponse.json(
          {
            error: {
              codigo: "datos_invalidos",
              mensaje: "Revisa los campos marcados.",
              campos: { motivo: "Este campo es obligatorio." },
            },
          },
          { status: 422 },
        ),
      ),
    ]);
    abrir();
    const dialogo = await abrirConVistaPrevia();

    await userEvent.selectOptions(dialogo.getByLabelText("Motivo"), "huelga");
    await userEvent.click(botonConfirmar(dialogo));

    expect(await dialogo.findByText("Este campo es obligatorio.")).toBeVisible();
    expect(screen.getByRole("dialog")).toBeVisible();
  });

  it("con «otro» exige el detalle para los pasajeros", async () => {
    abrir();
    const dialogo = await abrirConVistaPrevia();

    await userEvent.selectOptions(dialogo.getByLabelText("Motivo"), "otro");
    await userEvent.click(botonConfirmar(dialogo));

    expect(await dialogo.findByText("Describe el motivo para los pasajeros.")).toBeVisible();
  });

  it("muestra el `campos.detalle` del servidor junto al detalle", async () => {
    usarApi([
      http.post("*/api/v1/vuelos/:id/fuerza-mayor", () =>
        HttpResponse.json(
          {
            error: {
              codigo: "datos_invalidos",
              mensaje: "Revisa los campos marcados.",
              campos: { detalle: "Es demasiado largo." },
            },
          },
          { status: 422 },
        ),
      ),
    ]);
    abrir();
    const dialogo = await abrirConVistaPrevia();

    await userEvent.selectOptions(dialogo.getByLabelText("Motivo"), "huelga");
    await userEvent.type(
      dialogo.getByLabelText("Detalle para los pasajeros"),
      "Paro de controladores.",
    );
    await userEvent.click(botonConfirmar(dialogo));

    expect(await dialogo.findByText("Es demasiado largo.")).toBeVisible();
  });

  it("si la vista previa responde `vuelo_cerrado`, lo muestra y no ofrece confirmar", async () => {
    usarApi([
      http.get("*/api/v1/vuelos/:id/fuerza-mayor", () =>
        HttpResponse.json(
          {
            error: {
              codigo: "vuelo_cerrado",
              mensaje: "El vuelo ya salió, se realizó o está cancelado.",
            },
          },
          { status: 409 },
        ),
      ),
    ]);
    abrir();
    const dialogo = await abrirDialogo();

    expect(
      await dialogo.findByText("El vuelo ya salió, se realizó o está cancelado."),
    ).toBeVisible();
    expect(
      dialogo.queryByRole("button", { name: "Confirmar cancelación" }),
    ).not.toBeInTheDocument();
    expect(dialogo.getByRole("button", { name: "Volver" })).toBeEnabled();
  });

  it("si al confirmar el servidor responde `vuelo_cerrado`, lo explica y deja el diálogo abierto", async () => {
    usarApi([
      http.post("*/api/v1/vuelos/:id/fuerza-mayor", () =>
        HttpResponse.json(
          {
            error: {
              codigo: "vuelo_cerrado",
              mensaje: "El vuelo ya salió, se realizó o está cancelado.",
            },
          },
          { status: 409 },
        ),
      ),
    ]);
    abrir();
    const dialogo = await abrirConVistaPrevia();

    await userEvent.selectOptions(dialogo.getByLabelText("Motivo"), "huelga");
    await userEvent.click(botonConfirmar(dialogo));

    expect(
      await dialogo.findByText("El vuelo ya salió, se realizó o está cancelado."),
    ).toBeVisible();
    expect(screen.getByRole("dialog")).toBeVisible();
  });

  it("un vuelo que no existe muestra el error de la vista previa", async () => {
    usarApi([
      http.get("*/api/v1/vuelos/:id/fuerza-mayor", () =>
        HttpResponse.json(
          { error: { codigo: "no_encontrado", mensaje: "El vuelo no existe." } },
          { status: 404 },
        ),
      ),
    ]);
    abrir();
    const dialogo = await abrirDialogo();

    expect(await dialogo.findByText("El vuelo no existe.")).toBeVisible();
    expect(
      dialogo.queryByRole("button", { name: "Confirmar cancelación" }),
    ).not.toBeInTheDocument();
  });

  // Va al final: la API simulada cambia el estado del vuelo y de sus tiquetes.
  it("HU-32: confirma la cancelación, saca el vuelo de programados y cuenta los afectados", async () => {
    abrir();
    const dialogo = await abrirConVistaPrevia();

    await userEvent.selectOptions(dialogo.getByLabelText("Motivo"), "huelga");
    await userEvent.type(
      dialogo.getByLabelText("Detalle para los pasajeros"),
      "Paro de controladores aéreos.",
    );
    await userEvent.click(botonConfirmar(dialogo));

    await waitFor(() => expect(screen.queryByRole("dialog")).not.toBeInTheDocument());
    await waitFor(() =>
      expect(screen.queryByRole("row", { name: /STA-00135/ })).not.toBeInTheDocument(),
    );
    expect(
      await screen.findByText(
        "Cancelamos el vuelo STA-00135 por fuerza mayor. 42 tiquetes quedan pendientes de decisión y anulamos 1 reserva.",
      ),
    ).toBeVisible();
  });
});
