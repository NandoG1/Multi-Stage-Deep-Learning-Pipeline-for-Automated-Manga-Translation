"use client";

import Link from "next/link";
import { Magnetic } from "@/components/motion/magnetic";
import { useCopy } from "@/components/language-provider";
import { cn } from "@/lib/utils";

const CODE = "404";

export default function NotFound() {
  const text = useCopy().notFound;
  return (
    <main className="flex min-h-[calc(100vh-5rem)] w-full flex-col items-center justify-center gap-8 px-4 text-center">
      <h1
        aria-label={CODE}
        className="lettering flex select-none items-center justify-center leading-none text-foreground [font-size:clamp(5rem,18vw,11rem)]"
      >
        {CODE.split("").map((digit, index) => (
          <Magnetic key={index} strength={0.6} className={cn(index > 0 && "-ml-1")}>
            <span aria-hidden className="inline-block px-1 tabular-nums">
              {digit}
            </span>
          </Magnetic>
        ))}
      </h1>

      <div className="flex flex-col items-center gap-2">
        <p className="text-xl font-bold text-foreground">{text.title}</p>
        <p className="max-w-sm text-sm text-muted-foreground">{text.description}</p>
      </div>

      <Link
        href="/"
        className="inline-flex h-11 select-none items-center justify-center bg-primary px-6 text-sm font-semibold text-primary-foreground outline-none transition-colors hover:bg-foreground hover:text-background focus-visible:ring-2 focus-visible:ring-ring focus-visible:ring-offset-2 focus-visible:ring-offset-background"
      >
        {text.home}
      </Link>
    </main>
  );
}
