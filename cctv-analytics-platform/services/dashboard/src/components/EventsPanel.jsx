import React from 'react';

const EVENT_ICONS = {
  ZONE_ENTRY: '🚪',
  ZONE_EXIT: '🚶',
  LINE_CROSSING: '🚷',
  WRONG_WAY: '🚫',
  LOITERING: '⏳',
  CROWD_FORMATION: '👥',
  SPEED_VIOLATION: '⚡',
  OBJECT_REMOVED: '📦',
  PPE_VIOLATION: '🪖',
  FIRE_VIOLATION: '🔥'
};

function getSeverityClass(severity = '') {
  const s = severity.toLowerCase();
  if (s === 'critical') return 'severity-critical';
  if (s === 'warning')  return 'severity-warning';
  return 'severity-info';
}

function timeAgo(ts) {
  // Handle both ISO strings and unix timestamps
  let date;
  if (typeof ts === 'number') {
    date = new Date(ts * 1000);
  } else {
    date = new Date(ts);
  }
  const diff = (Date.now() - date.getTime()) / 1000;
  if (diff < 0) return 'just now';
  if (diff < 60) return `${Math.floor(diff)}s ago`;
  if (diff < 3600) return `${Math.floor(diff / 60)}m ago`;
  return `${Math.floor(diff / 3600)}h ago`;
}

function formatEventType(type) {
  return (type || '').replace(/_/g, ' ');
}

export default function EventsPanel({ events, loading, error }) {
  const lastEventId = React.useRef(null);

  // Play a subtle notification sound for critical events
  const playAlert = React.useCallback(() => {
    try {
      const ctx = new (window.AudioContext || window.webkitAudioContext)();
      const osc = ctx.createOscillator();
      const gain = ctx.createGain();
      osc.type = 'sine';
      osc.frequency.setValueAtTime(880, ctx.currentTime);
      gain.gain.setValueAtTime(0.1, ctx.currentTime);
      gain.gain.exponentialRampToValueAtTime(0.0001, ctx.currentTime + 0.5);
      osc.connect(gain);
      gain.connect(ctx.destination);
      osc.start();
      osc.stop(ctx.currentTime + 0.5);
    } catch (e) { console.warn('Audio alert failed:', e); }
  }, []);

  React.useEffect(() => {
    if (events.length > 0) {
      const latest = events[0];
      if (latest.event_id !== lastEventId.current) {
        lastEventId.current = latest.event_id;
        if (latest.severity === 'critical') {
          playAlert();
        }
      }
    }
  }, [events, playAlert]);

  return (
    <div className="events-panel">
      <div className="panel-header">
        <h2 className="panel-title">🛡️ Security Events</h2>
        <div className="panel-header-right">
          <span className="event-count-badge">{events.length}</span>
          {loading && <div className="loader small" />}
        </div>
      </div>

      {error && <div className="error-banner">{error}</div>}

      <div className="events-list">
        {events.map((event, idx) => (
          <div
            key={event.event_id || event.id || idx}
            className={`event-card ${getSeverityClass(event.severity)} ${
              idx === 0 && event.severity === 'critical' ? 'animate-pulse-critical' : ''
            }`}
            style={{ animationDelay: `${idx * 40}ms` }}
          >
            <div className="event-card-icon">
              {EVENT_ICONS[event.event_type] || '📋'}
            </div>
            <div className="event-card-body">
              <div className="event-card-top">
                <span className="event-type-label">
                  {formatEventType(event.event_type)}
                </span>
                <span className={`severity-pill ${getSeverityClass(event.severity)}`}>
                  {(event.severity || 'info').toUpperCase()}
                </span>
              </div>
              <p className="event-card-desc">{event.description}</p>
              <div className="event-card-meta">
                <span className="event-camera">📷 {event.camera_id}</span>
                <span className="event-time" title={new Date(
                  typeof event.timestamp === 'number' ? event.timestamp * 1000 : event.timestamp
                ).toLocaleString()}>
                  {timeAgo(event.timestamp)}
                </span>
              </div>
            </div>
          </div>
        ))}
        {events.length === 0 && !loading && !error && (
          <div className="events-empty">
            <span className="empty-icon">🔍</span>
            <p>No events detected yet</p>
            <p className="empty-sub">Monitoring is active — events will appear here</p>
          </div>
        )}
      </div>
    </div>
  );
}
