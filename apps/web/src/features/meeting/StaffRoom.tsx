"use client";

import Link from "next/link";
import { useParams, useSearchParams } from "next/navigation";
import { useCallback, useState } from "react";
import ui from "@/components/ui/ui.module.css";
import type { DemoSession } from "@/features/demos/types";
import { useSession } from "@/features/session/SessionProvider";
import { API_BASE_URL, apiRequest } from "@/lib/api/client";
import { END_CONFIRM, TAKEOVER_CONFIRM, staffActions } from "./controls";
import { DeviceCheck, type DeviceChoice } from "./DeviceCheck";
import { Room } from "./Room";
import type { RoomAccess, RoomState } from "./types";

/** Staff join a demo room as a read-only observer or as a co-host who can take over (J-06). */
export function StaffRoom() {
  const { id } = useParams<{ id: string }>();
  const role = useSearchParams().get("role") === "cohost" ? "cohost" : "observer";
  const { activeTenantId } = useSession();
  const [access, setAccess] = useState<RoomAccess | null>(null);
  const [devices, setDevices] = useState<DeviceChoice | null>(null);
  const [demoId, setDemoId] = useState<string | null>(null);
  const [confirm, setConfirm] = useState<"takeover" | "end" | null>(null);
  const [msg, setMsg] = useState<string | null>(null);
  const [left, setLeft] = useState(false);

  const pollState = useCallback(async (): Promise<RoomState | null> => {
    const r = await apiRequest<DemoSession>("GET", `/api/v1/demo-sessions/${id}`, {
      tenantId: activeTenantId,
    });
    if (!r.ok) return null;
    setDemoId(r.data.demo_id);
    return {
      status: r.data.status,
      controller: r.data.controller,
      host_state: r.data.host_state,
      current_step: r.data.current_step,
      end_at: r.data.end_at,
    };
  }, [id, activeTenantId]);

  const fetchAsset = useCallback(
    async (assetId: string) => {
      if (!demoId || !activeTenantId) return null;
      const r = await fetch(`${API_BASE_URL}/api/v1/demos/${demoId}/assets/${assetId}/content`, {
        headers: { "X-Tenant-ID": activeTenantId },
        credentials: "include",
      });
      return r.ok ? URL.createObjectURL(await r.blob()) : null;
    },
    [demoId, activeTenantId],
  );

  const fetchShot = useCallback(
    async (shotId: string) => {
      if (!activeTenantId) return null;
      const r = await fetch(`${API_BASE_URL}/api/v1/demo-sessions/${id}/shots/${shotId}`, {
        headers: { "X-Tenant-ID": activeTenantId },
        credentials: "include",
      });
      return r.ok ? URL.createObjectURL(await r.blob()) : null;
    },
    [id, activeTenantId],
  );

  async function enter(choice: DeviceChoice) {
    const r = await apiRequest<RoomAccess>("POST", `/api/v1/demo-sessions/${id}/room-token`, {
      tenantId: activeTenantId,
      body: { role },
    });
    if (!r.ok) {
      setMsg(r.error.message);
      return;
    }
    setDevices(choice);
    setAccess(r.data);
  }

  async function act(action: "takeover" | "return-to-ai" | "end") {
    setConfirm(null);
    const r = await apiRequest<RoomState>("POST", `/api/v1/demo-sessions/${id}/${action}`, {
      tenantId: activeTenantId,
    });
    setMsg(
      r.ok
        ? action === "takeover"
          ? "You are presenting. The AI host is paused."
          : action === "return-to-ai"
            ? "Handed back to the AI host."
            : "The demo has ended."
        : r.error.message,
    );
  }

  const controls = (state: RoomState | null) => {
    const actions = staffActions(role, state?.controller ?? "ai", state?.status ?? "waiting");
    if (confirm)
      return (
        <div className={ui.banner} role="alertdialog" aria-label="Confirm">
          <p>{confirm === "takeover" ? TAKEOVER_CONFIRM : END_CONFIRM}</p>
          <div className={ui.row}>
            <button
              type="button"
              className={ui.button}
              onClick={() => act(confirm === "takeover" ? "takeover" : "end")}
            >
              {confirm === "takeover" ? "Yes, take over" : "Yes, end the demo"}
            </button>
            <button
              type="button"
              className={`${ui.button} ${ui.secondary}`}
              onClick={() => setConfirm(null)}
            >
              Cancel
            </button>
          </div>
        </div>
      );
    return (
      <>
        {actions.includes("takeover") && (
          <button type="button" className={ui.button} onClick={() => setConfirm("takeover")}>
            Take over from the AI
          </button>
        )}
        {actions.includes("return") && (
          <button type="button" className={ui.button} onClick={() => act("return-to-ai")}>
            Hand back to the AI
          </button>
        )}
        {actions.includes("end") && (
          <button
            type="button"
            className={`${ui.button} ${ui.secondary}`}
            onClick={() => setConfirm("end")}
          >
            End demo
          </button>
        )}
        {msg && (
          <span role="status" className={ui.hint}>
            {msg}
          </span>
        )}
      </>
    );
  };

  return (
    <main className={`${ui.page} ${ui.stack}`}>
      <Link className={ui.link} href={`/demo-sessions/${id}`}>
        Back to the session
      </Link>
      <h1 className={ui.h1}>{role === "cohost" ? "Join as co-host" : "Watch as observer"}</h1>
      {role === "observer" && (
        <p className={ui.hint}>
          Observers can watch and read the chat. Guests do not see you speak.
        </p>
      )}
      {left ? (
        <p>You left the room.</p>
      ) : access && devices ? (
        <Room
          access={access}
          devices={devices}
          pollState={pollState}
          fetchAsset={fetchAsset}
          fetchShot={fetchShot}
          onLeave={() => setLeft(true)}
          controls={controls}
        />
      ) : (
        <DeviceCheck canPublish={role === "cohost"} onJoin={enter} />
      )}
      {!access && msg && (
        <p className={ui.alert} role="alert">
          {msg}
        </p>
      )}
    </main>
  );
}
