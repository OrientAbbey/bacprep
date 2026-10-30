import { describe, expect, it } from "vitest";
import { liensPartage, lienSite, messageComplet } from "./invitation";

const URL_SITE = "https://bacprep.example/";
const TEXTE = "Je révise avec BacPrep & mes amis : épreuves/corrigés ?";

describe("invitation", () => {
  it("l'adresse partagée est la racine du site, sans double barre", () => {
    expect(lienSite("https://bacprep.example")).toBe("https://bacprep.example/");
    expect(lienSite("https://bacprep.example///")).toBe("https://bacprep.example/");
  });
  it("le message complet = texte + adresse", () => {
    expect(messageComplet("Salut", URL_SITE)).toBe("Salut https://bacprep.example/");
  });
  it("cinq canaux, dans l'ordre WhatsApp, Facebook, Telegram, SMS, e-mail", () => {
    expect(liensPartage(URL_SITE, TEXTE, "Sujet").map((l) => l.canal)).toEqual(["whatsapp", "facebook", "telegram", "sms", "email"]);
  });
  it("WhatsApp : message + adresse encodés dans `text`, décodables sans perte", () => {
    const l = liensPartage(URL_SITE, TEXTE, "S").find((x) => x.canal === "whatsapp")!;
    expect(l.href.startsWith("https://wa.me/?text=")).toBe(true);
    expect(decodeURIComponent(l.href.split("text=")[1])).toBe(messageComplet(TEXTE, URL_SITE));
    expect([...new URL(l.href).searchParams.keys()]).toEqual(["text"]); // le « & » du texte n'a pas fabriqué de faux paramètre
  });
  it("Facebook : l'adresse seule dans `u`", () => {
    const l = liensPartage(URL_SITE, TEXTE, "S").find((x) => x.canal === "facebook")!;
    const p = new URL(l.href).searchParams;
    expect(p.get("u")).toBe(URL_SITE);
    expect(p.get("quote")).toBe(TEXTE);
  });
  it("Telegram, SMS, e-mail : champs corrects ; seuls les sites externes s'ouvrent dans un nouvel onglet", () => {
    const ls = liensPartage(URL_SITE, TEXTE, "Découvre BacPrep");
    const tg = new URL(ls.find((x) => x.canal === "telegram")!.href).searchParams;
    expect([tg.get("url"), tg.get("text")]).toEqual([URL_SITE, TEXTE]);
    const mail = ls.find((x) => x.canal === "email")!;
    expect(mail.href.startsWith("mailto:?subject=D%C3%A9couvre%20BacPrep&body=")).toBe(true);
    expect(ls.find((x) => x.canal === "sms")!.href.startsWith("sms:?&body=")).toBe(true);
    expect(ls.filter((l) => l.externe).map((l) => l.canal)).toEqual(["whatsapp", "facebook", "telegram"]);
  });
});
