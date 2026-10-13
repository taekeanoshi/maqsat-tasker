import { useRef, useState, type FormEvent } from "react";
import { Link } from "react-router-dom";
import { ApiError } from "../api/client";
import { IconTrash } from "../components/Icons";
import { AnimatePresence, m } from "../components/motion";
import { ErrorState, Loading, PageHeader } from "../components/States";
import { WaterGlass } from "../components/WaterGlass";
import { shrinkPhoto, useHealth, useHealthMutations } from "../hooks/useHealth";
import { confirmAction, haptic } from "../telegram/webapp";
import type { DayValue, Health as HealthData } from "../types/features";

const GOALS = [1500, 2000, 2500];
const litres = (ml: number) => `${ml / 1000}`.replace(".", ",") + " л";
const wd = (iso: string) => new Date(iso + "T12:00:00").toLocaleDateString("ru-RU", { weekday: "short" });

export default function Health() {
  const { data, error, refetch } = useHealth();
  if (!data) return error ? <ErrorState error={error} onRetry={() => refetch()} /> : <Loading />;
  return (
    <div>
      <PageHeader icon="🫀" title="Здоровье" subtitle={<>Вода и еда за сегодня. Видите только вы. <Link to="/personal" className="underline">← Личное</Link></>} />
      <div className="grid gap-3 lg:grid-cols-2">
        <WaterCard h={data} />
        <FoodCard h={data} />
      </div>
    </div>
  );
}

/* ------------------------------------------------------------------ water */

function WaterCard({ h }: { h: HealthData }) {
  const mut = useHealthMutations();
  const cells = Math.max(h.glasses_goal, h.glasses_done);
  const done = h.glasses_done >= h.glasses_goal;
  const tap = (i: number) => {
    // the next empty glass fills, the last filled one empties; the others are ignored on purpose
    if (i === h.glasses_done) { haptic.tap(); mut.water.mutate(1); }
    else if (i === h.glasses_done - 1) { haptic.tap(); mut.water.mutate(-1); }
  };
  return (
    <section className="card p-4">
      <div className="flex items-center justify-between">
        <h2 className="text-[14px] font-semibold">💧 Вода</h2>
        <span className="tnum text-[12.5px] text-hint">{h.water_ml} из {h.water_goal_ml} мл</span>
      </div>
      <div className="mt-4 grid grid-cols-5 justify-items-center gap-x-1 gap-y-3 sm:grid-cols-5">
        {Array.from({ length: cells }, (_, i) => (
          <button key={i} onClick={() => tap(i)} aria-label={`Стакан ${i + 1}`} className="rounded-md p-0.5 transition-transform active:scale-90">
            <WaterGlass filled={i < h.glasses_done} />
          </button>
        ))}
      </div>
      <p className="mt-4 text-center text-[15px]">
        <b className="tnum">{h.glasses_done}</b> из <b className="tnum">{h.glasses_goal}</b> стаканов
        {done && <span className="ml-1">🎉</span>}
      </p>
      <div className="mt-3 flex gap-2">
        <m.button whileTap={{ scale: 0.96 }} className="btn-primary flex-1" onClick={() => { haptic.tap(); mut.water.mutate(1); }}>
          + Стакан ({h.glass_ml} мл)
        </m.button>
        <button className="btn-quiet" disabled={h.glasses_done === 0} onClick={() => mut.water.mutate(-1)} aria-label="Убрать последний стакан">−1</button>
      </div>
      <p className="section-title mt-4">Норма в день</p>
      <div className="flex gap-2">
        {GOALS.map((g) => (
          <button key={g} onClick={() => mut.settings.mutate({ water_goal_ml: g })}
            className={h.water_goal_ml === g ? "btn-primary flex-1" : "btn-quiet flex-1"}>
            {litres(g)} · {g / h.glass_ml}
          </button>
        ))}
      </div>
      <Week values={h.water_week} goal={h.water_goal_ml} unit="мл" />
    </section>
  );
}

function Week({ values, goal, unit }: { values: DayValue[]; goal?: number | null; unit: string }) {
  const top = Math.max(goal ?? 0, ...values.map((v) => v.value), 1);
  return (
    <div className="mt-4">
      <p className="section-title">7 дней</p>
      <div className="flex items-end gap-1.5" style={{ height: 64 }}>
        {values.map((v, i) => {
          const hit = goal ? v.value >= goal : false;
          return (
            <div key={v.date} className="flex flex-1 flex-col items-center justify-end gap-1" title={`${v.value} ${unit}`}>
              <m.div className={`w-full rounded-sm ${hit ? "bg-ok" : "bg-accent"} ${v.value ? "" : "opacity-20"}`}
                initial={{ height: 0 }} animate={{ height: Math.max(3, (v.value / top) * 48) }} transition={{ delay: i * 0.03 }} />
              <span className="text-[10.5px] text-hint">{wd(v.date)}</span>
            </div>
          );
        })}
      </div>
    </div>
  );
}

/* ------------------------------------------------------------------ food */

function FoodCard({ h }: { h: HealthData }) {
  const mut = useHealthMutations();
  const file = useRef<HTMLInputElement>(null);
  const [title, setTitle] = useState("");
  const [kcal, setKcal] = useState("");
  const [goal, setGoal] = useState<string | null>(null);
  const err = mut.photo.error || mut.addMeal.error || mut.removeMeal.error || mut.editMeal.error;
  const pct = h.kcal_goal ? Math.min(100, Math.round((h.kcal_today / h.kcal_goal) * 100)) : null;

  const onFile = async (f?: File) => {
    if (!f) return;
    try {
      const img = await shrinkPhoto(f);
      mut.photo.mutate({ ...img, hint: title.trim() });
      setTitle("");
    } catch {
      mut.photo.reset();
    }
    if (file.current) file.current.value = "";
  };
  const add = (e: FormEvent) => {
    e.preventDefault();
    const k = parseInt(kcal, 10);
    if (!title.trim() || !k) return;
    mut.addMeal.mutate({ title: title.trim(), kcal: k }, { onSuccess: () => { setTitle(""); setKcal(""); haptic.success(); } });
  };
  const saveGoal = () => {
    const v = parseInt(goal ?? "", 10);
    mut.settings.mutate({ kcal_goal: Number.isFinite(v) ? v : 0 });
    setGoal(null);
  };

  return (
    <section className="card p-4">
      <div className="flex items-center justify-between">
        <h2 className="text-[14px] font-semibold">🍽 Еда</h2>
        {goal === null ? (
          <button className="text-[12.5px] text-hint underline" onClick={() => setGoal(String(h.kcal_goal ?? ""))}>
            {h.kcal_goal ? `цель ${h.kcal_goal} ккал` : "задать цель"}
          </button>
        ) : (
          <span className="flex items-center gap-1">
            <input className="input w-20 py-1 text-[13px]" inputMode="numeric" autoFocus value={goal} placeholder="ккал"
              onChange={(e) => setGoal(e.target.value.replace(/\D/g, ""))} onKeyDown={(e) => e.key === "Enter" && saveGoal()} />
            <button className="btn-quiet px-2 py-1 text-[13px]" onClick={saveGoal}>ОК</button>
          </span>
        )}
      </div>
      <p className="mt-3 text-[26px] font-bold tnum">{h.kcal_today} <span className="text-[14px] font-medium text-hint">ккал</span></p>
      {pct !== null && (
        <div className="mt-1 h-1.5 overflow-hidden rounded-full bg-hover">
          <m.div className={`h-full ${h.kcal_today > (h.kcal_goal ?? 0) ? "bg-warn" : "bg-ok"}`} initial={false} animate={{ width: `${pct}%` }} />
        </div>
      )}
      {(h.protein_today || h.fat_today || h.carbs_today) > 0 && (
        <p className="mt-2 text-[13px] text-hint">Б {h.protein_today} · Ж {h.fat_today} · У {h.carbs_today} г</p>
      )}

      <div className="mt-4 flex gap-2">
        <input ref={file} type="file" accept="image/*" hidden onChange={(e) => onFile(e.target.files?.[0])} />
        <m.button whileTap={{ scale: 0.96 }} className="btn-primary flex-1" disabled={!h.ai_enabled || mut.photo.isPending}
          onClick={() => file.current?.click()}>
          {mut.photo.isPending ? "🔍 Смотрю на фото…" : "📸 Фото блюда"}
        </m.button>
      </div>
      {!h.ai_enabled && <p className="mt-1.5 text-[12.5px] text-hint">Распознавание по фото скоро появится. Пока можно добавить вручную.</p>}
      {h.ai_enabled && <p className="mt-1.5 text-[12.5px] text-hint">Оценка примерная. Название в поле ниже поможет ИИ точнее.</p>}

      <form onSubmit={add} className="mt-3 flex gap-2">
        <input className="input flex-1" placeholder="Что съели" value={title} maxLength={120} onChange={(e) => setTitle(e.target.value)} />
        <input className="input w-20" placeholder="ккал" inputMode="numeric" value={kcal} onChange={(e) => setKcal(e.target.value.replace(/\D/g, "").slice(0, 4))} />
        <button className="btn-quiet" disabled={!title.trim() || !kcal}>+</button>
      </form>
      {err instanceof ApiError && <p className="mt-2 text-[13px] text-danger" role="alert">{err.message}</p>}

      <ul className="mt-3 space-y-0.5">
        <AnimatePresence initial={false}>
          {h.meals.map((meal) => (
            <m.li key={meal.id} layout initial={{ opacity: 0, y: 6 }} animate={{ opacity: 1, y: 0 }} exit={{ opacity: 0, height: 0 }} className="row">
              <span className="min-w-0 flex-1 truncate">{meal.source === "PHOTO" ? "📸 " : ""}{meal.title}</span>
              <input className="tnum w-14 rounded bg-transparent text-right outline-none focus:bg-hover" inputMode="numeric" defaultValue={meal.kcal}
                aria-label="Калории" onBlur={(e) => { const v = parseInt(e.target.value, 10); if (v && v !== meal.kcal) mut.editMeal.mutate({ id: meal.id, kcal: v }); }} />
              <span className="text-[12.5px] text-hint">ккал</span>
              <button className="btn-ghost px-1.5 py-1" aria-label="Убрать"
                onClick={async () => { if (await confirmAction(`Убрать «${meal.title}»?`)) mut.removeMeal.mutate(meal.id); }}><IconTrash size={15} /></button>
            </m.li>
          ))}
        </AnimatePresence>
      </ul>
      {h.meals.length === 0 && <p className="mt-3 text-center text-[13px] text-hint">Сегодня ещё ничего не записано.</p>}
      <Week values={h.kcal_week} goal={h.kcal_goal} unit="ккал" />
    </section>
  );
}
