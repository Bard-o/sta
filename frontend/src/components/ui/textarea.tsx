import type { ComponentProps } from "react";
import { cn } from "@/lib/utils";

/** Control de texto multilínea con el estilo de `sta-input`; `rows` define la altura inicial. */
export function Textarea({ className, rows = 6, ...props }: ComponentProps<"textarea">) {
  return (
    <textarea
      rows={rows}
      className={cn("sta-input block h-auto resize-y py-2", className)}
      {...props}
    />
  );
}
