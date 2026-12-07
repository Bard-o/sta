import { useId } from "react";
import { Link } from "react-router";
import { useMutation, useQueryClient } from "@tanstack/react-query";
import { toast } from "sonner";
import { ApiError, api, unwrap, type Schemas } from "@/api/client";
import { PERFIL_KEY } from "@/auth/perfil";
import { useSuscripcion } from "@/auth/suscripcion";
import { Glass } from "@/components/ui/glass";
import { Notice } from "@/components/ui/notice";
import { Switch } from "@/components/ui/switch";

/** Activa o desactiva solo el correo semanal de recomendaciones (HU-45). El de noticias se
 *  cambia con `useSuscripcion`; el contrato deja que cada uno viaje solo. */
function useSuscripcionRecomendaciones() {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: (recomendaciones: boolean) =>
      unwrap(api.PUT("/api/v1/usuarios/me/suscripcion", { body: { recomendaciones } })),
    onSuccess: ({ recomendaciones }) =>
      queryClient.setQueryData<Schemas["PerfilSalida"]>(PERFIL_KEY, (perfil) =>
        perfil ? { ...perfil, suscrito_recomendaciones: recomendaciones } : perfil,
      ),
  });
}

type FilaCorreoProps = {
  titulo: string;
  ayuda: string;
  checked: boolean;
  disabled: boolean;
  onCheckedChange: (activado: boolean) => void;
};

/** Un correo del panel: título, ayuda y su interruptor. */
function FilaCorreo({ titulo, ayuda, checked, disabled, onCheckedChange }: FilaCorreoProps) {
  const idTitulo = useId();
  const idAyuda = useId();
  return (
    <div className="flex items-start justify-between gap-4">
      <div>
        <p id={idTitulo} className="font-semibold">
          {titulo}
        </p>
        <p id={idAyuda} className="caption sta-muted">
          {ayuda}
        </p>
      </div>
      <Switch
        aria-labelledby={idTitulo}
        aria-describedby={idAyuda}
        checked={checked}
        onCheckedChange={onCheckedChange}
        disabled={disabled}
      />
    </div>
  );
}

/** S05 · Correos que recibes (HU-08, HU-45). Solo el cliente. Suscribirse a noticias exige el
 *  correo verificado; darse de baja siempre se permite. El correo semanal de recomendaciones no
 *  lo exige: el envío ya filtra a quien no verificó. */
export function Suscripcion({ perfil }: { perfil: Schemas["PerfilSalida"] }) {
  const noticias = useSuscripcion();
  const recomendaciones = useSuscripcionRecomendaciones();

  const sinVerificar = !perfil.email_verificado;
  const error = noticias.error;
  const correoNoVerificado = error instanceof ApiError && error.codigo === "correo_no_verificado";
  const avisarVerificacion = sinVerificar || correoNoVerificado;

  const cambiarNoticias = (activar: boolean) =>
    noticias.mutate(activar, {
      onSuccess: ({ noticias }) =>
        toast.success(
          noticias
            ? "Te suscribiste a las noticias de vuelos y promociones."
            : "Te diste de baja de las noticias. Ya no te enviaremos esos correos.",
        ),
    });

  const cambiarRecomendaciones = (activar: boolean) =>
    recomendaciones.mutate(activar, {
      onSuccess: ({ recomendaciones }) =>
        toast.success(
          recomendaciones
            ? "Recibirás el correo semanal de recomendaciones."
            : "Ya no recibirás el correo semanal de recomendaciones.",
        ),
    });

  return (
    <Glass as="div" title="Correos que recibes">
      {avisarVerificacion && (
        <Notice tone="info">
          Verifica tu correo para suscribirte a noticias.{" "}
          <Link className="sta-link" to="/verificar-correo">
            Verificar correo
          </Link>
        </Notice>
      )}
      {error && !correoNoVerificado && <Notice tone="danger">{error.message}</Notice>}
      {recomendaciones.error && <Notice tone="danger">{recomendaciones.error.message}</Notice>}
      <div className="flex flex-col gap-4">
        <FilaCorreo
          titulo="Noticias de vuelos y promociones"
          ayuda="Te avisamos cada vuelo nuevo y cada promoción."
          checked={perfil.suscrito_noticias}
          onCheckedChange={cambiarNoticias}
          // Se puede apagar siempre; encender exige el correo verificado.
          disabled={noticias.isPending || (sinVerificar && !perfil.suscrito_noticias)}
        />
        <FilaCorreo
          titulo="Recomendaciones semanales"
          ayuda="Vuelos afines a lo que sueles buscar y comprar."
          checked={perfil.suscrito_recomendaciones}
          onCheckedChange={cambiarRecomendaciones}
          disabled={recomendaciones.isPending}
        />
      </div>
    </Glass>
  );
}
