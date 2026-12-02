import type { ComponentProps } from "react";
import { cn } from "@/lib/utils";

/** Botón de opción nativo (accesible por teclado y lector de pantalla) teñido con el color de
 *  acento, como `Checkbox`. Las opciones de un grupo comparten `name`. */
export function Radio({ className, ...props }: Omit<ComponentProps<"input">, "type">) {
  return (
    <input
      type="radio"
      className={cn(
        "size-5 shrink-0 cursor-pointer accent-accent focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-focus disabled:cursor-not-allowed",
        className,
      )}
      {...props}
    />
  );
}
