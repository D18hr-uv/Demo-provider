"use client";

import { useEffect, useState } from "react";
import ui from "@/components/ui/ui.module.css";
import { stepKindLabel } from "@/features/demos/format";
import type { StepView } from "./types";

/** The approved slides-and-text fallback when the room or AI host cannot run (spec "Failure"). */
export function StaticPresentation({
  steps,
  fetchAsset,
  reason,
}: {
  steps: StepView[];
  fetchAsset: (id: string) => Promise<string | null>;
  reason: string;
}) {
  const [i, setI] = useState(0);
  const [asset, setAsset] = useState<string | null>(null);
  const step = steps[i];
  const assetId = step?.config.asset_id;

  useEffect(() => {
    let url: string | null = null;
    let live = true;
    if (assetId)
      void fetchAsset(assetId).then((u) => {
        url = u;
        if (live) setAsset(u);
      });
    return () => {
      live = false;
      if (url) URL.revokeObjectURL(url);
      setAsset(null);
    };
  }, [assetId, fetchAsset]);

  if (!step) return <p className={ui.muted}>This demo has no steps.</p>;
  return (
    <section
      className={`${ui.card} ${ui.stack}`}
      aria-labelledby="pres-h"
      data-testid="static-presentation"
    >
      <p className={`${ui.badge} ${ui.badgeWarn}`}>{reason}</p>
      <h2 id="pres-h" className={ui.h2}>
        {step.title}
      </h2>
      <p className={ui.hint}>
        {stepKindLabel(step.kind as Parameters<typeof stepKindLabel>[0])} · step {i + 1} of{" "}
        {steps.length}
      </p>
      {(step.config.text || step.config.prompt) && <p>{step.config.text ?? step.config.prompt}</p>}
      {asset && (
        // eslint-disable-next-line @next/next/no-img-element -- private blob URL, not optimisable
        <img src={asset} alt={`Slide for ${step.title}`} className={ui.stageImage} />
      )}
      <div className={ui.row}>
        <button
          type="button"
          className={`${ui.button} ${ui.secondary}`}
          disabled={i === 0}
          onClick={() => setI(i - 1)}
        >
          Previous
        </button>
        <button
          type="button"
          className={ui.button}
          disabled={i >= steps.length - 1}
          onClick={() => setI(i + 1)}
        >
          Next
        </button>
      </div>
    </section>
  );
}
