import { useRef, type KeyboardEvent, type PointerEvent } from "react";

type PaneResizeHandleProps = {
  axis: "horizontal" | "vertical";
  label: string;
  controls: string;
  value: number;
  min: number;
  max: number;
  defaultValue: number;
  onResize: (value: number) => void;
};

export function PaneResizeHandle({ axis, label, controls, value, min, max, defaultValue, onResize }: PaneResizeHandleProps) {
  const drag = useRef<{ pointerId: number; coordinate: number; size: number } | null>(null);
  const clamp = (size: number) => Math.min(max, Math.max(min, size));
  const coordinate = (event: PointerEvent<HTMLDivElement>) => axis === "vertical" ? event.clientX : event.clientY;

  function handlePointerDown(event: PointerEvent<HTMLDivElement>) {
    if (event.button !== 0) return;
    event.preventDefault();
    drag.current = { pointerId: event.pointerId, coordinate: coordinate(event), size: value };
    event.currentTarget.setPointerCapture(event.pointerId);
  }

  function handlePointerMove(event: PointerEvent<HTMLDivElement>) {
    if (drag.current?.pointerId !== event.pointerId) return;
    onResize(clamp(drag.current.size + drag.current.coordinate - coordinate(event)));
  }

  function stopDragging(event: PointerEvent<HTMLDivElement>) {
    if (drag.current?.pointerId !== event.pointerId) return;
    drag.current = null;
    if (event.currentTarget.hasPointerCapture(event.pointerId)) {
      event.currentTarget.releasePointerCapture(event.pointerId);
    }
  }

  function handleKeyDown(event: KeyboardEvent<HTMLDivElement>) {
    const step = event.shiftKey ? 32 : 16;
    const delta = axis === "vertical"
      ? event.key === "ArrowLeft" ? step : event.key === "ArrowRight" ? -step : null
      : event.key === "ArrowUp" ? step : event.key === "ArrowDown" ? -step : null;
    if (delta !== null) {
      event.preventDefault();
      onResize(clamp(value + delta));
    } else if (event.key === "Home") {
      event.preventDefault();
      onResize(clamp(defaultValue));
    }
  }

  return (
    <div
      className={`studio-pane-separator studio-pane-separator-${axis}`}
      role="separator"
      tabIndex={0}
      aria-label={label}
      aria-controls={controls}
      aria-orientation={axis}
      aria-valuemin={min}
      aria-valuemax={max}
      aria-valuenow={Math.round(value)}
      aria-valuetext={`${Math.round(value)} pixels`}
      title="Arraste para redimensionar. Duplo clique para restaurar."
      onPointerDown={handlePointerDown}
      onPointerMove={handlePointerMove}
      onPointerUp={stopDragging}
      onPointerCancel={stopDragging}
      onLostPointerCapture={() => { drag.current = null; }}
      onDoubleClick={() => onResize(clamp(defaultValue))}
      onKeyDown={handleKeyDown}
    >
      <span aria-hidden="true" />
    </div>
  );
}
