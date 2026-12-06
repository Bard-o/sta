import type { ComponentProps } from "react";
import { cn } from "@/lib/utils";

/** Botón de opción nativo (accesible por teclado y lector de pantalla) dibujado por `sta-radio`,
 *  como `Checkbox`: 20 px de dibujo y 44 px de área táctil en celular. Las opciones de un grupo
 *  comparten `name`. */
export function Radio({ className, ...props }: Omit<ComponentProps<"input">, "type">) {
  return <input type="radio" className={cn("sta-radio", className)} {...props} />;
}
