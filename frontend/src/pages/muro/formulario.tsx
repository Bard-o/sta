import { zodResolver } from "@hookform/resolvers/zod";
import { useEffect, useRef, useState } from "react";
import { useForm } from "react-hook-form";
import { z } from "zod";
import { ApiError } from "@/api/client";
import { usePublicarMensaje } from "@/auth/muro";
import { Button } from "@/components/ui/button";
import { CampoArea } from "@/components/ui/campos";
import { Form, FormField, FormItem, FormMessage } from "@/components/ui/form";
import { Glass } from "@/components/ui/glass";
import { Notice } from "@/components/ui/notice";
import { Segmented } from "@/components/ui/segmented";
import { MAX_TEXTO, MENSAJE_LARGO, MENSAJE_OBLIGATORIO, TIPOS, type TipoMensaje } from "./estado";

const MENSAJE_RED = "No pudimos comunicarnos con el servidor. Intenta de nuevo.";

const esquema = z.object({
  tipo: z.enum(["peticion", "queja", "reclamo", "felicitacion"]),
  // Sin `.trim()`: el contrato guarda el texto tal cual. Solo se usa `trim()` para saber si está
  // vacío o es de puros espacios.
  texto: z
    .string()
    .refine((valor) => valor.trim().length > 0, MENSAJE_OBLIGATORIO)
    .max(MAX_TEXTO, MENSAJE_LARGO),
});

type Entrada = z.input<typeof esquema>;
type Datos = z.output<typeof esquema>;

const CAMPOS_API = ["tipo", "texto"] as const;
type CampoApi = (typeof CAMPOS_API)[number];
const esCampoApi = (campo: string): campo is CampoApi =>
  (CAMPOS_API as readonly string[]).includes(campo);

/** Formulario de HU-41: publica un mensaje con su tipo y avisa que ya no se puede cambiar.
 *  Con `enfocar` (HU-49) lleva la vista al campo del mensaje y lo deja listo para escribir. */
export function FormularioMensaje({
  onPublicado,
  enfocar = false,
}: {
  onPublicado?: () => void;
  enfocar?: boolean;
}) {
  const publicar = usePublicarMensaje();
  const [errorGeneral, setErrorGeneral] = useState<string | null>(null);
  const formulario = useRef<HTMLFormElement>(null);

  useEffect(() => {
    if (!enfocar) return;
    // `enfocar` llega cuando ya cargaron los mensajes del muro: antes, estos empujaban el campo
    // hacia abajo y quedaba casi fuera de la pantalla (#277). El foco no desplaza la vista.
    const campo = formulario.current?.querySelector("textarea");
    campo?.focus({ preventScroll: true });
    campo?.scrollIntoView?.({ block: "center" });
  }, [enfocar]);

  const form = useForm<Entrada, unknown, Datos>({
    resolver: zodResolver(esquema),
    mode: "onTouched",
    defaultValues: { tipo: "peticion", texto: "" },
  });

  const enviar = form.handleSubmit(async (datos) => {
    setErrorGeneral(null);
    form.clearErrors();
    try {
      await publicar.mutateAsync(datos);
      form.reset();
      onPublicado?.();
    } catch (error) {
      if (!(error instanceof ApiError)) {
        setErrorGeneral(MENSAJE_RED);
        return;
      }
      let mostrado = false;
      // IU-07: el error del servidor se muestra junto al campo que lo causó.
      for (const [campo, mensaje] of Object.entries(error.campos)) {
        if (esCampoApi(campo)) {
          form.setError(campo, { message: mensaje });
          mostrado = true;
        }
      }
      if (!mostrado) setErrorGeneral(error.message);
    }
  });

  return (
    <Glass as="section" title="Escribir un mensaje">
      <Form {...form}>
        <form ref={formulario} onSubmit={enviar} noValidate className="flex flex-col gap-3">
          <FormField
            control={form.control}
            name="tipo"
            render={({ field }) => (
              <FormItem>
                <span className="sta-field__label">Tipo</span>
                <Segmented<TipoMensaje>
                  label="Tipo de mensaje"
                  options={TIPOS}
                  value={field.value}
                  onChange={field.onChange}
                />
                <FormMessage />
              </FormItem>
            )}
          />

          <CampoArea<Entrada>
            name="texto"
            label="Mensaje"
            placeholder="Cuéntanos qué pasó e incluye el código de vuelo o de reserva si aplica."
          />

          {errorGeneral && <Notice tone="danger">{errorGeneral}</Notice>}

          <div className="mt-1">
            <Button type="submit" variant="primary" block disabled={publicar.isPending}>
              {publicar.isPending ? "Publicando…" : "Publicar en mi muro"}
            </Button>
          </div>
          <p className="caption sta-muted">
            Una vez publicado, el mensaje no se puede editar ni borrar.
          </p>
        </form>
      </Form>
    </Glass>
  );
}
