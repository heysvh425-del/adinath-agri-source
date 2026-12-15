import { useEffect, useRef, useState } from "react";
import { CircleAlert, LoaderCircle, ShieldAlert, Wifi, WifiOff } from "lucide-react";
import { API_BASE_URL, AUTH_EXPIRED_EVENT, apiRequest, getAccessToken } from "../api/client";

const HEALTH_INTERVAL_MS = 15_000;
const HEARTBEAT_INTERVAL_MS = 20_000;
const RECONNECT_DELAYS_MS = [1_000, 2_000, 5_000, 10_000, 20_000];

function healthUrl() {
  return `${API_BASE_URL}/api/health/db`;
}

function websocketUrl() {
  const apiAddress = API_BASE_URL || window.location.origin;
  const url = new URL("/api/sync/stream", apiAddress);
  url.protocol = url.protocol === "https:" ? "wss:" : "ws:";
  return url.toString();
}

const STATUS_COPY = {
  connected: { label: "Connected", icon: Wifi, title: "Central ERP server and live updates are connected." },
  reconnecting: { label: "Reconnecting", icon: LoaderCircle, title: "Reconnecting to the central ERP server." },
  offline: { label: "Connection lost", icon: WifiOff, title: "This computer is offline. Transactions require a server connection." },
  unavailable: { label: "Server unavailable", icon: CircleAlert, title: "The central ERP server or database is not responding." },
  expired: { label: "Session expired", icon: ShieldAlert, title: "Your session expired. Sign in again to continue." },
};

export default function SystemConnectionStatus() {
  const [status, setStatus] = useState("reconnecting");
  const [retryKey, setRetryKey] = useState(0);
  const lastLocalMutationAt = useRef(0);

  useEffect(() => {
    let stopped = false;
    let healthTimerId;
    let reconnectTimerId;
    let socket;
    let heartbeatId;
    let reconnectAttempt = 0;
    let databaseAvailable = false;
    let socketConnected = false;
    let previousHealthFailure = false;
    let sessionExpired = false;
    let sessionCheckInFlight = false;

    const scheduleHealthCheck = (delayMs) => {
      clearTimeout(healthTimerId);
      healthTimerId = window.setTimeout(checkDatabase, delayMs);
    };

    const checkDatabase = async () => {
      if (stopped) return;
      if (!navigator.onLine) {
        databaseAvailable = false;
        setStatus("offline");
        scheduleHealthCheck(HEALTH_INTERVAL_MS);
        return;
      }

      if (!databaseAvailable && !sessionExpired) setStatus("reconnecting");
      const controller = new AbortController();
      const timeoutId = window.setTimeout(() => controller.abort(), 5_000);
      try {
        const response = await fetch(healthUrl(), {
          method: "GET",
          headers: { Accept: "application/json" },
          cache: "no-store",
          credentials: "omit",
          signal: controller.signal,
        });
        if (!response.ok) throw new Error(`Health endpoint returned ${response.status}.`);
        const health = await response.json();
        if (health?.status !== "ok" || health?.database !== "connected") {
          throw new Error("The ERP database health check did not confirm connectivity.");
        }

        previousHealthFailure = false;
        databaseAvailable = true;
        if (!socket || socket.readyState === WebSocket.CLOSED) connectLiveUpdates();
        if (socketConnected && !sessionExpired) setStatus("connected");
        else if (!sessionExpired) setStatus("reconnecting");
        scheduleHealthCheck(HEALTH_INTERVAL_MS);
      } catch {
        databaseAvailable = false;
        socketConnected = false;
        if (socket && socket.readyState !== WebSocket.CLOSED) socket.close();
        if (!sessionExpired) {
          setStatus(navigator.onLine ? (previousHealthFailure ? "reconnecting" : "unavailable") : "offline");
        }
        previousHealthFailure = true;
        scheduleHealthCheck(RECONNECT_DELAYS_MS[Math.min(reconnectAttempt, RECONNECT_DELAYS_MS.length - 1)]);
      } finally {
        window.clearTimeout(timeoutId);
      }
    };

    const connectLiveUpdates = () => {
      if (stopped || sessionExpired || !databaseAvailable || !getAccessToken()) return;
      if (socket && (socket.readyState === WebSocket.OPEN || socket.readyState === WebSocket.CONNECTING)) return;
      try {
        socket = new WebSocket(websocketUrl());
      } catch {
        scheduleReconnect();
        return;
      }

      socket.addEventListener("open", () => {
        reconnectAttempt = 0;
        socket.send(JSON.stringify({ type: "authenticate", access_token: getAccessToken() }));
        heartbeatId = window.setInterval(() => {
          if (socket?.readyState === WebSocket.OPEN) {
            socket.send(JSON.stringify({ type: "ping", access_token: getAccessToken() }));
          }
        }, HEARTBEAT_INTERVAL_MS);
      });

      socket.addEventListener("message", (event) => {
        let message;
        try {
          message = JSON.parse(event.data);
        } catch {
          return;
        }
        if (message?.type === "connected") {
          socketConnected = true;
          if (!sessionExpired) setStatus("connected");
        } else if (message?.type === "business_data_changed") {
          if (Date.now() - lastLocalMutationAt.current > 2_000) {
            window.dispatchEvent(new Event("adinath:business-data-changed"));
          }
        } else if (message?.type === "authentication_expired") {
          setStatus("reconnecting");
          socket.close();
        }
      });

      socket.addEventListener("close", (event) => {
        window.clearInterval(heartbeatId);
        socketConnected = false;
        if (event.code === 4401 && !sessionCheckInFlight) {
          sessionCheckInFlight = true;
          void apiRequest("/api/auth/me", { dedupe: false })
            .then(() => {
              if (!stopped && databaseAvailable) scheduleReconnect();
            })
            .catch(() => {
              sessionExpired = true;
              window.dispatchEvent(new Event(AUTH_EXPIRED_EVENT));
              setStatus("expired");
            })
            .finally(() => { sessionCheckInFlight = false; });
          return;
        }
        if (event.code === 4403) {
          setStatus("unavailable");
          return;
        }
        if (databaseAvailable && !stopped && !sessionExpired) {
          setStatus("reconnecting");
          scheduleReconnect();
        }
      });

      socket.addEventListener("error", () => {
        // The close event schedules a bounded retry; network errors carry no useful detail here.
      });
    };

    const scheduleReconnect = () => {
      if (stopped || !databaseAvailable) return;
      const delayMs = RECONNECT_DELAYS_MS[Math.min(reconnectAttempt, RECONNECT_DELAYS_MS.length - 1)];
      reconnectAttempt += 1;
      clearTimeout(reconnectTimerId);
      reconnectTimerId = window.setTimeout(connectLiveUpdates, delayMs);
    };

    const handleOnline = () => {
      previousHealthFailure = true;
      databaseAvailable = false;
      setStatus("reconnecting");
      scheduleHealthCheck(0);
    };
    const handleOffline = () => {
      databaseAvailable = false;
      socketConnected = false;
      if (socket) socket.close();
      setStatus("offline");
    };
    const handleAuthExpired = () => {
      sessionExpired = true;
      setStatus("expired");
    };
    const handleLocalMutation = () => { lastLocalMutationAt.current = Date.now(); };

    window.addEventListener("online", handleOnline);
    window.addEventListener("offline", handleOffline);
    window.addEventListener(AUTH_EXPIRED_EVENT, handleAuthExpired);
    window.addEventListener("adinath:local-business-mutation", handleLocalMutation);
    void checkDatabase();

    return () => {
      stopped = true;
      clearTimeout(healthTimerId);
      clearTimeout(reconnectTimerId);
      window.clearInterval(heartbeatId);
      if (socket) socket.close();
      window.removeEventListener("online", handleOnline);
      window.removeEventListener("offline", handleOffline);
      window.removeEventListener(AUTH_EXPIRED_EVENT, handleAuthExpired);
      window.removeEventListener("adinath:local-business-mutation", handleLocalMutation);
    };
  }, [retryKey]);

  const copy = STATUS_COPY[status] || STATUS_COPY.reconnecting;
  const Icon = copy.icon;
  return (
    <button
      type="button"
      className={`system-connection-status system-connection-status-${status}`}
      aria-live="polite"
      aria-label={`${copy.label}. Select to check the central server connection.`}
      title={copy.title}
      onClick={() => {
        setStatus("reconnecting");
        setRetryKey((current) => current + 1);
      }}
    >
      <Icon size={15} strokeWidth={1.9} aria-hidden="true" />
      <span>{copy.label}</span>
    </button>
  );
}
