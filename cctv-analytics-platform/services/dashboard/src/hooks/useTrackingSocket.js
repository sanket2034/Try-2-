import { useState, useEffect, useRef, useCallback } from 'react';

// Derive WebSocket URL from the API URL env var so this works in any deployment.
// Falls back to localhost:8000 for local development.
const _apiUrl = import.meta.env.VITE_API_URL || 'http://localhost:8000';
const WS_URL = _apiUrl.replace(/^http/, 'ws') + '/ws/tracking';
const RECONNECT_BASE_MS = 1000;
const RECONNECT_MAX_MS = 16000;

/**
 * Subscribes to ws://localhost:8000/ws/tracking.
 * Backend now sends one message per frame with all tracks batched:
 *   { frame_id, timestamp, tracks: [{ track_id, class_name, confidence, bbox }] }
 *
 * Returns:
 *   detections  – Array of track objects for the latest frame
 *   wsStatus    – 'connecting' | 'connected' | 'disconnected'
 */
export function useTrackingSocket() {
  const [detectionsByCamera, setDetectionsByCamera] = useState({});
  const [wsStatus, setWsStatus] = useState('disconnected');

  const wsRef = useRef(null);
  const reconnectDelay = useRef(RECONNECT_BASE_MS);
  const reconnectTimer = useRef(null);
  const unmounted = useRef(false);

  const connect = useCallback(() => {
    if (unmounted.current) return;
    setWsStatus('connecting');

    const ws = new WebSocket(WS_URL);
    wsRef.current = ws;

    ws.onopen = () => {
      reconnectDelay.current = RECONNECT_BASE_MS;
      setWsStatus('connected');
    };

    ws.onmessage = (event) => {
      try {
        const msg = JSON.parse(event.data);
        const camId = msg.camera_id || 'test_camera';
        setDetectionsByCamera(prev => ({
          ...prev,
          [camId]: msg.tracks || []
        }));
      } catch {
        // ignore unparseable frames
      }
    };

    const scheduleReconnect = () => {
      if (unmounted.current) return;
      setWsStatus('disconnected');
      reconnectTimer.current = setTimeout(() => {
        reconnectDelay.current = Math.min(
          reconnectDelay.current * 2,
          RECONNECT_MAX_MS
        );
        connect();
      }, reconnectDelay.current);
    };

    ws.onclose = scheduleReconnect;
    ws.onerror = () => ws.close();
  }, []);

  useEffect(() => {
    unmounted.current = false;
    connect();
    return () => {
      unmounted.current = true;
      clearTimeout(reconnectTimer.current);
      wsRef.current?.close();
    };
  }, [connect]);

  return { 
    detections: detectionsByCamera['test_camera'] || [], 
    detectionsByCamera, 
    wsStatus 
  };
}
