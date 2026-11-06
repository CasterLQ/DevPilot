import { CircleSlash2 } from "lucide-react";

export function CapabilityNotice({ title, detail }: { title: string; detail: string }) {
  return (
    <section className="capability-notice" aria-labelledby="capability-title">
      <span className="capability-icon"><CircleSlash2 size={19} strokeWidth={1.7} /></span>
      <div>
        <h2 id="capability-title" className="text-sm font-medium text-foreground">{title}</h2>
        <p className="mt-1 max-w-2xl text-xs leading-5 text-muted-foreground">{detail}</p>
      </div>
    </section>
  );
}
