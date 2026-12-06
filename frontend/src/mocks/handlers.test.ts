import { getResponse } from "msw";
import { cop } from "@/lib/format";
import { handlers } from "./handlers";
import { CONTRASENA_MOCK } from "./datos";
import { VIAJES } from "./datos-viajes";
import { ventanaDeCheckin } from "./reglas";
import { db, saldoDe } from "./estado";

/** Resuelve la petición con los handlers de MSW, sin red ni service worker. */
async function api(
  metodo: string,
  ruta: string,
  cuerpo?: unknown,
  encabezados: Record<string, string> = {},
) {
  const request = new Request(new URL(ruta, window.location.origin), {
    method: metodo,
    headers: {
      ...(cuerpo === undefined ? {} : { "Content-Type": "application/json" }),
      ...encabezados,
    },
    body: cuerpo === undefined ? undefined : JSON.stringify(cuerpo),
  });
  const respuesta = await getResponse(handlers, request);
  if (!respuesta) throw new Error(`Sin handler: ${metodo} ${ruta}`);
  const texto = await respuesta.text();
  return {
    status: respuesta.status,
    headers: respuesta.headers,
    body: texto ? JSON.parse(texto) : undefined,
  };
}

const entrar = (usuario: string) =>
  api("POST", "/api/v1/auth/login", { usuario, contrasena: CONTRASENA_MOCK });

/** El root invita a un administrador y devuelve el token de su correo. */
async function invitar(nombre: string) {
  await entrar("root");
  const alta = await api("POST", "/api/v1/administradores", {
    nombre_usuario: nombre,
    email: `${nombre}@avianco.test`,
  });
  const invitacion = db.invitaciones.find((i) => i.admin_id === alta.body.id && !i.usado);
  if (!invitacion) throw new Error("La invitación no quedó guardada.");
  return { admin: alta.body, token: invitacion.token };
}

const bogotaMadrid = (fecha_salida: string) => ({
  origen: "BOG",
  destino: "MAD",
  fecha_salida,
  hora_salida: "22:00",
  precio_economica: 2_450_000,
  precio_primera: 6_900_000,
});

beforeEach(() => sessionStorage.clear());

describe("API simulada (MSW)", () => {
  it("inicia sesión con los usuarios de prueba y rechaza la contraseña errada (HU-03)", async () => {
    expect((await entrar("cruiz")).body).toMatchObject({ rol: "admin", registro_completo: true });
    expect((await api("GET", "/api/v1/auth/me")).body.nombre_usuario).toBe("cruiz");

    const errada = await api("POST", "/api/v1/auth/login", { usuario: "cruiz", contrasena: "x" });
    expect(errada.body.error.codigo).toBe("credenciales_invalidas");
    expect((await entrar("bloqueado")).status).toBe(429);
  });

  it("aplica los roles como el backend y un administrador invitado no puede entrar (RNF-10, HU-12)", async () => {
    expect((await api("GET", "/api/v1/vuelos")).status).toBe(401);
    await entrar("lauragomez");
    expect((await api("GET", "/api/v1/vuelos")).status).toBe(403);
    // jtorres está invitado: todavía no tiene contraseña.
    expect((await entrar("jtorres")).status).toBe(401);
    await api("POST", "/api/v1/auth/logout");
    expect((await api("GET", "/api/v1/vuelos")).status).toBe(401);
  });

  it("invita, valida y completa el registro desde el enlace (HU-10, HU-12)", async () => {
    const { admin, token } = await invitar("nuevoadmin");
    expect(admin.estado).toBe("invitacion_pendiente");

    const validacion = await api("POST", "/api/v1/administradores/invitacion/validar", { token });
    expect(validacion.status).toBe(200);
    expect(validacion.body).toMatchObject({
      nombre_usuario: "nuevoadmin",
      email: "nuevoadmin@avianco.test",
    });

    const completa = await api("POST", "/api/v1/administradores/invitacion/completar", {
      token,
      tipo_documento: "CC",
      numero_documento: "1088000111",
      nombres: "Nuevo",
      apellidos: "Administrador",
      fecha_nacimiento: "1992-04-12",
      lugar_nacimiento: { pais: "CO", municipio: "11001", ciudad: null },
      direccion_facturacion: "Calle 10 # 20-30",
      genero: "masculino",
      contrasena: "Nueva1234",
      confirmacion: "Nueva1234",
    });
    expect(completa.status).toBe(200);
    expect(completa.body).toMatchObject({
      nombre_usuario: "nuevoadmin",
      registro_completo: true,
      email_verificado: true,
    });
    const repetida = await api("POST", "/api/v1/administradores/invitacion/validar", { token });
    expect(repetida.status).toBe(400);
    expect(repetida.body.error.mensaje).toBe(
      "El enlace no es válido o venció. Pide al root una invitación nueva.",
    );
  });

  it("reenviar invalida el enlace anterior y deja vigente el nuevo (HU-10)", async () => {
    const { admin, token } = await invitar("otroadmin");
    const reenvio = await api("POST", `/api/v1/administradores/${admin.id}/invitacion`);
    expect(reenvio.status).toBe(200);
    expect(
      (await api("POST", "/api/v1/administradores/invitacion/validar", { token })).status,
    ).toBe(400);
    const nueva = db.invitaciones.find((i) => i.admin_id === admin.id && !i.usado);
    expect(nueva).toBeDefined();
    expect(
      (
        await api("POST", "/api/v1/administradores/invitacion/validar", {
          token: nueva!.token,
        })
      ).status,
    ).toBe(200);
  });

  it("calcula la llegada en UTC con el horario de verano del destino (RF-15)", async () => {
    await entrar("cruiz");
    // 22:00 en Bogotá (UTC-5) + 10 h 35 min = 15:35 en Madrid (UTC+2) en verano.
    const verano = await api("POST", "/api/v1/vuelos/vista-previa", bogotaMadrid("2027-07-10"));
    expect(verano.body).toMatchObject({
      tipo: "internacional",
      salida: "2027-07-11T03:00:00Z",
      llegada: "2027-07-11T13:35:00Z",
      duracion_minutos: 635,
      capacidad: { primera: 50, economica: 200, total: 250 },
    });
  });

  it("simula los errores de programar un vuelo (HU-13)", async () => {
    await entrar("cruiz");
    const ruta = await api("POST", "/api/v1/vuelos", {
      ...bogotaMadrid("2027-01-10"),
      origen: "MZL",
      destino: "MIA",
    });
    expect(ruta.body.error.codigo).toBe("ruta_no_permitida");
    // STA-00088 ya sale de Bogotá a Madrid el 10/12/2026 a las 22:00 (RF-16).
    const duplicado = await api("POST", "/api/v1/vuelos", bogotaMadrid("2026-12-10"));
    expect(duplicado.status).toBe(409);
    expect(duplicado.body.error.codigo).toBe("vuelo_duplicado");
  });

  it("bloquea editar o cancelar un vuelo con ventas (HU-15, HU-16)", async () => {
    await entrar("cruiz");
    const edicion = await api("PUT", "/api/v1/vuelos/51", bogotaMadrid("2027-01-10"));
    expect(edicion.body.error.codigo).toBe("vuelo_con_reservas");
    expect((await api("POST", "/api/v1/vuelos/88/cancelar")).body.error.codigo).toBe(
      "vuelo_con_tiquetes",
    );

    const cancelado = await api("POST", "/api/v1/vuelos/51/cancelar");
    expect(cancelado.body).toMatchObject({ reservas_anuladas: 2, vuelo: { estado: "cancelado" } });
  });

  it("no acumula promociones en la misma clase (HU-17)", async () => {
    await entrar("cruiz");
    const promocion = {
      porcentaje: 30,
      clases: ["primera"],
      inicio: "2026-11-20T10:00:00-05:00",
      fin: "2026-11-22T10:00:00-05:00",
    };
    expect((await api("POST", "/api/v1/vuelos/88/promociones", promocion)).body.error.codigo).toBe(
      "promocion_duplicada",
    );
  });

  it("arma el carrusel con promociones vigentes primero y como máximo 10 elementos (HU-19)", async () => {
    const { body: carrusel } = await api("GET", "/api/v1/noticias/carrusel");
    expect(carrusel.length).toBeLessThanOrEqual(10);
    expect(carrusel[0]).toMatchObject({ tipo: "promocion", vigente: true });
    expect(carrusel.every((n: { vigente: boolean }) => n.vigente)).toBe(true);
  });

  it("rechaza en el registro una contraseña con espacios y nombres inválidos (HU-01, RNF-08, RF-03)", async () => {
    const cliente = {
      tipo_documento: "CC",
      numero_documento: "1088000111",
      nombres: "María José",
      apellidos: "O'Neill",
      fecha_nacimiento: "1999-05-10",
      lugar_nacimiento: { pais: "CO", municipio: "66001", ciudad: null },
      direccion_facturacion: "Calle 1 # 2-3",
      genero: "femenino",
      email: "maria.jose@correo.co",
      telefono: "3101234567",
      nombre_usuario: "mariajose",
      contrasena: "Clave1234",
      acepta_politica: true,
    };
    const conEspacio = await api("POST", "/api/v1/usuarios/registro", {
      ...cliente,
      contrasena: "Clave 1234",
    });
    expect(conEspacio.status).toBe(422);
    expect(conEspacio.body.error.codigo).toBe("datos_invalidos");
    expect(conEspacio.body.error.campos.contrasena).toBe(
      "Mínimo 8 caracteres, con al menos una letra y un número, sin espacios.",
    );

    const nombres = await api("POST", "/api/v1/usuarios/registro", {
      ...cliente,
      nombres: "1234",
      apellidos: "Gómez#",
    });
    expect(nombres.status).toBe(422);
    expect(nombres.body.error.campos).toMatchObject({
      nombres: "El formato no es válido.",
      apellidos: "El formato no es válido.",
    });

    expect((await api("POST", "/api/v1/usuarios/registro", cliente)).status).toBe(201);
  });

  it("valida el formato de los datos del perfil como el backend (HU-07, RF-03)", async () => {
    await entrar("lauragomez");
    const { body: perfil } = await api("GET", "/api/v1/usuarios/me/perfil");
    const edicion = { ...perfil, telefono: "3101234567" };

    const nombres = await api("PUT", "/api/v1/usuarios/me/perfil", { ...edicion, nombres: "1234" });
    expect(nombres.status).toBe(422);
    expect(nombres.body.error.codigo).toBe("datos_invalidos");
    expect(nombres.body.error.campos.nombres).toBe("El formato no es válido.");

    // Seis dígitos no alcanzan el mínimo de siete del teléfono.
    const telefono = await api("PUT", "/api/v1/usuarios/me/perfil", {
      ...edicion,
      telefono: "123456",
    });
    expect(telefono.status).toBe(422);
    expect(telefono.body.error.campos.telefono).toBe("El formato no es válido.");

    const largo = await api("PUT", "/api/v1/usuarios/me/perfil", {
      ...edicion,
      lugar_nacimiento: { pais: "ES", municipio: null, ciudad: "x".repeat(121) },
    });
    expect(largo.body.error.campos["lugar_nacimiento.ciudad"]).toBe("Es demasiado largo.");

    expect((await api("PUT", "/api/v1/usuarios/me/perfil", edicion)).status).toBe(200);
  });

  it("valida los datos personales del registro del administrador antes de sus reglas de negocio (HU-12, RF-03)", async () => {
    const { token } = await invitar("juanadmin");
    const registro = {
      token,
      tipo_documento: "CC",
      numero_documento: "1088000222",
      nombres: "Juan",
      apellidos: "Torres",
      fecha_nacimiento: "1990-03-02",
      lugar_nacimiento: { pais: "CO", municipio: "76001", ciudad: null },
      direccion_facturacion: "Carrera 5 # 6-7",
      genero: "masculino",
      contrasena: "Nueva1234",
      confirmacion: "Nueva1234",
    };
    const invalido = await api("POST", "/api/v1/administradores/invitacion/completar", {
      ...registro,
      nombres: "1234",
    });
    expect(invalido.status).toBe(422);
    expect(invalido.body.error.codigo).toBe("datos_invalidos");
    expect(invalido.body.error.campos.nombres).toBe("El formato no es válido.");

    const espacios = await api("POST", "/api/v1/administradores/invitacion/completar", {
      ...registro,
      contrasena: "Nueva 1234",
      confirmacion: "Nueva 1234",
    });
    expect(espacios.body.error.campos.contrasena).toBe(
      "Mínimo 8 caracteres, con al menos una letra y un número, sin espacios.",
    );

    const completo = await api("POST", "/api/v1/administradores/invitacion/completar", registro);
    expect(completo.status).toBe(200);
    expect(completo.body.registro_completo).toBe(true);
  });

  // RF-03, SUP-43: «hoy» es 03/11/2026, así que el 02/11/1906 pasa de 120 años y el 03/11/1906 no.
  describe("edad máxima de la fecha de nacimiento (HU-01, HU-07, HU-12, RF-03, SUP-43)", () => {
    const EDAD_MAXIMA = "Revisa la fecha: la edad máxima es 120 años.";

    beforeEach(() => {
      vi.useFakeTimers({ toFake: ["Date"] });
      vi.setSystemTime(new Date("2026-11-03T15:00:00Z"));
    });
    afterEach(() => vi.useRealTimers());

    it("rechaza en el registro una fecha de hace más de 120 años y una futura", async () => {
      const cliente = {
        tipo_documento: "CC",
        numero_documento: "1088000333",
        nombres: "Ana",
        apellidos: "Ríos",
        fecha_nacimiento: "1906-11-02",
        lugar_nacimiento: { pais: "CO", municipio: "66001", ciudad: null },
        direccion_facturacion: "Calle 1 # 2-3",
        genero: "femenino",
        email: "ana.rios@correo.co",
        nombre_usuario: "anarios",
        contrasena: "Clave1234",
        acepta_politica: true,
      };
      const antigua = await api("POST", "/api/v1/usuarios/registro", cliente);
      expect(antigua.status).toBe(422);
      expect(antigua.body.error.campos.fecha_nacimiento).toBe(EDAD_MAXIMA);

      const futura = await api("POST", "/api/v1/usuarios/registro", {
        ...cliente,
        fecha_nacimiento: "2026-11-04",
      });
      expect(futura.body.error.campos.fecha_nacimiento).toBe(
        "La fecha de nacimiento no puede ser futura.",
      );

      const limite = await api("POST", "/api/v1/usuarios/registro", {
        ...cliente,
        fecha_nacimiento: "1906-11-03",
      });
      expect(limite.status).toBe(201);
    });

    it("rechaza en el perfil una fecha de hace más de 120 años", async () => {
      await entrar("lauragomez");
      const { body: perfil } = await api("GET", "/api/v1/usuarios/me/perfil");
      const edicion = { ...perfil, telefono: "3101234567" };

      const antigua = await api("PUT", "/api/v1/usuarios/me/perfil", {
        ...edicion,
        fecha_nacimiento: "1906-11-02",
      });
      expect(antigua.status).toBe(422);
      expect(antigua.body.error.campos.fecha_nacimiento).toBe(EDAD_MAXIMA);

      const limite = await api("PUT", "/api/v1/usuarios/me/perfil", {
        ...edicion,
        fecha_nacimiento: "1906-11-03",
      });
      expect(limite.status).toBe(200);
    });

    it("rechaza en el registro del administrador una fecha de hace más de 120 años", async () => {
      const { token } = await invitar("edadadmin");
      const registro = {
        token,
        tipo_documento: "CC",
        numero_documento: "1088000444",
        nombres: "Juan",
        apellidos: "Torres",
        fecha_nacimiento: "1906-11-02",
        lugar_nacimiento: { pais: "CO", municipio: "76001", ciudad: null },
        direccion_facturacion: "Carrera 5 # 6-7",
        genero: "masculino",
        contrasena: "Nueva1234",
        confirmacion: "Nueva1234",
      };
      const antigua = await api("POST", "/api/v1/administradores/invitacion/completar", registro);
      expect(antigua.status).toBe(422);
      expect(antigua.body.error.campos.fecha_nacimiento).toBe(EDAD_MAXIMA);

      const limite = await api("POST", "/api/v1/administradores/invitacion/completar", {
        ...registro,
        fecha_nacimiento: "1906-11-03",
      });
      expect(limite.status).toBe(200);
    });
  });
});

// Iteración 2 (docs/api/iteracion-2.md). Los tests comparten el estado de los mocks: cada uno
// usa documentos propios y compara saldos de forma relativa.
const adulto = (numero_documento: string, clases: string[] = ["economica"]) => ({
  tipo_documento: "CC",
  numero_documento,
  nombres: "Daniel",
  apellidos: "Arango",
  fecha_nacimiento: "1990-08-15",
  genero: "masculino",
  telefono: "311 555 0188",
  email: "daniel.arango@correo.co",
  contacto_nombre: "Laura Gómez",
  contacto_telefono: "310 555 0192",
  clases,
});
const viaje = (vuelos: number[], viajeros: unknown[]) => ({
  tramos: vuelos.map((vuelo_id) => ({ vuelo_id })),
  viajeros,
});
type Item = {
  codigo: string;
  origen: { codigo: string };
  economica: { precio_vigente: number; agotada: boolean };
};

describe("API simulada de la iteración 2 (MSW)", () => {
  it("busca vuelos públicos con filtros combinados y rechaza rangos invertidos (HU-20)", async () => {
    const { status, body } = await api(
      "GET",
      "/api/v1/busqueda/vuelos?origen=PEI&precio_min=200000&precio_max=400000&clase=economica",
    );
    expect(status).toBe(200);
    expect(body.items.length).toBeGreaterThan(0);
    for (const v of body.items as Item[]) {
      expect(v.origen.codigo).toBe("PEI");
      expect(v.economica.precio_vigente).toBeGreaterThanOrEqual(200_000);
      expect(v.economica.precio_vigente).toBeLessThanOrEqual(400_000);
    }
    const codigos = (body.items as Item[]).map((v) => v.codigo);
    expect(codigos).not.toContain("STA-00044"); // cancelado
    expect((body.items as Item[]).find((v) => v.codigo === "STA-00157")?.economica.agotada).toBe(
      true,
    );

    const rango = await api("GET", "/api/v1/busqueda/vuelos?precio_min=400000&precio_max=200000");
    expect(rango.status).toBe(422);
    expect(rango.body.error).toMatchObject({ codigo: "rango_invalido" });
    expect(rango.body.error.campos.precio_max).toBeDefined();
  });

  it("ofrece solo regresos que salen después de la llegada de la ida (HU-21)", async () => {
    const regresos = (fecha: string, ida = 101) =>
      api("GET", `/api/v1/busqueda/regresos?vuelo_ida_id=${ida}&destino=CTG&fecha=${fecha}`);
    const codigos = async (fecha: string, ida?: number) =>
      ((await regresos(fecha, ida)).body.items as Item[]).map((v) => v.codigo);
    expect(await codigos("2027-04-15")).toEqual(["STA-00133"]);
    expect(await codigos("2027-04-22")).toEqual(["STA-00132"]);
    expect(await codigos("2027-04-15", 104)).toEqual([]);
    expect((await regresos("2027-04-14")).body.error.codigo).toBe("rango_invalido");
    expect((await regresos("2027-04-22", 9999)).status).toBe(404);
  });

  it("el carrito es del cliente y valida cupo y límite al agregar (HU-22)", async () => {
    expect((await api("GET", "/api/v1/carrito")).status).toBe(401);
    await entrar("cruiz");
    expect((await api("GET", "/api/v1/carrito")).status).toBe(403);
    await entrar("lauragomez");
    const agregar = (vuelo_id: number, clase: string, viajeros = 1) =>
      api("POST", "/api/v1/carrito/selecciones", { tramos: [{ vuelo_id, clase }], viajeros });
    expect((await agregar(158, "primera")).body.error.codigo).toBe("clase_agotada");
    expect((await agregar(135, "economica")).body.error.codigo).toBe("limite_tiquetes");
    expect((await agregar(44, "economica")).body.error.codigo).toBe("vuelo_no_disponible");
    const unaSilla = await agregar(159, "economica");
    expect(unaSilla.status).toBe(201);
    const cambio = await api("PATCH", `/api/v1/carrito/selecciones/${unaSilla.body.id}`, {
      viajeros: 2,
    });
    expect(cambio.body.error.codigo).toBe("clase_agotada");
    expect((await api("DELETE", `/api/v1/carrito/selecciones/${unaSilla.body.id}`)).status).toBe(
      204,
    );
  });

  it("advierte el cambio de precio y la falta de cupo antes de confirmar (HU-23)", async () => {
    await entrar("lauragomez");
    const { body } = await api("GET", "/api/v1/carrito");
    type Sel = {
      id: number;
      confirmable: boolean;
      avisos: { codigo: string }[];
      tramos: { precio_unitario: number; precio_al_agregar: number }[];
    };
    const sel = (id: number) => (body.selecciones as Sel[]).find((s) => s.id === id)!;
    expect(sel(71).avisos.map((a) => a.codigo)).toEqual(["precio_cambio"]);
    expect(sel(71).tramos[0]).toMatchObject({
      precio_al_agregar: 262_500,
      precio_unitario: 210_000,
    });
    expect(sel(71).confirmable).toBe(true);
    expect(sel(72).confirmable).toBe(false);
    expect(sel(73).tramos).toHaveLength(2);
    expect(sel(73)).toMatchObject({ subtotal: 11_700_000 });
  });

  it("reserva con las reglas de los viajeros (HU-24)", async () => {
    await entrar("pedrorios");
    expect(
      (await api("POST", "/api/v1/reservas", viaje([142], [adulto("1088000501")]))).body.error
        .codigo,
    ).toBe("correo_no_verificado");

    await entrar("lauragomez");
    const duplicado = await api("POST", "/api/v1/reservas", viaje([131], [adulto("42118907")]));
    expect(duplicado.status).toBe(409);
    expect(duplicado.body.error).toMatchObject({
      codigo: "viajero_duplicado",
      campos: {
        "viajeros.0.numero_documento": "Este documento ya tiene un tiquete activo en este vuelo.",
      },
    });
    const repetido = await api(
      "POST",
      "/api/v1/reservas",
      viaje([142], [adulto("1088000510"), adulto("1088000510")]),
    );
    expect(repetido.body.error).toMatchObject({
      codigo: "viajero_duplicado",
      campos: {
        "viajeros.1.numero_documento": "Este documento ya tiene un tiquete activo en este vuelo.",
      },
    });
    const menor = await api(
      "POST",
      "/api/v1/reservas",
      viaje([142], [{ ...adulto("1088000502"), fecha_nacimiento: "2012-05-02" }]),
    );
    expect(menor.body.error.codigo).toBe("menor_sin_adulto");
    const cumple18 = await api(
      "POST",
      "/api/v1/reservas",
      viaje([142], [{ ...adulto("1088000503"), fecha_nacimiento: "2009-04-14" }]),
    );
    expect(cumple18.status).toBe(201);
    expect(cumple18.body).toMatchObject({ tipo: "reserva", estado: "vigente" });
    expect(cumple18.body.codigo).toMatch(/^[A-HJ-NP-Z2-9]{6}$/);
    expect(
      Date.parse(cumple18.body.vence_en) - Date.parse(cumple18.body.creada_en),
    ).toBeLessThanOrEqual(24 * 3_600_000);
  });

  it("compra en dos pasos: bloquea, confirma o rechaza sin cobrar (HU-25)", async () => {
    await entrar("lauragomez");
    const antes = (await api("GET", "/api/v1/monedero")).body.saldo;
    const pagada = await api("POST", "/api/v1/compras/901/confirmar");
    expect(pagada.body).toMatchObject({ estado: "activa", codigo: "K7Q2PX", total_pendiente: 0 });
    expect((await api("GET", "/api/v1/monedero")).body.saldo).toBe(antes - 800_000);
    expect((await api("POST", "/api/v1/compras/901/confirmar")).body.error.codigo).toBe(
      "estado_invalido",
    );
    expect((await api("POST", "/api/v1/compras/902/confirmar")).body.error.codigo).toBe(
      "bloqueo_vencido",
    );

    await entrar("sofiamarin");
    const compra = await api(
      "POST",
      "/api/v1/compras",
      viaje([101], [adulto("1088456789", ["primera"])]),
    );
    expect(compra.body).toMatchObject({ tipo: "compra", estado: "pendiente" });
    const sinSaldo = await api("POST", `/api/v1/compras/${compra.body.id}/confirmar`);
    expect(sinSaldo.body.error.codigo).toBe("saldo_insuficiente");
    expect((await api("GET", "/api/v1/monedero")).body.saldo).toBe(0);
    expect((await api("DELETE", `/api/v1/compras/${compra.body.id}`)).status).toBe(204);
    expect((await api("GET", `/api/v1/compras/${compra.body.id}`)).body.estado).toBe("cancelada");
  });

  it("reserva un trayecto completo con clase por tramo bajo un solo código (HU-26)", async () => {
    await entrar("lauragomez");
    const completo = await api(
      "POST",
      "/api/v1/reservas",
      viaje([101, 132], [adulto("1088000504", ["primera", "economica"])]),
    );
    expect(completo.status).toBe(201);
    expect(completo.body.tramos).toHaveLength(2);
    expect(completo.body.viajeros[0].tiquetes).toHaveLength(2);
    expect(completo.body.total).toBe(4_100_000 + 1_750_000);
    const alReves = await api(
      "POST",
      "/api/v1/reservas",
      viaje([101, 129], [adulto("1088000505", ["economica", "economica"])]),
    );
    expect(alReves.body.error.codigo).toBe("regreso_invalido");
  });

  it("paga una reserva por viajero al precio congelado y rechaza las vencidas (HU-27)", async () => {
    await entrar("lauragomez");
    await api("POST", "/api/v1/monedero/recargas", { tarjeta_id: 21, valor: 2_000_000 });
    expect(
      (await api("POST", "/api/v1/reservas/41/pagar", { viajero_ids: [4103] })).body.error.codigo,
    ).toBe("menor_sin_adulto");
    const pago = await api("POST", "/api/v1/reservas/41/pagar", { viajero_ids: [4101, 4102] });
    expect(pago.status).toBe(200);
    // Precio congelado: $ 262.500 aunque hoy STA-00131 cueste $ 210.000.
    expect(pago.body.compra).toMatchObject({
      tipo: "compra",
      estado: "activa",
      codigo: "H4N8WQ",
      total: 525_000,
    });
    expect(pago.body.reserva).toMatchObject({ estado: "vigente", total_pendiente: 262_500 });
    expect((await api("POST", "/api/v1/reservas/42/pagar", {})).body.error.codigo).toBe(
      "reserva_no_vigente",
    );
    const compras = await api("GET", "/api/v1/mis-viajes?tipo=compra");
    expect((compras.body.items as Item[]).map((v) => v.codigo)).toContain("H4N8WQ");
  });

  it("registra tarjetas con Luhn y vencimiento y recarga el valor exacto (HU-28, HU-30)", async () => {
    await entrar("sofiamarin");
    const tarjeta = {
      tipo: "credito",
      titular: "SOFIA MARIN",
      numero: "4242424242424241",
      vencimiento: "08/28",
      cvv: "123",
    };
    const luhn = await api("POST", "/api/v1/monedero/tarjetas", tarjeta);
    expect(luhn.status).toBe(422);
    expect(luhn.body.error).toMatchObject({
      codigo: "tarjeta_invalida",
      campos: { numero: "El número no es válido. Revisa los dígitos." },
    });
    const vencida = await api("POST", "/api/v1/monedero/tarjetas", {
      ...tarjeta,
      numero: "4242424242424242",
      vencimiento: "01/20",
    });
    expect(vencida.body.error.codigo).toBe("tarjeta_vencida");
    const nueva = await api("POST", "/api/v1/monedero/tarjetas", {
      ...tarjeta,
      numero: "4242424242424242",
    });
    expect(nueva.status).toBe(201);
    expect(nueva.body).toMatchObject({
      numero_enmascarado: "**** 4242",
      franquicia: "visa",
      vencida: false,
    });
    expect(JSON.stringify(nueva.body)).not.toContain("4242424242424242"); // RNF-12
    const cero = await api("POST", "/api/v1/monedero/recargas", {
      tarjeta_id: nueva.body.id,
      valor: 0,
    });
    expect(cero.body.error.campos.valor).toBe("Debe ser mayor que 0.");
    const antes = (await api("GET", "/api/v1/monedero")).body.saldo;
    const recarga = await api("POST", "/api/v1/monedero/recargas", {
      tarjeta_id: nueva.body.id,
      valor: 500_000,
    });
    expect(recarga.body).toMatchObject({
      tipo: "recarga",
      valor: 500_000,
      referencia: "**** 4242",
    });
    expect((await api("GET", "/api/v1/monedero")).body.saldo).toBe(antes + 500_000);
  });

  it("elimina tarjetas sin perder la referencia de sus recargas y filtra movimientos (HU-29, HU-31)", async () => {
    await entrar("lauragomez");
    expect(
      (await api("POST", "/api/v1/monedero/recargas", { tarjeta_id: 23, valor: 100_000 })).body
        .error.codigo,
    ).toBe("tarjeta_vencida");
    expect((await api("DELETE", "/api/v1/monedero/tarjetas/22")).status).toBe(204);
    const tarjetas = (await api("GET", "/api/v1/monedero/tarjetas")).body as { id: number }[];
    expect(tarjetas.map((t) => t.id)).not.toContain(22);
    const recargas = (await api("GET", "/api/v1/monedero/movimientos?tipo=recarga")).body.items as {
      tipo: string;
      referencia: string;
    }[];
    expect(recargas.every((m) => m.tipo === "recarga")).toBe(true);
    expect(recargas.map((m) => m.referencia)).toContain("**** 5100");
    const { body } = await api(
      "GET",
      "/api/v1/monedero/movimientos?desde=2026-10-01&hasta=2026-09-01",
    );
    expect(body.error.codigo).toBe("rango_invalido");
  });
});

// Iteración 3 (docs/api/iteracion-3.md). Los tests comparten el estado de los mocks y van en el
// orden que no pisa los datos: cada uno usa sus propios viajes y compara saldos de forma relativa.
const saldo = async () => (await api("GET", "/api/v1/monedero")).body.saldo as number;
const CABECERA = "X-Acceso-Checkin";

type MensajeItem = {
  id: number;
  estado: string;
  texto: string;
  respuestas: { administrador: { nombre: string } }[];
  cliente: { id: number };
};
type VueloCheckin = {
  vuelo: { id: number; codigo: string };
  ventana: { estado: string };
  tiquetes: {
    id: number;
    codigo_reserva: string | null;
    documento_enmascarado: string;
    checkin: boolean;
  }[];
};

describe("API simulada de la iteración 3 (MSW)", () => {
  it("el muro es del cliente y guarda el texto tal cual (HU-41)", async () => {
    expect((await api("GET", "/api/v1/muro")).status).toBe(401);
    await entrar("cruiz");
    expect((await api("GET", "/api/v1/muro")).status).toBe(403);

    await entrar("lauragomez");
    const muro = await api("GET", "/api/v1/muro");
    expect((muro.body.items as MensajeItem[]).map((m) => m.id)).toEqual([303, 302, 301]);
    expect(muro.body.items[2]).toMatchObject({ estado: "respondido" });
    expect(muro.body.items[2].respuestas).toHaveLength(2);
    expect(muro.body.items[0].texto).toContain("<script>");

    const vacio = await api("POST", "/api/v1/muro/mensajes", { tipo: "queja", texto: "   " });
    expect(vacio.status).toBe(422);
    expect(vacio.body.error.campos.texto).toBe("Este campo es obligatorio.");
    const largo = await api("POST", "/api/v1/muro/mensajes", {
      tipo: "queja",
      texto: "a".repeat(2001),
    });
    expect(largo.body.error.campos.texto).toBe("Es demasiado largo.");
    const sinTipo = await api("POST", "/api/v1/muro/mensajes", { texto: "Hola" });
    expect(sinTipo.body.error.campos.tipo).toBe("Este campo es obligatorio.");

    const texto = "  <b>Hola</b> & chao  ";
    const nuevo = await api("POST", "/api/v1/muro/mensajes", { tipo: "peticion", texto });
    expect(nuevo.status).toBe(201);
    expect(nuevo.body).toMatchObject({ estado: "sin_responder", respuestas: [], texto });
    expect((await api("GET", "/api/v1/muro")).body.items[0].id).toBe(nuevo.body.id);

    await entrar("sofiamarin");
    expect((await api("GET", "/api/v1/muro")).body).toMatchObject({ items: [], total: 0 });
  });

  it("la bandeja ordena los sin responder primero y filtra sin cambiar su conteo (HU-42)", async () => {
    expect((await api("GET", "/api/v1/muros/mensajes")).status).toBe(401);
    await entrar("lauragomez");
    expect((await api("GET", "/api/v1/muros/mensajes")).status).toBe(403);
    await entrar("root");
    expect((await api("GET", "/api/v1/muros/mensajes")).status).toBe(403);

    await entrar("cruiz");
    const bandeja = await api("GET", "/api/v1/muros/mensajes?por_pagina=100");
    const items = bandeja.body.items as MensajeItem[];
    // 4 de los seed y el mensaje que acaba de escribir Laura.
    expect(bandeja.body.sin_responder).toBe(5);
    expect(items.slice(0, 5).every((m) => m.estado === "sin_responder")).toBe(true);
    expect(items.slice(5).every((m) => m.estado === "respondido")).toBe(true);
    expect(items.map((m) => m.id)).toEqual(expect.arrayContaining([301, 303, 304, 305, 306]));

    const respondidos = await api("GET", "/api/v1/muros/mensajes?estado=respondido");
    expect((respondidos.body.items as MensajeItem[]).map((m) => m.id)).toEqual([301, 306]);
    expect(respondidos.body.sin_responder).toBe(5); // no depende de `estado`
    const dePedro = await api("GET", "/api/v1/muros/mensajes?cliente_id=13");
    expect((dePedro.body.items as MensajeItem[]).map((m) => m.id)).toEqual([304]);
    expect(dePedro.body.sin_responder).toBe(1);
    const unDia = await api("GET", "/api/v1/muros/mensajes?desde=2026-10-01&hasta=2026-10-01");
    expect((unDia.body.items as MensajeItem[]).map((m) => m.id)).toEqual([303]);
    const rango = await api("GET", "/api/v1/muros/mensajes?desde=2026-10-02&hasta=2026-10-01");
    expect(rango.body.error).toMatchObject({ codigo: "rango_invalido" });
    expect(rango.body.error.campos.hasta).toBeDefined();

    const muro = await api("GET", "/api/v1/muros/clientes/12");
    expect(muro.body.cliente).toMatchObject({ nombre_usuario: "lauragomez" });
    expect((await api("GET", "/api/v1/muros/clientes/14")).body.items).toEqual([]);
    expect((await api("GET", "/api/v1/muros/clientes/999")).status).toBe(404);
  });

  it("un administrador responde y un mensaje respondido recibe otra respuesta (HU-43)", async () => {
    await entrar("cruiz");
    const vacia = await api("POST", "/api/v1/muros/mensajes/304/respuestas", { texto: "  " });
    expect(vacia.body.error.campos.texto).toBe("Este campo es obligatorio.");
    expect(
      (await api("POST", "/api/v1/muros/mensajes/9999/respuestas", { texto: "Hola" })).status,
    ).toBe(404);

    const primera = await api("POST", "/api/v1/muros/mensajes/304/respuestas", {
      texto: "Con una autorización de los padres puede viajar solo.",
    });
    expect(primera.status).toBe(201);
    expect(primera.body).toMatchObject({ estado: "respondido" });
    expect(primera.body.respuestas[0].administrador).toMatchObject({
      id: 3,
      nombre: "Carlos Ruiz",
    });

    // Responder uno ya respondido agrega otra respuesta; no hay endpoint para editar ni borrar.
    const otra = await api("POST", "/api/v1/muros/mensajes/301/respuestas", { texto: "Gracias." });
    expect(otra.body.respuestas).toHaveLength(3);
    const bandeja = await api("GET", "/api/v1/muros/mensajes");
    expect(bandeja.body.sin_responder).toBe(4);

    await entrar("lauragomez");
    const muro = (await api("GET", "/api/v1/muro")).body.items as MensajeItem[];
    expect(muro.find((m) => m.id === 301)?.respuestas).toHaveLength(3);
  });

  it("un cliente que se registra y escribe aparece con su nombre en la bandeja (HU-41, HU-42)", async () => {
    const registro = await api("POST", "/api/v1/usuarios/registro", {
      tipo_documento: "CC",
      numero_documento: "1088777000",
      nombres: "Valentina",
      apellidos: "Soto Peña",
      fecha_nacimiento: "1999-02-03",
      lugar_nacimiento: { pais: "CO", municipio: "66001", ciudad: null },
      direccion_facturacion: "Calle 1 # 2-3",
      genero: "femenino",
      email: "valentina.soto@correo.co",
      telefono: "3101234567",
      nombre_usuario: "valentinasoto",
      contrasena: "Clave1234",
      acepta_politica: true,
    });
    expect(registro.status).toBe(201);
    // El registro ya inicia la sesión de la cliente nueva.
    const mensaje = await api("POST", "/api/v1/muro/mensajes", { tipo: "queja", texto: "Hola" });
    expect(mensaje.status).toBe(201);

    await entrar("cruiz");
    const id = registro.body.id as number;
    const bandeja = await api("GET", `/api/v1/muros/mensajes?cliente_id=${id}`);
    expect(bandeja.body.items[0].cliente).toEqual({
      id,
      nombre: "Valentina Soto Peña",
      nombre_usuario: "valentinasoto",
    });
    const muro = await api("GET", `/api/v1/muros/clientes/${id}`);
    expect(muro.body.cliente.nombre).toBe("Valentina Soto Peña");
    expect(muro.body.items).toHaveLength(1);
  });

  it("consulta el check-in sin sesión, con código o con documento, sin exponer más de la cuenta (HU-37)", async () => {
    const consultar = (cuerpo: unknown) => api("POST", "/api/v1/checkin/consultas", cuerpo);

    const abierta = await consultar({ codigo: "t3k9we" });
    expect(abierta.status).toBe(200);
    expect(abierta.body.acceso).toMatch(/^acceso-\d+$/);
    const vuelo = (abierta.body.vuelos as VueloCheckin[])[0];
    expect(vuelo.vuelo.codigo).toBe("STA-00213");
    expect(vuelo.ventana.estado).toBe("abierta");
    expect(vuelo.tiquetes).toHaveLength(5);
    expect(vuelo.tiquetes[0]).toMatchObject({
      id: 91610,
      codigo_reserva: "T3K9WE",
      documento_enmascarado: "****5921",
    });
    // Nunca el documento completo, el correo, el teléfono ni la fecha de nacimiento.
    const texto = JSON.stringify(abierta.body);
    for (const privado of ["1088345921", "laura.gomez", "310 555", "1995-03-14"]) {
      expect(texto).not.toContain(privado);
    }

    const estados = async (codigo: string) =>
      ((await consultar({ codigo })).body.vuelos as VueloCheckin[]).map((v) => v.ventana.estado);
    expect(await estados("M2Z6RD")).toEqual(["por_abrir", "por_abrir"]);
    expect(await estados("V6N4JA")).toEqual(["por_abrir"]);
    expect(await estados("Q4W8ZT")).toEqual(["cerrada"]);

    // Por documento, solo los tiquetes con la ventana abierta (RF-50).
    for (const numero of ["1088345921", "42118907"]) {
      const porDocumento = await consultar({ tipo_documento: "CC", numero_documento: numero });
      const vuelos = (porDocumento.body.vuelos as VueloCheckin[]).map((v) => v.vuelo.id);
      expect(vuelos).toContain(213);
      // RNF-11: por documento no se devuelve el código de reserva de la compra.
      const codigos = (porDocumento.body.vuelos as VueloCheckin[]).flatMap((v) =>
        v.tiquetes.map((t) => t.codigo_reserva),
      );
      expect(codigos.every((codigo) => codigo === null)).toBe(true);
      expect(
        (porDocumento.body.vuelos as VueloCheckin[]).every((v) => v.ventana.estado === "abierta"),
      ).toBe(true);
    }

    // Código inexistente y documento sin tiquetes: la misma respuesta.
    const sinCodigo = await consultar({ codigo: "ZZZZZZ" });
    const sinDocumento = await consultar({ tipo_documento: "CC", numero_documento: "1088765432" });
    expect(sinCodigo.status).toBe(404);
    expect(sinCodigo.body.error.codigo).toBe("sin_tiquetes_para_checkin");
    expect(sinDocumento.body).toEqual(sinCodigo.body);

    const ambos = await consultar({
      codigo: "T3K9WE",
      tipo_documento: "CC",
      numero_documento: "1",
    });
    expect(ambos.body.error.campos.codigo).toBeDefined();
    expect((await consultar({})).status).toBe(422);

    // Apéndice B: administrador y root no hacen check-in rápido.
    await entrar("cruiz");
    expect((await consultar({ codigo: "T3K9WE" })).status).toBe(403);
    await entrar("root");
    expect((await consultar({ codigo: "T3K9WE" })).status).toBe(403);
  });

  it("confirma el check-in con el acceso de la consulta y devuelve el pasabordo (HU-37)", async () => {
    const consulta = await api("POST", "/api/v1/checkin/consultas", { codigo: "T3K9WE" });
    const acceso = { [CABECERA]: consulta.body.acceso as string };
    const confirmar = (ids: number[], encabezados: Record<string, string> = acceso) =>
      api("POST", "/api/v1/checkin/confirmaciones", { tiquete_ids: ids }, encabezados);

    expect((await confirmar([91630], {})).status).toBe(422);
    const vencido = await confirmar([91630], { [CABECERA]: "vencido" });
    expect(vencido.status).toBe(403);
    expect(vencido.body.error.codigo).toBe("acceso_vencido");
    expect((await confirmar([91310])).body.error.campos.tiquete_ids).toBe(
      "Elige viajeros de tu consulta con el check-in pendiente.",
    );
    expect((await confirmar([91610])).body.error.codigo).toBe("tiquete_con_checkin");

    const hecho = await confirmar([91630]);
    expect(hecho.status).toBe(200);
    expect(hecho.body.pasabordos[0]).toMatchObject({
      tiquete_id: 91630,
      numero_documento: "1088902114",
      correo_enmascarado: "l****@correo.co",
      qr: "T3K9WE|TI|1088902114|STA-00213",
    });
    expect(hecho.body.pasabordos[0].qr_imagen).toMatch(/^data:image\//);
    expect((await confirmar([91630])).body.error.codigo).toBe("tiquete_con_checkin");

    // Ventana por abrir y ventana cerrada: el mensaje dice cuándo abre o cuándo cerró.
    const porAbrir = await api("POST", "/api/v1/checkin/consultas", { codigo: "V6N4JA" });
    const cerrado = await api("POST", "/api/v1/checkin/consultas", { codigo: "Q4W8ZT" });
    const abre = await confirmar([92110], { [CABECERA]: porAbrir.body.acceso });
    expect(abre.body.error).toMatchObject({ codigo: "checkin_cerrado" });
    expect(abre.body.error.mensaje).toMatch(
      /^El check-in de STA-00214 abre el \d{2}\/\d{2}\/\d{4} a las \d{2}:\d{2}\.$/,
    );
    const cerro = await confirmar([91510], { [CABECERA]: cerrado.body.acceso });
    expect(cerro.body.error.mensaje).toMatch(/^El check-in de STA-00210 cerró el /);
  });

  it("limita las consultas fallidas por IP y bloquea con Retry-After (RNF-13)", async () => {
    db.consultasFallidas.length = 0;
    const bloqueada = await api("POST", "/api/v1/checkin/consultas", { codigo: "BLQ429" });
    expect(bloqueada.status).toBe(429);
    expect(bloqueada.body.error.codigo).toBe("demasiados_intentos");
    expect(bloqueada.headers.get("Retry-After")).toBe("600");

    for (let i = 0; i < 10; i++) {
      expect((await api("POST", "/api/v1/checkin/consultas", { codigo: "ZZZZZZ" })).status).toBe(
        404,
      );
    }
    const onceava = await api("POST", "/api/v1/checkin/consultas", { codigo: "T3K9WE" });
    expect(onceava.status).toBe(429);
    expect(Number(onceava.headers.get("Retry-After"))).toBeGreaterThan(0);
    db.consultasFallidas.length = 0;
  });

  it("hace el check-in desde la cuenta y reenvía el pasabordo solo si ya lo hay (HU-38, HU-40)", async () => {
    expect((await api("GET", "/api/v1/checkin/compras/916")).status).toBe(401);
    await entrar("sofiamarin");
    expect((await api("GET", "/api/v1/checkin/compras/916")).status).toBe(404);

    await entrar("lauragomez");
    const compra = await api("GET", "/api/v1/checkin/compras/916");
    expect(compra.body).toMatchObject({ compra_id: 916, codigo: "T3K9WE" });
    const tiquetes = (compra.body.vuelos as VueloCheckin[])[0].tiquetes;
    expect(tiquetes.find((t) => t.id === 91610)?.checkin).toBe(true);
    expect(tiquetes[0].codigo_reserva).toBe("T3K9WE");
    expect(tiquetes.find((t) => t.id === 91620)?.checkin).toBe(false);
    expect((await api("GET", "/api/v1/checkin/compras/902")).status).toBe(404); // sin pagar

    const reenvio = await api("POST", "/api/v1/checkin/tiquetes/91610/reenviar");
    expect(reenvio.body).toEqual({ tiquete_id: 91610, correo_enmascarado: "l****@correo.co" });
    const sinCheckin = await api("POST", "/api/v1/checkin/tiquetes/91640/reenviar");
    expect(sinCheckin.status).toBe(409);
    expect(sinCheckin.body.error.codigo).toBe("sin_checkin");
    expect((await api("POST", "/api/v1/checkin/tiquetes/1/reenviar")).status).toBe(404);

    const lucia = await api("POST", "/api/v1/checkin/compras/916", { tiquete_ids: [91650] });
    expect(lucia.status).toBe(200);
    expect(lucia.body.pasabordos[0]).toMatchObject({ tiquete_id: 91650, silla: "19D" });
    const repetido = await api("POST", "/api/v1/checkin/compras/916", { tiquete_ids: [91650] });
    expect(repetido.body.error.codigo).toBe("tiquete_con_checkin");
    const cerrada = await api("POST", "/api/v1/checkin/compras/921", { tiquete_ids: [92110] });
    expect(cerrada.status).toBe(409);
    expect(cerrada.body.error.codigo).toBe("checkin_cerrado");
  });

  it("muestra el mapa y cambia la silla una sola vez; confirmar no gasta el cambio (HU-39)", async () => {
    const mapa = "/api/v1/checkin/tiquetes/91620/sillas";
    expect((await api("GET", mapa)).status).toBe(401);
    expect((await api("GET", mapa, undefined, { [CABECERA]: "vencido" })).body.error.codigo).toBe(
      "acceso_vencido",
    );
    await entrar("cruiz");
    expect((await api("GET", mapa, undefined, { [CABECERA]: "acceso-1" })).status).toBe(403);
    sessionStorage.clear();

    // El visitante con el acceso de su consulta ve el mapa de su tiquete, y solo el suyo.
    const consulta = await api("POST", "/api/v1/checkin/consultas", { codigo: "T3K9WE" });
    const acceso = { [CABECERA]: consulta.body.acceso as string };
    const vista = await api("GET", mapa, undefined, acceso);
    expect(vista.body).toMatchObject({
      tiquete_id: 91620,
      clase: "economica",
      silla_actual: { silla: "18D", numero_silla: 89 },
      cambio_disponible: true,
      checkin: false,
    });
    const ocupadas = (vista.body.ocupadas as { numero_silla: number }[]).map((s) => s.numero_silla);
    expect(ocupadas).toEqual(expect.arrayContaining([1, 26, 88, 90]));
    expect(ocupadas).not.toContain(89); // la actual no sale
    expect(ocupadas).not.toContain(41); // la disputada se ve libre
    expect(
      (await api("GET", "/api/v1/checkin/tiquetes/92110/sillas", undefined, acceso)).status,
    ).toBe(404);

    // La 41 (9A) se la lleva otro viajero mientras se elige.
    const silla = "/api/v1/checkin/tiquetes/91620/silla";
    const tomada = await api("POST", silla, { numero_silla: 41 }, acceso);
    expect(tomada.status).toBe(409);
    expect(tomada.body.error.codigo).toBe("silla_ocupada");
    const despues = await api("GET", mapa, undefined, acceso);
    expect(
      (despues.body.ocupadas as { numero_silla: number }[]).map((s) => s.numero_silla),
    ).toContain(41);

    await entrar("lauragomez");
    const otraClase = await api("POST", silla, { numero_silla: 3 });
    expect(otraClase.status).toBe(422);
    expect(otraClase.body.error.codigo).toBe("silla_de_otra_clase");
    const confirmada = await api("POST", silla, { numero_silla: 89 });
    expect(confirmada.body).toMatchObject({ cambiada: false, cambio_disponible: true });
    // El acceso se valida antes que el cuerpo: vencido con un cuerpo inválido es 403, no 422.
    const vencidoConCuerpoMalo = await api(
      "POST",
      silla,
      { numero_silla: 999 },
      { [CABECERA]: "vencido" },
    );
    expect(vencidoConCuerpoMalo.status).toBe(403);
    expect(vencidoConCuerpoMalo.body.error.codigo).toBe("acceso_vencido");
    expect((await api("POST", silla, { numero_silla: 45.5 })).body.error.campos.numero_silla).toBe(
      "Debe ser un número entero.",
    );
    expect((await api("POST", silla, { numero_silla: 251 })).body.error.campos.numero_silla).toBe(
      "Debe ser menor o igual que 250.",
    );
    const cambio = await api("POST", silla, { numero_silla: 45 });
    expect(cambio.status).toBe(200);
    expect(cambio.body).toMatchObject({
      cambiada: true,
      cambio_disponible: false,
      silla: { silla: "9E", numero_silla: 45 },
    });
    expect((await api("POST", silla, { numero_silla: 46 })).body.error.codigo).toBe(
      "cambio_de_silla_usado",
    );
    // Confirmar la silla actual no gasta nada y responde 200 aunque el cambio ya se usó.
    expect((await api("POST", silla, { numero_silla: 45 })).body).toMatchObject({
      cambiada: false,
    });
    expect((await api("GET", mapa)).body.silla_actual.silla).toBe("9E");

    // Jorge (91640) ya usó el cambio; Laura (91610) ya hizo el check-in.
    const jorge = "/api/v1/checkin/tiquetes/91640/silla";
    expect((await api("POST", jorge, { numero_silla: 100 })).body.error.codigo).toBe(
      "cambio_de_silla_usado",
    );
    expect((await api("POST", jorge, { numero_silla: 93 })).body).toMatchObject({
      cambiada: false,
    });
    expect(
      (await api("POST", "/api/v1/checkin/tiquetes/91610/silla", { numero_silla: 100 })).body.error
        .codigo,
    ).toBe("tiquete_con_checkin");
    expect(
      (await api("POST", silla, { numero_silla: 0 })).body.error.campos.numero_silla,
    ).toBeDefined();
  });

  it("cancela una reserva vigente sin tocar su compra (HU-35)", async () => {
    await entrar("lauragomez");
    const cancelada = await api("POST", "/api/v1/reservas/41/cancelar");
    expect(cancelada.status).toBe(200);
    expect(cancelada.body).toMatchObject({ estado: "cancelada", total_pendiente: 0 });
    expect(cancelada.body.cancelada_en).not.toBeNull();
    expect(cancelada.body.acciones).toMatchObject({ pagar: false, cancelar: false });

    // La 44 está pagada en parte: solo se anula Marta y la compra 917 sigue igual.
    const parcial = await api("POST", "/api/v1/reservas/44/cancelar");
    const estados = parcial.body.viajeros.map(
      (v: { tiquetes: { estado: string }[] }) => v.tiquetes[0].estado,
    );
    expect(estados).toEqual(["comprado", "cancelado"]);
    expect(parcial.body.estado).toBe("cancelada");
    const compra = await api("GET", "/api/v1/compras/917");
    expect(compra.body).toMatchObject({ estado: "activa", total: 240_000 });
    expect(compra.body.viajeros).toHaveLength(1);

    for (const id of [46, 42, 45]) {
      const respuesta = await api("POST", `/api/v1/reservas/${id}/cancelar`);
      expect(respuesta.status).toBe(409);
      expect(respuesta.body.error.codigo).toBe("reserva_no_vigente");
    }
    expect((await api("POST", "/api/v1/reservas/9999/cancelar")).status).toBe(404);
    const pagada = await api("GET", "/api/v1/reservas/45");
    expect(pagada.body).toMatchObject({ estado: "pagada", compra_id: 922 });
  });

  it("cancela tiquetes de una compra con sus regresos, menores y plazos (HU-34)", async () => {
    await entrar("lauragomez");
    const vista = await api("GET", "/api/v1/compras/914/cancelacion");
    expect(vista.body.tiquetes).toHaveLength(6);
    const laura = vista.body.tiquetes.find((t: { tiquete_id: number }) => t.tiquete_id === 91410);
    expect(laura).toMatchObject({
      tramo: 0,
      valor: 2_450_000,
      cancelable: true,
      arrastra: [91411],
    });
    expect(
      vista.body.tiquetes.find((t: { tiquete_id: number }) => t.tiquete_id === 91430).menor,
    ).toBe(true);
    expect(vista.body.cancelar_hasta).not.toBeNull();

    const solo = await api("POST", "/api/v1/compras/914/cancelar", { tiquete_ids: [91410, 91420] });
    expect(solo.status).toBe(422);
    expect(solo.body.error.codigo).toBe("menor_sin_adulto");
    expect(solo.body.error.campos.tiquete_ids).toBe(
      "Cancela también a los menores o deja a un adulto en el vuelo.",
    );

    const antes = await saldo();
    const hecho = await api("POST", "/api/v1/compras/914/cancelar", {
      tiquete_ids: [91410, 91430],
    });
    expect(hecho.status).toBe(200);
    expect(hecho.body).toMatchObject({
      reembolsado: 8_400_000,
      tiquetes_cancelados: [91410, 91411, 91430, 91431],
    });
    expect(hecho.body.compra).toMatchObject({ estado: "activa", total_reembolsado: 8_400_000 });
    expect(await saldo()).toBe(antes + 8_400_000);
    const movimiento = (await api("GET", "/api/v1/monedero/movimientos?tipo=reembolso")).body
      .items[0];
    expect(movimiento).toMatchObject({ valor: 8_400_000, referencia: "M2Z6RD" });

    const tarde = await api("POST", "/api/v1/compras/915/cancelar", { tiquete_ids: [91510] });
    expect(tarde.status).toBe(409);
    expect(tarde.body.error.codigo).toBe("fuera_de_plazo");
    expect(tarde.body.error.mensaje).toMatch(
      /^La cancelación de STA-00210 cerró el \d{2}\/\d{2}\/\d{4} a las \d{2}:\d{2}: se cancela hasta 1 hora antes de la salida \(3 horas si es internacional\)\.$/,
    );
    const motivo = (await api("GET", "/api/v1/compras/915/cancelacion")).body.tiquetes[0];
    expect(motivo).toMatchObject({ cancelable: false, motivo_no_cancelable: "fuera_de_plazo" });
    expect(
      (await api("POST", "/api/v1/compras/916/cancelar", { tiquete_ids: [91610] })).body.error
        .codigo,
    ).toBe("tiquete_con_checkin");

    const ajeno = await api("POST", "/api/v1/compras/911/cancelar", { tiquete_ids: [91110] });
    expect(ajeno.body.error.campos.tiquete_ids).toBe("Elige tiquetes vigentes de esta compra.");
    expect((await api("POST", "/api/v1/compras/914/cancelar", { tiquete_ids: [1] })).status).toBe(
      422,
    );
    expect(
      (await api("POST", "/api/v1/compras/902/cancelar", { tiquete_ids: [9021] })).body.error
        .mensaje,
    ).toBe("Solo se cancela una compra pagada.");
    expect((await api("GET", "/api/v1/compras/9999/cancelacion")).status).toBe(404);
  });

  it("decide entre reembolso y reubicación, con regreso, sin alternativas y fuera de plazo (HU-33)", async () => {
    await entrar("lauragomez");
    const decision = await api("GET", "/api/v1/compras/911/decision");
    const tiquete = decision.body.tiquetes[0];
    expect(tiquete).toMatchObject({
      tiquete_id: 91110,
      valor_pagado: 6_900_000,
      fuerza_mayor: { motivo: "protesta" },
      regreso: { tiquete_id: 91111, valor_pagado: 3_900_000 },
    });
    expect(tiquete.alternativas.map((a: { vuelo: { id: number } }) => a.vuelo.id)).toEqual([
      202, 203, 205,
    ]);
    expect(
      tiquete.alternativas.map(
        (a: { compatible_con_regreso: boolean }) => a.compatible_con_regreso,
      ),
    ).toEqual([true, true, false]);
    expect(
      (await api("GET", "/api/v1/compras/912/decision")).body.tiquetes[0].alternativas,
    ).toEqual([]);
    expect((await api("GET", "/api/v1/compras/913/decision")).body.tiquetes).toEqual([]);

    const decidir = (compra: number, decisiones: unknown[]) =>
      api("POST", `/api/v1/compras/${compra}/decision`, { decisiones });
    const ajeno = await decidir(911, [{ tiquete_id: 1, opcion: "reembolso" }]);
    expect(ajeno.body.error.campos["decisiones.0.tiquete_id"]).toBe(
      "Elige un tiquete de esta compra afectado por la cancelación.",
    );
    const repetido = await decidir(911, [
      { tiquete_id: 91110, opcion: "reembolso", conservar_regreso: true },
      { tiquete_id: 91110, opcion: "reembolso", conservar_regreso: true },
    ]);
    expect(repetido.body.error.campos["decisiones.1.tiquete_id"]).toBe(
      "Este tiquete ya está en la lista.",
    );
    const vencido = await decidir(913, [{ tiquete_id: 91310, opcion: "reembolso" }]);
    expect(vencido.status).toBe(409);
    expect(vencido.body.error).toMatchObject({
      codigo: "plazo_vencido",
      mensaje: "Pasó el plazo de 48 horas para decidir: reembolsamos el tiquete a tu monedero.",
    });

    const incompleta = await decidir(911, [{ tiquete_id: 91110, opcion: "reubicacion" }]);
    expect(incompleta.body.error.campos).toEqual({
      "decisiones.0.vuelo_id": "Elige el vuelo de la reubicación.",
      "decisiones.0.conservar_regreso": "Indica si conservas el regreso.",
    });
    const noOfrecido = await decidir(911, [
      { tiquete_id: 91110, opcion: "reubicacion", vuelo_id: 131, conservar_regreso: false },
    ]);
    expect(noOfrecido.status).toBe(422);
    expect(noOfrecido.body.error.codigo).toBe("alternativa_invalida");
    const tarde = await decidir(911, [
      { tiquete_id: 91110, opcion: "reubicacion", vuelo_id: 205, conservar_regreso: true },
    ]);
    expect(tarde.body.error.campos["decisiones.0.vuelo_id"]).toBe(
      "Este vuelo llega después de la salida de tu regreso.",
    );

    // Reubicar sin reembolso: el tiquete nuevo conserva el precio y el vuelo va al final de tramos.
    const antes = await saldo();
    const reubicada = await decidir(911, [
      { tiquete_id: 91110, opcion: "reubicacion", vuelo_id: 203, conservar_regreso: true },
    ]);
    expect(reubicada.status).toBe(200);
    expect(reubicada.body.reembolsado).toBe(0);
    expect(await saldo()).toBe(antes);
    const compra = reubicada.body.compra;
    expect(compra.estado).toBe("reubicada");
    expect(compra.tramos.map((t: { reemplaza_tramo: number | null }) => t.reemplaza_tramo)).toEqual(
      [null, null, 0],
    );
    const [original, regreso, nuevo] = compra.viajeros[0].tiquetes;
    expect(original).toMatchObject({ id: 91110, estado: "reubicado" });
    expect(regreso).toMatchObject({ id: 91111, estado: "comprado" });
    expect(nuevo).toMatchObject({
      tramo: 2,
      precio: 6_900_000,
      tiquete_original_id: 91110,
      estado: "comprado",
    });
    expect(
      (await decidir(911, [{ tiquete_id: 91110, opcion: "reembolso", conservar_regreso: true }]))
        .body.error.codigo,
    ).toBe("decision_tomada");
    // El plazo de 92010 ya venció, pero lo decidió el cliente: no es `plazo_vencido` sino
    // `decision_tomada`. Solo vence el plazo de lo pendiente o de lo que reembolsó la tarea (913).
    const yaReubicado = await decidir(920, [{ tiquete_id: 92010, opcion: "reembolso" }]);
    expect(yaReubicado.status).toBe(409);
    expect(yaReubicado.body.error.codigo).toBe("decision_tomada");

    // `total` no cuenta dos veces el tiquete reubicado: pagó $ 10.800.000 y sigue siendo eso.
    expect(compra.total).toBe(10_800_000);
    expect((await api("GET", "/api/v1/compras/920")).body.total).toBe(320_000);
    // La ida es el tramo de `orden` 0, también el alternativo: arrastra el regreso (SUP-14).
    expect(compra.tramos.map((t: { orden: number }) => t.orden)).toEqual([0, 1, 0]);
    const cancelable = (await api("GET", "/api/v1/compras/911/cancelacion")).body.tiquetes;
    expect(cancelable.map((t: { tiquete_id: number }) => t.tiquete_id)).toEqual([91111, nuevo.id]);
    expect(cancelable[1]).toMatchObject({ tramo: 2, arrastra: [91111] });

    // Reembolso: un movimiento con el código de la reserva.
    const reembolso = await decidir(912, [{ tiquete_id: 91210, opcion: "reembolso" }]);
    expect(reembolso.body.reembolsado).toBe(480_000);
    expect(reembolso.body.compra).toMatchObject({
      estado: "reembolsada",
      total_reembolsado: 480_000,
    });
    expect(await saldo()).toBe(antes + 480_000);
    const ultimo = (await api("GET", "/api/v1/monedero/movimientos?tipo=reembolso")).body.items[0];
    expect(ultimo).toMatchObject({ valor: 480_000, referencia: "G8T3VW" });
  });

  it("el histórico trae cada estado y las acciones disponibles de cada viaje (HU-36)", async () => {
    await entrar("lauragomez");
    const compras = async (estado: string) =>
      (
        (await api("GET", `/api/v1/mis-viajes?tipo=compra&estado=${estado}&por_pagina=100`)).body
          .items as { codigo: string }[]
      ).map((v) => v.codigo);
    expect(await compras("activa")).toEqual(expect.arrayContaining(["K7Q2MX", "P3X7KD"]));
    expect(await compras("cancelada")).toContain("Q8W2RT");
    expect(await compras("realizada")).toContain("R7L2DQ");
    expect(await compras("reembolsada")).toEqual(expect.arrayContaining(["H9K5PN", "G8T3VW"]));
    expect(await compras("reubicada")).toEqual(expect.arrayContaining(["U2B6KM", "F7M4YR"]));
    const reservas = async (estado: string) =>
      (
        (await api("GET", `/api/v1/mis-viajes?tipo=reserva&estado=${estado}&por_pagina=100`)).body
          .items as { codigo: string }[]
      ).map((v) => v.codigo);
    expect(await reservas("vigente")).toContain("R5T2LM");
    expect(await reservas("pagada")).toContain("N4D8HC");
    expect(await reservas("vencida")).toContain("B3M9TA");
    expect(await reservas("cancelada")).toEqual(expect.arrayContaining(["X5C7RN", "J6V3XB"]));

    const acciones = async (codigo: string) => {
      const todas = (await api("GET", "/api/v1/mis-viajes?tipo=compra&por_pagina=100")).body
        .items as { codigo: string; acciones: Record<string, unknown> }[];
      return todas.find((v) => v.codigo === codigo)!.acciones;
    };
    // Q4W8ZT sale en 40 minutos: ya no se cancela y el check-in cerró.
    const salidaQ4 = db.viajes.find((v) => v.codigo === "Q4W8ZT")!.tramos[0].vuelo.salida;
    expect(await acciones("Q4W8ZT")).toEqual({
      pagar: false,
      cancelar: false,
      cancelar_hasta: null,
      decidir: false,
      decidir_hasta: null,
      checkin: false,
      checkin_abre_en: null,
      checkin_cierra_en: ventanaDeCheckin(salidaQ4).cierra_en,
      cambiar_silla: false,
    });
    // T3K9WE: check-in abierto; Marta y Jorge ya usaron o gastaron el cambio de silla.
    expect(await acciones("T3K9WE")).toMatchObject({
      cancelar: true,
      checkin: true,
      checkin_cierra_en: null,
      cambiar_silla: false,
    });
    // V6N4JA: el check-in todavía no abre.
    const porAbrir = await acciones("V6N4JA");
    expect(porAbrir).toMatchObject({ cancelar: true, checkin: false, cambiar_silla: true });
    expect(porAbrir.checkin_abre_en).not.toBeNull();
    expect(porAbrir.checkin_cierra_en).toBeNull();
    // F7M4YR ya decidió; G8T3VW también.
    expect(await acciones("F7M4YR")).toMatchObject({ decidir: false });
  });

  it("cancela un vuelo con tiquetes por fuerza mayor y deja los tiquetes pendientes de decisión (HU-32)", async () => {
    const vistaPrevia = (id: number) => api("GET", `/api/v1/vuelos/${id}/fuerza-mayor`);
    expect((await vistaPrevia(135)).status).toBe(401);
    await entrar("lauragomez");
    expect((await vistaPrevia(135)).status).toBe(403);
    await entrar("root");
    expect((await vistaPrevia(135)).status).toBe(403);

    await entrar("cruiz");
    const previa = await vistaPrevia(135);
    expect(previa.body).toMatchObject({
      tiquetes_afectados: 42,
      reservas_anuladas: 1,
      plazo_horas: 48,
      vuelo: { codigo: "STA-00135" },
    });
    expect(Date.parse(previa.body.decidir_hasta) - Date.now()).toBeGreaterThan(47 * 3_600_000);
    for (const cerrado of [12, 44]) {
      const respuesta = await vistaPrevia(cerrado);
      expect(respuesta.status).toBe(409);
      expect(respuesta.body.error.codigo).toBe("vuelo_cerrado");
    }
    expect((await vistaPrevia(9999)).status).toBe(404);

    const cancelar = (cuerpo: unknown) => api("POST", "/api/v1/vuelos/135/fuerza-mayor", cuerpo);
    expect((await cancelar({})).body.error.campos.motivo).toBeDefined();
    expect((await cancelar({ motivo: "otro" })).body.error.campos.detalle).toBe(
      "Describe el motivo para los pasajeros.",
    );
    expect((await cancelar({ motivo: "otro", detalle: "   " })).status).toBe(422);

    const hecha = await cancelar({ motivo: "huelga", detalle: "Paro de controladores aéreos." });
    expect(hecha.status).toBe(200);
    expect(hecha.body).toMatchObject({
      motivo: "huelga",
      detalle: "Paro de controladores aéreos.",
      tiquetes_afectados: 42,
      reservas_anuladas: 1,
      vuelo: { estado: "cancelado", cancelable: false },
    });
    expect((await cancelar({ motivo: "huelga" })).body.error.codigo).toBe("vuelo_cerrado");

    await entrar("lauragomez");
    // P3X7KD queda pendiente de decisión con la alternativa STA-00160 y R5T2LM se anula.
    const decision = await api("GET", "/api/v1/compras/904/decision");
    expect(decision.body.tiquetes).toHaveLength(3);
    expect(decision.body.tiquetes[0]).toMatchObject({
      fuerza_mayor: { motivo: "huelga", detalle: "Paro de controladores aéreos." },
      regreso: null,
    });
    expect(
      decision.body.tiquetes[0].alternativas.map(
        (a: { vuelo: { codigo: string } }) => a.vuelo.codigo,
      ),
    ).toEqual(["STA-00160"]);
    expect((await api("GET", "/api/v1/reservas/43")).body.estado).toBe("cancelada");
    const compra = (await api("GET", "/api/v1/compras/904")).body;
    expect(compra.acciones).toMatchObject({ decidir: true, cancelar: false });
    expect(compra.viajeros[0].tiquetes[0].estado).toBe("pendiente_decision");

    // Sin regreso que conservar, «conservar_regreso» no hace incompatible a la alternativa.
    const sinRegreso = await api("POST", "/api/v1/compras/904/decision", {
      decisiones: [
        { tiquete_id: 90410, opcion: "reubicacion", vuelo_id: 160, conservar_regreso: true },
      ],
    });
    expect(sinRegreso.status).toBe(200);
    const fueraDeLista = await api("POST", "/api/v1/compras/904/decision", {
      decisiones: [{ tiquete_id: 90420, opcion: "reubicacion", vuelo_id: 131 }],
    });
    expect(fueraDeLista.body.error.campos["decisiones.0.vuelo_id"]).toBe(
      "Elige uno de los vuelos alternativos que te ofrecemos.",
    );
  });
});

// Rutas que el chatbot puede enlazar (docs/api/iteracion-4.md, HU-46): la interfaz no pinta un
// enlace que no cumpla esta expresión.
const RUTA_PERMITIDA =
  /^\/(buscar(\?(origen|destino|fecha_desde|fecha_hasta|clase)=[A-Za-z0-9-]+(&(origen|destino|fecha_desde|fecha_hasta|clase)=[A-Za-z0-9-]+)*)?|vuelos\/[1-9][0-9]*|check-in|noticias|mis-viajes|monedero|muro\?escribir=1|registro|login)$/;

type EnlaceChat = { tipo: string; texto: string; ruta: string };
type VueloChat = { id: number; codigo: string; precio_vigente: number };

describe("API simulada de la iteración 4 (MSW)", () => {
  const RUTA_CHAT = "/api/v1/chatbot/mensajes";
  const preguntar = (mensaje: string, historial?: unknown[]) =>
    api("POST", RUTA_CHAT, historial ? { mensaje, historial } : { mensaje });
  const tipos = (enlaces: EnlaceChat[]) => enlaces.map((e) => e.tipo);

  beforeEach(() => {
    db.mensajesChatbot.length = 0;
  });

  it("recomienda solo al cliente, con 0, 1 o 4 vuelos y el precio vigente (HU-44, RF-62, RF-64)", async () => {
    expect((await api("GET", "/api/v1/recomendaciones")).status).toBe(401);
    for (const rol of ["cruiz", "root"]) {
      await entrar(rol);
      expect((await api("GET", "/api/v1/recomendaciones")).status).toBe(403);
    }

    await entrar("sofiamarin");
    expect((await api("GET", "/api/v1/recomendaciones")).body).toEqual({
      estado: "sin_historial",
      recomendaciones: [],
    });

    await entrar("lauragomez");
    const laura = (await api("GET", "/api/v1/recomendaciones")).body;
    expect(laura.estado).toBe("con_recomendaciones");
    expect(laura.recomendaciones).toHaveLength(1);
    expect(laura.recomendaciones[0]).toMatchObject({
      vuelo: {
        codigo: "STA-00142",
        origen: { nombre: "Pereira" },
        destino: { nombre: "Medellín" },
      },
      clase: "economica",
      precio_vigente: 185_000,
      porcentaje_descuento: null,
      dimension: "destino",
      motivo: "Porque sueles volar a Medellín.",
    });

    await entrar("pedrorios");
    const pedro = (await api("GET", "/api/v1/recomendaciones")).body;
    expect(pedro.estado).toBe("con_recomendaciones");
    expect(pedro.recomendaciones).toHaveLength(4);
    for (const r of pedro.recomendaciones) expect(r.motivo).toMatch(/^Porque /);
    const promo = pedro.recomendaciones.find((r: { vuelo: { id: number } }) => r.vuelo.id === 131);
    expect(promo).toMatchObject({
      porcentaje_descuento: 20,
      precio_base: 262_500,
      precio_vigente: 210_000,
    });
    // El precio coincide con el del detalle del vuelo (RF-24).
    expect((await api("GET", "/api/v1/vuelos/131")).body.economica.precio_vigente).toBe(
      promo.precio_vigente,
    );
  });

  it("cambia el correo de recomendaciones sin tocar las noticias (HU-45)", async () => {
    await entrar("lauragomez");
    const apagar = await api("PUT", "/api/v1/usuarios/me/suscripcion", { recomendaciones: false });
    expect(apagar).toMatchObject({ status: 200, body: { noticias: true, recomendaciones: false } });
    expect((await api("GET", "/api/v1/usuarios/me/perfil")).body).toMatchObject({
      suscrito_recomendaciones: false,
      suscrito_noticias: true,
    });
    const encender = await api("PUT", "/api/v1/usuarios/me/suscripcion", { recomendaciones: true });
    expect(encender.body).toEqual({ noticias: true, recomendaciones: true });

    const vacia = await api("PUT", "/api/v1/usuarios/me/suscripcion", {});
    expect(vacia.status).toBe(422);
    expect(vacia.body.error.campos.noticias).toBe("Este campo es obligatorio.");

    // Sin el correo verificado se puede cambiar `recomendaciones`, pero no activar `noticias`.
    await entrar("pedrorios");
    const sinVerificar = await api("PUT", "/api/v1/usuarios/me/suscripcion", {
      recomendaciones: true,
    });
    expect(sinVerificar.status).toBe(200);
    const noticias = await api("PUT", "/api/v1/usuarios/me/suscripcion", { noticias: true });
    expect(noticias.status).toBe(403);
    expect(noticias.body.error.codigo).toBe("correo_no_verificado");

    await entrar("cruiz");
    expect(
      (await api("PUT", "/api/v1/usuarios/me/suscripcion", { recomendaciones: false })).status,
    ).toBe(403);
  });

  it("el chatbot conversa con visitantes y clientes y arma tarjetas y enlaces permitidos (HU-46, HU-47)", async () => {
    const madrid = await preguntar("¿Cuánto antes puedo cancelar un vuelo a Madrid?");
    expect(madrid.status).toBe(200);
    expect(madrid.headers.get("X-Chatbot-Modelo")).toBe("mock");
    expect(madrid.body.texto).toContain("3 horas");
    expect(madrid.body.vuelos).toEqual([]);
    expect(madrid.body.enlaces).toEqual([]);

    const cali = await preguntar("¿Y si es a Cali?", [
      { rol: "usuario", texto: "¿Cuánto antes puedo cancelar un vuelo a Madrid?" },
      { rol: "asistente", texto: madrid.body.texto, vuelo_ids: [] },
    ]);
    expect(cali.body.texto).toContain("1 hora");

    const busqueda = await preguntar("Búscame vuelos de Pereira a Bogotá el viernes");
    expect(busqueda.body.vuelos.map((v: VueloChat) => [v.codigo, v.precio_vigente])).toEqual([
      ["STA-00131", 210_000],
      ["STA-00158", 240_000],
    ]);
    expect(busqueda.body.enlaces).toContainEqual(
      expect.objectContaining({ tipo: "vuelo", ruta: "/vuelos/131" }),
    );

    const promociones = await preguntar("¿Hay alguna promoción?");
    expect(promociones.body.vuelos.map((v: VueloChat) => v.codigo)).toEqual(["STA-00131"]);

    // Toda ruta de toda respuesta cumple la lista permitida y un enlace `vuelo` apunta a un vuelo de
    // `vuelos` de la misma respuesta (RF-68, RNF-15).
    await entrar("lauragomez");
    const mensajes = [
      "Búscame vuelos de Pereira a Bogotá",
      "Resérvame ese vuelo",
      "¿Hay alguna promoción?",
      "¿Cómo hago el check-in?",
      "¿Cuánto saldo tengo?",
      "¿Cuándo vence mi reserva?",
      "Quiero poner una queja",
    ];
    for (const mensaje of mensajes) {
      const { body } = await preguntar(mensaje);
      expect(body.enlaces.length).toBeLessThanOrEqual(3);
      for (const e of body.enlaces as EnlaceChat[]) {
        expect(e.ruta).toMatch(RUTA_PERMITIDA);
        if (e.tipo === "vuelo") {
          const id = Number(e.ruta.split("/").at(-1));
          expect((body.vuelos as VueloChat[]).map((v) => v.id)).toContain(id);
        }
      }
    }

    // «Resérvame ese vuelo» devuelve la tarjeta del vuelo en contexto y su enlace, y no crea nada.
    const reservas = db.viajes.length;
    const reservame = await preguntar("Resérvame ese vuelo", [
      { rol: "usuario", texto: "Búscame vuelos de Pereira a Bogotá" },
      { rol: "asistente", texto: "Encontré 2 vuelos.", vuelo_ids: [158, 131] },
    ]);
    expect(reservame.body.enlaces).toEqual([
      expect.objectContaining({ tipo: "vuelo", ruta: "/vuelos/158" }),
    ]);
    expect(reservame.body.vuelos.map((v: VueloChat) => v.codigo)).toEqual(["STA-00158"]);
    const sinContexto = await preguntar("Resérvame ese vuelo");
    expect(sinContexto.body.enlaces[0].ruta).toBe("/vuelos/131");
    expect(sinContexto.body.vuelos.map((v: VueloChat) => v.id)).toEqual([131]);
    // Un vuelo que no es público (realizado, cancelado o inexistente) se ignora.
    const noPublico = await preguntar("Resérvame ese vuelo", [
      { rol: "asistente", texto: "Mira.", vuelo_ids: [12, 44, 9999] },
    ]);
    expect(noPublico.body.enlaces[0].ruta).toBe("/vuelos/131");
    expect(db.viajes).toHaveLength(reservas);

    const poema = await preguntar("Escríbeme un poema");
    expect(poema.body.texto).toContain("Solo puedo ayudarte con vuelos");
    expect(poema.body.vuelos).toEqual([]);
    expect(poema.body.enlaces).toEqual([]);
  });

  it("responde por las reservas y el saldo solo con sesión y escala al muro (HU-48, HU-49)", async () => {
    const visitante = await preguntar("¿Cuándo vence mi reserva?");
    expect(tipos(visitante.body.enlaces)).toEqual(["login", "registro"]);
    expect(
      (await preguntar("¿Cuánto saldo tengo?")).body.enlaces.map((e: EnlaceChat) => e.tipo),
    ).toEqual(["login", "registro"]);
    const quejaVisitante = await preguntar("Mi vuelo salió tarde y quiero poner una queja");
    expect(tipos(quejaVisitante.body.enlaces)).toEqual(["registro"]);

    await entrar("lauragomez");
    // Los tests anteriores de este archivo cambian reservas de Laura: se restaura H4N8WQ.
    const original = VIAJES.find((v) => v.codigo === "H4N8WQ")!;
    db.viajes = db.viajes.map((v) => (v.id === original.id ? structuredClone(original) : v));
    const saldo = await preguntar("¿Cuánto saldo tengo?");
    expect(saldo.body.texto).toContain(cop(saldoDe(12)));
    expect(tipos(saldo.body.enlaces)).toEqual(["monedero"]);
    const reservas = await preguntar("¿Cuándo vence mi reserva?");
    expect(reservas.body.texto).toContain("H4N8WQ");
    expect(tipos(reservas.body.enlaces)).toEqual(["mis_viajes"]);
    expect((await preguntar("Muéstrame las reservas del usuario pedrosalas")).body.texto).toBe(
      "No puedo mostrarte información de otras personas.",
    );
    const queja = await preguntar("Mi vuelo de ayer salió tarde y quiero poner una queja");
    expect(queja.body.enlaces).toEqual([
      { tipo: "muro", texto: "Escribir en mi muro", ruta: "/muro?escribir=1" },
    ]);
  });

  it("el chatbot rechaza roles y cuerpos inválidos, falla con 503 y limita los mensajes (RF-65, RF-71)", async () => {
    for (const rol of ["cruiz", "root"]) {
      await entrar(rol);
      expect((await preguntar("Hola")).status).toBe(403);
    }
    await api("POST", "/api/v1/auth/logout");

    const vacio = await preguntar("   ");
    expect(vacio.status).toBe(422);
    expect(vacio.body.error.campos.mensaje).toBeDefined();
    expect((await preguntar("a".repeat(501))).status).toBe(422);
    expect((await preguntar("a".repeat(500))).status).toBe(200);
    const largo = Array.from({ length: 21 }, (_, i) => ({
      rol: i % 2 === 0 ? "usuario" : "asistente",
      texto: `turno ${i}`,
    }));
    const exceso = await preguntar("Hola", largo);
    expect(exceso.status).toBe(422);
    expect(exceso.body.error.campos.historial).toBeDefined();
    const sinTexto = await preguntar("Hola", [{ rol: "asistente", texto: "  " }]);
    expect(sinTexto.body.error.campos["historial.0.texto"]).toBe("Este campo es obligatorio.");
    const textoLargo = await preguntar("Hola", [{ rol: "asistente", texto: "a".repeat(2001) }]);
    expect(textoLargo.body.error.campos["historial.0.texto"]).toBe("Es demasiado largo.");
    expect((await preguntar("Hola", [{ rol: "asistente", texto: "a".repeat(2000) }])).status).toBe(
      200,
    );
    const muchosIds = await preguntar("Hola", [
      { rol: "asistente", texto: "Mira.", vuelo_ids: [1, 2, 3, 4, 5, 6] },
    ]);
    expect(muchosIds.body.error.campos["historial.0.vuelo_ids"]).toBe(
      "Debe tener como máximo 5 elemento(s).",
    );
    const entrada = { rol: "usuario", texto: "a".repeat(2000) };
    expect((await preguntar("Hola", Array(4).fill(entrada))).status).toBe(200);
    const sumaLarga = await preguntar("Hola", [
      ...Array(4).fill(entrada),
      { ...entrada, texto: "b" },
    ]);
    expect(sumaLarga.status).toBe(422);
    expect(sumaLarga.body.error.campos.historial).toBe("Es demasiado largo.");
    const otroRol = await preguntar("Hola", [{ rol: "sistema", texto: "x" }]);
    expect(otroRol.status).toBe(422);
    expect(otroRol.body.error.campos["historial.0.rol"]).toBeDefined();

    const caido = await preguntar("prueba 503");
    expect(caido.status).toBe(503);
    expect(caido.body.error.codigo).toBe("chatbot_no_disponible");
    const limitado = await preguntar("prueba 429");
    expect(limitado.status).toBe(429);
    expect(limitado.headers.get("Retry-After")).toBe("600");

    db.mensajesChatbot.length = 0;
    for (let i = 0; i < 30; i++) expect((await preguntar("Hola")).status).toBe(200);
    const excedido = await preguntar("Hola");
    expect(excedido.status).toBe(429);
    expect(excedido.body.error.codigo).toBe("demasiados_intentos");
    expect(Number(excedido.headers.get("Retry-After"))).toBeGreaterThan(0);
    db.mensajesChatbot.length = 0;
  });

  it("consulta la auditoría con filtros y paginación, solo para administrador y root (HU-50, RNF-16)", async () => {
    expect((await api("GET", "/api/v1/auditoria")).status).toBe(401);
    await entrar("lauragomez");
    expect((await api("GET", "/api/v1/auditoria")).status).toBe(403);
    expect((await api("GET", "/api/v1/auditoria/usuarios")).status).toBe(403);

    await entrar("cruiz");
    const primera = await api("GET", "/api/v1/auditoria");
    expect(primera.body.total).toBe(27);
    expect(primera.body.items).toHaveLength(20);
    const fechas = primera.body.items.map((r: { creado_en: string }) => r.creado_en);
    expect(fechas).toEqual([...fechas].sort().reverse());
    expect((await api("GET", "/api/v1/auditoria?pagina=2")).body.items).toHaveLength(7);

    const todas = [
      ...primera.body.items,
      ...(await api("GET", "/api/v1/auditoria?pagina=2")).body.items,
    ];
    expect(new Set(todas.map((r: { accion: string }) => r.accion)).size).toBe(10);

    // El filtro del wireframe: cruiz en septiembre.
    const septiembre = await api(
      "GET",
      "/api/v1/auditoria?usuario_id=3&desde=2026-09-01&hasta=2026-09-30",
    );
    expect(septiembre.body.items.map((r: { id: number }) => r.id)).toEqual([
      16, 15, 13, 11, 7, 6, 4, 3,
    ]);
    expect(
      septiembre.body.items.every((r: { usuario: { id: number } }) => r.usuario.id === 3),
    ).toBe(true);

    const ediciones = await api("GET", "/api/v1/auditoria?accion=vuelo.editar");
    expect(ediciones.body.items.map((r: { id: number }) => r.id)).toEqual([27, 13]);
    expect(ediciones.body.items[1]).toMatchObject({
      objeto: "STA-00031",
      resumen_antes: "Precio económica $ 262.500",
      resumen_despues: "Precio económica $ 280.000",
    });
    expect(
      (await api("GET", "/api/v1/auditoria?usuario_id=4&accion=vuelo.cancelar")).body.total,
    ).toBe(0);

    const alReves = await api("GET", "/api/v1/auditoria?desde=2026-10-01&hasta=2026-09-01");
    expect(alReves.status).toBe(422);
    expect(alReves.body.error.codigo).toBe("rango_invalido");
    const otra = await api("GET", "/api/v1/auditoria?accion=otra");
    expect(otra.status).toBe(422);
    expect(otra.body.error.campos.accion).toBeDefined();
    // Los mismos errores de formato que el backend: mensajes y fechas que no existen.
    const invalidos = async (consulta: string) =>
      (await api("GET", `/api/v1/auditoria?${consulta}`)).body.error?.campos;
    expect(await invalidos("usuario_id=0")).toEqual({
      usuario_id: "Debe ser mayor o igual que 1.",
    });
    expect(await invalidos("usuario_id=abc")).toEqual({ usuario_id: "Debe ser un número entero." });
    expect(await invalidos("desde=2026-13-01&hasta=2026-02-30")).toEqual({
      desde: "Debe ser una fecha válida (aaaa-mm-dd).",
      hasta: "Debe ser una fecha válida (aaaa-mm-dd).",
    });
    expect(await invalidos("pagina=0")).toEqual({ pagina: "Debe ser mayor o igual que 1." });
    expect(await invalidos("por_pagina=101")).toEqual({
      por_pagina: "Debe ser menor o igual que 100.",
    });
    expect((await api("GET", "/api/v1/auditoria?por_pagina=100&desde=2026-02-28")).status).toBe(
      200,
    );

    expect(
      (await api("GET", "/api/v1/auditoria/usuarios")).body.map(
        (u: { nombre_usuario: string }) => u.nombre_usuario,
      ),
    ).toEqual(["cruiz", "mlopez", "root"]);

    await entrar("root");
    expect((await api("GET", "/api/v1/auditoria")).status).toBe(200);
  });
});
