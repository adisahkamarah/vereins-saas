"use client";

import { useState } from "react";
import { type MemberStatus, statusLabels, transitionLabel, transitions } from "@/lib/members";
import { Button, Field } from "@/components/ui";

function today(): string {
  const d = new Date();
  const pad = (n: number) => String(n).padStart(2, "0");
  return `${d.getFullYear()}-${pad(d.getMonth() + 1)}-${pad(d.getDate())}`;
}

export type StatusChange = { status: MemberStatus; effective_date?: string; reason?: string };

/** Buttons for the allowed status changes; each opens a short confirmation form. */
export function StatusActions({
  current,
  busy,
  onChange,
}: {
  current: MemberStatus;
  busy?: boolean;
  onChange: (change: StatusChange) => void;
}) {
  const [target, setTarget] = useState<MemberStatus | null>(null);
  const [date, setDate] = useState(today());
  const [reason, setReason] = useState("");
  const options = transitions[current];
  if (options.length === 0) return <p className="text-sm text-muted">Die Mitgliedschaft ist beendet.</p>;

  if (!target) {
    return (
      <div className="flex flex-wrap gap-2">
        {options.map((t) => (
          <Button
            key={t}
            size="sm"
            variant={t === "beendet" ? "danger" : "secondary"}
            onClick={() => {
              setTarget(t);
              setDate(today());
              setReason("");
            }}
          >
            {transitionLabel(current, t)}
          </Button>
        ))}
      </div>
    );
  }

  const ending = target === "beendet";
  const approving = current === "antrag" && target === "aktiv";
  return (
    <form
      className="space-y-3"
      onSubmit={(e) => {
        e.preventDefault();
        onChange({
          status: target,
          ...(ending || approving ? { effective_date: date } : {}),
          ...(ending && reason.trim() ? { reason: reason.trim() } : {}),
        });
      }}
    >
      <p className="text-sm">
        Neuer Status: <strong>{statusLabels[target]}</strong>
      </p>
      {(ending || approving) && (
        <Field
          label={ending ? "Austrittsdatum" : "Eintrittsdatum"}
          type="date"
          required
          value={date}
          onChange={(e) => setDate(e.target.value)}
        />
      )}
      {ending && (
        <Field label="Grund (optional)" maxLength={500} value={reason} onChange={(e) => setReason(e.target.value)} />
      )}
      <div className="flex gap-2">
        <Button type="submit" size="sm" variant={ending ? "danger" : "primary"} loading={busy} disabled={(ending || approving) && !date}>
          {transitionLabel(current, target)}
        </Button>
        <Button type="button" size="sm" variant="secondary" onClick={() => setTarget(null)}>
          Abbrechen
        </Button>
      </div>
    </form>
  );
}
