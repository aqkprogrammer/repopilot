import { Suspense } from "react";

import { TaskView } from "@/components/TaskView";
import { Skeleton } from "@/components/ui";

export default function TaskPage() {
  return (
    <Suspense fallback={<Skeleton className="h-48 w-full" />}>
      <TaskView />
    </Suspense>
  );
}
