import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { api } from "../api/client";
import type { Health } from "../types/features";

const KEY = ["health"];
const STORE = "health.cache";

function cached(): Health | undefined {
  try { return JSON.parse(localStorage.getItem(STORE) ?? "null") ?? undefined; } catch { return undefined; }
}

export const useHealth = () =>
  useQuery({
    queryKey: KEY,
    queryFn: async () => {
      const data = await api<Health>("/health");
      try { localStorage.setItem(STORE, JSON.stringify(data)); } catch { /* private mode */ }
      return data;
    },
    initialData: cached,
    initialDataUpdatedAt: 0,
  });

export function useHealthMutations() {
  const qc = useQueryClient();
  const set = (h: Health) => {
    qc.setQueryData(KEY, h);
    try { localStorage.setItem(STORE, JSON.stringify(h)); } catch { /* private mode */ }
  };
  const post = <T,>(path: string, method: string, body?: T) => api<Health>(path, { method, body: body ? JSON.stringify(body) : undefined });
  return {
    water: useMutation({
      mutationFn: (delta: 1 | -1) => post("/health/water", "POST", { delta }),
      // optimistic: the glass fills instantly, the server answer then replaces the number
      onMutate: (delta: 1 | -1) => {
        const old = qc.getQueryData<Health>(KEY);
        if (old) set({ ...old, glasses_done: Math.max(0, old.glasses_done + delta), water_ml: Math.max(0, old.water_ml + delta * old.glass_ml) });
      },
      onSuccess: set,
      onError: () => qc.invalidateQueries({ queryKey: KEY }),
    }),
    settings: useMutation({
      mutationFn: (b: { water_goal_ml?: number; kcal_goal?: number }) => post("/health/settings", "PATCH", b),
      onSuccess: set,
    }),
    addMeal: useMutation({
      mutationFn: (b: { title: string; kcal: number }) => post("/health/meals", "POST", b),
      onSuccess: set,
    }),
    photo: useMutation({
      mutationFn: (b: { image_b64: string; mime: string; hint: string }) => post("/health/meals/photo", "POST", b),
      onSuccess: set,
    }),
    editMeal: useMutation({
      mutationFn: ({ id, ...b }: { id: string; kcal?: number; title?: string }) => post(`/health/meals/${id}`, "PATCH", b),
      onSuccess: set,
    }),
    removeMeal: useMutation({
      mutationFn: (id: string) => post(`/health/meals/${id}`, "DELETE"),
      onSuccess: set,
    }),
  };
}

/** Shrinks a photo to ~1024px JPEG in the browser: a phone shot is several MB, the server limit is smaller. */
export async function shrinkPhoto(file: File, max = 1024): Promise<{ image_b64: string; mime: string }> {
  const bmp = await createImageBitmap(file);
  const k = Math.min(1, max / Math.max(bmp.width, bmp.height));
  const canvas = document.createElement("canvas");
  canvas.width = Math.round(bmp.width * k);
  canvas.height = Math.round(bmp.height * k);
  canvas.getContext("2d")!.drawImage(bmp, 0, 0, canvas.width, canvas.height);
  const blob: Blob = await new Promise((res, rej) => canvas.toBlob((b) => (b ? res(b) : rej(new Error("toBlob"))), "image/jpeg", 0.82));
  const buf = new Uint8Array(await blob.arrayBuffer());
  let bin = "";
  for (let i = 0; i < buf.length; i += 0x8000) bin += String.fromCharCode(...buf.subarray(i, i + 0x8000));
  return { image_b64: btoa(bin), mime: "image/jpeg" };
}
