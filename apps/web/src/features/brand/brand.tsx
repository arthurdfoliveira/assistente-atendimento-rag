import { useQuery } from "@tanstack/react-query";
import { useEffect } from "react";

import { client, unwrap } from "../../api/client";

/** Nome, cor, logo e frases do negócio. Se falhar, as telas funcionam com a cor neutra. */
export function useBrand() {
  return useQuery({
    queryKey: ["brand"],
    queryFn: () => unwrap(client.GET("/api/brand")),
    staleTime: Infinity,
  });
}

/** Aplica a marca à página inteira: cor de destaque, título e ícone da aba. */
export function BrandTheme() {
  const { data } = useBrand();

  useEffect(() => {
    if (!data) return;
    document.documentElement.style.setProperty("--brand", data.color);
    document.title = data.name;
    const icon = document.querySelector<HTMLLinkElement>("link[rel=icon]");
    if (icon && data.logo) icon.href = asImage(data.logo);
  }, [data]);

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
