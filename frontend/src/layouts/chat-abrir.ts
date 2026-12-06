import { createContext, useContext } from "react";

// Cómo abrir la ventana del chatbot (S30 y S31) desde cualquier pantalla: S29 lo usa en «Abrir
// información». El layout (`AppLayout`) da la función real; sin él (visitante fuera del layout, o
// un test) no hace nada.
export const AbrirChatContext = createContext<() => void>(() => {});

/** La función que abre la ventana del chatbot. */
export function useAbrirChat(): () => void {
  return useContext(AbrirChatContext);
}
