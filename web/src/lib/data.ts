import type { Session } from "@supabase/supabase-js";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useEffect, useState } from "react";
import { supabase } from "./supabase";
import type { AppSettings, Clip, ClipSettings, Device, Job } from "./types";

function check<T>(result: { data: T | null; error: { message: string } | null }): T {
  if (result.error) throw new Error(result.error.message);
  return result.data as T;
}

export function useSession(): { session: Session | null; loading: boolean } {
  const [session, setSession] = useState<Session | null>(null);
  const [loading, setLoading] = useState(true);
  useEffect(() => {
    supabase.auth.getSession().then(({ data }) => {
      setSession(data.session);
      setLoading(false);
    });
    const { data } = supabase.auth.onAuthStateChange((_event, next) => setSession(next));
    return () => data.subscription.unsubscribe();
  }, []);
  return { session, loading };
}

/** The first account to sign in becomes the owner; everyone else is refused by the database. */
export function useOwner(enabled: boolean) {
  return useQuery({
    queryKey: ["owner"],
    enabled,
    queryFn: async () => check(await supabase.rpc("claim_ownership")) as boolean,
  });
}

/** Live updates: any change to jobs, clips or devices refreshes what's on screen. */
export function useLiveUpdates(enabled: boolean) {
  const client = useQueryClient();
  useEffect(() => {
    if (!enabled) return;
    const channel = supabase
      .channel("clipper-live")
      .on("postgres_changes", { event: "*", schema: "public", table: "jobs" }, () =>
        client.invalidateQueries({ queryKey: ["jobs"] }),
      )
      .on("postgres_changes", { event: "*", schema: "public", table: "clips" }, () =>
        client.invalidateQueries({ queryKey: ["clips"] }),
      )
      .on("postgres_changes", { event: "*", schema: "public", table: "devices" }, () =>
        client.invalidateQueries({ queryKey: ["devices"] }),
      )
      .subscribe();
    return () => {
      supabase.removeChannel(channel);
    };
  }, [enabled, client]);
}

export function useJobs() {
  return useQuery({
    queryKey: ["jobs"],
    queryFn: async () =>
      check(await supabase.from("jobs").select("*").order("created_at", { ascending: false }).limit(100)) as Job[],
    refetchInterval: 60_000,
  });
}

export function useJob(id: string | undefined) {
  return useQuery({
    queryKey: ["jobs", id],
    enabled: Boolean(id),
    queryFn: async () => check(await supabase.from("jobs").select("*").eq("id", id!).single()) as Job,
    refetchInterval: (query) => (query.state.data?.status === "running" ? 15_000 : false),
  });
}

export function useClips(jobId: string | undefined) {
  return useQuery({
    queryKey: ["clips", jobId],
    enabled: Boolean(jobId),
    queryFn: async () =>
      check(
        await supabase.from("clips").select("*").eq("job_id", jobId!).is("replaced_by", null).order("number"),
      ) as Clip[],
  });
}

export function useNewClipCounts() {
  return useQuery({
    queryKey: ["clips", "new-counts"],
    queryFn: async () => {
      const rows = check(
        await supabase.from("clips").select("job_id").eq("status", "new").is("replaced_by", null),
      ) as { job_id: string }[];
      const counts: Record<string, number> = {};
      for (const row of rows) counts[row.job_id] = (counts[row.job_id] ?? 0) + 1;
      return counts;
    },
  });
}

export function useDevices() {
  return useQuery({
    queryKey: ["devices"],
    queryFn: async () =>
      check(await supabase.from("devices").select("*").eq("enabled", true).order("created_at")) as Device[],
    refetchInterval: 45_000,
  });
}

export function useAppSettings() {
  return useQuery({
    queryKey: ["settings"],
    queryFn: async () => check(await supabase.from("app_settings").select("*").eq("id", 1).single()) as AppSettings,
  });
}

function useInvalidate(...keys: string[]) {
  const client = useQueryClient();
  return () => Promise.all(keys.map((key) => client.invalidateQueries({ queryKey: [key] })));
}

export function useCreateJob() {
  const refresh = useInvalidate("jobs");
  return useMutation({
    mutationFn: async (input: { source: string; settings: Partial<ClipSettings> }) =>
      check(
        await supabase
          .from("jobs")
          .insert({ source: input.source.trim(), settings: input.settings, permission_confirmed: true })
          .select("id")
          .single(),
      ) as { id: string },
    onSuccess: refresh,
  });
}

export function useStopJob() {
  const refresh = useInvalidate("jobs");
  return useMutation({
    mutationFn: async (job: Job) => {
      if (job.status === "queued") {
        check(await supabase.from("jobs").update({ status: "cancelled", stage: "Stopped" }).eq("id", job.id));
      } else {
        check(await supabase.from("jobs").update({ cancel_requested: true }).eq("id", job.id));
      }
    },
    onSuccess: refresh,
  });
}

export function useUpdateClip() {
  const refresh = useInvalidate("clips");
  return useMutation({
    mutationFn: async (input: { id: string; status?: Clip["status"]; title?: string }) => {
      const { id, ...fields } = input;
      check(await supabase.from("clips").update(fields).eq("id", id));
    },
    onSuccess: refresh,
  });
}

export function useRecut() {
  const refresh = useInvalidate("jobs");
  return useMutation({
    mutationFn: async (input: { job: Job; clip: Clip; start: number; end: number }) =>
      check(
        await supabase
          .from("jobs")
          .insert({
            kind: "recut",
            source: input.job.source,
            settings: { ...input.job.settings, start: input.start, end: input.end },
            permission_confirmed: true,
            parent_clip: input.clip.id,
          })
          .select("id")
          .single(),
      ),
    onSuccess: refresh,
  });
}

export function usePairingCode() {
  return useMutation({
    mutationFn: async () => check(await supabase.rpc("create_pairing_code")) as string,
  });
}

export function useRemoveDevice() {
  const refresh = useInvalidate("devices");
  return useMutation({
    mutationFn: async (id: string) => {
      check(await supabase.from("devices").update({ enabled: false }).eq("id", id));
    },
    onSuccess: refresh,
  });
}

export function useSaveSettings() {
  const refresh = useInvalidate("settings");
  return useMutation({
    mutationFn: async (fields: Partial<AppSettings>) => {
      check(await supabase.from("app_settings").update({ ...fields, updated_at: new Date().toISOString() }).eq("id", 1));
    },
    onSuccess: refresh,
  });
}
