"""Endpoints del módulo usuarios. Contrato: docs/api/iteracion-1.md (HU-01 a HU-12)."""

from typing import Annotated

from fastapi import APIRouter, Depends, File, Response, UploadFile, status

from app.core.auth import (
    UsuarioActual,
    UsuarioOpcional,
    UsuarioSesion,
    borrar_cookie_sesion,
    poner_cookie_sesion,
    require_role,
)
from app.core.db import DbSession
from app.core.errors import (
    DatosInvalidos,
    NoEncontrado,
    SinPermiso,
    respuestas_error,
)
from app.core.security import Rol
from app.modules.usuarios import catalogos, service
from app.modules.usuarios.schemas import (
    AdministradorEntrada,
    AdministradorSalida,
    BloqueoDesactivacion,
    CambioContrasenaEntrada,
    CompletarInvitacionEntrada,
    DepartamentoSalida,
    DesactivacionSalida,
    InvitacionSalida,
    LoginEntrada,
    MensajeSalida,
    MunicipioSalida,
    PaisSalida,
    PerfilEntrada,
    PerfilSalida,
    ReenviarInvitacionEntrada,
    RegistroClienteEntrada,
    RestablecimientoConfirmacion,
    RestablecimientoSolicitud,
    SuscripcionEntrada,
    SuscripcionSalida,
    TokenEntrada,
    UsuarioSalida,
    ValidarInvitacionEntrada,
)

Cliente = Annotated[UsuarioActual, Depends(require_role(Rol.CLIENTE))]
ClienteOAdmin = Annotated[UsuarioActual, Depends(require_role(Rol.CLIENTE, Rol.ADMIN))]
Root = Annotated[UsuarioActual, Depends(require_role(Rol.ROOT))]


def solo_visitante(usuario: UsuarioOpcional) -> None:
    """HU-01, Apéndice B: el registro de clientes es solo para visitantes.

    Con una sesión abierta responde 403 sin_permiso. (Esto no va en el docstring del endpoint:
    ese texto sale en el OpenAPI y cambiaría los tipos generados del frontend.)
    """
    if usuario is not None:
        raise SinPermiso()


# ---------- Sesión: /auth ----------

auth = APIRouter(prefix="/auth", tags=["auth"])


@auth.post("/login", response_model=UsuarioSalida, responses=respuestas_error(429))
def login(datos: LoginEntrada, response: Response, db: DbSession) -> UsuarioSalida:
    """Inicia sesión con nombre de usuario (o correo) y contraseña (RF-06, HU-03)."""
    usuario = service.autenticar(db, datos.usuario, datos.contrasena)
    poner_cookie_sesion(response, usuario.id, usuario.rol, usuario.version_sesion)
    return UsuarioSalida.model_validate(usuario)


@auth.post("/logout", status_code=status.HTTP_204_NO_CONTENT)
def logout(response: Response, usuario: UsuarioOpcional, db: DbSession) -> None:
    """Cierra la sesión en el servidor y borra la cookie (HU-04)."""
    if usuario is not None:
        service.cerrar_sesiones(db, usuario.id)
    borrar_cookie_sesion(response)


@auth.get("/me", response_model=UsuarioSalida)
def me(usuario: UsuarioSesion, db: DbSession) -> UsuarioSalida:
    """Usuario de la sesión actual."""
    return UsuarioSalida.model_validate(service.obtener_usuario_para_sesion(db, usuario.id))


@auth.post("/restablecimiento", status_code=status.HTTP_202_ACCEPTED, response_model=MensajeSalida)
def solicitar_restablecimiento(datos: RestablecimientoSolicitud, db: DbSession) -> MensajeSalida:
    """Envía el enlace para restablecer la contraseña si el correo existe (HU-05, RF-07).

    Responde lo mismo exista o no el correo.
    """
    service.solicitar_restablecimiento(db, datos.email)
    return MensajeSalida(mensaje=service.MENSAJE_RESTABLECIMIENTO)


@auth.post(
    "/restablecimiento/confirmar",
    status_code=status.HTTP_204_NO_CONTENT,
)
def confirmar_restablecimiento(datos: RestablecimientoConfirmacion, db: DbSession) -> None:
    """Define la contraseña nueva con el token del enlace y cierra todas las sesiones (HU-05)."""
    service.confirmar_restablecimiento(
        db,
        datos.token,
        contrasena_nueva=datos.contrasena_nueva,
        confirmacion=datos.confirmacion,
    )


# ---------- Cuenta propia: /usuarios ----------

cuenta = APIRouter(prefix="/usuarios", tags=["usuarios"])


@cuenta.post(
    "/registro",
    status_code=status.HTTP_201_CREATED,
    response_model=UsuarioSalida,
    responses=respuestas_error(409),
    dependencies=[Depends(solo_visitante)],
)
def registrar_cliente(
    datos: RegistroClienteEntrada, response: Response, db: DbSession
) -> UsuarioSalida:
    """Registra un cliente, inicia su sesión y envía el enlace de verificación (HU-01)."""
    nuevo = service.registrar_cliente(db, datos)
    poner_cookie_sesion(response, nuevo.id, nuevo.rol, nuevo.version_sesion)
    return UsuarioSalida.model_validate(nuevo)


@cuenta.post(
    "/verificacion",
    status_code=status.HTTP_204_NO_CONTENT,
    responses=respuestas_error(409),
)
def verificar_correo(datos: TokenEntrada, db: DbSession) -> None:
    """Marca el correo como verificado con el token del enlace (HU-02).

    Si el enlace es de un cambio de perfil, el correo pendiente pasa a ser el de la cuenta
    (HU-07).
    """
    service.verificar_correo(db, datos.token)


@cuenta.post(
    "/me/verificacion/reenviar",
    status_code=status.HTTP_204_NO_CONTENT,
    responses=respuestas_error(409),
)
def reenviar_verificacion(usuario: ClienteOAdmin, db: DbSession) -> None:
    """Envía un enlace nuevo e invalida el anterior (HU-02)."""
    service.reenviar_verificacion(db, usuario.id)


@cuenta.put("/me/contrasena", status_code=status.HTTP_204_NO_CONTENT)
def cambiar_contrasena(
    datos: CambioContrasenaEntrada, usuario: UsuarioSesion, db: DbSession
) -> None:
    """Cambia la contraseña indicando la actual (HU-06). Único modo para el root."""
    service.cambiar_contrasena(
        db,
        usuario.id,
        contrasena_actual=datos.contrasena_actual,
        contrasena_nueva=datos.contrasena_nueva,
        confirmacion=datos.confirmacion,
    )


@cuenta.get("/me/perfil", response_model=PerfilSalida)
def obtener_perfil(usuario: ClienteOAdmin, db: DbSession) -> PerfilSalida:
    """Perfil del cliente o administrador de la sesión (HU-07)."""
    return service.obtener_perfil(db, usuario.id)


@cuenta.put("/me/perfil", response_model=PerfilSalida, responses=respuestas_error(409))
def actualizar_perfil(datos: PerfilEntrada, usuario: ClienteOAdmin, db: DbSession) -> PerfilSalida:
    """Actualiza el perfil. Un correo nuevo queda pendiente hasta verificarse (HU-07)."""
    return service.actualizar_perfil(db, usuario.id, datos)


@cuenta.put("/me/imagen", response_model=PerfilSalida)
def subir_imagen_perfil(
    imagen: Annotated[UploadFile, File(description="JPG o PNG, máximo 2 MB.")],
    usuario: ClienteOAdmin,
    db: DbSession,
) -> PerfilSalida:
    """Sube o reemplaza la imagen de perfil (HU-01, HU-07)."""
    return service.subir_imagen(db, usuario.id, imagen.file)


@cuenta.get(
    "/me/imagen",
    response_class=Response,
    responses={200: {"content": {"image/png": {}, "image/jpeg": {}}}, **respuestas_error(404)},
)
def obtener_imagen_perfil(usuario: ClienteOAdmin, db: DbSession) -> Response:
    """Imagen de perfil de la sesión (la URL que trae `imagen_url`)."""
    contenido, tipo = service.obtener_imagen(db, usuario.id)
    return Response(content=contenido, media_type=tipo)


@cuenta.delete("/me/imagen", status_code=status.HTTP_204_NO_CONTENT)
def eliminar_imagen_perfil(usuario: ClienteOAdmin, db: DbSession) -> None:
    """Quita la imagen de perfil."""
    service.borrar_imagen(db, usuario.id)


@cuenta.put("/me/suscripcion", response_model=SuscripcionSalida)
def cambiar_suscripcion(
    datos: SuscripcionEntrada, usuario: Cliente, db: DbSession
) -> SuscripcionSalida:
    """Cambia el correo de noticias (HU-08, RF-09), el semanal de recomendaciones (HU-45,
    RF-63) o los dos. Solo cambia lo que llega."""
    if datos.noticias is None and datos.recomendaciones is None:
        # Mismo error que cuando `noticias` era obligatorio (IU-07).
        raise DatosInvalidos(campos={"noticias": "Este campo es obligatorio."})
    suscripciones = service.cambiar_suscripcion(
        db,
        usuario.id,
        noticias=datos.noticias,
        recomendaciones=datos.recomendaciones,
    )
    return SuscripcionSalida(
        noticias=suscripciones.noticias,
        recomendaciones=suscripciones.recomendaciones,
    )


@cuenta.post("/suscripcion/baja", status_code=status.HTTP_204_NO_CONTENT)
def dar_baja_suscripcion(datos: TokenEntrada, db: DbSession) -> None:
    """Baja de noticias con el enlace del correo, sin iniciar sesión (HU-08, RF-56)."""
    service.dar_baja_con_token(db, datos.token)


@cuenta.get("/me/desactivacion", response_model=DesactivacionSalida)
def consultar_desactivacion(usuario: Cliente, db: DbSession) -> DesactivacionSalida:
    """Indica si la cuenta se puede desactivar y qué lo impide (HU-09)."""
    bloqueos = [
        BloqueoDesactivacion.model_validate(bloqueo, from_attributes=True)
        for bloqueo in service.bloqueos_de_desactivacion(db, usuario.id)
    ]
    return DesactivacionSalida(puede_desactivar=not bloqueos, bloqueos=bloqueos)


@cuenta.post(
    "/me/desactivacion",
    status_code=status.HTTP_204_NO_CONTENT,
    responses=respuestas_error(409),
)
def desactivar_cuenta(usuario: Cliente, response: Response, db: DbSession) -> None:
    """Desactiva la cuenta (borrado lógico) y cierra la sesión (HU-09, RF-10)."""
    service.desactivar_cuenta(db, usuario.id)
    borrar_cookie_sesion(response)


# ---------- Administradores: /administradores ----------

administradores = APIRouter(prefix="/administradores", tags=["administradores"])


@administradores.get("", response_model=list[AdministradorSalida])
def listar_administradores(usuario: Root, db: DbSession) -> list[AdministradorSalida]:
    """Administradores con su estado, del más reciente al más antiguo (HU-10, HU-11)."""
    return service.listar_administradores(db)


@administradores.post(
    "",
    status_code=status.HTTP_201_CREATED,
    response_model=AdministradorSalida,
    responses=respuestas_error(409),
)
def crear_administrador(
    datos: AdministradorEntrada, usuario: Root, db: DbSession
) -> AdministradorSalida:
    """Invita por correo a un administrador; nadie define su contraseña (HU-10, RF-02)."""
    return service.crear_administrador(db, datos, usuario_id=usuario.id)


@administradores.post(
    "/invitacion/validar",
    response_model=InvitacionSalida,
    responses=respuestas_error(400),
)
def validar_invitacion(datos: ValidarInvitacionEntrada, db: DbSession) -> InvitacionSalida:
    """Valida el enlace de la invitación sin consumirlo (HU-12)."""
    return service.validar_invitacion(db, datos.token)


@administradores.post(
    "/invitacion/completar",
    response_model=UsuarioSalida,
    responses=respuestas_error(400, 409, 422),
)
def completar_invitacion(
    datos: CompletarInvitacionEntrada, response: Response, db: DbSession
) -> UsuarioSalida:
    """Completa el registro del administrador y define su contraseña (HU-12)."""
    usuario = service.completar_invitacion(db, datos)
    poner_cookie_sesion(response, usuario.id, usuario.rol, usuario.version_sesion)
    return UsuarioSalida.model_validate(usuario)


@administradores.post(
    "/{admin_id}/invitacion",
    response_model=AdministradorSalida,
    responses=respuestas_error(404, 409, 422),
)
def reenviar_invitacion(
    admin_id: int,
    usuario: Root,
    db: DbSession,
    datos: ReenviarInvitacionEntrada | None = None,
) -> AdministradorSalida:
    """Invalida la invitación anterior y envía una nueva por 72 horas (HU-10)."""
    return service.reenviar_invitacion(db, admin_id, datos, usuario_id=usuario.id)


@administradores.post(
    "/{admin_id}/desactivar",
    response_model=AdministradorSalida,
    responses=respuestas_error(404, 409),
)
def desactivar_administrador(admin_id: int, usuario: Root, db: DbSession) -> AdministradorSalida:
    """Desactiva un administrador y cierra sus sesiones (HU-11)."""
    return service.desactivar_administrador(db, admin_id, usuario_id=usuario.id)


@administradores.post(
    "/{admin_id}/reactivar",
    response_model=AdministradorSalida,
    responses=respuestas_error(404, 409),
)
def reactivar_administrador(admin_id: int, usuario: Root, db: DbSession) -> AdministradorSalida:
    """Reactiva un administrador desactivado (HU-11)."""
    return service.reactivar_administrador(db, admin_id, usuario_id=usuario.id)


# ---------- Catálogo de lugares de nacimiento: /lugares ----------

# El catálogo es estático: solo cambia con un despliegue. Un día de caché basta para no pedirlo
# en cada formulario y permite corregir un nombre sin invalidar nada a mano.
CACHE_CATALOGO = "public, max-age=86400"

lugares = APIRouter(prefix="/lugares", tags=["lugares"])


@lugares.get("/paises", response_model=list[PaisSalida])
def listar_paises(response: Response) -> list[PaisSalida]:
    """Países ISO 3166-1 con nombres en español (HU-01, HU-07, HU-12)."""
    response.headers["Cache-Control"] = CACHE_CATALOGO
    return [PaisSalida(codigo=pais.codigo, nombre=pais.nombre) for pais in catalogos.PAISES]


@lugares.get("/departamentos", response_model=list[DepartamentoSalida])
def listar_departamentos(response: Response) -> list[DepartamentoSalida]:
    """Departamentos de la DIVIPOLA, incluida Bogotá D. C. (HU-01, HU-07, HU-12)."""
    response.headers["Cache-Control"] = CACHE_CATALOGO
    return [
        DepartamentoSalida(codigo=departamento.codigo, nombre=departamento.nombre)
        for departamento in catalogos.DEPARTAMENTOS
    ]


@lugares.get(
    "/departamentos/{codigo}/municipios",
    response_model=list[MunicipioSalida],
    responses=respuestas_error(404),
)
def listar_municipios(codigo: str, response: Response) -> list[MunicipioSalida]:
    """Municipios de un departamento, ordenados por nombre (HU-01, HU-07, HU-12)."""
    if catalogos.buscar_departamento(codigo) is None:
        raise NoEncontrado()
    response.headers["Cache-Control"] = CACHE_CATALOGO
    return [
        MunicipioSalida(codigo=municipio.codigo, nombre=municipio.nombre)
        for municipio in catalogos.municipios_de(codigo)
    ]


router = APIRouter()
router.include_router(auth)
router.include_router(cuenta)
router.include_router(administradores)
router.include_router(lugares)
