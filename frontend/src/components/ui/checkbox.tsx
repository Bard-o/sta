import type { ComponentProps } from "react";
import { cn } from "@/lib/utils";

/** Casilla nativa (accesible por teclado y lector de pantalla) dibujada por `sta-check`: 20 px de
 *  dibujo y 44 px de área táctil en celular (RNF-27). */
export function Checkbox({ className, ...props }: Omit<ComponentProps<"input">, "type">) {
  return <input type="checkbox" className={cn("sta-check", className)} {...props} />;
}
