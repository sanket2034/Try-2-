import React, { useState, useEffect, useRef } from 'react';
import CameraFeed   from './components/CameraFeed';
import EventsPanel  from './components/EventsPanel';
import { useTrackingSocket } from './hooks/useTrackingSocket';

function StatusBadge({ status }) {
  return (
    <span className={`ws-status ws-status--${status}`}>
      <span className="ws-dot" />
      {status === 'connected' ? 'LIVE' : status === 'connecting' ? 'CONNECTING…' : 'OFFLINE'}
    </span>
  );
}

function InlineSummary({ detectionsByCamera, events }) {
  let persons = 0;
  let vehicles = 0;

  Object.values(detectionsByCamera || {}).forEach(dets => {
    persons += dets.filter(d => d.class_name === 'person').length;
    vehicles += dets.filter(d =>
      ['car', 'truck', 'bus', 'motorbike'].includes(d.class_name)
    ).length;
  });

  const criticalEvents = events.filter(e => e.severity === 'critical').length;
  const warningEvents = events.filter(e => e.severity === 'warning').length;

  return (
    <div className="header-summary">
      <div className="summary-pill summary-persons">
        <span className="pill-dot"></span>
        <span className="pill-val">{persons}</span>
        <span className="pill-lbl">People</span>
      </div>
      <div className="summary-pill summary-vehicles">
        <span className="pill-dot"></span>
        <span className="pill-val">{vehicles}</span>
        <span className="pill-lbl">Vehicles</span>
      </div>
      <div className="summary-pill summary-critical">
        <span className="pill-dot"></span>
        <span className="pill-val">{criticalEvents}</span>
        <span className="pill-lbl">Critical</span>
      </div>
      <div className="summary-pill summary-warning">
        <span className="pill-dot"></span>
        <span className="pill-val">{warningEvents}</span>
        <span className="pill-lbl">Warnings</span>
      </div>
    </div>
  );
}

function App() {
  const [events, setEvents]   = useState([]);
  const [loading, setLoading] = useState(true);
  const [error, setError]     = useState(null);
  const [clock, setClock]     = useState(new Date());

  const [viewMode, setViewMode] = useState('single');
  const [selectedCamera, setSelectedCamera] = useState('test_camera');

  const cameras = ['test_camera', 'camera_2', 'camera_3'];

  // Stable map of event_id/id -> event object to deduplicate across polls
  const eventMapRef = useRef(new Map());
  // Cursor: only fetch events newer than this timestamp (ISO string)
  const sinceRef    = useRef(null);

  const { detectionsByCamera, wsStatus } = useTrackingSocket();

  const loadEvents = async () => {
    try {
      const url = sinceRef.current
        ? `${import.meta.env.VITE_API_URL || 'http://localhost:8000'}/events?limit=50&since=${encodeURIComponent(sinceRef.current)}`
        : `${import.meta.env.VITE_API_URL || 'http://localhost:8000'}/events?limit=50`;

      const res = await fetch(url);
      if (!res.ok) throw new Error('Failed to fetch events');
      const data = await res.json();

      if (data.length > 0) {
        let changed = false;
        data.forEach(evt => {
          const key = evt.event_id || String(evt.id);
          if (!eventMapRef.current.has(key)) {
            eventMapRef.current.set(key, evt);
            changed = true;
          }
        });

        if (changed) {
          // Update cursor to the most recent timestamp seen
          sinceRef.current = data[0].timestamp;
          // Rebuild array sorted newest-first, capped at 100 entries
          const sorted = Array.from(eventMapRef.current.values())
            .sort((a, b) => new Date(b.timestamp) - new Date(a.timestamp))
            .slice(0, 100);
          setEvents(sorted);
        }
      }
      setError(null);
    } catch (err) {
      setError('Failed to connect to backend API');
      console.error(err);
    } finally {
      setLoading(false);
    }
  };

  useEffect(() => {
    loadEvents();
    const evtInterval = setInterval(loadEvents, 5000);
    const clkInterval = setInterval(() => setClock(new Date()), 1000);
    return () => { clearInterval(evtInterval); clearInterval(clkInterval); };
  }, []);

  return (
    <div className="dashboard-container">
      <header className="dashboard-header">
        <div className="header-left">
          <div className="header-logo">
            <span className="logo-icon">⬡</span>
          </div>
          <div>
            <h1 className="header-title">CCTV AI Analytics</h1>
            <p className="header-sub">Real-time edge security panel</p>
          </div>
        </div>

        <div className="header-center">
          <div className="view-modes-toggle">
            <button 
              className={`toggle-btn ${viewMode === 'single' ? 'active' : ''}`}
              onClick={() => setViewMode('single')}
            >
              Single Feed
            </button>
            <button 
              className={`toggle-btn ${viewMode === 'grid' ? 'active' : ''}`}
              onClick={() => setViewMode('grid')}
            >
              Grid View (3 Streams)
            </button>
          </div>
        </div>

        <div className="header-right">
          <InlineSummary detectionsByCamera={detectionsByCamera} events={events} />
          <div className="header-divider" />
          <StatusBadge status={wsStatus} />
          <span className="header-clock">
            {clock.toLocaleTimeString([], { hour: '2-digit', minute: '2-digit', second: '2-digit', hour12: false })}
          </span>
        </div>
      </header>

      <main className="dashboard-main">
        {viewMode === 'single' ? (
          <CameraFeed 
            cameraId={selectedCamera} 
            detections={detectionsByCamera[selectedCamera] || []} 
            cameras={cameras}
            selectedCamera={selectedCamera}
            onCameraChange={setSelectedCamera}
          />
        ) : (
          <div className="camera-grid">
            {cameras.map(camId => (
              <CameraFeed 
                key={camId} 
                cameraId={camId} 
                detections={detectionsByCamera[camId] || []} 
              />
            ))}
          </div>
        )}
        <EventsPanel events={events} loading={loading} error={error} />
      </main>
    </div>
  );
}

export default App;
