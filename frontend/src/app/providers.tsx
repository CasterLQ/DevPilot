"use client";

import { QueryClient, QueryClientProvider, useQueryClient } from "@tanstack/react-query";
import { useEffect, useRef, useState, type ReactNode } from "react";
import { usePathname, useRouter, useSearchParams } from "next/navigation";
import { useIdentity } from "@/hooks/use-identity";
import { useWorkspaceStore } from "@/stores/workspace-store";

function IdentityBoundary() {
  const pathname = usePathname();
  const requestedProject = useSearchParams().get("project");
  const router = useRouter();
  const queryClient = useQueryClient();
  const identity = useIdentity();
  const selectedProject = useWorkspaceStore((state) => state.projectId);
  const previous = useRef<string | undefined>(undefined);
  const setIdentity = useWorkspaceStore((state) => state.setIdentity);
  const reset = useWorkspaceStore((state) => state.reset);

  useEffect(() => {
    if (pathname === "/login") {
      queryClient.clear();
      previous.current = undefined;
      return;
    }
    if (identity.data) {
      const projectIds = identity.data.projects.map((project) => project.project_id);
      const active = selectedProject;
      const preferred = requestedProject;
      const projectId = preferred && projectIds.includes(preferred) ? preferred : active && projectIds.includes(active) ? active : projectIds[0] ?? "";
      const scope = JSON.stringify([identity.data.tenant_id, identity.data.user_id, projectId, identity.data.projects, identity.data.capabilities]);
      if (previous.current && previous.current !== scope) {
        useWorkspaceStore.getState().abortStreams();
        void queryClient.cancelQueries({ predicate: (query) => query.queryKey[0] !== "identity" });
        queryClient.removeQueries({ predicate: (query) => query.queryKey[0] !== "identity" });
      }
      setIdentity(identity.data.user_id, projectIds, projectId, identity.data.tenant_id);
      previous.current = scope;
    }
  }, [identity.data, pathname, queryClient, requestedProject, selectedProject, setIdentity]);

  useEffect(() => {
    const expire = () => {
      queryClient.clear();
      reset();
      previous.current = undefined;
      if (pathname !== "/login") router.replace("/login?error=credentials");
    };
    window.addEventListener("devpilot:session-expired", expire);
    return () => window.removeEventListener("devpilot:session-expired", expire);
  }, [pathname, queryClient, reset, router]);

  useEffect(() => {
    if (identity.error && pathname !== "/login") {
      void queryClient.cancelQueries({ predicate: (query) => query.queryKey[0] !== "identity" });
      queryClient.removeQueries({ predicate: (query) => query.queryKey[0] !== "identity" });
      reset();
      if ("status" in identity.error && identity.error.status === 401) router.replace("/login?error=credentials");
    }
  }, [identity.error, pathname, queryClient, reset, router]);
  return null;
}

export function Providers({ children }: { children: ReactNode }) {
  const [client] = useState(
    () => new QueryClient({ defaultOptions: { queries: { staleTime: 15_000, retry: false, refetchOnWindowFocus: false }, mutations: { retry: false } } }),
  );

  return <QueryClientProvider client={client}><IdentityBoundary />{children}</QueryClientProvider>;
}
