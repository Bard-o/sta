/// <reference types="node" />
// RNF-27 · IU-01: en celular todo objetivo táctil del sistema de diseño mide al menos 44 × 44 px.
import { existsSync, readFileSync } from "node:fs";
import path from "node:path";
import { describe, expect, it } from "vitest";

// En el repo `design/` está junto a `frontend/`; en el contenedor se monta dentro de `/app`
// (docker-compose.yml), es decir, dentro de la carpeta del frontend.
const DISENO = [
  path.resolve(process.cwd(), "../design"),
  path.resolve(process.cwd(), "design"),
].find((carpeta) => existsSync(path.join(carpeta, "components.css")))!;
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

  it("RNF-27: la regla táctil cubre botones, menú, placa, usuario, enlaces, casillas, radios, segmentado, campos y paginación", () => {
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
});
