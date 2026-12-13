"use client";

import {
  ConnectionState,
  type Participant,
  Room as LkRoom,
  RoomEvent,
  Track,
} from "livekit-client";
import { type FormEvent, type ReactNode, useCallback, useEffect, useRef, useState } from "react";
import ui from "@/components/ui/ui.module.css";
import { utcText } from "@/features/demos/format";
import type { DeviceChoice } from "./DeviceCheck";
import {
  type ConnState,
  controllerText,
  parseGuestQuestion,
  parseHostMessage,
  questionRecipients,
  roomStatusText,
} from "./roomMessages";
import { StaticPresentation } from "./StaticPresentation";
import type { ChatMessage, RoomAccess, RoomState, StageMessage } from "./types";

const AI = "ai-host";

type Line =
  ChatMessage | { type: "mine"; text: string } | { type: "guest"; name: string; text: string };

function Tile({ p }: { p: Participant }) {
  const ref = useRef<HTMLVideoElement>(null);
  const cam = p.getTrackPublication(Track.Source.Camera)?.track;
  useEffect(() => {
    const el = ref.current;
    if (!cam || !el) return;
    cam.attach(el);
    return () => {
      cam.detach(el);
    };
  }, [cam]);
  const ai = p.identity === AI;
  return (
    <div className={ai ? `${ui.tile} ${ui.tileAi}` : ui.tile} data-testid={ai ? "ai-tile" : "tile"}>
      {cam && !ai ? (
        <video ref={ref} autoPlay playsInline muted={p.isLocal} />
      ) : (
        <span aria-hidden>{ai ? "AI" : (p.name || "?").slice(0, 1)}</span>
      )}
      <span className={ui.tileName}>
        {ai
          ? `${p.name || "AI host"} · AI`
          : p.isLocal
            ? `${p.name || "You"} (you)`
            : p.name || "Guest"}
      </span>
    </div>
  );
}

/** The live demo room (UX-025). Staff add their controls through ``controls``. */
export function Room({
  access,
  devices,
  pollState,
  fetchAsset,
  fetchShot,
  onLeave,
  controls,
}: {
  access: RoomAccess;
  devices: DeviceChoice;
  pollState: () => Promise<RoomState | null>;
  fetchAsset: (id: string) => Promise<string | null>;
  /** Loads a browser-demo screenshot of this session (P10). */
  fetchShot?: (id: string) => Promise<string | null>;
  onLeave: () => void;
  controls?: (state: RoomState | null) => ReactNode;
}) {
  const roomRef = useRef<LkRoom | null>(null);
  const audio = useRef<HTMLDivElement>(null);
  const [conn, setConn] = useState<ConnState>("connecting");
  const [people, setPeople] = useState<Participant[]>([]);
  const [lines, setLines] = useState<Line[]>([]);
  const [stage, setStage] = useState<StageMessage | null>(null);
  const [state, setState] = useState<RoomState | null>(null);
  const [mic, setMic] = useState(devices.microphone);
  const [cam, setCam] = useState(devices.camera);
  const [error, setError] = useState<string | null>(null);
  const [now, setNow] = useState(() => Date.now());
  const canPublish = access.role !== "observer";
  const staff = access.role === "observer" || access.role === "cohost";
  const [cooldown, setCooldown] = useState(false);

  const refresh = useCallback(() => {
    const r = roomRef.current;
    if (!r) return;
    setPeople([r.localParticipant, ...Array.from(r.remoteParticipants.values())]);
  }, []);

  useEffect(() => {
    const room = new LkRoom({ adaptiveStream: true, dynacast: true });
    roomRef.current = room;
    const decoder = new TextDecoder();
    room
      .on(RoomEvent.ConnectionStateChanged, (s: ConnectionState) =>
        setConn(
          s === ConnectionState.Connected
            ? "connected"
            : s === ConnectionState.Reconnecting || s === ConnectionState.SignalReconnecting
              ? "reconnecting"
              : s === ConnectionState.Disconnected
                ? "disconnected"
                : "connecting",
        ),
      )
      .on(RoomEvent.ParticipantConnected, refresh)
      .on(RoomEvent.ParticipantDisconnected, refresh)
      .on(RoomEvent.TrackSubscribed, (track) => {
        if (track.kind === Track.Kind.Audio && audio.current)
          audio.current.appendChild(track.attach());
        refresh();
      })
      .on(RoomEvent.TrackUnsubscribed, (track) => {
        track.detach().forEach((el) => el.remove());
        refresh();
      })
      .on(RoomEvent.LocalTrackPublished, refresh)
      .on(RoomEvent.LocalTrackUnpublished, refresh)
      .on(RoomEvent.TrackMuted, refresh)
      .on(RoomEvent.TrackUnmuted, refresh)
      .on(RoomEvent.DataReceived, (payload, participant, _kind, topic) => {
        if (!participant || !topic) return;
        let data: unknown = null;
        try {
          data = JSON.parse(decoder.decode(payload));
        } catch {
          return;
        }
        if (participant.identity !== AI) {
          // Only the team receives guests' questions (see questionRecipients).
          const q = staff ? parseGuestQuestion(topic, data) : null;
          if (q)
            setLines((l) => [...l, { type: "guest", name: participant.name || "Guest", text: q }]);
          return;
        }
        const msg = parseHostMessage(topic, data);
        if (!msg) return;
        if (msg.type === "stage") setStage(msg);
        else setLines((l) => [...l, msg]);
      });
    room
      .connect(access.url, access.token)
      .then(async () => {
        refresh();
        if (canPublish) {
          try {
            await room.localParticipant.setMicrophoneEnabled(devices.microphone);
            await room.localParticipant.setCameraEnabled(devices.camera);
          } catch {
            setError("Your camera or microphone could not start. You can still watch and chat.");
          }
        }
        refresh();
      })
      .catch(() => setConn("disconnected"));
    return () => {
      void room.disconnect();
      roomRef.current = null;
    };
  }, [access.url, access.token, canPublish, staff, devices.camera, devices.microphone, refresh]);

  useEffect(() => {
    let live = true;
    const tick = async () => {
      const s = await pollState();
      if (live && s) setState(s);
      if (live) setNow(Date.now());
    };
    void tick();
    const t = setInterval(tick, 3000);
    return () => {
      live = false;
      clearInterval(t);
    };
  }, [pollState]);

  async function ask(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const form = event.currentTarget;
    const text = String(new FormData(form).get("question") ?? "").trim();
    const room = roomRef.current;
    if (!text || !room || cooldown) return;
    await room.localParticipant.publishData(new TextEncoder().encode(JSON.stringify({ text })), {
      reliable: true,
      topic: "question",
      destinationIdentities: questionRecipients(Array.from(room.remoteParticipants.keys())),
    });
    setLines((l) => [...l, { type: "mine", text }]);
    form.reset();
    // The host takes one question per guest every few seconds.
    setCooldown(true);
    setTimeout(() => setCooldown(false), 5000);
  }

  async function toggleMic() {
    await roomRef.current?.localParticipant.setMicrophoneEnabled(!mic);
    setMic(!mic);
    refresh();
  }
  async function toggleCam() {
    await roomRef.current?.localParticipant.setCameraEnabled(!cam);
    setCam(!cam);
    refresh();
  }
  async function leave() {
    await roomRef.current?.disconnect();
    onLeave();
  }

  const controller = state?.controller ?? access.controller;
  const hostState = state?.host_state ?? access.host_state;
  const ended = state && ["completed", "cancelled", "failed", "no_show"].includes(state.status);
  const started = new Date(access.start_at).getTime();
  const minutes = Math.max(0, Math.floor((now - started) / 60000));
  const lastHost = [...lines].reverse().find((l) => l.type === "chat") as ChatMessage | undefined;

  if (ended)
    return (
      <section className={`${ui.card} ${ui.stack}`} data-testid="room-ended">
        <h2 className={ui.h2}>The demo has ended</h2>
        <p>Thank you for joining {access.demo_name}.</p>
      </section>
    );

  return (
    <section className={ui.stack} aria-label="Demo room" data-testid="room">
      <header className={`${ui.card} ${ui.stack}`}>
        <div className={ui.row}>
          <strong>{access.demo_name}</strong>
          <span className={ui.badge} data-testid="room-status">
            {state?.status === "live" ? `Live · ${minutes} min` : "Starting soon"}
          </span>
          <span className={`${ui.badge} ${ui.badgeWarn}`} data-testid="provider-label">
            {access.provider_label}
          </span>
          <span className={ui.spacer} />
          <span className={ui.hint} role="status" data-testid="connection">
            {roomStatusText(conn)}
          </span>
        </div>
        <p className={ui.hint} data-testid="room-disclosure">
          {access.disclosure}
        </p>
        <p className={controller === "human" ? ui.banner : ui.hint} data-testid="controller">
          {controllerText(controller, hostState)}
        </p>
        <p className={ui.hint}>Ends at {utcText(access.end_at)}. This session is not recorded.</p>
      </header>
      {error && (
        <p className={ui.alert} role="alert">
          {error}
        </p>
      )}
      {hostState === "fallback" ? (
        <StaticPresentation
          steps={access.steps}
          fetchAsset={fetchAsset}
          reason="The AI host could not join — here is the presentation"
        />
      ) : (
        <div className={ui.roomGrid}>
          <div className={ui.tiles} aria-label="People in the room">
            {people.map((p) => (
              <Tile key={p.identity} p={p} />
            ))}
          </div>
          <div className={`${ui.card} ${ui.stack}`} aria-labelledby="stage-h" data-testid="stage">
            <h2 id="stage-h" className={ui.h2}>
              {stage ? stage.title : "The demo will start shortly"}
            </h2>
            {stage && (
              <>
                <p className={ui.hint}>
                  Step {stage.index + 1} of {stage.total}
                </p>
                {stage.kind === "browser" && stage.caption && (
                  <p className={ui.badge} data-testid="browser-caption" aria-live="polite">
                    {stage.caption}
                  </p>
                )}
                {stage.kind === "browser" && stage.shot_id && fetchShot && (
                  <StageAsset
                    key={stage.shot_id}
                    id={stage.shot_id}
                    fetchAsset={fetchShot}
                    alt={`Screen of the product: ${stage.caption ?? stage.title}`}
                  />
                )}
                {stage.text && stage.kind !== "browser" && <p>{stage.text}</p>}
                {stage.url && (
                  <a className={ui.link} href={stage.url} target="_blank" rel="noreferrer">
                    Open the page being shown
                  </a>
                )}
                {stage.asset_id && <StageAsset id={stage.asset_id} fetchAsset={fetchAsset} />}
              </>
            )}
          </div>
        </div>
      )}
      <section className={`${ui.card} ${ui.stack}`} aria-labelledby="chat-h">
        <h2 id="chat-h" className={ui.h2}>
          Chat
        </h2>
        <div className={ui.chat} data-testid="chat">
          {lines.map((l, i) =>
            l.type === "mine" ? (
              <p key={i} className={ui.hint}>
                You asked: {l.text}
              </p>
            ) : l.type === "guest" ? (
              <p key={i} data-kind="guest-question">
                <strong>{l.name} asks:</strong> {l.text}
              </p>
            ) : (
              <div key={i} data-kind={l.kind}>
                {l.question && <p className={ui.hint}>Q: {l.question}</p>}
                <p>
                  <strong>{l.name} (AI):</strong> {l.text}
                </p>
                {l.sources.length > 0 && <p className={ui.hint}>Source: {l.sources.join(", ")}</p>}
              </div>
            ),
          )}
        </div>
        <p className="sr-only" aria-live="polite">
          {lastHost ? `${lastHost.name}: ${lastHost.text}` : ""}
        </p>
        {canPublish && (
          <form className={ui.row} onSubmit={ask} aria-label="Ask a question">
            <input
              className={ui.input}
              name="question"
              maxLength={500}
              placeholder="Ask the host a question"
              aria-label="Your question"
            />
            <button type="submit" className={ui.button} disabled={cooldown}>
              Ask
            </button>
          </form>
        )}
      </section>
      <div className={ui.row} role="toolbar" aria-label="Room controls">
        {canPublish && (
          <>
            <button
              type="button"
              className={`${ui.button} ${ui.secondary}`}
              onClick={toggleMic}
              aria-pressed={mic}
            >
              {mic ? "Mute microphone" : "Unmute microphone"}
            </button>
            <button
              type="button"
              className={`${ui.button} ${ui.secondary}`}
              onClick={toggleCam}
              aria-pressed={cam}
            >
              {cam ? "Turn camera off" : "Turn camera on"}
            </button>
          </>
        )}
        {controls?.(state)}
        <span className={ui.spacer} />
        <button type="button" className={ui.button} onClick={leave}>
          Leave
        </button>
      </div>
      <div ref={audio} hidden />
    </section>
  );
}

function StageAsset({
  id,
  fetchAsset,
  alt = "Slide being shown",
}: {
  id: string;
  fetchAsset: (id: string) => Promise<string | null>;
  alt?: string;
}) {
  const [src, setSrc] = useState<string | null>(null);
  useEffect(() => {
    let url: string | null = null;
    let live = true;
    void fetchAsset(id).then((u) => {
      url = u;
      if (live) setSrc(u);
    });
    return () => {
      live = false;
      if (url) URL.revokeObjectURL(url);
    };
  }, [id, fetchAsset]);
  if (!src) return null;
  // eslint-disable-next-line @next/next/no-img-element -- private blob URL, not optimisable
  return <img src={src} alt={alt} className={ui.stageImage} />;
}
