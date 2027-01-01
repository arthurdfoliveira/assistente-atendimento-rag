import { useQuery } from "@tanstack/react-query";
import { useEffect } from "react";
import { useLocation } from "react-router";

import { client, unwrap } from "../../api/client";

/** Nome, cor, logo e frases do negócio. Se falhar, as telas funcionam com a cor neutra. */
export function useBrand() {
  return useQuery({
    queryKey: ["brand"],
    queryFn: () => unwrap(client.GET("/api/brand")),
    staleTime: Infinity,
  });
}

/** O mesmo título do index.html, que é o que o LinkedIn e o Google leem. */
export const SITE_TITLE = "Assistente de atendimento para empresas";

/**
 * Aplica a marca: cor de destaque, título e ícone da aba. A página inicial apresenta o projeto,
 * e não o negócio, então fica com o título dela.
 */
export function BrandTheme() {
  const { data } = useBrand();
  const landing = useLocation().pathname === "/";

  useEffect(() => {
    if (!data) return;
    document.documentElement.style.setProperty("--brand", data.color);
    document.title = landing ? SITE_TITLE : data.name;
    const icon = document.querySelector<HTMLLinkElement>("link[rel=icon]");
    if (icon && data.logo && !landing) icon.href = asImage(data.logo);
  }, [data, landing]);

  return null;
}

export function Logo({ className = "size-9" }: { className?: string }) {
  const { data } = useBrand();
  if (!data?.logo) return null;
  // Como imagem, e não como HTML: um script dentro do SVG não roda
  return <img src={asImage(data.logo)} alt="" className={`shrink-0 ${className}`} />;
}

function asImage(svg: string) {
  return `data:image/svg+xml,${encodeURIComponent(svg)}`;
}
