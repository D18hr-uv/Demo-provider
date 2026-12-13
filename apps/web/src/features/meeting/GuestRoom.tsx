"use client";

import { useCallback, useState } from "react";
import ui from "@/components/ui/ui.module.css";
import { API_BASE_URL, apiRequest } from "@/lib/api/client";
import { DeviceCheck, type DeviceChoice } from "./DeviceCheck";
import { Room } from "./Room";
import { StaticPresentation } from "./StaticPresentation";
import type { RoomAccess, RoomState, StepView } from "./types";

type Phase =
  | { kind: "lobby" }
  | { kind: "devices" }
  | { kind: "room"; access: RoomAccess; devices: DeviceChoice }
  | { kind: "presentation"; steps: StepView[]; reason: string };

/** From the lobby to the room for a guest holding a participant token. */
export function GuestRoom({
  participantToken,
  status,
  role,
  onLeave,
}: {
  participantToken: string;
  status: string;
  role: string;
  onLeave: () => void;
}) {
  const [phase, setPhase] = useState<Phase>({ kind: "lobby" });
  const [error, setError] = useState<string | null>(null);
  const headers = { "X-Participant-Token": participantToken };

  const fetchAsset = useCallback(
    async (id: string) => {
      const r = await fetch(`${API_BASE_URL}/api/v1/public/demo-room/assets/${id}`, {
        headers: { "X-Participant-Token": participantToken },
      });
      return r.ok ? URL.createObjectURL(await r.blob()) : null;
    },
    [participantToken],
  );

  const fetchShot = useCallback(
    async (shotId: string) => {
      const r = await fetch(`${API_BASE_URL}/api/v1/public/demo-room/shots/${shotId}`, {
        headers: { "X-Participant-Token": participantToken },
      });
      return r.ok ? URL.createObjectURL(await r.blob()) : null;
    },
    [participantToken],
  );

  const pollState = useCallback(async () => {
    const r = await apiRequest<RoomState>("GET", "/api/v1/public/demo-room/state", {
      init: { headers: { "X-Participant-Token": participantToken } },
    });
    return r.ok ? r.data : null;
  }, [participantToken]);

  async function presentation(reason: string) {
    const r = await apiRequest<{ steps: StepView[] }>(
      "GET",
      "/api/v1/public/demo-room/presentation",
      {
        init: { headers },
      },
    );
    if (r.ok) setPhase({ kind: "presentation", steps: r.data.steps, reason });
    else setError(r.error.message);
  }

  async function enter(devices: DeviceChoice) {
    const r = await apiRequest<RoomAccess>("POST", "/api/v1/public/demo-room/token", {
      init: { headers },
    });
    if (!r.ok) {
      if (r.error.code === "ROOM_UNAVAILABLE") return presentation(r.error.message);
      setError(r.error.message);
      setPhase({ kind: "lobby" });
      return;
    }
    if (r.data.host_state === "fallback")
      return presentation("The AI host could not join — here is the presentation");
    setPhase({ kind: "room", access: r.data, devices });
  }

  const open = status === "waiting" || status === "live" || status === "degraded";
  if (phase.kind === "room")
    return (
      <Room
        access={phase.access}
        devices={phase.devices}
        pollState={pollState}
        fetchAsset={fetchAsset}
        fetchShot={fetchShot}
        onLeave={onLeave}
      />
    );
  if (phase.kind === "presentation")
    return <StaticPresentation steps={phase.steps} fetchAsset={fetchAsset} reason={phase.reason} />;
  if (phase.kind === "devices")
    return <DeviceCheck canPublish={role !== "observer"} onJoin={enter} />;
  return (
    <>
      {open && (
        <button type="button" className={ui.button} onClick={() => setPhase({ kind: "devices" })}>
          Go to the room
        </button>
      )}
      {error && (
        <p className={ui.alert} role="alert">
          {error}
        </p>
      )}
    </>
  );
}
