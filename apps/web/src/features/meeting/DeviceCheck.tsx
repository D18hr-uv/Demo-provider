"use client";

import { useEffect, useRef, useState } from "react";
import ui from "@/components/ui/ui.module.css";

export type DeviceChoice = { camera: boolean; microphone: boolean };

/** Camera and microphone check before entering the room (P9-03). Joining without devices is fine. */
export function DeviceCheck({
  canPublish,
  onJoin,
}: {
  canPublish: boolean;
  onJoin: (choice: DeviceChoice) => void;
}) {
  const video = useRef<HTMLVideoElement>(null);
  const [stream, setStream] = useState<MediaStream | null>(null);
  const [problem, setProblem] = useState<string | null>(null);
  const [level, setLevel] = useState(0);
  const [camera, setCamera] = useState(true);
  const [microphone, setMicrophone] = useState(true);

  async function test() {
    setProblem(null);
    try {
      const s = await navigator.mediaDevices.getUserMedia({ video: true, audio: true });
      setStream(s);
    } catch {
      setProblem(
        "Your browser did not allow the camera or microphone. You can still join, watch and use the chat.",
      );
      setCamera(false);
      setMicrophone(false);
    }
  }

  useEffect(() => {
    if (!stream) return;
    if (video.current) video.current.srcObject = stream;
    const ctx = new AudioContext();
    const analyser = ctx.createAnalyser();
    ctx.createMediaStreamSource(stream).connect(analyser);
    const data = new Uint8Array(analyser.fftSize);
    let frame = 0;
    const loop = () => {
      analyser.getByteTimeDomainData(data);
      let peak = 0;
      for (const v of data) peak = Math.max(peak, Math.abs(v - 128));
      setLevel(Math.min(100, Math.round((peak / 128) * 100)));
      frame = requestAnimationFrame(loop);
    };
    loop();
    return () => {
      cancelAnimationFrame(frame);
      void ctx.close();
      stream.getTracks().forEach((t) => t.stop());
    };
  }, [stream]);

  function join() {
    stream?.getTracks().forEach((t) => t.stop());
    onJoin({ camera: canPublish && camera, microphone: canPublish && microphone });
  }

  return (
    <section className={`${ui.card} ${ui.stack}`} aria-labelledby="devices-h">
      <h2 id="devices-h" className={ui.h2}>
        Check your camera and microphone
      </h2>
      {!canPublish ? (
        <p className={ui.hint}>You are joining to watch. Your camera and microphone stay off.</p>
      ) : (
        <>
          {!stream && !problem && (
            <button type="button" className={`${ui.button} ${ui.secondary}`} onClick={test}>
              Test camera and microphone
            </button>
          )}
          {stream && (
            <div className={ui.stack}>
              <video
                ref={video}
                autoPlay
                muted
                playsInline
                className={ui.video}
                aria-label="Your camera"
              />
              <label className={ui.field}>
                <span className={ui.label}>Microphone level</span>
                <meter min={0} max={100} value={level} aria-label="Microphone level" />
              </label>
            </div>
          )}
          {problem && (
            <p className={ui.alert} role="alert">
              {problem}
            </p>
          )}
          <label className={ui.row}>
            <input type="checkbox" checked={camera} onChange={(e) => setCamera(e.target.checked)} />
            Join with camera on
          </label>
          <label className={ui.row}>
            <input
              type="checkbox"
              checked={microphone}
              onChange={(e) => setMicrophone(e.target.checked)}
            />
            Join with microphone on
          </label>
        </>
      )}
      <button type="button" className={ui.button} onClick={join}>
        Enter the room
      </button>
    </section>
  );
}
