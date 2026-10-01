import { useWorkspace } from "../hooks/useWorkspace";

export function WorkspaceSelector() {
  const { groups, group, setGroupId } = useWorkspace();
  if (!group) return null;
  if (groups.length < 2) return <span className="text-[15px] font-semibold">{group.title ?? "Группа"}</span>;
  return (
    <label className="relative inline-flex items-center">
      <span className="sr-only">Рабочее пространство</span>
      <select
        value={group.id}
        onChange={(e) => setGroupId(e.target.value)}
        className="appearance-none bg-transparent pr-6 text-[15px] font-semibold outline-none"
      >
        {groups.map((g) => <option key={g.id} value={g.id}>{g.title ?? "Группа"}</option>)}
      </select>
      <span className="pointer-events-none absolute right-0 text-hint" aria-hidden>▾</span>
    </label>
  );
}
