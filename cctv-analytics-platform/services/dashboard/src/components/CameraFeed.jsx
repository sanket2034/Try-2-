import React, { useRef, useEffect, useState, useCallback } from 'react';

/** Known video source dimensions — MJPEG stream frame size */
const NATIVE_W = 1920;
const NATIVE_H = 1080;

/** Detection colour by class_name */
const COLOURS = {
  person:    '#10b981', // green
  car:       '#3b82f6', // blue
  truck:     '#f97316', // orange
  bus:       '#eab308', // yellow
  motorbike: '#ec4899', // pink
  helmet:    '#f59e0b', // amber
  vest:      '#10b981', // emerald
  fire:      '#ef4444', // red
  smoke:     '#64748b', // slate
};
const DEFAULT_COLOUR = '#8b5cf6';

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
  ctx.lineWidth = 1.5;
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
  ctx.arc(offsetX + last[0] * scaleX, offsetY + last[1] * scaleY, 2.5, 0, Math.PI * 2);
  ctx.fill();
}

/**
 * Compute letterbox offsets and scales so canvas bbox coords map correctly
 */
function computeLetterbox(cw, ch, nw, nh) {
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

  return {
    scaleX: renderWidth / nw,
    scaleY: renderHeight / nh,
    offsetX,
    offsetY,
  };
}

/**
 * Draw all detections on the canvas with smooth interpolated boxes and trails.
 */
function drawDetections(ctx, cw, ch, nw, nh, interpolated, trails) {
  ctx.clearRect(0, 0, cw, ch);
  if (!nw || !nh || !cw || !ch) return;
  if (interpolated.length === 0) return;

  const { scaleX, scaleY, offsetX, offsetY } = computeLetterbox(cw, ch, nw, nh);

  // Draw trails first (behind boxes)
  Object.entries(trails).forEach(([tid, trail]) => {
    const det = interpolated.find(d => String(d.track_id) === tid);
    const colour = det ? getColour(det.class_name) : '#666';
    drawTrail(ctx, trail, colour + '60', offsetX, offsetY, scaleX, scaleY);
  });

  ctx.font = '600 11px Inter, system-ui, sans-serif';

  // Draw bounding boxes
  interpolated.forEach((det) => {
    const bbox = det.bbox;
    if (!bbox || bbox.length < 4) return;

    const [x1, y1, x2, y2] = bbox;
    const bx = offsetX + (x1 * scaleX);
    const by = offsetY + (y1 * scaleY);
    const bw = (x2 - x1) * scaleX;
    const bh = (y2 - y1) * scaleY;

    if (bw < 4 || bh < 4) return; // skip invisible boxes

    const colour = getColour(det.class_name);
    const label = `${det.class_name ? det.class_name.charAt(0).toUpperCase() + det.class_name.slice(1) : 'Unknown'} #${det.track_id}`;

    // Glow effect
    ctx.shadowColor = colour;
    ctx.shadowBlur = 4;

    // Outer thin box
    ctx.strokeStyle = colour;
    ctx.lineWidth = 1.5;
    ctx.beginPath();
    ctx.roundRect(bx, by, bw, bh, 3);
    ctx.stroke();
    ctx.shadowBlur = 0;

    // Corner accents for premium look
    const accentLen = Math.min(bw, bh, 16) * 0.4;
    ctx.strokeStyle = colour;
    ctx.lineWidth = 2.5;
    // top-left
    ctx.beginPath(); ctx.moveTo(bx, by + accentLen); ctx.lineTo(bx, by); ctx.lineTo(bx + accentLen, by); ctx.stroke();
    // top-right
    ctx.beginPath(); ctx.moveTo(bx + bw - accentLen, by); ctx.lineTo(bx + bw, by); ctx.lineTo(bx + bw, by + accentLen); ctx.stroke();
    // bottom-left
    ctx.beginPath(); ctx.moveTo(bx, by + bh - accentLen); ctx.lineTo(bx, by + bh); ctx.lineTo(bx + accentLen, by + bh); ctx.stroke();
    // bottom-right
    ctx.beginPath(); ctx.moveTo(bx + bw - accentLen, by + bh); ctx.lineTo(bx + bw, by + bh); ctx.lineTo(bx + bw, by + bh - accentLen); ctx.stroke();

    // Label background
    const labelWidth = ctx.measureText(label).width;
    const tagH = 18;
    const tagY = by > tagH + 4 ? by - tagH - 2 : by + 2;

    ctx.fillStyle = colour;
    ctx.globalAlpha = 0.9;
    ctx.beginPath();
    ctx.roundRect(bx - 0.75, tagY, labelWidth + 10, tagH, 3);
    ctx.fill();
    ctx.globalAlpha = 1;

    // Label text
    ctx.fillStyle = '#ffffff';
    ctx.fillText(label, bx + 5, tagY + 12);
  });
}

export default function CameraFeed({ cameraId = 'test_camera', detections, cameras, selectedCamera, onCameraChange }) {
  const STREAM_URL = `${import.meta.env.VITE_API_URL || 'http://localhost:8000'}/stream/camera/${cameraId}`;
  const wrapperRef = useRef(null);
  const imgRef     = useRef(null);
  const canvasRef  = useRef(null);
  const prevRef    = useRef({});      // track_id -> prev bbox
  const trailRef   = useRef({});      // track_id -> [[cx,cy], ...]
  const firstSeenRef = useRef({});    // track_id -> timestamp (ms)
  const animRef    = useRef(null);
  const retryRef   = useRef(null);
  const [streamOk, setStreamOk] = useState(true);
  const [nativeDimensions, setNativeDimensions] = useState({ w: 1920, h: 1080 });

  // Auto-retry when stream goes offline — try reconnecting every 5 seconds
  useEffect(() => {
    if (!streamOk) {
      retryRef.current = setTimeout(() => setStreamOk(true), 5000);
    }
    return () => clearTimeout(retryRef.current);
  }, [streamOk]);

  // Cache last-known detections for animation loop
  const detectionsRef = useRef(detections);
  useEffect(() => { detectionsRef.current = detections; }, [detections]);

  const animate = useCallback(() => {
    const canvas = canvasRef.current;
    const wrapper = wrapperRef.current;
    if (!canvas || !wrapper) {
      animRef.current = requestAnimationFrame(animate);
      return;
    }

    // Sync canvas physical size to wrapper DOM size
    const rect = wrapper.getBoundingClientRect();
    const cw = Math.round(rect.width);
    const ch = Math.round(rect.height);

    if (cw < 4 || ch < 4) {
      animRef.current = requestAnimationFrame(animate);
      return;
    }

    if (canvas.width !== cw || canvas.height !== ch) {
      canvas.width  = cw;
      canvas.height = ch;
    }

    const ctx = canvas.getContext('2d');
    const dets = detectionsRef.current;
    const prev   = prevRef.current;
    const trails = trailRef.current;
    const LERP_SPEED = 0.45;

    const interpolated = dets.map((det) => {
      const id = det.track_id;
      const currBbox = det.bbox;  // already [x1,y1,x2,y2] in native coords
      const prevBbox = prev[id];
      const smoothed = interpolateBbox(prevBbox, currBbox, LERP_SPEED);
      prev[id] = smoothed;

      // Dwell time
      if (!firstSeenRef.current[id]) firstSeenRef.current[id] = Date.now();
      const activeSec = Math.floor((Date.now() - firstSeenRef.current[id]) / 1000);

      // Update trail with center point (in native coords)
      const cx = (smoothed[0] + smoothed[2]) / 2;
      const cy = (smoothed[1] + smoothed[3]) / 2;
      if (!trails[id]) trails[id] = [];
      trails[id].push([cx, cy]);
      if (trails[id].length > 12) trails[id].shift();

      return {
        ...det,
        bbox: smoothed,
        activeSec,
        speed: Math.sqrt(Math.pow(det.velocity_x || 0, 2) + Math.pow(det.velocity_y || 0, 2)),
      };
    });

    // Clear stale track state
    const activeIds = new Set(dets.map(d => d.track_id));
    Object.keys(prev).forEach(k => {
      if (!activeIds.has(Number(k))) {
        delete prev[k];
        delete trails[k];
        delete firstSeenRef.current[k];
      }
    });

    // Use dynamic native dimensions of the camera feed
    drawDetections(ctx, cw, ch, nativeDimensions.w, nativeDimensions.h, interpolated, trails);
    animRef.current = requestAnimationFrame(animate);
  }, [nativeDimensions, cameraId]); // stable: no deps, uses refs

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
        <div className="panel-header-left">
          <span className="live-dot" />
          {cameras ? (
            <select 
              value={selectedCamera} 
              onChange={(e) => onCameraChange(e.target.value)}
              className="camera-select-inline"
            >
              {cameras.map(cam => (
                <option key={cam} value={cam}>
                  {cam === 'test_camera' ? 'Camera 1 (test_camera)' : cam === 'camera_2' ? 'Camera 2 (camera_2)' : 'Camera 3 (camera_3)'}
                </option>
              ))}
            </select>
          ) : (
            <h2 className="panel-title-text">
              {cameraId === 'test_camera' ? 'Camera 1 (test_camera)' : cameraId === 'camera_2' ? 'Camera 2 (camera_2)' : 'Camera 3 (camera_3)'}
            </h2>
          )}
        </div>
        <span className="det-count">
          {detections.length} target{detections.length !== 1 ? 's' : ''}
        </span>
      </div>

      <div className="feed-wrapper" ref={wrapperRef}>
        {streamOk ? (
          <>
            <img
              ref={imgRef}
              src={STREAM_URL}
              alt="Live camera feed"
              className="camera-img"
              onError={() => setStreamOk(false)}
              onLoad={(e) => {
                setStreamOk(true);
                if (e.target.naturalWidth && e.target.naturalHeight) {
                  setNativeDimensions({ w: e.target.naturalWidth, h: e.target.naturalHeight });
                }
              }}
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

        {/* HUD stats overlay */}
        {detections.length > 0 && (
          <div className="feed-hud-stats">
            {Object.entries(classCounts).map(([cls, count]) => (
              <div key={cls} className="hud-stat-chip">
                <span className="hud-stat-dot" style={{ background: getColour(cls) }} />
                <span className="hud-stat-label">{cls}</span>
                <span className="hud-stat-count">{count}</span>
              </div>
            ))}
          </div>
        )}
      </div>
    </div>
  );
}
