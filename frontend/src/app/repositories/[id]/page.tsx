import { Suspense } from "react";

import { RepositoryView } from "@/components/RepositoryView";
import { Skeleton } from "@/components/ui";

export default function RepositoryPage() {
  return (
    <Suspense fallback={<Skeleton className="h-40 w-full" />}>
      <RepositoryView />
    </Suspense>
  );
}
