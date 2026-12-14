"use client";

import useSWR, { mutate } from "swr";
import { toast } from "@/components/Toaster";
import { jobs, type SendJobDetail, type SendJobRead, type SendRequest } from "@/lib/api";

const LIST_KEY = "/api/jobs";

export function useJobs() {
  const { data, error, isLoading } = useSWR<SendJobRead[]>(LIST_KEY, () => jobs.list(), {
    refreshInterval: 3000,
    revalidateOnFocus: false,
  });

  async function createSend(body: SendRequest): Promise<SendJobRead> {
    const job = await jobs.create(body);
    await mutate(LIST_KEY);
    return job;
  }

  async function cancelJob(id: number): Promise<void> {
    await jobs.cancel(id);
    await mutate(LIST_KEY);
    await mutate(`/api/jobs/${id}`);
    toast.success("Job cancelled");
  }

  async function decide(id: number, approve: boolean): Promise<void> {
    await (approve ? jobs.approve(id) : jobs.reject(id));
    await mutate(LIST_KEY);
    await mutate(`/api/jobs/${id}`);
    toast.success(approve ? "Approved. It will send as scheduled." : "Rejected. Nothing was sent.");
  }

  async function resend(id: number, includeUnconfirmed: boolean): Promise<void> {
    const made = await jobs.resend(id, includeUnconfirmed);
    await mutate(LIST_KEY);
    await mutate(`/api/jobs/${id}`);
    toast.success(
      made.status === "awaiting_approval"
        ? `Resend #${made.id} is waiting for your approval.`
        : `Resending to ${made.counts.total} ${made.counts.total === 1 ? "person" : "people"} as job #${made.id}.`
    );
  }

  return {
    resend,
    decide,
    list: data ?? [],
    isLoading,
    isError: Boolean(error),
    error,
    createSend,
    cancelJob,
    refresh: () => mutate(LIST_KEY),
  };
}

export function useJobDetail(id: number | null) {
  const key = id == null ? null : `/api/jobs/${id}`;
  const { data, error, isLoading } = useSWR<SendJobDetail>(key, () => jobs.get(id!), {
    refreshInterval: (latest) => {
      const phase = (latest as SendJobDetail | undefined)?.status;
      if (phase === "running" || phase === "pending" || phase === "scheduled" || phase === "awaiting_approval") return 2000;
      return 0;
    },
    revalidateOnFocus: false,
  });

  return {
    detail: data,
    isLoading,
    isError: Boolean(error),
    error,
    refresh: () => mutate(key),
  };
}
