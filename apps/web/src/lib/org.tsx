"use client";

import { createContext, useCallback, useContext, useEffect, useState } from "react";
import { api, ApiError } from "@/lib/api";
import type { OrgSession } from "@/lib/types";

type OrgState = {
  orgId: string;
  session: OrgSession | null;
  error: ApiError | null;
  /** UI convenience only: the backend checks every permission again. */
  can: (permission: string) => boolean;
  reload: () => Promise<void>;
};

const OrgContext = createContext<OrgState | null>(null);

export function OrgProvider({ orgId, children }: { orgId: string; children: React.ReactNode }) {
  const [session, setSession] = useState<OrgSession | null>(null);
  const [error, setError] = useState<ApiError | null>(null);

  const reload = useCallback(async () => {
    try {
      setSession(await api<OrgSession>("/org/me", { orgId }));
      setError(null);
    } catch (e) {
      setSession(null);
      setError(e instanceof ApiError ? e : new ApiError(0, "unknown_error"));
    }
  }, [orgId]);

  useEffect(() => {
    // eslint-disable-next-line react-hooks/set-state-in-effect -- fetching data from the API on mount is intended
    void reload();
  }, [reload]);

  const can = useCallback(
    (permission: string) => !!session?.permissions.includes(permission),
    [session],
  );

  return (
    <OrgContext.Provider value={{ orgId, session, error, can, reload }}>
      {children}
    </OrgContext.Provider>
  );
}

export function useOrg(): OrgState {
  const ctx = useContext(OrgContext);
  if (!ctx) throw new Error("useOrg outside OrgProvider");
  return ctx;
}
