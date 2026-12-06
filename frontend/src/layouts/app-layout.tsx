import { useCallback, useState } from "react";
import { Link, Outlet, useLocation, useNavigate } from "react-router";
import { toast } from "sonner";
import { inicioDe, NAV_ROL, NAV_VISITANTE, nombreVisible, NOMBRE_ROL } from "@/auth/roles";
import { useCarrito } from "@/auth/carrito";
import { usePerfil } from "@/auth/perfil";
import { useLogout, useSesion } from "@/auth/sesion";
import { RUTA_VERIFICACION } from "@/auth/verificacion";
import { Backdrop } from "@/components/ui/backdrop";
import { Button } from "@/components/ui/button";
import { Notice } from "@/components/ui/notice";
import { Shell } from "@/components/ui/shell";
import { TopNav } from "@/components/ui/top-nav";
import { ChatbotVentana } from "./chatbot-ventana";
import { AbrirChatContext } from "./chat-abrir";

/** Backdrop + ventana + barra del rol. Todas las pantallas viven dentro de este layout. */
export function AppLayout() {
  const { data: usuario, isPending } = useSesion();
  const logout = useLogout();
  const navigate = useNavigate();
  const location = useLocation();
  // El root no tiene perfil con imagen; los demás la muestran en la barra.
  const { data: perfil } = usePerfil(Boolean(usuario) && usuario?.rol !== "root");
  // El contador del carrito en el menú (HU-23). Solo el cliente tiene carrito.
  const { data: carrito } = useCarrito(usuario?.rol === "cliente");

  // Administrador y root no usan el chatbot (Apéndice B): ni el botón ni la ventana.
  const hayChat = !isPending && (!usuario || usuario.rol === "cliente");
  const [chatAbierto, setChatAbierto] = useState(false);
  const abrirChat = useCallback(() => setChatAbierto(true), []);
  const cerrarChat = useCallback(() => setChatAbierto(false), []);
  // Si ya no hay chat (entra un administrador), la ventana no queda abierta para el próximo cliente.
  if (!hayChat && chatAbierto) setChatAbierto(false);

  const cerrarSesion = () =>
    logout.mutate(undefined, {
      onSuccess: () => {
        // HU-04: tras cerrar sesión se muestra la página pública de inicio.
        navigate("/", { replace: true });
        toast("Cerraste tu sesión.");
      },
      onError: (e) => toast.error(e.message),
    });

  // Mientras se resuelve la sesión la barra queda neutra: así quien ya entró no ve un instante el
  // menú de visitante antes del de su rol.
  const nav = isPending ? (
    <TopNav />
  ) : usuario ? (
    <TopNav
      homeHref={inicioDe(usuario)}
      items={NAV_ROL[usuario.rol].map((item) =>
        item.href === "/carrito" ? { ...item, count: carrito?.cantidad } : item,
      )}
      user={{
        name: nombreVisible(usuario),
        role: NOMBRE_ROL[usuario.rol],
        imageUrl: perfil?.imagen_url,
        // El root entra a /perfil solo para cambiar su contraseña (HU-06).
        href: "/perfil",
      }}
      right={
        <Button variant="ghost" size="sm" onClick={cerrarSesion} disabled={logout.isPending}>
          Cerrar sesión
        </Button>
      }
    />
  ) : (
    <TopNav
      items={NAV_VISITANTE}
      right={
        <>
          <Button variant="ghost" size="sm" href="/login">
            Iniciar sesión
          </Button>
          <Button variant="secondary" size="sm" href="/registro">
            Crear cuenta
          </Button>
        </>
      }
    />
  );

  // HU-02: un cliente con el correo sin verificar no puede reservar, comprar ni suscribirse.
  const avisarVerificacion =
    usuario?.rol === "cliente" &&
    !usuario.email_verificado &&
    location.pathname !== RUTA_VERIFICACION;

  return (
    <Backdrop className="flex min-h-full flex-col">
      <AbrirChatContext.Provider value={abrirChat}>
        <Shell nav={nav} chat={hayChat} chatAbierto={chatAbierto} onChat={abrirChat}>
          {avisarVerificacion && (
            <Notice tone="info">
              Verifica tu correo para reservar, comprar y suscribirte a noticias.{" "}
              <Link className="sta-link" to={RUTA_VERIFICACION}>
                Verificar correo
              </Link>
            </Notice>
          )}
          <Outlet />
        </Shell>
        {hayChat && <ChatbotVentana abierto={chatAbierto} onCerrar={cerrarChat} />}
      </AbrirChatContext.Provider>
    </Backdrop>
  );
}
