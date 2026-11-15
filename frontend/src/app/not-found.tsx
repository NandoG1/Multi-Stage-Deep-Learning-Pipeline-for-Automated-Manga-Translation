"use client";

import { NotFoundMagnetic } from "@/components/motion/not-found/magnetic";
import { useCopy } from "@/components/language-provider";

export default function NotFound() {
  const text = useCopy().notFound;
  return (
    <main className="flex min-h-[calc(100vh-5rem)] w-full items-center justify-center">
      <NotFoundMagnetic
        code="404"
        title={text.title}
        description={text.description}
        homeHref="/"
        homeLabel={text.home}
      />
    </main>
  );
}
