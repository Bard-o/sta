// S21 cuando el servidor rechaza la decisión porque ya no está pendiente: otra pestaña ya decidió
// (`decision_tomada`) o pasaron las 48 horas (`plazo_vencido`). Archivo aparte porque necesita el
// estado inicial del mock para las compras 911 y 912.
import { screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { getResponse } from "msw";
import { CONTRASENA_MOCK } from "@/mocks/datos";
import { handlers } from "@/mocks/handlers";
import { DecisionFuerzaMayorPage } from "@/pages/decision-fuerza-mayor";
import { renderRutas } from "@/test/render";

const rutas = [
  { path: "/mis-viajes/compras/:compraId/decision", element: <DecisionFuerzaMayorPage /> },
];

const pedir = (ruta: string, cuerpo?: unknown) =>
  fetch(
    new Request(new URL(ruta, window.location.origin), {
      method: cuerpo === undefined ? "GET" : "POST",
      headers: { "Content-Type": "application/json" },
      body: cuerpo === undefined ? undefined : JSON.stringify(cuerpo),
    }),
  );

beforeEach(async () => {
  sessionStorage.clear();
  vi.mocked(fetch).mockImplementation(async (input) => {
    const peticion = input as Request;
    return (await getResponse(handlers, peticion)) ?? new Response(null, { status: 404 });
  });
  await pedir("/api/v1/auth/login", { usuario: "lauragomez", contrasena: CONTRASENA_MOCK });
});

afterEach(() => {
  vi.useRealTimers();
});

async function confirmar(boton: string) {
  await userEvent.click(screen.getByRole("button", { name: boton }));
  const dialogo = within(await screen.findByRole("dialog", { name: "¿Confirmas tu decisión?" }));
  await userEvent.click(dialogo.getByRole("button", { name: "Confirmar" }));
}

describe("S21 · Decisión que ya no está pendiente (HU-33)", () => {
  it("`decision_tomada`: si otra pestaña ya decidió, lo dice y muestra cómo quedó el tiquete", async () => {
    renderRutas(rutas, "/mis-viajes/compras/911/decision");
    const laura = within(await screen.findByRole("group", { name: "Tiquete de Laura Gómez Ríos" }));
    await userEvent.click(laura.getByRole("radio", { name: /Reembolso/ }));
    await userEvent.click(laura.getByRole("radio", { name: "Sí, lo conservo" }));

    // Mientras tanto, la misma decisión desde otra pestaña.
    const otra = await pedir("/api/v1/compras/911/decision", {
      decisiones: [{ tiquete_id: 91110, opcion: "reembolso", conservar_regreso: true }],
    });
    expect(otra.status).toBe(200);

    await confirmar("Confirmar reembolso");
    expect(await screen.findByText("Ya decidiste sobre este tiquete.")).toBeVisible();
    expect(
      await screen.findByRole("heading", { name: "No tienes tiquetes por decidir" }),
    ).toBeVisible();
    expect(await screen.findByText("Reembolsado")).toBeVisible();
    expect(screen.queryByRole("radio")).toBeNull();
  });

  it("`plazo_vencido`: si el plazo vence antes de confirmar, avisa y el tiquete figura «Reembolsado»", async () => {
    renderRutas(rutas, "/mis-viajes/compras/912/decision");
    await screen.findByRole("group", { name: "Tiquete de Laura Gómez Ríos" });

    // Pasan las 46 horas del plazo de 912 mientras el cliente decide.
    vi.useFakeTimers({ toFake: ["Date"], shouldAdvanceTime: true });
    vi.setSystemTime(Date.now() + 47 * 3_600_000);

    await confirmar("Confirmar reembolso");
    await waitFor(() => expect(screen.queryByRole("dialog")).toBeNull());
    expect(
      await screen.findByText(
        "Pasó el plazo de 48 horas para decidir: reembolsamos el tiquete a tu monedero.",
      ),
    ).toBeVisible();
    expect(
      await screen.findByRole("heading", { name: "No tienes tiquetes por decidir" }),
    ).toBeVisible();
    expect(await screen.findByText("Reembolsado")).toBeVisible();
    expect(screen.queryByRole("button", { name: /^Confirmar/ })).toBeNull();
  });
});
