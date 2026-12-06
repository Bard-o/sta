import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { Checkbox } from "./checkbox";
import { Radio } from "./radio";

describe("Checkbox y Radio · RNF-27", () => {
  it("RNF-27 · HU-38: Checkbox es una casilla nativa con sta-check (área táctil de 44 px en celular)", async () => {
    const user = userEvent.setup();
    const { unmount } = render(
      <label>
        <Checkbox /> Acepto
      </label>,
    );
    const casilla = screen.getByRole("checkbox", { name: "Acepto" });
    expect(casilla).toHaveClass("sta-check");
    expect(casilla).toHaveAttribute("type", "checkbox");
    await user.click(casilla);
    expect(casilla).toBeChecked();

    unmount();
    render(
      <label>
        <Checkbox disabled /> Acepto
      </label>,
    );
    const deshabilitada = screen.getByRole("checkbox", { name: "Acepto" });
    expect(deshabilitada).toBeDisabled();
    await user.click(deshabilitada);
    expect(deshabilitada).not.toBeChecked();
  });

  it("RNF-27: Radio usa sta-radio y se elige con Tab y Espacio", async () => {
    const user = userEvent.setup();
    render(
      <>
        <label>
          <Radio name="clase" /> Económica
        </label>
        <label>
          <Radio name="clase" /> Primera
        </label>
      </>,
    );
    const economica = screen.getByRole("radio", { name: "Económica" });
    const primera = screen.getByRole("radio", { name: "Primera" });
    expect(economica).toHaveClass("sta-radio");
    expect(primera).toHaveClass("sta-radio");
    await user.tab();
    expect(economica).toHaveFocus();
    await user.keyboard(" ");
    expect(economica).toBeChecked();
    await user.keyboard("{ArrowDown}");
    expect(primera).toBeChecked();
    expect(economica).not.toBeChecked();
  });
});
