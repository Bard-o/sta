import { Glass } from "@/components/ui/glass";

/** S27 Muro del cliente: sus mensajes y las respuestas (HU-41, #193). */
export function MuroPage() {
  return (
    <div className="flex flex-col gap-6">
      <h1 className="sta-h1">Tu muro</h1>
      <Glass title="En construcción">
        <p className="body sta-muted">Esta pantalla llega en la iteración 3.</p>
      </Glass>
    </div>
  );
}
