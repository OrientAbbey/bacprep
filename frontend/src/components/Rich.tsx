import React from "react";

const TAGS = /<(b|i|c)>(.*?)<\/\1>/g;

/** Rend une phrase traduite contenant une mise en forme minimale : `<b>gras</b>`, `<i>italique</i>`,
 *  `<c>code</c>`. Le texte est toujours rendu comme TEXTE (jamais de HTML injecté) : seules ces trois
 *  balises sont reconnues, ce qui permet de traduire un paragraphe entier sans découper ses phrases. */
export function Rich({ text }: { text: string }) {
  const parts: React.ReactNode[] = [];
  let last = 0;
  let key = 0;
  for (const m of text.matchAll(TAGS)) {
    if (m.index > last) parts.push(text.slice(last, m.index));
    const inner = m[2];
    parts.push(
      m[1] === "b" ? (
        <strong key={key++}>{inner}</strong>
      ) : m[1] === "i" ? (
        <em key={key++}>{inner}</em>
      ) : (
        <code key={key++} className="font-mono-tag text-[0.9em]">
          {inner}
        </code>
      )
    );
    last = m.index + m[0].length;
  }
  if (last < text.length) parts.push(text.slice(last));
  return <>{parts}</>;
}
