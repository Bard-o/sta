import { screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { SoloVisitantes } from "@/auth/require-role";
import { RegistroPage } from "@/pages/registro";
import { CLIENTE, responderApi, SIN_SESION } from "@/test/api";
import { elegirLugar } from "@/test/lugar";
import { renderRutas } from "@/test/render";

const rutas = [
  {
    element: <SoloVisitantes />,
    children: [
      { path: "/registro", element: <RegistroPage /> },
      { path: "/login", element: <p>Pantalla de inicio de sesión</p> },
    ],
  },
  { path: "/cliente", element: <p>Inicio del cliente</p> },
];

const REGISTRO = "POST /api/v1/usuarios/registro";
const IMAGEN = "PUT /api/v1/usuarios/me/imagen";

const ok = {
  "GET /api/v1/auth/me": SIN_SESION,
  [REGISTRO]: { status: 201, body: CLIENTE },
  [IMAGEN]: { status: 200, body: {} },
};

type Opciones = { sinPolitica?: boolean; sobrescribe?: Record<string, string> };

/** Llena el formulario con datos válidos (los de Laura Gómez del wireframe S01). */
async function llenar({ sinPolitica, sobrescribe = {} }: Opciones = {}) {
  const user = userEvent.setup();
  const datos: Record<string, string> = {
    "Número de documento": "1088345921",
    Nombres: "Laura",
    Apellidos: "Gómez Ríos",
    "Fecha de nacimiento": "1995-03-14",
    "Dirección de facturación": "Cra. 7 # 19-28, Pereira",
    "Correo electrónico": "laura.gomez@correo.co",
    "Nombre de usuario": "lauragomez",
    Contraseña: "Clave1234",
    "Confirmar contraseña": "Clave1234",
    ...sobrescribe,
  };
  await user.selectOptions(await screen.findByLabelText("Género"), "femenino");
  for (const [etiqueta, valor] of Object.entries(datos)) {
    const campo = screen.getByLabelText(etiqueta);
    await user.clear(campo);
    if (valor) await user.type(campo, valor);
  }
  await elegirLugar(user, {
    departamento: "Risaralda",
    municipio: "Pereira",
  });
  if (!sinPolitica)
    await user.click(screen.getByRole("checkbox", { name: /política de tratamiento/ }));
  return user;
}

const crear = (user: ReturnType<typeof userEvent.setup>) =>
  user.click(screen.getByRole("button", { name: "Crear cuenta" }));

function peticiones(llave: string) {
  return vi
    .mocked(fetch)
    .mock.calls.map(([r]) => r as Request)
    .filter((r) => `${r.method} ${new URL(r.url).pathname}` === llave);
}

beforeEach(() => {
  vi.stubGlobal(
    "URL",
    Object.assign(URL, { createObjectURL: () => "blob:vista", revokeObjectURL: () => {} }),
  );
});

describe("S01 · Registro de cliente (HU-01)", () => {
  it("un registro con datos válidos crea la cuenta y lleva al inicio del cliente", async () => {
    responderApi(ok);
    const { router } = renderRutas(rutas, "/registro");
    const user = await llenar();
    await crear(user);

    await screen.findByText("Inicio del cliente");
    expect(router.state.location.pathname).toBe("/cliente");
    const [pedido] = peticiones(REGISTRO);
    expect(await pedido.json()).toEqual({
      tipo_documento: "CC",
      numero_documento: "1088345921",
      genero: "femenino",
      nombres: "Laura",
      apellidos: "Gómez Ríos",
      fecha_nacimiento: "1995-03-14",
      lugar_nacimiento: { pais: "CO", municipio: "66001", ciudad: null },
      direccion_facturacion: "Cra. 7 # 19-28, Pereira",
      email: "laura.gomez@correo.co",
      nombre_usuario: "lauragomez",
      contrasena: "Clave1234",
      acepta_politica: true,
    });
    expect(peticiones(IMAGEN)).toHaveLength(0);
  });

  it("rechaza el registro sin aceptar la política de datos, junto a la casilla", async () => {
    responderApi(ok);
    renderRutas(rutas, "/registro");
    const user = await llenar({ sinPolitica: true });
    await crear(user);

    expect(await screen.findByText(/Debes aceptar la política de tratamiento/)).toBeInTheDocument();
    expect(peticiones(REGISTRO)).toHaveLength(0);
  });

  it("indica el campo con error: fecha futura, correo mal formado y contraseña débil", async () => {
    responderApi(ok);
    renderRutas(rutas, "/registro");
    const user = await llenar({
      sobrescribe: {
        "Fecha de nacimiento": "2999-03-14",
        "Correo electrónico": "laura.gomez",
        Contraseña: "abcdefgh",
      },
    });
    await crear(user);

    expect(
      await screen.findByText("La fecha de nacimiento no puede ser futura."),
    ).toBeInTheDocument();
    expect(screen.getByText(/Escribe un correo válido/)).toBeInTheDocument();
    expect(screen.getByText("La contraseña debe tener al menos un número.")).toBeInTheDocument();
    expect(peticiones(REGISTRO)).toHaveLength(0);
  });

  it("rechaza una contraseña de menos de 8 caracteres", async () => {
    responderApi(ok);
    renderRutas(rutas, "/registro");
    const user = await llenar({ sobrescribe: { Contraseña: "Ab1" } });
    await crear(user);

    expect(
      await screen.findByText("La contraseña debe tener al menos 8 caracteres."),
    ).toBeInTheDocument();
  });

  // RNF-08: la contraseña no admite espacios; se avisa junto al campo sin llamar a la API.
  it("rechaza una contraseña con espacios junto al campo, sin llamar a la API", async () => {
    responderApi(ok);
    renderRutas(rutas, "/registro");
    const user = await llenar({
      sobrescribe: { Contraseña: "Clave 1234", "Confirmar contraseña": "Clave 1234" },
    });
    await crear(user);

    expect(await screen.findByText("La contraseña no puede tener espacios.")).toBeInTheDocument();
    expect(screen.getByLabelText("Contraseña")).toBeInvalid();
    expect(peticiones(REGISTRO)).toHaveLength(0);
  });

  // RF-03: nombres y apellidos solo con letras, espacios, apóstrofo o guion.
  it("rechaza nombres y apellidos con números o símbolos, junto a cada campo", async () => {
    responderApi(ok);
    renderRutas(rutas, "/registro");
    const user = await llenar({ sobrescribe: { Nombres: "1234", Apellidos: "Gómez#" } });
    await crear(user);

    expect(
      await screen.findAllByText("Usa solo letras, espacios, apóstrofo o guion."),
    ).toHaveLength(2);
    expect(screen.getByLabelText("Nombres")).toBeInvalid();
    expect(screen.getByLabelText("Apellidos")).toBeInvalid();
    expect(peticiones(REGISTRO)).toHaveLength(0);
  });

  // RNF-08: la confirmación debe coincidir con la contraseña.
  it("rechaza una confirmación de contraseña distinta, junto al campo", async () => {
    responderApi(ok);
    renderRutas(rutas, "/registro");
    const user = await llenar({ sobrescribe: { "Confirmar contraseña": "Clave9999" } });
    await crear(user);

    expect(await screen.findByText("Las contraseñas no coinciden.")).toBeInTheDocument();
    expect(screen.getByLabelText("Confirmar contraseña")).toBeInvalid();
    expect(peticiones(REGISTRO)).toHaveLength(0);
  });

  // IU-07: la confirmación se valida al salir del campo, sin enviar y sin marcar lo no tocado.
  it("marca la confirmación distinta al salir del campo, sin enviar", async () => {
    responderApi(ok);
    renderRutas(rutas, "/registro");
    const user = userEvent.setup();

    await user.type(await screen.findByLabelText("Contraseña"), "Clave1234");
    await user.type(screen.getByLabelText("Confirmar contraseña"), "Clave9999");
    await user.tab();

    expect(await screen.findByText("Las contraseñas no coinciden.")).toBeVisible();
    expect(screen.getByLabelText("Confirmar contraseña")).toBeInvalid();
    expect(screen.queryByText("Escribe tus nombres.")).not.toBeInTheDocument();
    expect(peticiones(REGISTRO)).toHaveLength(0);
  });

  // IU-07: al corregir cualquiera de las dos, la confirmación ya tocada se vuelve a comparar.
  it("quita el error de confirmación al corregir cualquiera de las dos contraseñas", async () => {
    responderApi(ok);
    renderRutas(rutas, "/registro");
    const user = userEvent.setup();

    const contrasena = await screen.findByLabelText("Contraseña");
    const confirmar = screen.getByLabelText("Confirmar contraseña");
    await user.type(contrasena, "Clave1234");
    await user.type(confirmar, "Clave9999");
    await user.tab();
    expect(await screen.findByText("Las contraseñas no coinciden.")).toBeVisible();

    await user.clear(confirmar);
    await user.type(confirmar, "Clave1234");
    await waitFor(() =>
      expect(screen.queryByText("Las contraseñas no coinciden.")).not.toBeInTheDocument(),
    );

    await user.clear(confirmar);
    await user.type(confirmar, "Otra9999");
    await user.tab();
    expect(await screen.findByText("Las contraseñas no coinciden.")).toBeVisible();

    await user.clear(contrasena);
    await user.type(contrasena, "Otra9999");
    await waitFor(() =>
      expect(screen.queryByText("Las contraseñas no coinciden.")).not.toBeInTheDocument(),
    );
    expect(peticiones(REGISTRO)).toHaveLength(0);
  });

  // RF-03: nombres compuestos y apellidos con apóstrofo son válidos.
  it("acepta nombres compuestos y apellidos con apóstrofo", async () => {
    responderApi(ok);
    renderRutas(rutas, "/registro");
    const user = await llenar({ sobrescribe: { Nombres: "María José", Apellidos: "O'Neill" } });
    await crear(user);

    await screen.findByText("Inicio del cliente");
    expect(await peticiones(REGISTRO)[0].json()).toMatchObject({
      nombres: "María José",
      apellidos: "O'Neill",
    });
  });

  it("muestra junto a cada campo los duplicados que reporta el servidor", async () => {
    responderApi({
      ...ok,
      [REGISTRO]: {
        status: 409,
        body: {
          error: {
            codigo: "datos_duplicados",
            mensaje: "Ya existe una cuenta con estos datos.",
            campos: {
              nombre_usuario: "Ese nombre de usuario ya está en uso.",
              email: "Ya existe una cuenta con este correo.",
            },
          },
        },
      },
    });
    renderRutas(rutas, "/registro");
    const user = await llenar();
    await crear(user);

    const usuario = await screen.findByLabelText("Nombre de usuario");
    await waitFor(() => expect(usuario).toBeInvalid());
    expect(screen.getByText("Ese nombre de usuario ya está en uso.")).toBeInTheDocument();
    expect(screen.getByText("Ya existe una cuenta con este correo.")).toBeInTheDocument();
    expect(screen.getByLabelText("Número de documento")).toBeValid();
    expect(screen.queryByText("Inicio del cliente")).not.toBeInTheDocument();
  });

  it("permite registrarse a un menor de edad (la restricción aplica al volar)", async () => {
    responderApi(ok);
    renderRutas(rutas, "/registro");
    const user = await llenar({
      sobrescribe: { "Fecha de nacimiento": "2018-06-01", "Número de documento": "RC123456" },
    });
    await user.selectOptions(screen.getByLabelText("Tipo de documento"), "RC");
    await crear(user);

    await screen.findByText("Inicio del cliente");
  });

  it("sube la imagen de perfil como multipart después de crear la cuenta", async () => {
    const adjuntar = vi.spyOn(FormData.prototype, "append");
    onTestFinished(() => adjuntar.mockRestore());
    responderApi(ok);
    renderRutas(rutas, "/registro");
    const user = await llenar();
    const archivo = new File(["x"], "laura.png", { type: "image/png" });
    await user.upload(screen.getByLabelText("Archivo de imagen de perfil"), archivo);
    expect(await screen.findByAltText("Tu imagen de perfil")).toBeInTheDocument();
    await crear(user);

    await screen.findByText("Inicio del cliente");
    const [subida] = peticiones(IMAGEN);
    expect(subida.headers.get("Content-Type")).toMatch(/^multipart\/form-data; boundary=/);
    // En jsdom el File no es el de Node: `Request.formData()` falla y el cuerpo serializado
    // pierde el contenido. Se comprueba que el formulario lleva el archivo elegido.
    expect(adjuntar).toHaveBeenCalledWith("imagen", archivo);
  });

  it("rechaza una imagen que no es JPG o PNG o pesa más de 2 MB, sin bloquear el registro", async () => {
    responderApi(ok);
    renderRutas(rutas, "/registro");
    const user = await llenar();
    const entrada = screen.getByLabelText("Archivo de imagen de perfil");

    await user.upload(entrada, new File(["x"], "foto.jpeg", { type: "image/jpeg" }));
    const grande = new File(["x"], "grande.png", { type: "image/png" });
    Object.defineProperty(grande, "size", { value: 3 * 1024 * 1024 });
    await user.upload(entrada, grande);
    expect(await screen.findByText(/pesa más de 2 MB/)).toBeInTheDocument();
    expect(screen.queryByAltText("Tu imagen de perfil")).toBeInTheDocument();

    await user.click(screen.getByRole("button", { name: "Quitar" }));
    await crear(user);
    await screen.findByText("Inicio del cliente");
    expect(peticiones(IMAGEN)).toHaveLength(0);
  });

  it("si falla la subida de la imagen, la cuenta ya está creada y entra igual", async () => {
    responderApi({
      ...ok,
      [IMAGEN]: {
        status: 422,
        body: { error: { codigo: "datos_invalidos", mensaje: "Revisa los campos marcados." } },
      },
    });
    renderRutas(rutas, "/registro");
    const user = await llenar();
    await user.upload(
      screen.getByLabelText("Archivo de imagen de perfil"),
      new File(["x"], "laura.png", { type: "image/png" }),
    );
    await crear(user);

    await screen.findByText("Inicio del cliente");
  });

  it("enlaza con el inicio de sesión", async () => {
    responderApi(ok);
    renderRutas(rutas, "/registro");
    const user = userEvent.setup();
    await user.click(await screen.findByRole("link", { name: "Inicia sesión" }));
    expect(await screen.findByText("Pantalla de inicio de sesión")).toBeInTheDocument();
  });
});

describe("S01 · Edad máxima de la fecha de nacimiento (HU-01, RF-03, SUP-43)", () => {
  beforeEach(() => {
    // Solo la fecha: «hoy» es 03/11/2026; los temporizadores siguen reales para userEvent.
    vi.useFakeTimers({ toFake: ["Date"] });
    vi.setSystemTime(new Date("2026-11-03T15:00:00Z"));
  });
  afterEach(() => vi.useRealTimers());

  it("limita el control de fecha entre hace 120 años y hoy", async () => {
    responderApi(ok);
    renderRutas(rutas, "/registro");

    const fecha = await screen.findByLabelText("Fecha de nacimiento");
    expect(fecha).toHaveAttribute("min", "1906-11-03");
    expect(fecha).toHaveAttribute("max", "2026-11-03");
  });

  it("rechaza una fecha de hace más de 120 años junto al campo, sin enviar", async () => {
    responderApi(ok);
    renderRutas(rutas, "/registro");
    const user = await llenar({ sobrescribe: { "Fecha de nacimiento": "1906-11-02" } });
    await crear(user);

    expect(
      await screen.findByText("Revisa la fecha: la edad máxima es 120 años."),
    ).toBeInTheDocument();
    expect(peticiones(REGISTRO)).toHaveLength(0);
  });

  it("acepta a quien cumple exactamente 120 años hoy", async () => {
    responderApi(ok);
    renderRutas(rutas, "/registro");
    const user = await llenar({ sobrescribe: { "Fecha de nacimiento": "1906-11-03" } });
    await crear(user);

    await screen.findByText("Inicio del cliente");
    expect(peticiones(REGISTRO)).toHaveLength(1);
  });
});
