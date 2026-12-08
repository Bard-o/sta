import { useSearchParams } from "react-router";
import { useMuro } from "@/auth/muro";
import { Glass } from "@/components/ui/glass";
import { Notice } from "@/components/ui/notice";
import { Pager } from "@/components/ui/pager";
import { FormularioMensaje } from "./muro/formulario";
import { MensajeMuro } from "./muro/mensaje";

/** S27 Muro del cliente (HU-41): sus mensajes, las respuestas de los administradores y el
 *  formulario para publicar uno nuevo. */
export function MuroPage() {
  const [params, setParams] = useSearchParams();
  const pagina = Math.max(1, Math.trunc(Number(params.get("pagina"))) || 1);
  // HU-49: el enlace del chatbot (`/muro?escribir=1`) abre el muro listo para escribir.
  const escribir = params.get("escribir") === "1";
  const muro = useMuro(pagina);
  const items = muro.data?.items ?? [];

  function cambiarPagina(nueva: number) {
    setParams(
      (previos) => {
        const siguiente = new URLSearchParams(previos);
        if (nueva > 1) siguiente.set("pagina", String(nueva));
        else siguiente.delete("pagina");
        return siguiente;
      },
      { replace: true },
    );
  }

  return (
    <div className="mx-auto flex w-full max-w-6xl flex-col gap-6">
      <div>
        <h1 className="sta-h1">Tu muro</h1>
        <p className="sta-sub">
          Solo tú y los administradores de la aerolínea lo ven. No es un chat en vivo: te
          respondemos aquí y te avisamos por correo.
        </p>
      </div>

      <div className="grid gap-6 lg:grid-cols-3 lg:items-start">
        <section className="flex min-w-0 flex-col gap-4 lg:col-span-2" aria-label="Tus mensajes">
          {muro.isPending && (
            <p role="status" className="body sta-muted">
              Cargando tu muro…
            </p>
          )}
          {muro.isError && <Notice tone="danger">{muro.error.message}</Notice>}

          {muro.data && items.length === 0 && (
            <Glass as="div" variant="inset">
              <p className="body-strong">Todavía no tienes mensajes.</p>
              <p className="body sta-muted mt-1">
                Escribe el primero para contarnos una petición, una queja, un reclamo o una
                felicitación.
              </p>
            </Glass>
          )}

          {items.map((mensaje) => (
            <MensajeMuro key={mensaje.id} mensaje={mensaje} />
          ))}

          {muro.data && (
            <Pager
              pagina={muro.data.pagina}
              total={muro.data.total}
              porPagina={muro.data.por_pagina}
              onChange={cambiarPagina}
            />
          )}
        </section>

        {/* El desplazamiento espera a que cargue el muro: los mensajes empujan el campo hacia abajo. */}
        <FormularioMensaje
          onPublicado={() => cambiarPagina(1)}
          enfocar={escribir && !muro.isPending}
        />
      </div>
    </div>
  );
}
