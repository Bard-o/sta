import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { Switch } from "./switch";

describe("Switch · RNF-27", () => {
  it("RNF-27: el interruptor usa sta-switch (área táctil de 44 px en celular) y cambia con el teclado", async () => {
    const user = userEvent.setup();
    const alCambiar = vi.fn();
    render(<Switch checked={false} onCheckedChange={alCambiar} aria-label="Recibir ofertas" />);
    const interruptor = screen.getByRole("switch", { name: "Recibir ofertas" });
    expect(interruptor).toHaveClass("sta-switch");
    expect(interruptor).toHaveAttribute("aria-checked", "false");
    await user.tab();
    await user.keyboard(" ");
    expect(alCambiar).toHaveBeenCalledWith(true);
  });
});
