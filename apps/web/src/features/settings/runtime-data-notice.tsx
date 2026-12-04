import { Link } from "react-router";
import t from "../../locales/zh-CN.json";
import { useRuntimeStatus, type RuntimeRole } from "./use-runtime-status";

export function useRuntimeDestination(roles: RuntimeRole[]) {
  const status = useRuntimeStatus();
  const copy = t.runtimeMode;
  const caps = roles.map((role) => status.data?.capabilities[role]);
  const external = [...new Set(caps.filter((cap) => cap?.local === false).map((cap) => cap?.label).filter(Boolean))];
  if (external.length > 0) return copy.destinationExternal.replace("{services}", external.join("、"));
  if (caps.every((cap) => cap?.local === true && cap.state !== "missing")) return copy.destinationLocal;
  return status.data ? copy.destinationMissing : copy.destinationUnknown;
}

export function RuntimeDataNotice({
  roles,
  className = "text-caption text-fg-secondary",
  id,
}: {
  roles: RuntimeRole[];
  className?: string;
  id?: string;
}) {
  const message = useRuntimeDestination(roles);
  return (
    <p id={id} className={className}>
      {message}{" "}
      <Link to={roles.length === 1 && roles[0] === "stt" ? "/settings/voice" : "/settings/ai"}
        className="font-medium text-accent-strong underline underline-offset-2">
        {t.app.settings}
      </Link>
    </p>
  );
}
