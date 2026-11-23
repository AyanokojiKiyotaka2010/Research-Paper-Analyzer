"use client";

import { useEffect, useRef } from "react";
import type { Core, ElementDefinition, LayoutOptions, StylesheetJson } from "cytoscape";

// cytoscape-dagre must be registered exactly once per page load.
let dagreRegistered = false;

interface Options {
  elements: ElementDefinition[];
  style: StylesheetJson;
  layout: LayoutOptions;
  useDagre?: boolean;
  /** Called after the instance is created; attach event handlers here. */
  onReady?: (cy: Core) => void;
}

/**
 * Creates a Cytoscape instance inside the returned container ref and tears it
 * down on change/unmount. Cytoscape touches `window`, so it is imported
 * dynamically inside the effect, which keeps it out of server rendering.
 * Callers should memoize `elements`, `style`, and `layout`; the instance is
 * rebuilt whenever they change.
 */
export function useCytoscape({ elements, style, layout, useDagre = false, onReady }: Options) {
  const containerRef = useRef<HTMLDivElement | null>(null);
  const cyRef = useRef<Core | null>(null);
  const onReadyRef = useRef(onReady);
  onReadyRef.current = onReady;

  useEffect(() => {
    let cancelled = false;
    let cy: Core | null = null;

    (async () => {
      const cytoscape = (await import("cytoscape")).default;
      if (useDagre && !dagreRegistered) {
        const dagre = (await import("cytoscape-dagre")).default;
        cytoscape.use(dagre);
        dagreRegistered = true;
      }
      if (cancelled || !containerRef.current) return;

      cy = cytoscape({
        container: containerRef.current,
        elements,
        style,
        layout,
        wheelSensitivity: 0.3,
        minZoom: 0.1,
        maxZoom: 3,
      });
      cyRef.current = cy;
      onReadyRef.current?.(cy);
    })();

    return () => {
      cancelled = true;
      cy?.destroy();
      cyRef.current = null;
    };
  }, [elements, style, layout, useDagre]);

  return { containerRef, cyRef };
}
