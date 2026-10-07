import { PageHeader } from "../components/States";
import { useNavigate } from "react-router-dom";
import { ApiError } from "../api/client";
import { Loading } from "../components/States";
import { TaskForm } from "../components/TaskForm";
import { useCreateTask, useMembers } from "../hooks/useApi";
import { useWorkspace } from "../hooks/useWorkspace";
import { haptic } from "../telegram/webapp";

export default function CreateTask() {
  const { group } = useWorkspace();
  const navigate = useNavigate();
  const { data: members, isLoading } = useMembers(group?.id);
  const create = useCreateTask(group?.id);
  if (isLoading || !group || !members) return <Loading />;

  return (
    <div>
      <PageHeader icon="✏️" title="Новая задача" subtitle={group.title ?? undefined} />
      <TaskForm
        members={members} tz={group.timezone} busy={create.isPending}
        error={create.error instanceof ApiError ? create.error.message : create.error ? "Не удалось создать задачу." : undefined}
        onSubmit={(v) =>
          create.mutate(
            {
              title: v.title.trim(), description: v.description.trim() || undefined, assignee_id: v.assignee_id,
              deadline: `${v.date}T${v.time}:00`, // local time of the group; the backend converts it to UTC
              priority: v.priority,
            },
            {
              onSuccess: (task) => { haptic.success(); navigate(`/tasks/${task.id}`, { replace: true }); },
              onError: () => haptic.error(),
            },
          )
        }
      />
    </div>
  );
}
