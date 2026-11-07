import { NotFoundMagnetic } from "@/components/motion/not-found/magnetic";

export default function NotFound() {
  return (
    <main className="flex min-h-[calc(100vh-5rem)] w-full items-center justify-center">
      <NotFoundMagnetic 
      code="404"
      title="Page Not Found"
      description="The page you are looking for does not exist."
      homeHref="/"
      homeLabel="Go Back Home"
      />
    </main>
  );
}