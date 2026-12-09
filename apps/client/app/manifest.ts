import type { MetadataRoute } from "next";

export default function manifest(): MetadataRoute.Manifest {
  return {
    id: "/",
    name: "میز خدمت هوشمند",
    short_name: "میزخدمت",
    description: "سامانه هوشمند درخواست و پیگیری خدمات اداری",
    start_url: "/",
    scope: "/",
    display: "standalone",
    background_color: "#efede7",
    theme_color: "#15554f",
    lang: "fa",
    dir: "rtl",
    icons: [
      {
        src: "/pwa/icon-192.png",
        sizes: "192x192",
        type: "image/png",
        purpose: "any",
      },
      {
        src: "/pwa/icon-512.png",
        sizes: "512x512",
        type: "image/png",
        purpose: "any",
      },
      {
        src: "/pwa/icon-512.png",
        sizes: "512x512",
        type: "image/png",
        purpose: "maskable",
      },
    ],
  };
}
