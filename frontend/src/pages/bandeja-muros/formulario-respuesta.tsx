import { zodResolver } from "@hookform/resolvers/zod";
import { useState } from "react";
import { useForm } from "react-hook-form";
import { z } from "zod";
import { ApiError } from "@/api/client";
import { useResponderMensaje } from "@/auth/muro-admin";
import { nombreVisible } from "@/auth/roles";
import { useSesion } from "@/auth/sesion";
import { Button } from "@/components/ui/button";
import { CampoArea } from "@/components/ui/campos";
import { Form } from "@/components/ui/form";
import { Glass } from "@/components/ui/glass";
import { Notice } from "@/components/ui/notice";
import { MAX_TEXTO, MENSAJE_LARGO, MENSAJE_OBLIGATORIO } from "@/pages/muro/estado";

const MENSAJE_RED = "No pudimos comunicarnos con el servidor. Intenta de nuevo.";

const esquema = z.object({
  // Sin `.trim()`: el contrato guarda el texto tal cual. Solo se usa `trim()` para saber si está
  // vacío o es de puros espacios.
  texto: z
    .string()
    .refine((valor) => valor.trim().length > 0, MENSAJE_OBLIGATORIO)
    .max(MAX_TEXTO, MENSAJE_LARGO),
});

type Entrada = z.input<typeof esquema>;
type Datos = z.output<typeof esquema>;

/** Formulario de HU-43: responde un mensaje del muro y deja la respuesta firmada. */
export function FormularioRespuesta({
  mensajeId,
  onCerrar,
}: {
  mensajeId: number;
  onCerrar: () => void;
}) {
  const sesion = useSesion();
  const responder = useResponderMensaje();
  const [errorGeneral, setErrorGeneral] = useState<string | null>(null);
  const form = useForm<Entrada, unknown, Datos>({
    resolver: zodResolver(esquema),
    mode: "onTouched",
    defaultValues: { texto: "" },
  });
  const nombre = sesion.data ? nombreVisible(sesion.data) : "el administrador";

  const enviar = form.handleSubmit(async (datos) => {
    setErrorGeneral(null);
    form.clearErrors();
    try {
      await responder.mutateAsync({ mensajeId, texto: datos.texto });
      form.reset();
    } catch (error) {
      if (!(error instanceof ApiError)) {
        setErrorGeneral(MENSAJE_RED);
        return;
      }
      // IU-07: el error del servidor se muestra junto al campo que lo causó.
      if (error.campos.texto) form.setError("texto", { message: error.campos.texto });
      else setErrorGeneral(error.message);
    }
  });

  return (
    <Glass as="div" variant="inset" aria-label={`Responder el mensaje ${mensajeId}`}>
      <Form {...form}>
        <form onSubmit={enviar} noValidate className="flex flex-col gap-3">
          <CampoArea<Entrada>
            name="texto"
            label={`Tu respuesta, firmada como ${nombre}`}
            rows={4}
            placeholder="Escribe la respuesta que verá el cliente en su muro."
          />

          {errorGeneral && <Notice tone="danger">{errorGeneral}</Notice>}

          <div className="flex flex-wrap items-center gap-2">
            <Button type="submit" variant="primary" disabled={responder.isPending}>
              {responder.isPending ? "Enviando…" : "Responder"}
            </Button>
            <Button variant="ghost" size="sm" onClick={onCerrar}>
              Cerrar
            </Button>
          </div>
          <p className="caption sta-muted">
            El cliente recibe un aviso por correo. La respuesta queda en la auditoría.
          </p>
        </form>
      </Form>
    </Glass>
  );
}
