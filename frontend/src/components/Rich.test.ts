import { createElement } from "react";
import { renderToStaticMarkup } from "react-dom/server";
import { describe, expect, it } from "vitest";
import { Rich } from "./Rich";

const rendu = (text: string) => renderToStaticMarkup(createElement(Rich, { text }));

describe("Rich", () => {
  it("rend gras, italique et code", () => {
    expect(rendu("a <b>gras</b> et <i>it</i> puis <c>x</c>.")).toBe(
      'a <strong>gras</strong> et <em>it</em> puis <code class="font-mono-tag text-[0.9em]">x</code>.'
    );
  });
  it("n'interprète jamais d'autre HTML", () => {
    expect(rendu("<script>alert(1)</script> <b>ok</b>")).toBe("&lt;script&gt;alert(1)&lt;/script&gt; <strong>ok</strong>");
  });
  it("texte sans balise inchangé", () => {
    expect(rendu("simple")).toBe("simple");
  });
});
