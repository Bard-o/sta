import { render, screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { useState } from "react";
import { SeatMap } from "./seat-map";

const sillas = () => screen.getAllByRole("button", { name: /^Silla / });
const letras = (fila: HTMLElement) =>
  within(fila)
    .getAllByRole("button")
    .map((b) => b.getAttribute("aria-label")!.match(/^Silla \d+([A-Z])/)![1])
    .join("");
const fila = (n: number) =>
  screen.getByRole("button", { name: new RegExp(`^Silla ${n}A,`) }).parentElement!;

describe("SeatMap · RF-54, IU-04", () => {
  it("RF-54: un vuelo nacional muestra 150 sillas en 30 filas AB|CDE", () => {
    render(<SeatMap />);
    expect(sillas()).toHaveLength(150);
    expect(letras(fila(1))).toBe("ABCDE");
    expect(letras(fila(30))).toBe("ABCDE");
    expect(screen.getByText(/Primera clase · filas 1 a 5/)).toBeVisible();
    expect(screen.getByText(/Económica · filas 6 a 30/)).toBeVisible();
  });

  it("RF-54: un vuelo internacional muestra 250 sillas: primera AB|C|DE y económica ABC|DEFG|HJK sin la I", () => {
    render(<SeatMap tipo="internacional" />);
    expect(sillas()).toHaveLength(250);
    expect(letras(fila(1))).toBe("ABCDE");
    expect(letras(fila(10))).toBe("ABCDE");
    expect(letras(fila(11))).toBe("ABCDEFGHJK");
    expect(screen.queryByRole("button", { name: /^Silla 11I,/ })).toBeNull();
    expect(screen.getByText(/Primera clase · filas 1 a 10/)).toBeVisible();
    expect(screen.getByText(/Económica · filas 11 a 30/)).toBeVisible();
  });

  it("IU-04: deja un hueco por cada pasillo en la fila y en las letras", () => {
    const { container, rerender } = render(<SeatMap />);
    expect(fila(1).className).toContain("sta-cabin__cols--2-3");
    expect(fila(1).children).toHaveLength(1 + 2 + 1 + 3); // número, AB, pasillo, CDE
    rerender(<SeatMap tipo="internacional" />);
    expect(fila(1).className).toContain("sta-cabin__cols--2-1-2");
    expect(fila(1).children).toHaveLength(1 + 2 + 1 + 1 + 1 + 2);
    expect(fila(11).className).toContain("sta-cabin__cols--3-4-3");
    expect(fila(11).children).toHaveLength(1 + 3 + 1 + 4 + 1 + 3);
    // Con dos disposiciones distintas, cada clase lleva sus letras.
    expect(container.querySelectorAll(".sta-cabin__letters")).toHaveLength(2);
  });

  it("IU-04: distingue libre, ocupada, la actual y la elegida por algo más que el color", () => {
    render(<SeatMap current="12C" selected="9A" taken={["3A"]} />);
    const libre = screen.getByRole("button", { name: "Silla 4A, libre" });
    const ocupada = screen.getByRole("button", { name: "Silla 3A, ocupada" });
    const actual = screen.getByRole("button", { name: "Silla 12C, tu silla actual" });
    const elegida = screen.getByRole("button", { name: "Silla 9A, seleccionada" });

    expect(libre).toHaveTextContent("");
    expect(ocupada).toHaveClass("sta-seat--taken"); // rayado
    expect(actual).toHaveClass("sta-seat--current");
    expect(actual).toHaveTextContent("12C");
    expect(elegida).toHaveClass("sta-seat--selected");
    expect(elegida).toHaveTextContent("9A");
    expect(elegida).toHaveAttribute("aria-pressed", "true");
  });

  it("RF-54: las ocupadas no se pueden seleccionar", async () => {
    const onSelect = vi.fn();
    render(<SeatMap taken={["3A"]} onSelect={onSelect} />);
    const ocupada = screen.getByRole("button", { name: "Silla 3A, ocupada" });
    expect(ocupada).toBeDisabled();
    await userEvent.click(ocupada);
    expect(onSelect).not.toHaveBeenCalled();
  });

  it("RF-54: la otra clase se atenúa y no se puede seleccionar", async () => {
    const onSelect = vi.fn();
    render(<SeatMap ticketClass="economica" onSelect={onSelect} />);
    const deOtraClase = screen.getByRole("button", { name: "Silla 2B, de otra clase" });
    expect(deOtraClase).toBeDisabled();
    expect(fila(2)).toHaveClass("sta-cabin__dim");
    await userEvent.click(deOtraClase);
    expect(onSelect).not.toHaveBeenCalled();

    expect(screen.getByRole("button", { name: "Silla 6A, libre" })).toBeEnabled();
    expect(fila(6)).not.toHaveClass("sta-cabin__dim");
    await userEvent.click(screen.getByRole("button", { name: "Silla 6A, libre" }));
    expect(onSelect).toHaveBeenCalledWith("6A");
  });

  it("con tiquete de primera, la económica queda deshabilitada", () => {
    render(<SeatMap tipo="internacional" ticketClass="primera" />);
    expect(screen.getByRole("button", { name: "Silla 11A, de otra clase" })).toBeDisabled();
    expect(screen.getByRole("button", { name: "Silla 10E, libre" })).toBeEnabled();
  });

  it("onSelect recibe la silla elegida y la silla actual no se puede volver a elegir", async () => {
    const onSelect = vi.fn();
    render(<SeatMap current="12C" onSelect={onSelect} />);
    await userEvent.click(screen.getByRole("button", { name: "Silla 9A, libre" }));
    expect(onSelect).toHaveBeenCalledTimes(1);
    expect(onSelect).toHaveBeenCalledWith("9A");
    await userEvent.click(screen.getByRole("button", { name: "Silla 12C, tu silla actual" }));
    expect(onSelect).toHaveBeenCalledTimes(1);
  });

  it("controlado desde el padre: la elegida se marca al volver en `selected`", async () => {
    function Pantalla() {
      const [silla, setSilla] = useState<string | null>(null);
      return <SeatMap selected={silla} onSelect={setSilla} />;
    }
    render(<Pantalla />);
    await userEvent.click(screen.getByRole("button", { name: "Silla 9A, libre" }));
    expect(screen.getByRole("button", { name: "Silla 9A, seleccionada" })).toBeVisible();
    await userEvent.click(screen.getByRole("button", { name: "Silla 7C, libre" }));
    expect(screen.getByRole("button", { name: "Silla 7C, seleccionada" })).toBeVisible();
    expect(screen.getByRole("button", { name: "Silla 9A, libre" })).toBeVisible();
  });

  it("sin onSelect guarda la elección por su cuenta", async () => {
    render(<SeatMap />);
    await userEvent.click(screen.getByRole("button", { name: "Silla 9A, libre" }));
    expect(screen.getByRole("button", { name: "Silla 9A, seleccionada" })).toBeVisible();
  });

  it("se opera con el teclado", async () => {
    const onSelect = vi.fn();
    render(<SeatMap onSelect={onSelect} />);
    await userEvent.tab();
    expect(screen.getByRole("button", { name: "Silla 1A, libre" })).toHaveFocus();
    await userEvent.tab();
    await userEvent.keyboard("{Enter}");
    expect(onSelect).toHaveBeenCalledWith("1B");
    await userEvent.keyboard(" ");
    expect(onSelect).toHaveBeenCalledTimes(2);
  });

  it("fromRow y toRow dibujan solo esas filas; maxHeight pone la zona desplazable dentro del mapa", () => {
    render(<SeatMap fromRow={4} toRow={7} maxHeight={320} footer="filas 8 a 30" />);
    expect(sillas()).toHaveLength(20);
    expect(screen.queryByRole("button", { name: /^Silla 3A,/ })).toBeNull();
    expect(screen.getByText("filas 8 a 30")).toBeVisible();
    const zona = screen.getByRole("region", { name: "Filas de la cabina" });
    expect(zona).toHaveStyle({ maxHeight: "320px" });
    expect(zona).toHaveAttribute("tabindex", "0");
  });

  it("RNF-27 · HU-39: con maxHeight las 250 sillas internacionales van dentro de la zona desplazable del mapa, no de la página", () => {
    render(<SeatMap tipo="internacional" maxHeight={560} />);
    const zona = screen.getByRole("region", { name: "Filas de la cabina" });
    expect(zona).toHaveClass("sta-cabin__scroll");
    expect(zona).toHaveAttribute("tabindex", "0");
    expect(within(zona).getAllByRole("button", { name: /^Silla / })).toHaveLength(250);
    expect(fila(11).className).toContain("sta-cabin__cols--3-4-3");
  });

  it("SeatMap.Legend muestra las cuatro convenciones", () => {
    render(<SeatMap.Legend />);
    for (const texto of ["Libre", "Ocupada", "Tu silla actual", "La que eliges"]) {
      expect(screen.getByText(texto)).toBeVisible();
    }
  });
});
