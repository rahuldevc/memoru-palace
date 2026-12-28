"use client";

import { useEffect } from "react";
import { usePathname } from "next/navigation";

function report(event: string, level: "INFO" | "WARNING" | "ERROR" = "INFO", detail?: string) {
  fetch("/api/client-events", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ event, level, route: window.location.pathname, detail: detail?.slice(0, 500) }),
    keepalive: true,
  }).catch(() => {});
}

export function ClientTelemetry() {
  const pathname = usePathname();
  useEffect(() => { report("route_change", "INFO", pathname); }, [pathname]);
  useEffect(() => {
    const onError = (event: ErrorEvent) => report("runtime_error", "ERROR", event.message);
    const onRejection = (event: PromiseRejectionEvent) =>
      report("unhandled_rejection", "ERROR", event.reason instanceof Error ? event.reason.message : String(event.reason));
    const onOnline = () => report("network_online");
    const onOffline = () => report("network_offline", "WARNING");
    window.addEventListener("error", onError);
    window.addEventListener("unhandledrejection", onRejection);
    window.addEventListener("online", onOnline);
    window.addEventListener("offline", onOffline);
    return () => {
      window.removeEventListener("error", onError);
      window.removeEventListener("unhandledrejection", onRejection);
      window.removeEventListener("online", onOnline);
      window.removeEventListener("offline", onOffline);
    };
  }, []);
  return null;
}
