import { useWorkspace } from "../hooks/useWorkspace";

function Mark({ title }: { title: string }) {
  return (
    <span className="flex h-[22px] w-[22px] shrink-0 items-center justify-center rounded text-[12px] font-semibold"
      style={{ background: "var(--tag-orange)", color: "var(--tag-orange-fg)" }} aria-hidden>
      {title.trim().charAt(0).toUpperCase() || "G"}
    </span>
  );
}

export function WorkspaceSelector() {
  const { groups, group, setGroupId } = useWorkspace();
  if (!group) return null;
  const title = group.title ?? "Группа";
  if (groups.length < 2) {
    return <span className="row -ml-1 text-[14px] font-medium"><Mark title={title} /><span className="truncate">{title}</span></span>;
  }
  return (
    <label className="row relative -ml-1 cursor-pointer text-[14px] font-medium">
      <span className="sr-only">Рабочее пространство</span>
      <Mark title={title} />
      <span className="truncate">{title}</span>
      <span className="text-hint" aria-hidden>⌄</span>
      <select value={group.id} onChange={(e) => setGroupId(e.target.value)} className="absolute inset-0 cursor-pointer opacity-0">
        {groups.map((g) => <option key={g.id} value={g.id}>{g.title ?? "Группа"}</option>)}
      </select>
    </label>
  );
}
