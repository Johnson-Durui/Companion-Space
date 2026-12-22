import { useQuery } from "@tanstack/react-query";
import {
  api,
  bodyOf,
  connectionsKey,
  fetchConnections,
  fetchRoles,
  rolesKey,
  voiceStatusKey,
} from "../../app/api";
import { deriveReadiness, type ReadinessState } from "./readiness-logic";

export { voiceStatusKey };

export async function fetchVoiceStatus() {
  return bodyOf(await api.GET("/api/v2/voice/status"));
}

export interface UseReadinessResult extends ReadinessState {
  isPending: boolean;
  isError: boolean;
  refetch: () => void;
}

export function useReadiness(enabled = true): UseReadinessResult {
  const roles = useQuery({
    queryKey: rolesKey,
    queryFn: fetchRoles,
    enabled,
  });
  const voice = useQuery({
    queryKey: voiceStatusKey,
    queryFn: fetchVoiceStatus,
    enabled,
  });
  const connections = useQuery({
    queryKey: connectionsKey,
    queryFn: fetchConnections,
    enabled: enabled && Boolean(roles.data && Object.keys(roles.data).length),
  });

  const derived = deriveReadiness(
    roles.data as Record<string, unknown> | undefined,
    voice.data?.stt_configured,
    Array.isArray(connections.data)
      ? connections.data.filter((entry) => entry.key_missing).map((entry) => entry.id)
      : [],
  );

  return {
    ...derived,
    isPending: roles.isPending || voice.isPending,
    isError: roles.isError || voice.isError,
    refetch: () => {
      void roles.refetch();
      void voice.refetch();
      void connections.refetch();
    },
  };
}
