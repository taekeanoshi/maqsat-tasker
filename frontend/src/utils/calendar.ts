/** Google Calendar "new event" template: opens the Calendar app/site with the fields filled in. */
const ts = (d: Date) => d.toISOString().replace(/[-:]/g, "").replace(/\.\d{3}/, "");

export function gcalLink(title: string, start: Date, end?: Date, details = ""): string {
  const e = end ?? new Date(start.getTime() + 30 * 60_000);
  const q = new URLSearchParams({ action: "TEMPLATE", text: title.slice(0, 200), dates: `${ts(start)}/${ts(e)}` });
  if (details) q.set("details", details.slice(0, 1000));
  return `https://calendar.google.com/calendar/render?${q.toString()}`;
}

export function taskGcalLink(title: string, deadline: string, link?: string): string {
  const end = new Date(deadline);
  return gcalLink(`⏰ ${title}`, new Date(end.getTime() - 30 * 60_000), end,
    `Задача из Maqsat Tasker${link ? `\n${link}` : ""}`);
}
