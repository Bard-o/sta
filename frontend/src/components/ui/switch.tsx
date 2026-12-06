import type { ComponentProps } from "react";
import { cn } from "@/lib/utils";

export interface SwitchProps extends Omit<ComponentProps<"button">, "onChange" | "role"> {
  checked: boolean;
  onCheckedChange: (activado: boolean) => void;
}

/** Interruptor (role="switch"): activado se pinta con el acento y la perilla se desplaza, así que
 *  el estado no depende solo del color. Se rotula con `aria-labelledby` o `aria-label`. Lo dibuja
 *  `sta-switch`: pista de 48 × 28 px y área táctil de 44 px en celular (RNF-27). */
export function Switch({ checked, onCheckedChange, className, disabled, ...props }: SwitchProps) {
  return (
    <button
      type="button"
      role="switch"
      aria-checked={checked}
      disabled={disabled}
      onClick={() => onCheckedChange(!checked)}
      className={cn("sta-switch", className)}
      {...props}
    >
      <span aria-hidden="true" className="sta-switch__thumb" />
    </button>
  );
}
