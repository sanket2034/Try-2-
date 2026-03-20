import React, { useRef, useEffect, useState, useCallback } from 'react';

const STREAM_URL = 'http://localhost:8000/stream/camera/test_camera';

/** Detection colour by class_name */
const COLOURS = {
  person: '#22c55e',
  car:    '#3b82f6',
  truck:  '#f97316',
  bus:    '#eab308',
  motorbike: '#ec4899',
};
const DEFAULT_COLOUR = '#a78bfa';

function getColour(className) {
  return COLOURS[(className || '').toLowerCase()] ?? DEFAULT_COLOUR;
}

function lerp(a, b, t) {
  return a + (b - a) * t;
}

function interpolateBbox(prev, curr, t) {
  if (!prev) return curr;
  return [
    lerp(prev[0], curr[0], t),
    lerp(prev[1], curr[1], t),
    lerp(prev[2], curr[2], t),
    lerp(prev[3], curr[3], t),
  ];
}

/**
 * Draw motion trail (polyline of recent center positions)
 */
function drawTrail(ctx, trail, colour, offsetX, offsetY, scaleX, scaleY) {
  if (!trail || trail.length < 2) return;
  ctx.beginPath();
  ctx.strokeStyle = colour;
  ctx.lineWidth = 2;
  ctx.setLineDash([4, 4]);

  for (let i = 0; i < trail.length; i++) {
    const [cx, cy] = trail[i];
    const sx = offsetX + cx * scaleX;
    const sy = offsetY + cy * scaleY;
    if (i === 0) ctx.moveTo(sx, sy);
    else ctx.lineTo(sx, sy);
  }
  ctx.stroke();
  ctx.setLineDash([]);

  // Draw a small dot at the latest position
  const last = trail[trail.length - 1];
  ctx.fillStyle = colour;
  ctx.beginPath();
  ctx.arc(offsetX + last[0] * scaleX, offsetY + last[1] * scaleY, 3, 0, Math.PI * 2);
  ctx.fill();
}

/**
 * Draw all detections on the canvas with smooth interpolated boxes and trails.
 */
function drawDetections(ctx, cw, ch, nw, nh, interpolated, trails) {
  ctx.clearRect(0, 0, cw, ch);
  if (!nw || !nh) return;

  const imgRatio = nw / nh;
  const containerRatio = cw / ch;
  let renderWidth, renderHeight, offsetX = 0, offsetY = 0;

  if (containerRatio > imgRatio) {
    renderHeight = ch;
    renderWidth = ch * imgRatio;
    offsetX = (cw - renderWidth) / 2;
  } else {
    renderWidth = cw;
    renderHeight = cw / imgRatio;
    offsetY = (ch - renderHeight) / 2;
  }

  const scaleX = renderWidth / nw;
  const scaleY = renderHeight / nh;

  // Draw trails first (behind boxes)
  Object.entries(trails).forEach(([tid, trail]) => {
    const det = interpolated.find(d => String(d.track_id) === tid);
    const colour = det ? getColour(det.class_name) : '#666';
    drawTrail(ctx, trail, colour + '80', offsetX, offsetY, scaleX, scaleY);
  });

  // Draw bounding boxes
  interpolated.forEach((det) => {
    const bbox = det.bbox;
    if (!bbox || bbox.length < 4) return;

    const [x1, y1, x2, y2] = bbox;
    const bx = offsetX + (x1 * scaleX);
    const by = offsetY + (y1 * scaleY);
    const bw = (x2 - x1) * scaleX;
    const bh = (y2 - y1) * scaleY;

    const colour = getColour(det.class_name);
    const dwell = det.activeSec ? `${det.activeSec}s` : '';
    const speed = det.speed > 5 ? ` v:${Math.round(det.speed)}` : '';
    const label  = `${det.class_name} #${det.track_id} ${dwell}${speed}`;

    // Glow effect
    ctx.shadowColor = colour;
    ctx.shadowBlur = 8;

    // Box
    ctx.strokeStyle = colour;
    ctx.lineWidth = 2;
    ctx.beginPath();
    ctx.roundRect(bx, by, bw, bh, 4);
    ctx.stroke();
    ctx.shadowBlur = 0;

    // Label background
    const confText = `${Math.round((det.confidence || 0) * 100)}%`;
    const labelWidth = ctx.measureText(label).width;
    const confWidth = ctx.measureText(confText).width;
    const tagH = 18;
    const tagY = by > tagH + 2 ? by - tagH - 2 : by;

    ctx.fillStyle = colour;
    ctx.globalAlpha = 0.92;
    ctx.beginPath();
    ctx.roundRect(bx - 1, tagY, labelWidth + confWidth + 18, tagH, 3);
    ctx.fill();
    ctx.globalAlpha = 1;

    // Label text
    ctx.fillStyle = '#ffffff';
    ctx.fillText(label, bx + 4, tagY + 13);
    ctx.fillStyle = 'rgba(255,255,255,0.7)';
    ctx.fillText(confText, bx + labelWidth + 10, tagY + 13);
  });
}

export default function CameraFeed({ detections }) {
  const imgRef    = useRef(null);
  const canvasRef = useRef(null);
  const prevRef   = useRef({});     // track_id -> prev bbox
  const trailRef  = useRef({});     // track_id -> [[cx,cy], ...]
  const firstSeenRef = useRef({});  // track_id -> timestamp
  const animRef   = useRef(null);
  const [streamOk, setStreamOk] = useState(true);

  const animate = useCallback(() => {
    const img = imgRef.current;
    const canvas = canvasRef.current;
    if (!img || !canvas) return;

    const cw = img.clientWidth;
    const ch = img.clientHeight;
    if (canvas.width !== cw) canvas.width = cw;
    if (canvas.height !== ch) canvas.height = ch;

    const ctx = canvas.getContext('2d');
    const { naturalWidth: nw, naturalHeight: nh } = img;
    const prev = prevRef.current;
    const trails = trailRef.current;
    const LERP_SPEED = 0.35;

    const interpolated = detections.map((det) => {
      const id = det.track_id;
      const currBbox = det.bbox;
      const prevBbox = prev[id];
      const smoothed = interpolateBbox(prevBbox, currBbox, LERP_SPEED);
      prev[id] = smoothed;

      // Dwell time
      if (!firstSeenRef.current[id]) firstSeenRef.current[id] = Date.now();
      const activeSec = Math.floor((Date.now() - firstSeenRef.current[id]) / 1000);

      // Update trail with center point
      const cx = (smoothed[0] + smoothed[2]) / 2;
      const cy = (smoothed[1] + smoothed[3]) / 2;
      if (!trails[id]) trails[id] = [];
      trails[id].push([cx, cy]);
      if (trails[id].length > 12) trails[id].shift(); // Keep last 12 positions

      return { 
        ...det, 
        bbox: smoothed, 
        activeSec,
        speed: Math.sqrt(Math.pow(det.velocity_x || 0, 2) + Math.pow(det.velocity_y || 0, 2))
      };
    });

    // Clear stale tracks
    const activeIds = new Set(detections.map(d => d.track_id));
    Object.keys(prev).forEach(k => {
      if (!activeIds.has(Number(k))) {
        delete prev[k];
        delete trails[k];
        delete firstSeenRef.current[k];
      }
    });

    drawDetections(ctx, cw, ch, nw, nh, interpolated, trails);
    animRef.current = requestAnimationFrame(animate);
  }, [detections]);

  useEffect(() => {
    animRef.current = requestAnimationFrame(animate);
    return () => cancelAnimationFrame(animRef.current);
  }, [animate]);

  // Count objects by class
  const classCounts = {};
  detections.forEach(d => {
    const cn = d.class_name || 'other';
    classCounts[cn] = (classCounts[cn] || 0) + 1;
  });

  return (
    <div className="camera-panel">
      <div className="panel-header">
        <h2 className="panel-title">
          <span className="live-dot" />
          Live Feed — test_camera
        </h2>
        <span className="det-count">
          {detections.length} object{detections.length !== 1 ? 's' : ''}
        </span>
      </div>

      <div className="feed-wrapper">
        {streamOk ? (
          <>
            <img
              ref={imgRef}
              src={STREAM_URL}
              alt="Live camera feed"
              className="camera-img"
              onError={() => setStreamOk(false)}
              onLoad={() => setStreamOk(true)}
            />
            <canvas ref={canvasRef} className="detection-canvas" />
          </>
        ) : (
          <div className="stream-offline">
            <span className="offline-icon">📷</span>
            <p>Stream offline</p>
            <p className="offline-sub">{STREAM_URL}</p>
            <button className="retry-btn" onClick={() => setStreamOk(true)}>
              Retry
            </button>
          </div>
        )}
      </div>

      {/* Object stats bar */}
      <div className="stats-bar">
        {Object.entries(classCounts).map(([cls, count]) => (
          <div key={cls} className="stat-chip">
            <span className="stat-dot" style={{ background: getColour(cls) }} />
            <span className="stat-label">{cls}</span>
            <span className="stat-count">{count}</span>
          </div>
        ))}
        {detections.length === 0 && (
          <span className="stat-empty">No objects detected</span>
        )}
      </div>

      {/* Detection legend */}
      <div className="legend">
        {Object.entries(COLOURS).map(([cls, col]) => (
          <span key={cls} className="legend-item">
            <span className="legend-dot" style={{ background: col }} />
            {cls}
          </span>
        ))}
        <span className="legend-item">
          <span className="legend-dot" style={{ background: DEFAULT_COLOUR }} />
          other
        </span>
      </div>
    </div>
  );
}
