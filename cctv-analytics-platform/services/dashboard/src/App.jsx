import React, { useState, useEffect } from 'react';
import { fetchEvents } from './api';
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

function SummaryStrip({ detections, events }) {
  const persons = detections.filter(d => d.class_name === 'person').length;
  const vehicles = detections.filter(d =>
    ['car', 'truck', 'bus', 'motorbike'].includes(d.class_name)
  ).length;
  const criticalEvents = events.filter(e =>
    e.severity === 'critical'
  ).length;
  const warningEvents = events.filter(e =>
    e.severity === 'warning'
  ).length;

  return (
    <div className="summary-strip">
      <div className="summary-item summary-persons">
        <span className="summary-icon">👤</span>
        <span className="summary-value">{persons}</span>
        <span className="summary-label">People</span>
      </div>
      <div className="summary-item summary-vehicles">
        <span className="summary-icon">🚗</span>
        <span className="summary-value">{vehicles}</span>
        <span className="summary-label">Vehicles</span>
      </div>
      <div className="summary-item summary-critical">
        <span className="summary-icon">🚨</span>
        <span className="summary-value">{criticalEvents}</span>
        <span className="summary-label">Critical</span>
      </div>
      <div className="summary-item summary-warning">
        <span className="summary-icon">⚠️</span>
        <span className="summary-value">{warningEvents}</span>
        <span className="summary-label">Warnings</span>
      </div>
    </div>
  );
}

function App() {
  const [events, setEvents]   = useState([]);
  const [loading, setLoading] = useState(true);
  const [error, setError]     = useState(null);
  const [clock, setClock]     = useState(new Date());

  const { detections, wsStatus } = useTrackingSocket();

  const loadEvents = async () => {
    try {
      const data = await fetchEvents();
      setEvents(data);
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
            <p className="header-sub">Real-time detection &amp; event monitoring</p>
          </div>
        </div>
        <div className="header-right">
          <StatusBadge status={wsStatus} />
          <span className="header-clock">
            {clock.toLocaleTimeString()}
          </span>
        </div>
      </header>

      {/* Summary strip */}
      <SummaryStrip detections={detections} events={events} />

      <main className="dashboard-main">
        <CameraFeed detections={detections} />
        <EventsPanel events={events} loading={loading} error={error} />
      </main>
    </div>
  );
}

export default App;
