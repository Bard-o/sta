/// <reference types="node" />
// RNF-27 · IU-01: en celular todo objetivo táctil del sistema de diseño mide al menos 44 × 44 px.
import { readFileSync } from "node:fs";
import path from "node:path";
import { describe, expect, it } from "vitest";

// docker-compose.yml monta ./design en /app/design y el cwd es /app/frontend, igual que en el repo:
// `design/` queda en ../../../../design desde esta carpeta.
const DISENO = import.meta.dirname
  ? path.resolve(import.meta.dirname, "../../../../design")
  : path.resolve(process.cwd(), "../design");
const leer = (archivo: string) => readFileSync(path.join(DISENO, archivo), "utf8");

const css = leer("components.css");
const MARCADOR = "Objetivos táctiles en celular (RNF-27)";
const bloque = css.slice(css.indexOf(MARCADOR));
const selectorTactil = bloque.slice(
  bloque.indexOf("@media"),
  bloque.indexOf("min-height: var(--touch-min)"),
);

describe("Objetivos táctiles · RNF-27, IU-01", () => {
  it("RNF-27: tokens.json define touch-min de 44px y tokens.css lo publica", () => {
    const tokens = JSON.parse(leer("tokens.json")) as {
      spacing: { tokens: { name: string; value: string }[] };
    };
    expect(tokens.spacing.tokens.find((t) => t.name === "touch-min")?.value).toBe("44px");
    expect(leer("tokens.css")).toContain("--touch-min: 44px;");
  });

  it("RNF-27: la regla táctil cubre botones, menú, placa, usuario, enlaces, casillas, radios, interruptor, fichas, segmentado, campos y paginación", () => {
    expect(css.indexOf(MARCADOR)).toBeGreaterThan(-1);
    expect(bloque).toContain("@media (max-width: 720px), (pointer: coarse)");
    expect(bloque).toContain("min-height: var(--touch-min)");
    expect(bloque).toContain("min-width: var(--touch-min)");
    for (const selector of [
      ".sta-btn",
      ".sta-nav__item",
      ".sta-brand",
      ".sta-user",
      ".sta-link",
      ".sta-seg__opt",
      ".sta-input",
      ".sta-pager__n",
      ".sta-check",
      ".sta-radio",
      ".sta-switch",
      ".sta-ficha",
      ".sta-search__btn",
    ]) {
      expect(selectorTactil).toContain(selector);
    }
  });

  it("RNF-27 · HU-39: en celular las sillas miden touch-min y la cabina se desplaza dentro de .sta-cabin__scroll", () => {
    expect(bloque).toContain("--cabin-seat: var(--touch-min)");
    const zona = /\.sta-cabin__scroll \{([^}]*)\}/.exec(css)?.[1] ?? "";
    expect(zona).toContain("overflow: auto");
    expect(zona).toContain("max-width: 100%");
    expect(css).toMatch(/\.sta-cabin__cols--3-4-3 \{[^}]*var\(--cabin-seat\)/);
    expect(css).toMatch(/\.sta-seat \{[^}]*var\(--cabin-seat, 32px\)/);
  });

  it("RNF-27: la regla táctil no agranda la leyenda del mapa", () => {
    expect(selectorTactil).not.toContain(".sta-seat");
  });

  it("RNF-27: .sta-search solo sube su alto; su min-width de 260 px no baja a 44", () => {
    expect(selectorTactil).not.toMatch(/\.sta-search[,\s]/);
    expect(bloque).toMatch(/\.sta-search \{ min-height: var\(--touch-min\); \}/);
  });

  it("RNF-27: los controles que comparten fila no se encogen y la paginación envuelve", () => {
    expect(bloque).toMatch(/\.sta-btn, [^{]*\.sta-pager__n[^{]*\{ flex-shrink: 0; \}/);
    expect(css).toMatch(/\.sta-pager \{[^}]*flex-wrap: wrap/);
  });

  it("RNF-27: casilla, radio e interruptor crecen solo en el área táctil (margen negativo)", () => {
    expect(bloque).toContain(
      ".sta-check, .sta-radio { margin: calc((var(--touch-min) - 20px) / -2); }",
    );
    expect(bloque).toContain(".sta-switch { margin-block: calc((28px - var(--touch-min)) / 2); }");
  });

  it("RNF-27: .sta-link en celular no centra su texto", () => {
    expect(bloque).toMatch(/\.sta-link \{ display: inline-flex; align-items: center; \}/);
    expect(bloque).not.toMatch(/\.sta-link \{[^}]*justify-content/);
  });

  it("IU-01: en alto contraste casilla y radio vuelven al control nativo y la casilla indeterminada tiene su raya", () => {
    expect(css).toMatch(/@media \(forced-colors: active\) \{[^}]*appearance: auto/);
    expect(css).toMatch(/\.sta-check:indeterminate::after \{[^}]*height: 0/);
  });
});
