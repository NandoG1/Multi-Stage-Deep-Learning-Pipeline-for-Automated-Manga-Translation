import type { Metadata } from "next";
import { Archivo, Dela_Gothic_One } from "next/font/google";
import "./globals.css";
import { ThemeProvider } from "@/components/theme-provider";
import { LanguageProvider } from "@/components/language-provider";
import { FaviconLogo } from "@/components/dynamic-logo";
import { AppHeader } from "@/components/app-header";

// Interface text. The width axis is loaded so small labels can run slightly
// condensed without swapping typefaces.
const archivo = Archivo({
  variable: "--font-archivo",
  subsets: ["latin"],
  axes: ["wdth"],
  display: "swap",
});

// Lettering: a Japanese display gothic that also draws Latin, so 日本語 and
// "Bahasa Indonesia" share one voice.
const delaGothic = Dela_Gothic_One({
  variable: "--font-dela",
  weight: "400",
  subsets: ["latin"],
  display: "swap",
});

export const metadata: Metadata = {
  title: "KAI",
  description:
    "KAI translates Japanese manga into Indonesian. Menerjemahkan manga berbahasa Jepang ke bahasa Indonesia.",
};

export default function RootLayout({ children }: LayoutProps<"/">) {
  return (
    <html
      lang="en"
      className={`${archivo.variable} ${delaGothic.variable} h-full antialiased`}
      suppressHydrationWarning
    >
      <body className="flex min-h-full flex-col">
        <ThemeProvider
          attribute="class"
          defaultTheme="system"
          enableSystem
          disableTransitionOnChange
        >
          <LanguageProvider>
            <FaviconLogo />
            <AppHeader />
            {children}
          </LanguageProvider>
        </ThemeProvider>
      </body>
    </html>
  );
}
