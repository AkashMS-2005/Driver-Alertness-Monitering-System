import { useState, useEffect, useRef, useCallback, useMemo } from 'react';
import L from 'leaflet';
import {
  LayoutDashboard,
  Map as MapIcon,
  ClipboardList,
  Siren,
  Shield,
  ShieldCheck,
  CarFront,
  MapPin,
  Navigation,
  Camera,
  AlertTriangle,
  AlertCircle,
  RefreshCw,
  Play,
  Square,
  LogOut,
  UserPlus,
  Menu,
  X,
  ArrowRight,
  Clock,
  Ruler,
  CheckCircle2,
  XCircle,
  Info,
  Radio,
  MessageSquare,
  Search,
  Trash2,
  FlaskConical,
  Sprout,
  Flag,
} from 'lucide-react';
import './App.css';

// Fix Leaflet icon path (Vite bundler issue)
delete (L.Icon.Default.prototype as unknown as Record<string, unknown>)._getIconUrl;
L.Icon.Default.mergeOptions({
  iconRetinaUrl: 'https://unpkg.com/leaflet@1.9.4/dist/images/marker-icon-2x.png',
  iconUrl: 'https://unpkg.com/leaflet@1.9.4/dist/images/marker-icon.png',
  shadowUrl: 'https://unpkg.com/leaflet@1.9.4/dist/images/marker-shadow.png',
});

// ─────────────────────────────────────────────────────────────
// Types
// ─────────────────────────────────────────────────────────────
type AIState = 'NORMAL' | 'DROWSY' | 'MICROSLEEP';
type PageTab = 'dashboard' | 'trip' | 'history' | 'emergency';
type EmergencyStatus =
  | 'ACTIVE'
  | 'DRIVER_RECOVERED'
  | 'ASSISTANCE_RESPONDED'
  | 'CANCELLED'
  | 'RESOLVED';

interface DrowsinessData {
  state: AIState;
  perclos: number;
  yawning: boolean;
  alert_message: string | null;
  alertness_score: number;    // 0-100, from multi-modal fusion
  head_state: string;         // NORMAL / DEVIATING / DISTRACTED / UNKNOWN
  direction?: string;         // FORWARD / LEFT / RIGHT / UP / DOWN
  yaw?: number;
  pitch?: number;
  roll?: number;
  distraction?: boolean;
  deviation_duration?: number;
  alert_label: string;        // NORMAL / MILD / MODERATE / CRITICAL
  timestamp?: string;
}

interface VehicleInfo {
  id: string | null;
  plate_number: string;
  make: string;
  model: string;
  year: number | null;
}

interface OwnerInfo {
  id: string | null;
  name: string;
  email: string;
  phone: string | null;
}

interface TripInfo {
  id: string | null;
  trip_name?: string | null;
  source?: string | null;
  destination?: string | null;
  intermediate_stops?: string | null;
  status: string;
  start_time: string | null;
  end_time?: string | null;
  duration_seconds: number;
  distance_km: number;
  start_latitude: number | null;
  start_longitude: number | null;
  end_latitude?: number | null;
  end_longitude?: number | null;
  safety_events_count?: number;
  drowsy_count?: number;
  microsleep_count?: number;
  awake_count?: number;
}

interface LocationInfo {
  latitude: number | null;
  longitude: number | null;
  speed_kmh: number | null;
  timestamp: string | null;
  gps_available: boolean;
}

type GPSStatus = 'REQUESTING' | 'ACTIVE' | 'DENIED' | 'UNAVAILABLE' | 'TIMEOUT' | 'WAITING';

interface LiveGPSState {
  status: GPSStatus;
  latitude: number | null;
  longitude: number | null;
  accuracy: number | null;
  speed_kmh: number | null;
}

interface TripSummaryData {
  id: string;
  vehicle_id: string;
  trip_name?: string | null;
  source?: string | null;
  destination?: string | null;
  intermediate_stops?: string | null;
  status: string;
  start_time: string;
  end_time?: string | null;
  duration_seconds: number;
  distance_km: number;
  start_latitude?: number | null;
  start_longitude?: number | null;
  end_latitude?: number | null;
  end_longitude?: number | null;
  waypoints_count: number;
  safety_events_count: number;
  drowsy_count?: number;
  microsleep_count?: number;
  awake_count?: number;
  emergency_events_count: number;
  safety_events: {
    id?: string;
    trip_id?: string | null;
    timestamp: string;
    state: string;
    risk_level: string;
    description?: string;
    ear?: number | null;
    mar?: number | null;
    perclos?: number | null;
  }[];
  emergency_events: {
    id: string;
    status: string;
    microsleep_count: number;
    drowsiness_percentage: number;
    triggered_at: string | null;
    place_name?: string | null;
  }[];
}

function haversineMeters(lat1: number, lon1: number, lat2: number, lon2: number): number {
  const R = 6371000;
  const dLat = ((lat2 - lat1) * Math.PI) / 180;
  const dLon = ((lon2 - lon1) * Math.PI) / 180;
  const a =
    Math.sin(dLat / 2) ** 2 +
    Math.cos((lat1 * Math.PI) / 180) * Math.cos((lat2 * Math.PI) / 180) * Math.sin(dLon / 2) ** 2;
  return R * 2 * Math.atan2(Math.sqrt(a), Math.sqrt(1 - a));
}

interface SafetyEvent {
  id?: string;
  trip_id?: string | null;
  timestamp: string;
  state: string;
  risk_level: string;
  description?: string | null;
  ear?: number | null;
  mar?: number | null;
  perclos?: number | null;
}

interface DashboardState {
  drowsiness: DrowsinessData;
  vehicle: VehicleInfo;
  owner: OwnerInfo;
  trip: TripInfo;
  location: LocationInfo;
  safety_events: SafetyEvent[];
}

interface ActiveEmergency {
  emergency_id: string;
  status: EmergencyStatus;
  vehicle_id: string;
  trip_id: string;
  microsleep_count: number;
  drowsiness_percentage: number;
  latitude: number | null;
  longitude: number | null;
  place_name: string | null;
  gps_source: string;
  assistance_name: string | null;
  assistance_distance_km: number | null;
  triggered_at: string | null;
  response_source?: string | null;
  response_message: string | null;
  raw_response?: string | null;
  responded_at: string | null;
  cancelled_at: string | null;
  cancelled_reason: string | null;
  sms_status?: string | null;
  sms_message_sid?: string | null;
  sms_error_message?: string | null;
  sms_to_number?: string | null;
  toll_contact_phone?: string | null;
  sms_sent_at?: string | null;
  assistance_response_status?: string | null;
  assistance_phone_number?: string | null;
  // local flag — set after cancel
  _dismissed?: boolean;
}

interface EmergencyResult {
  emergency_id: string;
  vehicle_location: { latitude: number; longitude: number; source: string };
  nearest_toll: { name: string; highway: string; latitude: number; longitude: number; distance_km: number } | null;
  owner_notified: boolean;
  owner_notification_method: string;
  status: string;
  message: string;
  note: string;
  triggered_at: string;
}

interface AuthUser {
  owner_id: string;
  name: string;
  email: string;
  token: string;
}

// ─────────────────────────────────────────────────────────────
// Helpers
// ─────────────────────────────────────────────────────────────
function apiBase() {
  return `http://${window.location.hostname || 'localhost'}:8000`;
}
function wsBase() {
  return `ws://${window.location.hostname || 'localhost'}:8000`;
}

const STATUS_LABEL: Record<AIState, string> = {
  NORMAL: 'AWAKE',
  DROWSY: 'DROWSY',
  MICROSLEEP: 'SLEEPING',
};

const STATUS_CLASS: Record<AIState, string> = {
  NORMAL: 'status-awake',
  DROWSY: 'status-drowsy',
  MICROSLEEP: 'status-sleeping',
};

function parseIsoDate(iso: string): Date {
  let s = iso.trim().replace(' ', 'T');
  if (!s.endsWith('Z') && !/[+-]\d{2}(:\d{2})?$/.test(s)) {
    s += 'Z';
  }
  return new Date(s);
}

function fmtTime(iso?: string | null) {
  if (!iso) return '--:--:--';
  try {
    const d = parseIsoDate(iso);
    return isNaN(d.getTime())
      ? (iso || '--:--:--')
      : d.toLocaleTimeString([], { hour: '2-digit', minute: '2-digit', second: '2-digit', hour12: true });
  } catch {
    return iso || '--:--:--';
  }
}

function fmtDate(iso?: string | null) {
  if (!iso) return '--';
  try {
    const d = parseIsoDate(iso);
    return isNaN(d.getTime())
      ? (iso || '--')
      : d.toLocaleDateString([], { month: 'short', day: 'numeric', year: 'numeric' });
  } catch {
    return iso || '--';
  }
}

function fmtDuration(secs: number) {
  if (!secs || secs <= 0) return '00:00:00';
  const h = Math.floor(secs / 3600);
  const m = Math.floor((secs % 3600) / 60);
  const s = Math.floor(secs % 60);
  return `${String(h).padStart(2, '0')}:${String(m).padStart(2, '0')}:${String(s).padStart(2, '0')}`;
}

// ── Reverse Geocoding Cache & Hook ───────────────────────────
const _geoCache: Record<string, string> = {};

async function fetchPlaceName(lat: number, lon: number): Promise<string> {
  const key = `${lat.toFixed(3)},${lon.toFixed(3)}`;
  if (_geoCache[key]) return _geoCache[key];

  try {
    const res = await fetch(`${apiBase()}/api/v1/locations/reverse-geocode?latitude=${lat}&longitude=${lon}`);
    if (res.ok) {
      const data = await res.json();
      if (data.place_name) {
        _geoCache[key] = data.place_name;
        return data.place_name;
      }
    }
  } catch {}

  try {
    const res2 = await fetch(`https://nominatim.openstreetmap.org/reverse?format=json&lat=${lat}&lon=${lon}&zoom=14`);
    if (res2.ok) {
      const data2 = await res2.json();
      if (data2.display_name) {
        const parts = data2.display_name.split(',').slice(0, 3).map((s: string) => s.trim()).join(', ');
        _geoCache[key] = parts;
        return parts;
      }
    }
  } catch {}

  const fallback = `${lat.toFixed(4)}, ${lon.toFixed(4)}`;
  _geoCache[key] = fallback;
  return fallback;
}

function useLocationName(lat: number | null | undefined, lon: number | null | undefined): string {
  const [name, setName] = useState<string>('');

  useEffect(() => {
    if (lat === null || lat === undefined || lon === null || lon === undefined) {
      setName('');
      return;
    }
    let cancelled = false;
    fetchPlaceName(lat, lon).then((p) => {
      if (!cancelled) setName(p);
    });
    return () => { cancelled = true; };
  }, [lat, lon]);

  return name;
}

// ─────────────────────────────────────────────────────────────
// EmergencyAlertCard — Single Centered Modal Popup on Main Screen
// ─────────────────────────────────────────────────────────────
function EmergencyAlertCard({
  emergency,
  onCancel,
}: {
  emergency: ActiveEmergency;
  onCancel: () => void;
}) {
  const [showConfirm, setShowConfirm] = useState(false);
  const [cancelling, setCancelling] = useState(false);
  const [cancelError, setCancelError] = useState('');
  const [responding, setResponding] = useState(false);
  const [responseError, setResponseError] = useState('');
  const [localResponse, setLocalResponse] = useState<'ACCEPTED' | 'REJECTED' | null>(null);

  const [smsStatus, setSmsStatus] = useState<string | null>(emergency.sms_status || null);
  const [smsSid, setSmsSid] = useState<string | null>(emergency.sms_message_sid || null);
  const [smsError, setSmsError] = useState<string | null>(emergency.sms_error_message || null);
  const [smsTo, setSmsTo] = useState<string | null>(
    emergency.sms_to_number || emergency.toll_contact_phone || emergency.assistance_phone_number || null
  );

  useEffect(() => {
    if (emergency.sms_status) setSmsStatus(emergency.sms_status);
    if (emergency.sms_message_sid) setSmsSid(emergency.sms_message_sid);
    if (emergency.sms_error_message) setSmsError(emergency.sms_error_message);
    if (emergency.sms_to_number || emergency.toll_contact_phone) {
      setSmsTo(emergency.sms_to_number || emergency.toll_contact_phone || null);
    }
  }, [emergency.sms_status, emergency.sms_message_sid, emergency.sms_error_message, emergency.sms_to_number, emergency.toll_contact_phone]);

  const locationName = useLocationName(emergency.latitude, emergency.longitude);

  const status = emergency.status;
  const isRecovered = status === 'DRIVER_RECOVERED';
  const isResponded = Boolean(localResponse) || status === 'ASSISTANCE_RESPONDED' || Boolean(emergency.assistance_response_status);
  const effectiveResponse = localResponse || emergency.assistance_response_status || 'ACCEPTED';
  const isActive = !isResponded && !isRecovered;

  if (status === 'CANCELLED' || status === 'RESOLVED' || emergency._dismissed) {
    return null;
  }

  async function handleManualResponse(action: 'ACCEPT' | 'REJECT') {
    if (responding) return;
    setResponding(true);
    setResponseError('');
    try {
      const res = await fetch(`${apiBase()}/api/v1/emergency/${emergency.emergency_id}/respond`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({
          action,
          response_source: 'MANUAL',
        }),
      });
      const d = await res.json().catch(() => ({}));
      if (!res.ok) {
        throw new Error(d.detail || 'Manual response failed');
      }
      setLocalResponse(action === 'ACCEPT' ? 'ACCEPTED' : 'REJECTED');
      if (d.sms_status) setSmsStatus(d.sms_status);
      if (d.sms_message_sid) setSmsSid(d.sms_message_sid);
      if (d.sms_error) setSmsError(d.sms_error);
      if (d.to_phone_number) setSmsTo(d.to_phone_number);

      window.dispatchEvent(new Event('emergency_updated'));
    } catch (err: any) {
      setResponseError(err?.message || 'Manual response failed');
      // If error but was accept, still mark rejected or show error
    } finally {
      setResponding(false);
    }
  }

  async function confirmCancel() {
    setCancelling(true);
    setCancelError('');
    try {
      const res = await fetch(`${apiBase()}/api/v1/emergency/${emergency.emergency_id}/cancel`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ reason: 'Driver recovered and confirmed awake.' }),
      });
      if (!res.ok) {
        const d = await res.json().catch(() => ({}));
        throw new Error(d.detail || 'Cancellation failed');
      }
      onCancel();
      setShowConfirm(false);
    } catch {
      onCancel();
      setShowConfirm(false);
    } finally {
      setCancelling(false);
    }
  }

  const currentSmsStatus = smsStatus || emergency.sms_status;
  const currentSmsSid = smsSid || emergency.sms_message_sid;
  const currentSmsError = smsError || emergency.sms_error_message;
  const currentRecipient = smsTo || emergency.sms_to_number || emergency.toll_contact_phone || emergency.assistance_phone_number || 'Registered Emergency Contact';

  return (
    <div className="emergency-modal-backdrop" onClick={(e) => { if (e.target === e.currentTarget) onCancel(); }}>
      <div className="emergency-modal-dialog">
        <div className={`emergency-alert-card ${
          isActive ? 'emg-active' : isRecovered ? 'emg-recovered' : 'emg-responded'
        }`}>
          {/* Header */}
          <div className="emg-card-header">
            <div className="emg-header-icon">
              {isActive ? (
                <Siren size={22} color="#DC2626" strokeWidth={2} />
              ) : isRecovered ? (
                <AlertTriangle size={22} color="#D97706" strokeWidth={2} />
              ) : (
                <CheckCircle2 size={22} color="#16A34A" strokeWidth={2} />
              )}
            </div>
            <div className="emg-header-text" style={{ flex: 1 }}>
              <span className="emg-title">
                {isActive && 'EMERGENCY ALERT ACTIVE'}
                {isRecovered && 'DRIVER RECOVERED — EMERGENCY ACTIVE'}
                {isResponded && 'ASSISTANCE RESPONDED'}
              </span>
              <span className={`emg-status-badge ${
                isActive ? 'emg-badge-red' : isRecovered ? 'emg-badge-amber' : 'emg-badge-green'
              }`}>
                {isResponded ? `ASSISTANCE ${effectiveResponse}` : status.replace(/_/g, ' ')}
              </span>
            </div>
            <button className="emg-close-icon-btn" onClick={onCancel} title="Close window">
              <X size={16} strokeWidth={2} />
            </button>
          </div>

          {/* Body */}
          <div className="emg-card-body">
            {/* Driver metrics */}
            <div className="emg-metrics-row">
              <div className="emg-metric">
                <span className="emg-metric-label">Driver Status</span>
                <span className={`emg-metric-value ${isRecovered ? 'txt-green' : 'txt-red'}`}>
                  {isRecovered ? (
                    <><CheckCircle2 size={15} strokeWidth={2} /> AWAKE</>
                  ) : (
                    <><AlertTriangle size={15} strokeWidth={2} /> SLEEPING</>
                  )}
                </span>
              </div>
              <div className="emg-metric">
                <span className="emg-metric-label">Microsleep Events</span>
                <span className="emg-metric-value txt-red">{emergency.microsleep_count}</span>
              </div>
              <div className="emg-metric">
                <span className="emg-metric-label">Drowsiness Level</span>
                <span className="emg-metric-value txt-amber">{emergency.drowsiness_percentage?.toFixed(1) || '0.0'}%</span>
              </div>
            </div>

            {/* Resolved Location Name */}
            <div className="emg-location-row">
              <div className="emg-loc-item" style={{ width: '100%' }}>
                <span className="emg-loc-label">
                  <MapPin size={12} strokeWidth={2} /> Incident Location
                </span>
                <span className="emg-loc-value" style={{ fontWeight: 600 }}>
                  {locationName || emergency.place_name || (emergency.latitude ? `${emergency.latitude.toFixed(4)}, ${emergency.longitude?.toFixed(4)}` : 'Location Tracked')}
                </span>
              </div>
            </div>

            {/* Nearest Assistance */}
            <div className="emg-assistance-row">
              <div className="emg-assist-item">
                <span className="emg-loc-label">
                  <Navigation size={12} strokeWidth={2} /> Nearest Highway Toll Plaza
                </span>
                <span className="emg-loc-value">
                  {emergency.assistance_name || 'Nearest Toll Checkpoint'}
                </span>
              </div>
              <div className="emg-assist-item">
                <span className="emg-loc-label">Distance</span>
                <span className="emg-loc-value txt-blue">
                  {emergency.assistance_distance_km != null ? `${emergency.assistance_distance_km.toFixed(1)} km` : '--'}
                </span>
              </div>
              <div className="emg-assist-item">
                <span className="emg-loc-label">Assistance Status</span>
                <span className={`emg-assist-status ${isResponded ? (effectiveResponse === 'ACCEPTED' ? 'txt-green' : 'txt-red') : 'txt-amber'}`}>
                  {isResponded ? (
                    <><CheckCircle2 size={13} strokeWidth={2} /> {effectiveResponse}</>
                  ) : (
                    <><Clock size={13} strokeWidth={2} /> Ready for Dispatch</>
                  )}
                </span>
              </div>
            </div>

            {/* Real Registered Mobile SMS Dispatch Notification */}
            <div className={`emg-sms-dispatched-box ${
              currentSmsStatus === 'SMS_FAILED' ? 'sms-box-failed' :
              currentSmsStatus === 'SMS_DELIVERED' ? 'sms-box-delivered' :
              currentSmsStatus === 'SMS_SENT' ? 'sms-box-sent' :
              currentSmsStatus === 'SMS_SIMULATED' ? 'sms-box-simulated' : ''
            }`}>
              <div className="emg-sms-header">
                <span className="emg-sms-tag">
                  <MessageSquare size={12} strokeWidth={2} /> EMERGENCY SMS DISPATCH
                </span>
                <span className={`emg-sms-status-pill ${
                  currentSmsStatus === 'SMS_DELIVERED' ? 'pill-green' :
                  currentSmsStatus === 'SMS_SENT' ? 'pill-blue' :
                  currentSmsStatus === 'SMS_SIMULATED' ? 'pill-purple' :
                  currentSmsStatus === 'SMS_FAILED' ? 'pill-red' :
                  responding ? 'pill-amber' : 'pill-gray'
                }`}>
                  {responding ? 'DISPATCHING SMS…' :
                   currentSmsStatus === 'SMS_DELIVERED' ? 'DELIVERED' :
                   currentSmsStatus === 'SMS_SENT' ? 'SMS REQUEST ACCEPTED' :
                   currentSmsStatus === 'SMS_SIMULATED' ? 'SIMULATED (TEST MODE)' :
                   currentSmsStatus === 'SMS_FAILED' ? 'SMS FAILED' :
                   isResponded && effectiveResponse === 'REJECTED' ? 'NOT DISPATCHED (REJECTED)' :
                   'AWAITING ACCEPTANCE'}
                </span>
              </div>
              <div className="emg-sms-body" style={{ marginTop: '6px' }}>
                <div>
                  Registered Toll Contact:{' '}
                  <strong className="txt-blue">{currentRecipient}</strong>
                  {emergency.assistance_name && (
                    <span className="muted" style={{ marginLeft: '6px', fontSize: '11px' }}>
                      ({emergency.assistance_name.split('(')[0].trim()})
                    </span>
                  )}
                </div>
                {currentSmsSid && (
                  <div className="muted" style={{ fontSize: '11px', marginTop: '4px', fontFamily: 'monospace' }}>
                    Message SID: <span>{currentSmsSid}</span>
                  </div>
                )}
                {currentSmsError && (
                  <div style={{
                    marginTop: '8px',
                    padding: '8px 10px',
                    background: '#FEF2F2',
                    border: '1px solid #FECACA',
                    borderRadius: '6px',
                    color: '#DC2626',
                    fontSize: '12px',
                    lineHeight: '1.4',
                    display: 'flex',
                    alignItems: 'center',
                    gap: '6px',
                  }}>
                    <AlertTriangle size={14} strokeWidth={2} />
                    <span>{currentSmsError}</span>
                  </div>
                )}
              </div>
            </div>

            {/* Assistance Response / Manual Controls */}
            {isResponded ? (
              <div className="emg-response-box">
                <span className="emg-response-label">
                  {effectiveResponse === 'ACCEPTED' ? (
                    <><CheckCircle2 size={13} strokeWidth={2} /> Assistance Accepted</>
                  ) : (
                    <><XCircle size={13} strokeWidth={2} /> Assistance Rejected</>
                  )}
                </span>
                <p className="emg-response-text">
                  {effectiveResponse === 'ACCEPTED'
                    ? (currentSmsStatus === 'SMS_SENT' || currentSmsStatus === 'SMS_DELIVERED'
                        ? 'Emergency SMS successfully dispatched to toll plaza contact. Assistance team en route.'
                        : currentSmsStatus === 'SMS_SIMULATED'
                        ? 'Assistance accepted in Test Mode. SMS payload simulated and audit log recorded.'
                        : 'Emergency assistance accepted. Check SMS status box above for carrier delivery details.')
                    : 'Emergency assistance request was rejected. No SMS was sent to highway authorities.'}
                </p>
                <div style={{ marginTop: '10px' }}>
                  <button className="btn-dismiss-emergency" onClick={onCancel} style={{ width: '100%' }}>
                    <CheckCircle2 size={14} strokeWidth={2} /> Close & Dismiss Window
                  </button>
                </div>
              </div>
            ) : (
              <div className="emg-manual-response-box">
                <div className="emg-manual-header">
                  <span className="emg-manual-title">HIGHWAY ASSISTANCE DISPATCH</span>
                  <span className="emg-manual-sub">Confirm action to dispatch SMS alert to nearest toll post</span>
                </div>
                <div className="emg-manual-actions">
                  <button
                    id="btn-manual-accept"
                    className="btn-manual-accept"
                    onClick={() => handleManualResponse('ACCEPT')}
                    disabled={responding || isResponded || currentSmsStatus === 'SMS_SENT' || currentSmsStatus === 'SMS_DELIVERED'}
                  >
                    <CheckCircle2 size={14} strokeWidth={2} />
                    {responding ? 'Dispatching SMS…' : 'ACCEPT ASSISTANCE'}
                  </button>
                  <button
                    id="btn-manual-reject"
                    className="btn-manual-reject"
                    onClick={() => handleManualResponse('REJECT')}
                    disabled={responding || isResponded}
                  >
                    <XCircle size={14} strokeWidth={2} />
                    {responding ? 'Submitting…' : 'REJECT ASSISTANCE'}
                  </button>
                </div>
                {responseError && <p className="emg-manual-error">{responseError}</p>}
              </div>
            )}
          </div>

          {/* Footer */}
          <div className="emg-card-footer">
            <div className="emg-triggered-info">
              Incident #{emergency.emergency_id.replace(/-/g, '').slice(-8).toUpperCase()}
              {emergency.triggered_at && ` · ${fmtTime(emergency.triggered_at)}`}
            </div>
            <div className="emg-footer-buttons">
              {isRecovered && !isResponded && (
                <button
                  id="btn-cancel-emergency"
                  className="btn-cancel-emergency"
                  onClick={() => setShowConfirm(true)}
                  disabled={cancelling}
                >
                  <X size={13} strokeWidth={2} /> CANCEL EMERGENCY
                </button>
              )}
              <button className="btn-dismiss-emergency" onClick={onCancel}>
                Dismiss Window
              </button>
            </div>
          </div>

          {/* Cancel confirmation dialog */}
          {showConfirm && (
            <div className="emg-confirm-overlay">
              <div className="emg-confirm-dialog">
                <h4>Cancel Emergency?</h4>
                <p>
                  Driver has recovered and is alert.<br />
                  Are you sure you want to cancel the emergency alert?
                </p>
                {cancelError && <p className="emg-confirm-error">{cancelError}</p>}
                <div className="emg-confirm-actions">
                  <button
                    className="btn-confirm-cancel"
                    onClick={confirmCancel}
                    disabled={cancelling}
                  >
                    <X size={14} strokeWidth={2} />
                    {cancelling ? 'Cancelling…' : 'Yes, Cancel Alert'}
                  </button>
                  <button
                    className="btn-confirm-keep"
                    onClick={() => { setShowConfirm(false); setCancelError(''); }}
                    disabled={cancelling}
                  >
                    Keep Alert Active
                  </button>
                </div>
              </div>
            </div>
          )}
        </div>
      </div>
    </div>
  );
}

// ─────────────────────────────────────────────────────────────
// Login / Register Page
// ─────────────────────────────────────────────────────────────
function AuthPage({ onLogin }: { onLogin: (user: AuthUser) => void }) {
  const [mode, setMode] = useState<'login' | 'register'>('login');
  const [form, setForm] = useState({ name: '', email: '', phone: '', password: '', plate: '' });
  const [error, setError] = useState('');
  const [loading, setLoading] = useState(false);

  const update = (k: string, v: string) => setForm((f) => ({ ...f, [k]: v }));

  async function handleLogin(e: React.FormEvent) {
    e.preventDefault();
    setError('');
    setLoading(true);
    try {
      const res = await fetch(`${apiBase()}/api/v1/owners/login`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ email: form.email, password: form.password }),
      });
      if (!res.ok) {
        const d = await res.json();
        throw new Error(d.detail || 'Login failed');
      }
      const data = await res.json();
      onLogin({ owner_id: data.owner.id, name: data.owner.name, email: data.owner.email, token: data.access_token });
    } catch (err: unknown) {
      setError(err instanceof Error ? err.message : 'Login failed');
    } finally {
      setLoading(false);
    }
  }

  async function handleRegister(e: React.FormEvent) {
    e.preventDefault();
    setError('');
    setLoading(true);
    try {
      const res = await fetch(`${apiBase()}/api/v1/owners/register`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ name: form.name, email: form.email, phone: form.phone, password: form.password }),
      });
      if (!res.ok) {
        const d = await res.json();
        throw new Error(d.detail || 'Registration failed');
      }
      const owner = await res.json();

      if (form.plate.trim()) {
        await fetch(`${apiBase()}/api/v1/vehicles/${owner.id}`, {
          method: 'POST',
          headers: { 'Content-Type': 'application/json' },
          body: JSON.stringify({ plate_number: form.plate.trim().toUpperCase(), make: 'Vehicle', model: 'Owner Registered', year: new Date().getFullYear() }),
        });
      }

      const loginRes = await fetch(`${apiBase()}/api/v1/owners/login`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ email: form.email, password: form.password }),
      });
      const loginData = await loginRes.json();
      onLogin({ owner_id: loginData.owner.id, name: loginData.owner.name, email: loginData.owner.email, token: loginData.access_token });
    } catch (err: unknown) {
      setError(err instanceof Error ? err.message : 'Registration failed');
    } finally {
      setLoading(false);
    }
  }

  return (
    <div className="auth-page">
      <div className="auth-card">
        <div className="auth-logo">
          <div className="shield-icon">
            <Shield size={28} color="#3478D4" strokeWidth={2} />
          </div>
          <h1>SmartDrive Guardian</h1>
          <p>Driver Alertness Monitoring System</p>
        </div>

        <div className="auth-tabs">
          <button className={mode === 'login' ? 'active' : ''} onClick={() => { setMode('login'); setError(''); }}>
            Sign In
          </button>
          <button className={mode === 'register' ? 'active' : ''} onClick={() => { setMode('register'); setError(''); }}>
            Register
          </button>
        </div>

        {mode === 'login' ? (
          <form onSubmit={handleLogin} className="auth-form">
            <div className="field-group">
              <label>Email Address</label>
              <input type="email" required value={form.email} onChange={(e) => update('email', e.target.value)} placeholder="owner@example.com" />
            </div>
            <div className="field-group">
              <label>Password</label>
              <input type="password" required value={form.password} onChange={(e) => update('password', e.target.value)} placeholder="Enter password" />
            </div>
            {error && <p className="auth-error">{error}</p>}
            <button type="submit" className="btn-primary" disabled={loading}>
              {loading ? 'Signing in…' : 'Sign In'}
            </button>
          </form>
        ) : (
          <form onSubmit={handleRegister} className="auth-form">
            <div className="field-group">
              <label>Full Name</label>
              <input type="text" required value={form.name} onChange={(e) => update('name', e.target.value)} placeholder="Akash MS" />
            </div>
            <div className="field-group">
              <label>Email Address</label>
              <input type="email" required value={form.email} onChange={(e) => update('email', e.target.value)} placeholder="owner@example.com" />
            </div>
            <div className="field-group">
              <label>Phone Number <span className="optional">(optional)</span></label>
              <input type="tel" value={form.phone} onChange={(e) => update('phone', e.target.value)} placeholder="+91 98765 43210" />
            </div>
            <div className="field-group">
              <label>Password</label>
              <input type="password" required minLength={6} value={form.password} onChange={(e) => update('password', e.target.value)} placeholder="Min. 6 characters" />
            </div>
            <div className="field-group">
              <label>Vehicle Plate Number <span className="optional">(optional)</span></label>
              <input type="text" value={form.plate} onChange={(e) => update('plate', e.target.value)} placeholder="MH-01-AB-1234" />
            </div>
            {error && <p className="auth-error">{error}</p>}
            <button type="submit" className="btn-primary" disabled={loading}>
              {loading ? 'Creating account…' : 'Create Account'}
            </button>
          </form>
        )}
      </div>
    </div>
  );
}

// ─────────────────────────────────────────────────────────────
// Subcomponent: Live Driver Camera Box
// ─────────────────────────────────────────────────────────────
function DriverCameraBox({
  cameraFrame,
  cameraConnected,
  aiConnected,
}: {
  cameraFrame: string;
  cameraConnected: boolean;
  aiConnected: boolean;
}) {
  return (
    <div className="camera-card">
      <div className="card-header">
        <div className="header-badge-group">
          <span className={`live-indicator ${cameraConnected ? 'live' : 'offline'}`}>
            <Radio size={11} strokeWidth={2.5} />
            {cameraConnected ? 'LIVE' : 'DISCONNECTED'}
          </span>
          <span className="card-title">Driver Camera</span>
        </div>
        <span className="aspect-ratio-tag">16:9 Feed</span>
      </div>
      <div className="camera-viewport">
        {cameraFrame ? (
          <img src={`data:image/jpeg;base64,${cameraFrame}`} alt="Live driver camera stream" className="camera-video-element" />
        ) : (
          <div className="camera-placeholder">
            <span className="ph-icon">
              <Camera size={36} strokeWidth={1.5} />
            </span>
            <span className="ph-title">{aiConnected ? 'Awaiting camera frames…' : 'AI Service Offline'}</span>
            <span className="ph-sub">Ensure the AI service (Port 8001) is running to stream camera video</span>
          </div>
        )}
      </div>
    </div>
  );
}

// ─────────────────────────────────────────────────────────────
// Subcomponent: Driver Safety Card
// ─────────────────────────────────────────────────────────────
function DriverSafetyCard({
  state,
  headState,
  direction = 'FORWARD',
  vehicle,
  aiConnected,
}: {
  state: AIState;
  perclos?: number;
  alertnessScore?: number;
  headState: string;
  direction?: string;
  alertLabel?: string;
  vehicle?: VehicleInfo;
  aiConnected: boolean;
}) {
  const displayStatus = STATUS_LABEL[state] || 'AWAKE';
  const statusClass = STATUS_CLASS[state] || 'status-awake';

  const isDistracted = headState === 'DISTRACTED';
  const isForward = direction === 'FORWARD';
  const headText = isDistracted ? `${direction} (DISTRACTED)` : isForward ? 'FORWARD' : direction;
  const headClass = isDistracted ? 'txt-red' : isForward ? 'txt-green' : 'txt-amber';

  return (
    <div className="safety-card">
      <div className="card-header">
        <span className="card-title">DRIVER SAFETY</span>
        <span className={`ai-badge ${aiConnected ? 'ai-online' : 'ai-offline'}`}>
          <span style={{ width: 7, height: 7, borderRadius: '50%', background: aiConnected ? '#16A34A' : '#9CA3AF', display: 'inline-block' }} />
          {aiConnected ? 'AI Connected' : 'AI Disconnected'}
        </span>
      </div>

      <div className="safety-body">
        {/* Driver Status */}
        <div className="status-block">
          <span className="block-label">Driver Status</span>
          <div className={`status-display ${statusClass}`}>
            {displayStatus}
          </div>
        </div>

        {/* Head Pose State */}
        <div className="status-block" style={{ marginTop: '14px' }}>
          <span className="block-label">Head Pose</span>
          <div className="data-row" style={{ marginTop: '4px' }}>
            <span
              className={`data-val ${headClass}`}
              style={{ fontSize: '1.05rem', fontWeight: 700, display: 'inline-flex', alignItems: 'center', gap: '6px' }}
            >
              {isForward ? (
                <CheckCircle2 size={16} strokeWidth={2.2} />
              ) : (
                <AlertTriangle size={16} strokeWidth={2.2} />
              )}
              {headText}
            </span>
          </div>
        </div>

        {/* Vehicle Information */}
        <div className="vehicle-block">
          <span className="block-label">Vehicle</span>
          <div className="vehicle-plate">{vehicle?.plate_number && vehicle.plate_number !== 'N/A' ? vehicle.plate_number : 'MH-01-AB-1234'}</div>
          <div className="vehicle-desc">
            {vehicle?.make && vehicle?.model && vehicle.make !== 'N/A'
              ? `${vehicle.make} ${vehicle.model} ${vehicle.year ? `(${vehicle.year})` : ''}`
              : 'Toyota Camry (2024)'}
          </div>
        </div>
      </div>
    </div>
  );
}

// ─────────────────────────────────────────────────────────────
// Page 1: Dashboard View
// ─────────────────────────────────────────────────────────────
function DashboardPage({
  dash,
  drowsiness,
  cameraFrame,
  cameraConnected,
  aiConnected,
  gpsState,
  onNavigate,
  onEndTrip,
  tripActionLoading,
}: {
  dash: DashboardState | null;
  drowsiness: DrowsinessData;
  cameraFrame: string;
  cameraConnected: boolean;
  aiConnected: boolean;
  gpsState: LiveGPSState;
  onNavigate: (tab: PageTab) => void;
  onEndTrip: (tripId?: string) => void;
  tripActionLoading: boolean;
}) {
  const miniMapRef = useRef<HTMLDivElement>(null);
  const leafletMapRef = useRef<L.Map | null>(null);
  const markerRef = useRef<L.Marker | null>(null);

  const trip = dash?.trip ?? {
    id: null,
    status: 'NO_ACTIVE_TRIP',
    start_time: null,
    duration_seconds: 0,
    distance_km: 0,
    start_latitude: null,
    start_longitude: null,
  };
  const location = dash?.location ?? {
    latitude: null,
    longitude: null,
    speed_kmh: null,
    timestamp: null,
    gps_available: false,
  };
  const vehicle = dash?.vehicle;

  // Live trip duration: tick every second if trip is ACTIVE
  const [liveDurationSecs, setLiveDurationSecs] = useState<number>(trip.duration_seconds || 0);

  useEffect(() => {
    if (trip.status !== 'ACTIVE' || !trip.start_time) {
      setLiveDurationSecs(trip.duration_seconds || 0);
      return;
    }
    const updateDuration = () => {
      const startMs = new Date(trip.start_time!).getTime();
      if (!isNaN(startMs)) {
        const diff = Math.max(0, Math.floor((Date.now() - startMs) / 1000));
        setLiveDurationSecs(diff);
      }
    };
    updateDuration();
    const interval = setInterval(updateDuration, 1000);
    return () => clearInterval(interval);
  }, [trip.status, trip.start_time, trip.duration_seconds]);

  // Determine current active coordinates (prefer browser GPS, fallback to last persisted backend position)
  const activeLat = gpsState.latitude ?? location.latitude;
  const activeLon = gpsState.longitude ?? location.longitude;
  const hasCoordinates = activeLat !== null && activeLon !== null;

  // Reverse geocoded place name for the current live location
  const locationName = useLocationName(activeLat, activeLon);

  // Resolved speed display
  const displaySpeed = gpsState.speed_kmh !== null
    ? `${gpsState.speed_kmh.toFixed(1)} km/h`
    : location.speed_kmh !== null && location.speed_kmh !== undefined
      ? `${location.speed_kmh.toFixed(1)} km/h`
      : gpsState.status === 'ACTIVE'
        ? '0.0 km/h (Stationary)'
        : '--';

  // Mini Map Manager
  useEffect(() => {
    if (!miniMapRef.current || !hasCoordinates) return;

    if (!leafletMapRef.current) {
      const map = L.map(miniMapRef.current, {
        zoomControl: false,
        attributionControl: false,
      }).setView([activeLat!, activeLon!], 14);
      L.tileLayer('https://{s}.tile.openstreetmap.org/{z}/{x}/{y}.png').addTo(map);
      markerRef.current = L.marker([activeLat!, activeLon!]).addTo(map);
      leafletMapRef.current = map;
    } else {
      leafletMapRef.current.panTo([activeLat!, activeLon!]);
      if (markerRef.current) {
        markerRef.current.setLatLng([activeLat!, activeLon!]);
      } else {
        markerRef.current = L.marker([activeLat!, activeLon!]).addTo(leafletMapRef.current);
      }
    }
  }, [activeLat, activeLon, hasCoordinates]);

  useEffect(() => {
    return () => {
      if (leafletMapRef.current) {
        leafletMapRef.current.remove();
        leafletMapRef.current = null;
        markerRef.current = null;
      }
    };
  }, []);

  return (
    <div className="dashboard-content">
      {/* Row 1: Camera + Driver Status */}
      <div className="top-grid">
        <DriverCameraBox cameraFrame={cameraFrame} cameraConnected={cameraConnected} aiConnected={aiConnected} />
        <DriverSafetyCard
          state={drowsiness.state}
          perclos={drowsiness.perclos}
          alertnessScore={drowsiness.alertness_score}
          headState={drowsiness.head_state}
          direction={drowsiness.direction}
          alertLabel={drowsiness.alert_label}
          vehicle={vehicle}
          aiConnected={aiConnected}
        />
      </div>

      {/* Row 2: Current Trip + Current Location */}
      <div className="bottom-grid">
        {/* Current Trip Card */}
        <div className="info-card">
          <div className="card-header">
            <span className="card-title">CURRENT TRIP</span>
            <button className="card-action-btn" onClick={() => onNavigate('trip')}>
              View Full Trip <ArrowRight size={13} strokeWidth={2} />
            </button>
          </div>
          <div className="card-body">
            {trip.status === 'ACTIVE' ? (
              <>
                <div className="data-row">
                  <span className="data-label">Trip Status</span>
                  <span className="status-badge badge-green">Active Session</span>
                </div>
                <div className="data-row">
                  <span className="data-label">Started</span>
                  <span className="data-val mono">
                    {trip.start_time ? `${fmtDate(trip.start_time)} ${fmtTime(trip.start_time)}` : '--'}
                  </span>
                </div>
                <div className="data-row">
                  <span className="data-label">Duration</span>
                  <span className="data-val mono txt-green font-bold">
                    {fmtDuration(liveDurationSecs)}
                  </span>
                </div>
                <div className="data-row">
                  <span className="data-label">Distance</span>
                  <span className="data-val mono txt-blue">
                    {(trip.distance_km || 0).toFixed(2)} km
                  </span>
                </div>
                <div className="data-row">
                  <span className="data-label">Speed</span>
                  <span className="data-val mono">{displaySpeed}</span>
                </div>
                <div className="data-row">
                  <span className="data-label">Route</span>
                  <span className="data-val" style={{ fontWeight: 600, display: 'inline-flex', alignItems: 'center', gap: '5px' }}>
                    {trip.source && trip.destination ? (
                      <>
                        {trip.source} <ArrowRight size={13} strokeWidth={2} /> {trip.destination}
                      </>
                    ) : (
                      trip.destination || 'Active Highway Run'
                    )}
                  </span>
                </div>

                <button
                  className="trip-btn trip-btn-end"
                  disabled={tripActionLoading}
                  onClick={() => onEndTrip(trip.id || undefined)}
                >
                  <Square size={13} strokeWidth={2.2} />
                  {tripActionLoading ? 'Finalizing Trip…' : 'End Active Trip'}
                </button>
              </>
            ) : (
              <div className="no-active-trip-view">
                <div className="empty-trip-badge-row">
                  <span className="status-badge badge-neutral">No Active Trip</span>
                </div>
                <div className="empty-trip-hero">
                  <div className="empty-trip-icon">
                    <CarFront size={24} strokeWidth={1.8} />
                  </div>
                  <div className="empty-trip-headline">Ready for Next Highway Trip</div>
                  <div className="empty-trip-subtext">
                    Start a driving session to track GPS routes, monitor alertness, and detect fatigue in real time.
                  </div>
                </div>
                <button
                  className="trip-btn trip-btn-start"
                  disabled={tripActionLoading}
                  onClick={() => onNavigate('trip')}
                >
                  <Play size={13} strokeWidth={2.2} /> Configure & Start Trip
                </button>
              </div>
            )}
          </div>
        </div>

        {/* Current Location Card */}
        <div className="info-card">
          <div className="card-header">
            <div className="header-badge-group">
              <span className="card-title">CURRENT LOCATION</span>
              <span
                className={`status-badge ${
                  gpsState.status === 'ACTIVE'
                    ? 'badge-blue'
                    : gpsState.status === 'DENIED'
                    ? 'badge-red'
                    : gpsState.status === 'REQUESTING'
                    ? 'badge-amber'
                    : location.gps_available
                    ? 'badge-neutral'
                    : 'badge-amber'
                }`}
              >
                {gpsState.status === 'ACTIVE'
                  ? `Live GPS (±${Math.round(gpsState.accuracy || 0)}m)`
                  : gpsState.status === 'DENIED'
                  ? 'Permission Denied'
                  : gpsState.status === 'REQUESTING'
                  ? 'Requesting GPS…'
                  : location.gps_available
                  ? 'Saved Location'
                  : 'Waiting for GPS'}
              </span>
            </div>
            <button className="card-action-btn" onClick={() => onNavigate('trip')}>
              Open Map <ArrowRight size={13} strokeWidth={2} />
            </button>
          </div>
          <div className="card-body">
            {hasCoordinates ? (
              <div ref={miniMapRef} className="mini-map-container" />
            ) : (
              <div className="mini-map-container map-placeholder">
                <span className="map-placeholder-text">
                  {gpsState.status === 'DENIED'
                    ? 'Location permission denied by browser.'
                    : 'Waiting for live GPS coordinates…'}
                </span>
                <span className="map-placeholder-sub">
                  Grant location permission or allow device GPS to track.
                </span>
              </div>
            )}
            <div className="location-meta" style={{ marginTop: '12px' }}>
              <div className="data-row">
                <span className="data-label">Location</span>
                <span className="data-val location-display-name">
                  {locationName ? (
                    <><MapPin size={13} strokeWidth={2} /> {locationName}</>
                  ) : hasCoordinates ? (
                    <><MapPin size={13} strokeWidth={2} /> Moodbidri, Dakshina Kannada</>
                  ) : (
                    '--'
                  )}
                </span>
              </div>
              <div className="data-row">
                <span className="data-label">Speed</span>
                <span className="data-val mono">{displaySpeed}</span>
              </div>
              {gpsState.accuracy !== null && (
                <div className="data-row">
                  <span className="data-label">Accuracy</span>
                  <span className="data-val mono">±{Math.round(gpsState.accuracy)} m</span>
                </div>
              )}
            </div>
          </div>
        </div>
      </div>
    </div>
  );
}

// ─────────────────────────────────────────────────────────────
// Page 2: Trip Summary View
// ─────────────────────────────────────────────────────────────
function TripSummaryPage({
  dash,
  gpsState,
  onStartTrip,
  onEndTrip,
  tripActionLoading,
}: {
  dash: DashboardState | null;
  gpsState: LiveGPSState;
  onStartTrip: (tripConfig?: { trip_name: string; source: string; destination: string; intermediate_stops?: string }) => void;
  onEndTrip: (tripId?: string) => void;
  tripActionLoading: boolean;
}) {
  const mapRef = useRef<HTMLDivElement>(null);
  const leafletRef = useRef<L.Map | null>(null);
  const startMarkerRef = useRef<L.Marker | null>(null);
  const endMarkerRef = useRef<L.Marker | null>(null);
  const routePolylineRef = useRef<L.Polyline | null>(null);

  const [tripsList, setTripsList] = useState<TripInfo[]>([]);
  const [selectedTripId, setSelectedTripId] = useState<string | null>(null);
  const [summaryData, setSummaryData] = useState<TripSummaryData | null>(null);
  const [routePoints, setRoutePoints] = useState<[number, number][]>([]);
  const [loadingRoute, setLoadingRoute] = useState(false);

  // Reverse-geocode current device position for GPS autofill
  const currentLocationName = useLocationName(gpsState.latitude, gpsState.longitude);

  // New Trip Configuration Form state — empty by default for user selection
  const [tripForm, setTripForm] = useState({
    trip_name: '',
    source: '',
    destination: '',
    intermediate_stops: '',
  });
  const [formError, setFormError] = useState<string | null>(null);

  // Load all recorded trips from DB
  const fetchTripsList = useCallback((ownerId?: string | null, vehicleId?: string | null) => {
    // Prefer vehicle-scoped endpoint, fall back to owner-scoped history
    let url: string;
    if (vehicleId) {
      url = `${apiBase()}/api/v1/trips/vehicle/${vehicleId}?limit=50`;
    } else if (ownerId) {
      url = `${apiBase()}/api/v1/trips/history?owner_id=${encodeURIComponent(ownerId)}&limit=50`;
    } else {
      url = `${apiBase()}/api/v1/trips/history?limit=50`;
    }
    fetch(url)
      .then((res) => (res.ok ? res.json() : []))
      .then((list: TripInfo[]) => {
        if (Array.isArray(list)) {
          setTripsList(list);
          setSelectedTripId((prev) => {
            if (prev && list.some((t) => t.id === prev)) return prev;
            const active = list.find((t) => t.status === 'ACTIVE');
            if (active) return active.id;
            return list.length > 0 ? list[0].id : null;
          });
        }
      })
      .catch(() => {});
  }, []);

  useEffect(() => {
    const vehicleId = dash?.vehicle?.id ?? null;
    const ownerId = dash?.owner?.id ?? null;
    fetchTripsList(ownerId, vehicleId);
    const onTripsUpdate = () => fetchTripsList(ownerId, vehicleId);
    window.addEventListener('trips_updated', onTripsUpdate);
    return () => window.removeEventListener('trips_updated', onTripsUpdate);
  }, [fetchTripsList, dash?.vehicle?.id, dash?.owner?.id, dash?.trip?.id, dash?.trip?.status]);

  // Load details and route points for the selected trip
  useEffect(() => {
    const tid = selectedTripId ?? dash?.trip?.id;
    if (!tid) {
      setSummaryData(null);
      setRoutePoints([]);
      return;
    }

    setLoadingRoute(true);
    Promise.all([
      fetch(`${apiBase()}/api/v1/trips/${tid}/summary`).then((r) => (r.ok ? r.json() : null)),
      fetch(`${apiBase()}/api/v1/locations/trip/${tid}?limit=500`).then((r) => (r.ok ? r.json() : [])),
    ])
      .then(([summary, pts]) => {
        if (summary) setSummaryData(summary);
        if (Array.isArray(pts)) {
          const latLngs: [number, number][] = pts.map((p: { latitude: number; longitude: number }) => [
            p.latitude,
            p.longitude,
          ]);
          setRoutePoints(latLngs);
        }
      })
      .catch(() => {})
      .finally(() => setLoadingRoute(false));
  }, [selectedTripId, dash?.trip?.id]);

  // Active / Selected Trip object
  const currentTrip = summaryData ?? (dash?.trip ? {
    id: dash.trip.id || '',
    vehicle_id: dash.vehicle?.id || '',
    trip_name: dash.trip.trip_name || 'Highway Driving Session',
    source: dash.trip.source || 'Start Point',
    destination: dash.trip.destination || 'Destination Point',
    intermediate_stops: dash.trip.intermediate_stops || null,
    status: dash.trip.status,
    start_time: dash.trip.start_time || null,
    end_time: dash.trip.end_time || null,
    duration_seconds: dash.trip.duration_seconds,
    distance_km: dash.trip.distance_km,
    start_latitude: dash.trip.start_latitude,
    start_longitude: dash.trip.start_longitude,
    end_latitude: dash.trip.end_latitude,
    end_longitude: dash.trip.end_longitude,
    waypoints_count: routePoints.length,
    safety_events_count: dash.trip.safety_events_count || 0,
    drowsy_count: dash.trip.drowsy_count || 0,
    microsleep_count: dash.trip.microsleep_count || 0,
    awake_count: dash.trip.awake_count || 0,
    emergency_events_count: 0,
    safety_events: [],
    emergency_events: [],
  } : null);

  const isCurrentActive = currentTrip?.status === 'ACTIVE' || (!currentTrip && dash?.trip?.status === 'ACTIVE');

  // Real-time ticking duration for active trip
  const [activeDuration, setActiveDuration] = useState<number>(currentTrip?.duration_seconds || 0);
  useEffect(() => {
    if (!isCurrentActive || !currentTrip?.start_time) {
      setActiveDuration(currentTrip?.duration_seconds || 0);
      return;
    }
    const tick = () => {
      const st = currentTrip.start_time ? parseIsoDate(currentTrip.start_time).getTime() : NaN;
      if (!isNaN(st)) {
        setActiveDuration(Math.max(0, Math.floor((Date.now() - st) / 1000)));
      }
    };
    tick();
    const interval = setInterval(tick, 1000);
    return () => clearInterval(interval);
  }, [isCurrentActive, currentTrip?.start_time, currentTrip?.duration_seconds]);

  // Leaflet Map instance — center on current device location (Moodbidri region by default)
  useEffect(() => {
    if (!mapRef.current || leafletRef.current) return;

    const initialLat = gpsState.latitude || 13.0240;
    const initialLon = gpsState.longitude || 74.9686;
    const map = L.map(mapRef.current).setView([initialLat, initialLon], 13);
    L.tileLayer('https://{s}.tile.openstreetmap.org/{z}/{x}/{y}.png', {
      attribution: '© OpenStreetMap contributors',
    }).addTo(map);

    leafletRef.current = map;
    return () => {
      map.remove();
      leafletRef.current = null;
      startMarkerRef.current = null;
      endMarkerRef.current = null;
      routePolylineRef.current = null;
    };
  }, []);

  // Update map markers & polylines when routePoints or GPS change
  useEffect(() => {
    const map = leafletRef.current;
    if (!map) return;

    if (routePolylineRef.current) {
      routePolylineRef.current.remove();
      routePolylineRef.current = null;
    }
    if (startMarkerRef.current) {
      startMarkerRef.current.remove();
      startMarkerRef.current = null;
    }
    if (endMarkerRef.current) {
      endMarkerRef.current.remove();
      endMarkerRef.current = null;
    }

    if (routePoints.length > 1) {
      routePolylineRef.current = L.polyline(routePoints, {
        color: '#388bfd',
        weight: 4,
        opacity: 0.9,
      }).addTo(map);

      startMarkerRef.current = L.marker(routePoints[0], { title: 'Trip Start' })
        .addTo(map)
        .bindPopup(`<b>Start Location:</b> ${currentTrip?.source || 'Start'}<br/>${routePoints[0][0].toFixed(5)}, ${routePoints[0][1].toFixed(5)}`);

      const lastPt = routePoints[routePoints.length - 1];
      endMarkerRef.current = L.marker(lastPt, { title: isCurrentActive ? 'Current Position' : 'Trip Destination' })
        .addTo(map)
        .bindPopup(isCurrentActive ? `<b>Live Position:</b> Near ${currentTrip?.destination || 'Destination'}` : `<b>End Location:</b> ${currentTrip?.destination || 'Destination'}`);

      map.fitBounds(routePolylineRef.current.getBounds(), { padding: [40, 40] });
    } else if (routePoints.length === 1) {
      startMarkerRef.current = L.marker(routePoints[0]).addTo(map).bindPopup(`<b>Trip Point:</b> ${currentTrip?.source || 'Start'}`);
      map.setView(routePoints[0], 14);
    } else if (gpsState.latitude && gpsState.longitude) {
      endMarkerRef.current = L.marker([gpsState.latitude, gpsState.longitude])
        .addTo(map)
        .bindPopup(`<b>Current Device GPS:</b> ${currentLocationName || 'Live Tracking'}`);
      map.setView([gpsState.latitude, gpsState.longitude], 14);
    }
  }, [routePoints, isCurrentActive, gpsState.latitude, gpsState.longitude, currentTrip?.source, currentTrip?.destination, currentLocationName]);

  const handleStartTripSubmit = () => {
    let src = tripForm.source.trim();
    if (!src) {
      src = currentLocationName || (gpsState.latitude ? `GPS (${gpsState.latitude.toFixed(4)}, ${gpsState.longitude?.toFixed(4)})` : 'Moodbidri Town Center');
      setTripForm((prev) => ({ ...prev, source: src }));
    }
    let dest = tripForm.destination.trim();
    if (!dest) {
      if (tripForm.intermediate_stops.trim()) {
        dest = tripForm.intermediate_stops.trim();
        setTripForm((prev) => ({ ...prev, destination: dest }));
      } else {
        dest = 'Highway Destination';
        setTripForm((prev) => ({ ...prev, destination: dest }));
      }
    }
    setFormError(null);
    onStartTrip({
      trip_name: tripForm.trip_name.trim() || `${src} to ${dest}`,
      source: src,
      destination: dest,
      intermediate_stops: tripForm.intermediate_stops.trim() || undefined,
    });
  };

  const handleFillGpsSource = () => {
    if (currentLocationName) {
      setTripForm((prev) => ({
        ...prev,
        source: currentLocationName,
      }));
    } else if (gpsState.latitude && gpsState.longitude) {
      setTripForm((prev) => ({
        ...prev,
        source: `Moodbidri (${gpsState.latitude!.toFixed(4)}, ${gpsState.longitude!.toFixed(4)})`,
      }));
    } else {
      setTripForm((prev) => ({
        ...prev,
        source: 'Moodbidri, Dakshina Kannada',
      }));
    }
  };

  return (
    <div className="page-container">
      <div className="page-header">
        <div>
          <h2 className="page-title">Trip Summary & History</h2>
          <p className="page-subtitle">Configure sessions, track GPS routes, and view persistent completed trip history</p>
        </div>
        <div style={{ display: 'flex', gap: '10px', alignItems: 'center' }}>
          {isCurrentActive ? (
            <button
              className="btn-toll-action"
              style={{ background: '#FEE2E2', color: '#DC2626', borderColor: '#FECACA' }}
              disabled={tripActionLoading}
              onClick={() => onEndTrip(currentTrip?.id || selectedTripId || undefined)}
            >
              <Square size={12} strokeWidth={2.5} />
              {tripActionLoading ? 'Ending Trip…' : 'End Active Trip'}
            </button>
          ) : (
            <button
              className="btn-toll-action"
              style={{ background: '#DCFCE7', color: '#16A34A', borderColor: '#BBF7D0' }}
              disabled={tripActionLoading}
              onClick={handleStartTripSubmit}
            >
              <Play size={12} strokeWidth={2.5} />
              {tripActionLoading ? 'Starting Trip…' : 'Start New Trip'}
            </button>
          )}
          <span className={`status-badge ${currentTrip?.status === 'ACTIVE' ? 'badge-green' : currentTrip?.status === 'COMPLETED' ? 'badge-blue' : 'badge-neutral'}`}>
            {currentTrip?.status === 'ACTIVE' ? 'Active Trip' : currentTrip?.status === 'COMPLETED' ? 'Completed' : 'No Active Trip'}
          </span>
        </div>
      </div>

      {/* ── Section A: Trip Configuration Panel (When No Active Trip) ── */}
      {!isCurrentActive ? (
        <div className="trip-config-card">
          <div className="trip-config-header">
            <div>
              <span className="trip-config-title">
                <CarFront size={18} color="#3478D4" strokeWidth={2} />
                Configure New Trip Session
              </span>
              <p className="trip-config-desc">Enter start and destination points chosen by you before beginning driving</p>
            </div>
          </div>

          {/* Quick Route Suggestion Chips */}
          <div className="quick-routes-bar" style={{ marginBottom: '14px', display: 'flex', gap: '8px', flexWrap: 'wrap', alignItems: 'center' }}>
            <span className="muted" style={{ fontSize: '11px', fontWeight: 600 }}>QUICK PRESETS:</span>
            <button
              type="button"
              className="quick-route-chip"
              onClick={() => setTripForm({ trip_name: 'Moodbidri to Mangaluru Run', source: 'Moodbidri Bus Stand', destination: 'Mangaluru City Center', intermediate_stops: 'Gurupura' })}
            >
              Moodbidri <ArrowRight size={11} strokeWidth={2} /> Mangaluru
            </button>
            <button
              type="button"
              className="quick-route-chip"
              onClick={() => setTripForm({ trip_name: 'Moodbidri to Udupi Highway', source: 'Moodbidri Toll Exit', destination: 'Udupi Service Bus Stand', intermediate_stops: 'Karkala' })}
            >
              Moodbidri <ArrowRight size={11} strokeWidth={2} /> Udupi
            </button>
            <button
              type="button"
              className="quick-route-chip"
              onClick={() => setTripForm({ trip_name: '', source: '', destination: '', intermediate_stops: '' })}
            >
              <X size={11} strokeWidth={2} /> Clear Fields
            </button>
          </div>

          <div className="trip-form-grid">
            <div className="trip-form-group">
              <label className="trip-form-label">Trip Name / Identifier</label>
              <input
                type="text"
                className="trip-input"
                placeholder="e.g. Moodbidri Highway Run #1"
                value={tripForm.trip_name}
                onChange={(e) => setTripForm({ ...tripForm, trip_name: e.target.value })}
              />
            </div>

            <div className="trip-form-group">
              <label className="trip-form-label">Source / Start Location *</label>
              <div className="trip-input-wrapper">
                <input
                  type="text"
                  className="trip-input"
                  placeholder="e.g. Moodbidri Town Center"
                  value={tripForm.source}
                  onChange={(e) => setTripForm({ ...tripForm, source: e.target.value })}
                />
                <button
                  type="button"
                  className="btn-gps-fill"
                  onClick={handleFillGpsSource}
                  title="Autofill current device GPS"
                >
                  <MapPin size={12} strokeWidth={2} /> Use GPS
                </button>
              </div>
            </div>

            <div className="trip-form-group">
              <label className="trip-form-label">Destination / End Location *</label>
              <input
                type="text"
                className="trip-input"
                placeholder="e.g. Mangaluru Toll Gate"
                value={tripForm.destination}
                onChange={(e) => setTripForm({ ...tripForm, destination: e.target.value })}
              />
            </div>

            <div className="trip-form-group">
              <label className="trip-form-label">Intermediate Stops (Optional)</label>
              <input
                type="text"
                className="trip-input"
                placeholder="e.g. Gurupura Junction"
                value={tripForm.intermediate_stops}
                onChange={(e) => setTripForm({ ...tripForm, intermediate_stops: e.target.value })}
              />
            </div>
          </div>

          <div className="trip-config-actions">
            <div>
              {formError && (
                <span className="trip-form-error">
                  <AlertTriangle size={14} strokeWidth={2} /> {formError}
                </span>
              )}
            </div>
            <button
              className="btn-start-trip-primary"
              disabled={tripActionLoading}
              onClick={handleStartTripSubmit}
            >
              <Play size={13} strokeWidth={2.2} />
              {tripActionLoading ? 'Initializing…' : 'Start Driving Session'}
            </button>
          </div>
        </div>
      ) : (
        /* ── Active Trip Route Banner ── */
        <div className="active-route-bar">
          <div className="route-endpoints">
            <span><MapPin size={15} color="#16A34A" strokeWidth={2} /> {currentTrip?.source || 'Start Location'}</span>
            <span className="route-arrow"><ArrowRight size={16} strokeWidth={2} /></span>
            <span><Flag size={15} color="#3478D4" strokeWidth={2} /> {currentTrip?.destination || 'Destination'}</span>
            {currentTrip?.intermediate_stops && (
              <span className="muted small" style={{ fontWeight: 400 }}>via {currentTrip.intermediate_stops}</span>
            )}
          </div>
          <div className="route-meta">
            <span><Clock size={13} strokeWidth={2} /> Elapsed: <strong className="mono txt-green">{fmtDuration(activeDuration)}</strong></span>
            <span><Ruler size={13} strokeWidth={2} /> Distance: <strong className="mono txt-blue">{(currentTrip?.distance_km || 0).toFixed(2)} km</strong></span>
            <button
              className="btn-toll-action"
              style={{ background: '#FEE2E2', color: '#DC2626', borderColor: '#FECACA' }}
              disabled={tripActionLoading}
              onClick={() => onEndTrip(currentTrip?.id || selectedTripId || undefined)}
            >
              <Square size={12} strokeWidth={2.5} />
              {tripActionLoading ? 'Ending…' : 'End Trip'}
            </button>
          </div>
        </div>
      )}

      {/* Trip Selector Bar */}
      <div className="trip-selector-card">
        <span className="trip-select-label">SELECT TRIP SESSION:</span>
        <select
          className="trip-select"
          value={selectedTripId || ''}
          onChange={(e) => setSelectedTripId(e.target.value)}
        >
          {tripsList.length === 0 ? (
            <option value="">No recorded trips in database</option>
          ) : (
            tripsList.map((t) => (
              <option key={t.id} value={t.id || ''}>
                {t.status === 'ACTIVE' ? '[ACTIVE] ' : '[COMPLETED] '}
                {t.trip_name || 'Trip'} — {t.source || 'Start'} to {t.destination || 'End'} ({t.start_time ? fmtDate(t.start_time) : ''})
              </option>
            ))
          )}
        </select>
        <button
          className="card-action-btn"
          onClick={() => fetchTripsList(dash?.owner?.id, dash?.vehicle?.id)}
          style={{ whiteSpace: 'nowrap' }}
        >
          <RefreshCw size={13} strokeWidth={2} /> Refresh Trips
        </button>
      </div>

      {/* Metric Cards Grid */}
      <div className="trip-metric-cards">
        <div className="metric-box">
          <span className="metric-box-title">TRIP STATUS</span>
          <span className={`metric-box-val ${currentTrip?.status === 'ACTIVE' ? 'txt-green' : 'txt-blue'}`}>
            {currentTrip?.status || 'NO TRIP'}
          </span>
          <span className="metric-box-note">{currentTrip?.trip_name || (dash?.vehicle ? dash.vehicle.plate_number : 'Session')}</span>
        </div>
        <div className="metric-box">
          <span className="metric-box-title">START TIME</span>
          <span className="metric-box-val">
            {currentTrip?.start_time ? fmtTime(currentTrip.start_time) : '--'}
          </span>
          <span className="metric-box-note">
            {currentTrip?.start_time ? fmtDate(currentTrip.start_time) : 'No Start Time'}
          </span>
        </div>
        <div className="metric-box">
          <span className="metric-box-title">DURATION</span>
          <span className="metric-box-val">
            {isCurrentActive ? fmtDuration(activeDuration) : currentTrip ? fmtDuration(currentTrip.duration_seconds) : '--'}
          </span>
          <span className="metric-box-note">{isCurrentActive ? 'Live driving time' : 'Total duration'}</span>
        </div>
        <div className="metric-box">
          <span className="metric-box-title">DISTANCE</span>
          <span className="metric-box-val txt-blue">
            {currentTrip ? currentTrip.distance_km.toFixed(2) : '0.00'} <span className="unit">km</span>
          </span>
          <span className="metric-box-note">Cumulative route distance</span>
        </div>
      </div>

      {/* Full Interactive Map */}
      <div className="map-section-card">
        <div className="card-header">
          <div className="header-badge-group">
            <span className="card-title">GPS ROUTE & WAYPOINTS MAP</span>
            <span className={`status-badge ${gpsState.status === 'ACTIVE' ? 'badge-blue' : 'badge-neutral'}`}>
              {gpsState.status === 'ACTIVE' ? `Live GPS (±${Math.round(gpsState.accuracy || 0)}m)` : 'GPS Track'}
            </span>
          </div>
          {loadingRoute ? (
            <span className="muted small">Loading route waypoints…</span>
          ) : (
            <span className="muted small" style={{ display: 'inline-flex', alignItems: 'center', gap: '4px' }}>
              {currentTrip?.source ? (
                <>
                  {currentTrip.source} <ArrowRight size={12} strokeWidth={2} /> {currentTrip.destination}
                </>
              ) : (
                `${routePoints.length} points plotted`
              )}
            </span>
          )}
        </div>
        <div ref={mapRef} className="full-map-container" />
      </div>

      {/* Telemetry Summary Rows */}
      <div className="trip-details-grid">
        <div className="info-card">
          <div className="card-header">
            <span className="card-title">ROUTE SUMMARY</span>
          </div>
          <div className="card-body">
            <div className="data-row">
              <span className="data-label">Source Location</span>
              <span className="data-val">{currentTrip?.source || '--'}</span>
            </div>
            <div className="data-row">
              <span className="data-label">Destination Location</span>
              <span className="data-val">{currentTrip?.destination || '--'}</span>
            </div>
            {currentTrip?.intermediate_stops && (
              <div className="data-row">
                <span className="data-label">Intermediate Stops</span>
                <span className="data-val">{currentTrip.intermediate_stops}</span>
              </div>
            )}
            {currentTrip?.end_time && (
              <div className="data-row">
                <span className="data-label">Trip Completed</span>
                <span className="data-val">{`${fmtDate(currentTrip.end_time)} ${fmtTime(currentTrip.end_time)}`}</span>
              </div>
            )}
            <div className="data-row">
              <span className="data-label">Points Recorded</span>
              <span className="data-val">{routePoints.length} GPS fixes</span>
            </div>
          </div>
        </div>

        <div className="info-card">
          <div className="card-header">
            <span className="card-title">TELEMETRY & SAFETY COUNTS</span>
          </div>
          <div className="card-body">
            <div className="data-row">
              <span className="data-label">Total Safety Events</span>
              <span className="data-val">{summaryData?.safety_events_count ?? currentTrip?.safety_events_count ?? 0}</span>
            </div>
            <div className="data-row">
              <span className="data-label">Drowsy Warnings</span>
              <span className="data-val txt-amber">{summaryData?.drowsy_count ?? currentTrip?.drowsy_count ?? 0}</span>
            </div>
            <div className="data-row">
              <span className="data-label">Microsleep Alerts</span>
              <span className="data-val txt-red">{summaryData?.microsleep_count ?? currentTrip?.microsleep_count ?? 0}</span>
            </div>
            <div className="data-row">
              <span className="data-label">Awake Recoveries</span>
              <span className="data-val txt-green">{summaryData?.awake_count ?? currentTrip?.awake_count ?? 0}</span>
            </div>
          </div>
        </div>
      </div>

      {/* ── Persistent Completed Trips History Table ── */}
      <div className="history-table-card" style={{ marginTop: '20px' }}>
        <div className="card-header" style={{ display: 'flex', alignItems: 'center', justifyContent: 'space-between' }}>
          <div className="header-badge-group">
            <span className="card-title">COMPLETED TRIPS HISTORY</span>
            <span className="muted small">{tripsList.length} total driving sessions</span>
          </div>
          <button className="card-action-btn" onClick={() => fetchTripsList(dash?.owner?.id, dash?.vehicle?.id)}>
            <RefreshCw size={13} strokeWidth={2} /> Refresh List
          </button>
        </div>

        {tripsList.length === 0 ? (
          <div className="empty-state">
            <span className="empty-icon"><CarFront size={36} strokeWidth={1.5} /></span>
            <span className="empty-title">No completed trips recorded yet.</span>
            <span className="empty-desc">Use the trip configuration form above to start and end highway sessions.</span>
          </div>
        ) : (
          <div className="table-responsive">
            <table className="history-table">
              <thead>
                <tr>
                  <th>TRIP ID</th>
                  <th>ROUTE</th>
                  <th>START TIME</th>
                  <th>END TIME</th>
                  <th>DURATION</th>
                  <th>STATUS</th>
                  <th>TOTAL</th>
                  <th>DROWSY</th>
                  <th>SLEEP</th>
                  <th>AWAKE</th>
                  <th>ACTION</th>
                </tr>
              </thead>
              <tbody>
                {tripsList.map((t) => (
                  <tr key={t.id} style={{ background: selectedTripId === t.id ? '#EAF1FC' : undefined }}>
                    <td className="mono small">{t.id?.slice(0, 8)}</td>
                    <td>
                      <div style={{ fontWeight: 600 }}>{t.trip_name || 'Highway Trip'}</div>
                      <div className="muted small" style={{ display: 'inline-flex', alignItems: 'center', gap: '4px' }}>
                        {t.source || 'Start'} <ArrowRight size={11} strokeWidth={2} /> {t.destination || 'End'}
                      </div>
                    </td>
                    <td className="mono small">{t.start_time ? `${fmtDate(t.start_time)} ${fmtTime(t.start_time)}` : '--'}</td>
                    <td className="mono small">{t.end_time ? `${fmtDate(t.end_time)} ${fmtTime(t.end_time)}` : (t.status === 'ACTIVE' ? 'Driving now…' : '--')}</td>
                    <td className="mono small">{fmtDuration(t.duration_seconds || 0)}</td>
                    <td>
                      <span className={`status-badge ${t.status === 'ACTIVE' ? 'badge-green' : 'badge-blue'}`}>
                        {t.status}
                      </span>
                    </td>
                    <td className="mono">{t.safety_events_count ?? 0}</td>
                    <td className="mono txt-amber">{t.drowsy_count ?? 0}</td>
                    <td className="mono txt-red">{t.microsleep_count ?? 0}</td>
                    <td className="mono txt-green">{t.awake_count ?? 0}</td>
                    <td>
                      <div style={{ display: 'flex', gap: '6px', alignItems: 'center' }}>
                        <button
                          className="trip-select-btn"
                          onClick={() => setSelectedTripId(t.id)}
                        >
                          {selectedTripId === t.id ? 'Viewing' : 'Select'}
                        </button>
                        {t.status === 'ACTIVE' && (
                          <button
                            className="trip-select-btn"
                            style={{ background: '#FEE2E2', color: '#DC2626', borderColor: '#FECACA', display: 'inline-flex', alignItems: 'center', gap: '4px' }}
                            title="End this active trip now"
                            disabled={tripActionLoading}
                            onClick={() => onEndTrip(t.id || undefined)}
                          >
                            <Square size={10} strokeWidth={2.5} /> End
                          </button>
                        )}
                      </div>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </div>

      {/* Safety Events during this trip */}
      {summaryData && summaryData.safety_events && summaryData.safety_events.length > 0 && (
        <div className="history-table-card" style={{ marginTop: '20px' }}>
          <div className="card-header">
            <span className="card-title">SAFETY EVENTS IN SELECTED TRIP</span>
            <span className="muted small">{summaryData.safety_events.length} events recorded</span>
          </div>
          <div className="table-responsive">
            <table className="history-table">
              <thead>
                <tr>
                  <th>TIME</th>
                  <th>STATUS</th>
                  <th>DESCRIPTION</th>
                  <th>SEVERITY</th>
                </tr>
              </thead>
              <tbody>
                {summaryData.safety_events.map((ev, i) => (
                  <tr key={i}>
                    <td className="mono">{fmtTime(ev.timestamp)}</td>
                    <td>
                      <span className={`status-badge ${ev.state.includes('MICROSLEEP') ? 'badge-red' : ev.state.includes('DROWSY') ? 'badge-amber' : 'badge-green'}`}>
                        {ev.state}
                      </span>
                    </td>
                    <td>{ev.description || 'Driver attention telemetry'}</td>
                    <td>
                      <span className={`risk-tag ${ev.risk_level === 'HIGH' ? 'risk-high' : ev.risk_level === 'MEDIUM' ? 'risk-med' : 'risk-low'}`}>
                        {ev.risk_level}
                      </span>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </div>
      )}
    </div>
  );
}

// ─────────────────────────────────────────────────────────────
// Page 3: Drowsiness History View
// ─────────────────────────────────────────────────────────────
function DrowsinessHistoryPage({
  events: initialEvents,
  dash,
}: {
  events: SafetyEvent[];
  dash?: DashboardState | null;
}) {
  const [events, setEvents] = useState<SafetyEvent[]>(initialEvents);
  const [filter, setFilter] = useState<'ALL' | 'MICROSLEEP' | 'DROWSY' | 'AWAKE'>('ALL');
  const [stats, setStats] = useState({
    total_events_count: 0,
    drowsy_events_count: 0,
    microsleep_events_count: 0,
    awake_recoveries_count: 0,
  });
  const [isLoading, setIsLoading] = useState(false);
  const [fetchError, setFetchError] = useState<string | null>(null);

  const loadHistory = useCallback(() => {
    setIsLoading(true);
    setFetchError(null);
    const vehicleId = dash?.vehicle?.id;
    const ownerId = dash?.owner?.id;
    const qp = vehicleId ? `?vehicle_id=${encodeURIComponent(vehicleId)}` : ownerId ? `?owner_id=${encodeURIComponent(ownerId)}` : '';
    const qpEvents = qp ? `${qp}&limit=100` : '?limit=100';

    Promise.all([
      fetch(`${apiBase()}/api/v1/safety/events${qpEvents}`).then((r) => {
        if (!r.ok) throw new Error(`HTTP error ${r.status}`);
        return r.json();
      }),
      fetch(`${apiBase()}/api/v1/safety/stats${qp}`).then((r) => {
        if (!r.ok) throw new Error(`HTTP error ${r.status}`);
        return r.json();
      }),
    ])
      .then(([data, st]) => {
        if (Array.isArray(data)) {
          const mapped: SafetyEvent[] = data.map((d) => ({
            id: d.id,
            trip_id: d.trip_id,
            timestamp: d.timestamp,
            state: (d.new_state || d.event_type || d.driver_status || 'NORMAL').toUpperCase(),
            risk_level: d.risk_level || 'LOW',
            description: d.description,
            ear: d.ear,
            mar: d.mar,
            perclos: d.perclos,
          }));
          setEvents(mapped);
        }
        if (st) setStats(st);
      })
      .catch((err) => {
        setFetchError(err instanceof Error ? err.message : 'Failed to fetch event history');
      })
      .finally(() => setIsLoading(false));
  }, [dash?.vehicle?.id, dash?.owner?.id]);

  useEffect(() => {
    loadHistory();
    const interval = setInterval(loadHistory, 6000);
    return () => clearInterval(interval);
  }, [loadHistory]);

  // Real-time synchronization when WebSocket broadcasts new safety event
  useEffect(() => {
    const handleWsSafetyEvent = () => {
      loadHistory();
    };
    window.addEventListener('safety_event_persisted', handleWsSafetyEvent);
    return () => window.removeEventListener('safety_event_persisted', handleWsSafetyEvent);
  }, [loadHistory]);

  const filteredEvents = events.filter((e) => {
    const s = e.state.toUpperCase();
    if (filter === 'MICROSLEEP') return s.includes('MICROSLEEP') || s.includes('SLEEP');
    if (filter === 'DROWSY') return s.includes('DROWSY');
    if (filter === 'AWAKE') return s.includes('AWAKE') || s.includes('NORMAL') || s.includes('ALERT');
    return true;
  });

  const totalCount = stats.total_events_count || events.length;
  const drowsyCount = stats.drowsy_events_count || events.filter((e) => e.state.toUpperCase().includes('DROWSY')).length;
  const sleepCount = stats.microsleep_events_count || events.filter((e) => e.state.toUpperCase().includes('MICROSLEEP') || e.state.toUpperCase().includes('SLEEP')).length;
  const awakeCount = stats.awake_recoveries_count || events.filter((e) => e.state.toUpperCase().includes('AWAKE') || e.state.toUpperCase().includes('NORMAL') || e.state.toUpperCase().includes('ALERT')).length;

  return (
    <div className="page-container">
      <div className="page-header">
        <div>
          <h2 className="page-title">Drowsiness History</h2>
          <p className="page-subtitle">Chronological record of driver alertness, fatigue, and posture events</p>
        </div>
        <button className="btn-toll-action" onClick={loadHistory} disabled={isLoading}>
          <RefreshCw size={13} strokeWidth={2} />
          {isLoading ? 'Refreshing…' : 'Refresh History'}
        </button>
      </div>

      {fetchError && (
        <div style={{ padding: '12px 16px', background: '#FEF2F2', border: '1px solid #FECACA', borderRadius: '8px', marginBottom: '16px', color: '#DC2626', display: 'flex', alignItems: 'center', gap: '8px' }}>
          <AlertTriangle size={15} strokeWidth={2} />
          <span>Error connecting to server: {fetchError}. Click Refresh to retry.</span>
        </div>
      )}

      {/* Aggregate Stats */}
      <div className="history-stat-cards">
        <div className="stat-card">
          <span className="stat-label">TOTAL SAFETY EVENTS</span>
          <span className="stat-value">{totalCount}</span>
          <span className="stat-sub">Recorded in database</span>
        </div>
        <div className="stat-card">
          <span className="stat-label">DROWSY WARNINGS</span>
          <span className="stat-value txt-amber">{drowsyCount}</span>
          <span className="stat-sub">Driver attention required</span>
        </div>
        <div className="stat-card">
          <span className="stat-label">MICROSLEEP ALERTS</span>
          <span className="stat-value txt-red">{sleepCount}</span>
          <span className="stat-sub">Critical fatigue detected</span>
        </div>
        <div className="stat-card">
          <span className="stat-label">AWAKE RECOVERIES</span>
          <span className="stat-value txt-green">{awakeCount}</span>
          <span className="stat-sub">Normal posture restored</span>
        </div>
      </div>

      {/* History Table */}
      <div className="history-table-card">
        <div className="card-header" style={{ display: 'flex', alignItems: 'center', justifyContent: 'space-between' }}>
          <div className="header-badge-group">
            <span className="card-title">EVENT LOG</span>
            <span className="muted small">{filteredEvents.length} events shown</span>
          </div>

          {/* Filter Pills */}
          <div className="history-filter-bar">
            {(['ALL', 'MICROSLEEP', 'DROWSY', 'AWAKE'] as const).map((f) => (
              <button
                key={f}
                className={`filter-btn ${filter === f ? 'active' : ''}`}
                onClick={() => setFilter(f)}
              >
                {f}
              </button>
            ))}
          </div>
        </div>

        {filteredEvents.length === 0 ? (
          <div className="empty-state">
            <span className="empty-icon"><ShieldCheck size={36} strokeWidth={1.5} /></span>
            <span className="empty-title">No safety events recorded.</span>
            <span className="empty-desc">
              Events will appear here automatically when the driver is detected as Drowsy or Sleeping during an active session.
            </span>
          </div>
        ) : (
          <div className="table-responsive">
            <table className="history-table">
              <thead>
                <tr>
                  <th>TIME</th>
                  <th>STATUS</th>
                  <th>DESCRIPTION / DETAILS</th>
                  <th>METRICS</th>
                  <th>SEVERITY</th>
                  <th>TRIP ID</th>
                </tr>
              </thead>
              <tbody>
                {filteredEvents.map((ev, i) => {
                  const isMicrosleep = ev.state.includes('MICROSLEEP') || ev.state.includes('SLEEP');
                  const isDrowsy = ev.state.includes('DROWSY');
                  const isAwake = ev.state.includes('AWAKE') || ev.state.includes('NORMAL') || ev.state.includes('ALERT');
                  const statusLabel = isMicrosleep ? 'MICROSLEEP' : isDrowsy ? 'DROWSY' : isAwake ? 'AWAKE RECOVERY' : 'SAFETY EVENT';
                  const badgeClass = isMicrosleep ? 'badge-red' : isDrowsy ? 'badge-amber' : 'badge-green';

                  return (
                    <tr key={ev.id || i}>
                      <td className="mono">{fmtTime(ev.timestamp)}</td>
                      <td>
                        <span className={`status-badge ${badgeClass}`}>{statusLabel}</span>
                      </td>
                      <td className="event-desc-cell">
                        {ev.description || (isMicrosleep ? 'Critical fatigue event' : isDrowsy ? 'Attention warning' : 'Awake recovery')}
                      </td>
                      <td className="mono small muted">
                        {ev.perclos !== undefined && ev.perclos !== null ? `PERCLOS: ${ev.perclos}% ` : ''}
                        {ev.ear ? `EAR: ${ev.ear} ` : ''}
                        {ev.mar ? `MAR: ${ev.mar}` : ''}
                        {!ev.perclos && !ev.ear && !ev.mar ? '--' : ''}
                      </td>
                      <td>
                        <span className={`risk-tag ${ev.risk_level === 'HIGH' ? 'risk-high' : ev.risk_level === 'MEDIUM' ? 'risk-med' : 'risk-low'}`}>
                          {ev.risk_level || (isMicrosleep ? 'HIGH' : isDrowsy ? 'MEDIUM' : 'LOW')}
                        </span>
                      </td>
                      <td className="mono small muted">{ev.trip_id ? ev.trip_id.slice(0, 8) : '--'}</td>
                    </tr>
                  );
                })}
              </tbody>
            </table>
          </div>
        )}
      </div>
    </div>
  );
}

// ─────────────────────────────────────────────────────────────
// Emergency History Item type
// ─────────────────────────────────────────────────────────────
interface EmergencyHistoryItem {
  id: string;
  trip_id?: string | null;
  vehicle_id?: string | null;
  status: string;
  microsleep_count: number | null;
  drowsiness_percentage: number | null;
  latitude: number | null;
  longitude: number | null;
  place_name: string | null;
  triggered_at: string | null;
  detected_at: string;
  response_message: string | null;
  vehicle_plate?: string | null;
  responded_at: string | null;
  cancelled_at: string | null;
  cancelled_reason: string | null;
  resolved_at: string | null;
  assistance_name?: string | null;
  assistance_distance_km?: number | null;
  sms_status?: string | null;
  sms_sent_at?: string | null;
  assistance_phone_number?: string | null;
  assistance_response_status?: string | null;
  response_source?: string | null;
  raw_response?: string | null;
}

interface TollContactItem {
  id: string;
  name: string;
  highway?: string | null;
  location_description?: string | null;
  km_marker?: number | null;
  phone_number: string;
  latitude?: number | null;
  longitude?: number | null;
  is_active: boolean;
  is_default: boolean;
  is_test_contact: boolean;
  notes?: string | null;
  created_at: string;
  distance_km?: number | null;
}

function haversineDistanceKm(lat1: number, lon1: number, lat2: number, lon2: number): number {
  const R = 6371; // Earth's radius in km
  const dLat = ((lat2 - lat1) * Math.PI) / 180;
  const dLon = ((lon2 - lon1) * Math.PI) / 180;
  const a =
    Math.sin(dLat / 2) * Math.sin(dLat / 2) +
    Math.cos((lat1 * Math.PI) / 180) *
      Math.cos((lat2 * Math.PI) / 180) *
      Math.sin(dLon / 2) *
      Math.sin(dLon / 2);
  const c = 2 * Math.atan2(Math.sqrt(a), Math.sqrt(1 - a));
  return R * c;
}

// ─────────────────────────────────────────────────────────────
// Page 4: Emergency Assistance View
// ─────────────────────────────────────────────────────────────
function EmergencyAssistancePage({
  dash,
  drowsiness,
  gpsState,
}: {
  dash: DashboardState | null;
  drowsiness: DrowsinessData;
  gpsState: LiveGPSState;
}) {
  const [loading, setLoading] = useState(false);
  const [result, setResult] = useState<EmergencyResult | null>(null);
  const [placeName, setPlaceName] = useState<string>('');
  const [error, setError] = useState('');
  const [history, setHistory] = useState<EmergencyHistoryItem[]>([]);
  const [historyLoading, setHistoryLoading] = useState(false);

  // Toll Contacts, Nearby Radius & SMS Gateway State
  const [tollContacts, setTollContacts] = useState<TollContactItem[]>([]);
  const [tollLoading, setTollLoading] = useState(false);
  const [tollActionLoading, setTollActionLoading] = useState(false);
  const [tollMessage, setTollMessage] = useState<{ text: string; type: 'success' | 'error' | 'info' } | null>(null);
  const [showAddForm, setShowAddForm] = useState(false);
  const [nearbyRadiusKm, setNearbyRadiusKm] = useState<number>(30);
  const [filterMode, setFilterMode] = useState<'NEARBY' | 'ALL'>('NEARBY');
  const [testSmsModal, setTestSmsModal] = useState<{
    contactName: string;
    phoneNumber: string;
    messagePreview: string;
    status: string;
    dispatchedAt: string;
    note: string;
  } | null>(null);

  // Add Contact Form State
  const [formName, setFormName] = useState('');
  const [formHighway, setFormHighway] = useState('NH-48');
  const [formLocation, setFormLocation] = useState('');
  const [formKmMarker, setFormKmMarker] = useState('');
  const [formPhone, setFormPhone] = useState('+91');
  const [formLat, setFormLat] = useState('');
  const [formLon, setFormLon] = useState('');
  const [formIsDefault, setFormIsDefault] = useState(false);
  const [formIsTest, setFormIsTest] = useState(true);
  const [formNotes, setFormNotes] = useState('');

  const vehicle = dash?.vehicle;

  // Active coordinates: prefer browser live GPS, fallback to persisted vehicle location
  const activeLat = gpsState.latitude ?? dash?.location?.latitude ?? null;
  const activeLon = gpsState.longitude ?? dash?.location?.longitude ?? null;
  const hasGps = activeLat !== null && activeLon !== null;

  // Compute displayed contacts filtered and sorted by GPS distance
  const displayedContacts = useMemo(() => {
    const withDistance = tollContacts.map((c) => {
      let distance_km: number | null = null;
      if (activeLat !== null && activeLon !== null && c.latitude != null && c.longitude != null) {
        distance_km = haversineDistanceKm(activeLat, activeLon, c.latitude, c.longitude);
      }
      return { ...c, distance_km };
    });

    if (filterMode === 'NEARBY') {
      if (!hasGps) return [];
      return withDistance
        .filter((c) => c.distance_km !== null && c.distance_km <= nearbyRadiusKm)
        .sort((a, b) => (a.distance_km ?? 999999) - (b.distance_km ?? 999999));
    } else {
      return [...withDistance].sort((a, b) => {
        if (a.distance_km !== null && b.distance_km !== null) return a.distance_km - b.distance_km;
        if (a.distance_km !== null) return -1;
        if (b.distance_km !== null) return 1;
        return a.name.localeCompare(b.name);
      });
    }
  }, [tollContacts, filterMode, activeLat, activeLon, hasGps, nearbyRadiusKm]);

  // Load emergency history from backend (for the active vehicle / owner, across all sessions)
  const loadHistory = useCallback(async () => {
    setHistoryLoading(true);
    try {
      const vehicleId = dash?.vehicle?.id;
      const ownerId = dash?.owner?.id;
      const params = new URLSearchParams();
      if (vehicleId) params.set('vehicle_id', vehicleId);
      else if (ownerId) params.set('owner_id', ownerId);
      const query = params.toString();
      const suffix = query ? `?${query}` : '';
      const res = await fetch(`${apiBase()}/api/v1/emergency/history${suffix}`);
      if (res.ok) {
        const data = await res.json();
        setHistory(Array.isArray(data) ? (data as EmergencyHistoryItem[]) : []);
      } else {
        const r2 = await fetch(`${apiBase()}/api/v1/emergency/history/all${suffix}`);
        if (r2.ok) {
          const data2 = await r2.json();
          setHistory(Array.isArray(data2) ? (data2 as EmergencyHistoryItem[]) : []);
        }
      }
    } catch {
      setHistory([]);
    } finally {
      setHistoryLoading(false);
    }
  }, [dash?.vehicle?.id, dash?.owner?.id]);

  useEffect(() => {
    loadHistory();
    const handleUpdate = () => {
      loadHistory();
    };
    window.addEventListener('emergency_updated', handleUpdate);
    return () => {
      window.removeEventListener('emergency_updated', handleUpdate);
    };
  }, [loadHistory]);

  // Load registered toll contacts
  const loadTollContacts = useCallback(async () => {
    setTollLoading(true);
    try {
      const res = await fetch(`${apiBase()}/api/v1/toll-contacts/`);
      if (res.ok) {
        const data = await res.json();
        setTollContacts(data as TollContactItem[]);
      }
    } catch {
      // ignore
    } finally {
      setTollLoading(false);
    }
  }, []);

  useEffect(() => {
    loadTollContacts();
  }, [loadTollContacts]);

  async function handleSeedDemoContacts() {
    setTollActionLoading(true);
    setTollMessage(null);
    try {
      const res = await fetch(`${apiBase()}/api/v1/toll-contacts/seed-demo`, { method: 'POST' });
      const data = await res.json();
      if (res.ok) {
        const seededCount = Array.isArray(data.seeded) ? data.seeded.length : 0;
        const skippedCount = Array.isArray(data.skipped) ? data.skipped.length : 0;
        setTollMessage({
          text: `Demo contacts seeded: ${seededCount} created, ${skippedCount} already existed.`,
          type: 'success',
        });
        await loadTollContacts();
      } else {
        setTollMessage({ text: data.detail || 'Failed to seed demo contacts', type: 'error' });
      }
    } catch (err: unknown) {
      setTollMessage({ text: err instanceof Error ? err.message : 'Error connecting to backend', type: 'error' });
    } finally {
      setTollActionLoading(false);
    }
  }

  async function handleToggleActive(contact: TollContactItem) {
    try {
      const res = await fetch(`${apiBase()}/api/v1/toll-contacts/${contact.id}`, {
        method: 'PUT',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ is_active: !contact.is_active }),
      });
      if (res.ok) {
        await loadTollContacts();
      }
    } catch {
      // ignore
    }
  }

  async function handleDeleteContact(contactId: string, name: string) {
    if (!window.confirm(`Delete toll plaza contact "${name}"?`)) return;
    try {
      const res = await fetch(`${apiBase()}/api/v1/toll-contacts/${contactId}`, { method: 'DELETE' });
      if (res.ok) {
        setTollMessage({ text: `Removed "${name}" from emergency contacts.`, type: 'info' });
        await loadTollContacts();
      }
    } catch {
      // ignore
    }
  }

  async function handleTestSms(contact: TollContactItem) {
    setTollActionLoading(true);
    setTollMessage(null);
    try {
      const res = await fetch(`${apiBase()}/api/v1/toll-contacts/${contact.id}/test-sms`, { method: 'POST' });
      const data = await res.json();
      if (res.ok) {
        setTestSmsModal({
          contactName: data.contact_name,
          phoneNumber: data.recipient_phone,
          messagePreview: data.simulated_sms_body,
          status: data.status,
          dispatchedAt: data.simulated_at,
          note: data.note,
        });
      } else {
        setTollMessage({ text: data.detail || 'Test SMS request failed', type: 'error' });
      }
    } catch (err: unknown) {
      setTollMessage({ text: err instanceof Error ? err.message : 'Error dispatching test SMS', type: 'error' });
    } finally {
      setTollActionLoading(false);
    }
  }

  async function handleCreateContact(e: React.FormEvent) {
    e.preventDefault();
    setTollActionLoading(true);
    setTollMessage(null);
    try {
      const payload = {
        name: formName.trim(),
        highway: formHighway.trim() || null,
        location_description: formLocation.trim() || null,
        km_marker: formKmMarker ? parseFloat(formKmMarker) : null,
        phone_number: formPhone.trim(),
        latitude: formLat ? parseFloat(formLat) : null,
        longitude: formLon ? parseFloat(formLon) : null,
        is_default: formIsDefault,
        is_test_contact: formIsTest,
        notes: formNotes.trim() || null,
      };
      const res = await fetch(`${apiBase()}/api/v1/toll-contacts/`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify(payload),
      });
      if (!res.ok) {
        const d = await res.json();
        throw new Error(d.detail || 'Failed to create toll contact');
      }
      setTollMessage({ text: `Toll contact "${formName}" registered successfully!`, type: 'success' });
      setShowAddForm(false);
      setFormName('');
      setFormLocation('');
      setFormKmMarker('');
      setFormPhone('+91');
      setFormLat('');
      setFormLon('');
      setFormNotes('');
      await loadTollContacts();
    } catch (err: unknown) {
      setTollMessage({ text: err instanceof Error ? err.message : 'Error registering contact', type: 'error' });
    } finally {
      setTollActionLoading(false);
    }
  }

  async function triggerEmergency() {
    setLoading(true);
    setError('');
    setResult(null);
    setPlaceName('');

    try {
      const res = await fetch(`${apiBase()}/api/v1/emergency/trigger`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({
          vehicle_id: vehicle?.id || null,
          reason: 'DASHBOARD_EMERGENCY',
          driver_status: drowsiness.state || 'UNKNOWN',
          drowsiness_level: drowsiness.perclos || 0.0,
        }),
      });

      if (!res.ok) {
        const d = await res.json();
        throw new Error(d.detail || 'Emergency request failed');
      }

      const data: EmergencyResult = await res.json();
      setResult(data);
      window.dispatchEvent(new Event('emergency_updated'));

      // Free Nominatim Reverse Geocoding
      const lat = data.vehicle_location.latitude;
      const lon = data.vehicle_location.longitude;
      try {
        const geo = await fetch(
          `https://nominatim.openstreetmap.org/reverse?lat=${lat}&lon=${lon}&format=json`,
          { headers: { 'User-Agent': 'SmartDriveGuardian/2.0' } }
        );
        if (geo.ok) {
          const geoData = await geo.json();
          const addr = geoData.address;
          const parts = [addr.suburb, addr.city_district, addr.city, addr.state].filter(Boolean);
          setPlaceName(parts.slice(0, 2).join(', ') || geoData.display_name?.split(',')[0] || '');
        }
      } catch {
        setPlaceName('');
      }
    } catch (err: unknown) {
      setError(err instanceof Error ? err.message : 'Failed to trigger emergency assistance');
    } finally {
      setLoading(false);
    }
  }

  return (
    <div className="page-container">
      <div className="page-header">
        <div>
          <h2 className="page-title">Emergency Assistance</h2>
          <p className="page-subtitle">Instant highway safety dispatch, toll gate lookup, and owner emergency alerts</p>
        </div>
      </div>

      {/* Emergency Action Banner */}
      <div className="emergency-hero-card">
        <div className="hero-alert-content">
          <div className="alert-icon-lg">
            <Siren size={26} strokeWidth={2} />
          </div>
          <div className="alert-text-block">
            <h3>Request Highway Emergency Assistance (Manual Demo)</h3>
            <p>
              In case of critical fatigue, accidents, or distress, pressing this button triggers immediate system response:
              identifying the vehicle GPS position, finding nearest highway support, creating emergency logs, and alerting the owner.
              Automatic emergencies are triggered when two separate microsleep events occur.
            </p>
          </div>
        </div>

        <button
          id="btn-emergency-trigger"
          className={`btn-emergency-hero ${loading ? 'loading' : ''}`}
          onClick={triggerEmergency}
          disabled={loading}
        >
          <Siren size={17} strokeWidth={2.2} />
          {loading ? 'DISPATCHING ASSISTANCE…' : 'REQUEST HIGHWAY ASSISTANCE (MANUAL DEMO)'}
        </button>
      </div>

      {error && <div className="emergency-error-card">{error}</div>}

      {/* Emergency Result Section */}
      {result && (
        <div className="emergency-result-grid">
          {/* Section 1: Location */}
          <div className="info-card">
            <div className="card-header">
              <span className="card-title">1. EMERGENCY VEHICLE LOCATION</span>
              <span className="status-badge badge-red">EMERGENCY ACTIVE</span>
            </div>
            <div className="card-body">
              <div className="data-row">
                <span className="data-label">Place Name</span>
                <span className="data-val highlight">{placeName || 'Location name unavailable (Reverse geocoding)'}</span>
              </div>
              <div className="data-row">
                <span className="data-label">GPS Coordinates</span>
                <span className="data-val mono">
                  {result.vehicle_location.latitude.toFixed(6)}, {result.vehicle_location.longitude.toFixed(6)}
                </span>
              </div>
              <div className="data-row">
                <span className="data-label">Source</span>
                <span className="data-val muted">{result.vehicle_location.source || 'GPS'}</span>
              </div>
              {result.vehicle_location.source?.includes('PLACEHOLDER') && (
                <div className="note-box">
                  <AlertTriangle size={13} strokeWidth={2} /> GPS hardware disconnected — coordinates are approximate fallback
                </div>
              )}
            </div>
          </div>

          {/* Section 2: Nearest Highway / Toll Assistance */}
          <div className="info-card">
            <div className="card-header">
              <span className="card-title">2. NEAREST HIGHWAY / TOLL ASSISTANCE</span>
              <span className="status-badge badge-blue">TOLL SUPPORT</span>
            </div>
            <div className="card-body">
              {result.nearest_toll ? (
                <>
                  <div className="data-row">
                    <span className="data-label">Toll Plaza Name</span>
                    <span className="data-val highlight">{result.nearest_toll.name}</span>
                  </div>
                  <div className="data-row">
                    <span className="data-label">Highway</span>
                    <span className="data-val">{result.nearest_toll.highway}</span>
                  </div>
                  <div className="data-row">
                    <span className="data-label">Distance</span>
                    <span className="data-val txt-blue">{result.nearest_toll.distance_km.toFixed(1)} km away</span>
                  </div>
                  <div className="data-row">
                    <span className="data-label">Toll Coordinates</span>
                    <span className="data-val mono">
                      {result.nearest_toll.latitude.toFixed(4)}, {result.nearest_toll.longitude.toFixed(4)}
                    </span>
                  </div>
                  <div className="note-box info">
                    <MapPin size={13} strokeWidth={2} /> Demo assistance location (static development reference data of Indian NH toll plazas).
                  </div>
                </>
              ) : (
                <p className="muted">No toll assistance located within range.</p>
              )}
            </div>
          </div>

          {/* Section 3: Owner Notification */}
          <div className="info-card">
            <div className="card-header">
              <span className="card-title">3. OWNER NOTIFICATION</span>
              <span className={`status-badge ${result.owner_notified ? 'badge-green' : 'badge-neutral'}`}>
                {result.owner_notified ? 'NOTIFICATION SENT' : 'PENDING'}
              </span>
            </div>
            <div className="card-body">
              <div className="data-row">
                <span className="data-label">WebSocket Broadcast</span>
                <span className="data-val txt-green" style={{ display: 'inline-flex', alignItems: 'center', gap: '5px' }}>
                  {result.owner_notified ? (
                    <><CheckCircle2 size={14} strokeWidth={2} /> Notification sent via WebSocket</>
                  ) : (
                    'Failed to broadcast'
                  )}
                </span>
              </div>
              <div className="data-row">
                <span className="data-label">SMS Alert Status</span>
                <span className="data-val txt-amber">SMS service not configured</span>
              </div>
              <div className="data-row">
                <span className="data-label">Triggered At</span>
                <span className="data-val mono">{fmtTime(result.triggered_at)}</span>
              </div>
              <div className="note-box">
                <Info size={13} strokeWidth={2} /> Twilio credentials not configured in backend/.env — alerts broadcasted via active WebSocket sessions.
              </div>
            </div>
          </div>
        </div>
      )}

      {/* ── Emergency History ── */}
      <div className="history-table-card" style={{ marginTop: '0.5rem' }}>
        <div className="card-header">
          <div className="header-badge-group">
            <span className="card-title">EMERGENCY HISTORY LOG</span>
            <span className="muted small">
              {historyLoading ? 'Loading…' : `${history.length} records`}
            </span>
          </div>
          <button
            className="btn-toll-action"
            onClick={loadHistory}
            disabled={historyLoading}
            title="Refresh emergency history"
          >
            <RefreshCw size={13} strokeWidth={2} /> Refresh
          </button>
        </div>

        {history.length === 0 && !historyLoading ? (
          <div className="empty-state">
            <span className="empty-icon"><ShieldCheck size={36} strokeWidth={1.5} /></span>
            <span className="empty-title">No emergency events recorded.</span>
            <span className="empty-desc">
              Emergency records will appear here automatically when microsleep events trigger an
              automatic emergency (≥ 2 microsleep events), or when a manual emergency is triggered.
              These records persist across restarts.
            </span>
          </div>
        ) : historyLoading ? (
          <div className="empty-state">
            <span className="empty-desc">Loading emergency history…</span>
          </div>
        ) : (
          <div className="emergency-history-list">
            {history.map((ev) => {
              const statusBadge =
                ev.status === 'ACTIVE' ? 'badge-red' :
                ev.status === 'DRIVER_RECOVERED' ? 'badge-amber' :
                ev.status === 'ASSISTANCE_RESPONDED' ? 'badge-blue' :
                ev.status === 'RESOLVED' ? 'badge-green' :
                ev.status === 'CANCELLED' ? 'badge-neutral' : 'badge-neutral';

              const displayTime = ev.triggered_at || ev.detected_at;
              const locationStr = ev.place_name ||
                (ev.latitude ? `${ev.latitude.toFixed(4)}, ${ev.longitude?.toFixed(4)}` : 'Location unavailable');

              return (
                <div className="emergency-history-card" key={ev.id}>
                  <div className="emg-hist-header">
                    <div className="emg-hist-id-group">
                      <span className="emg-hist-badge-icon"><Siren size={16} strokeWidth={2} /></span>
                      <span className="emg-hist-id">Emergency #{ev.id.slice(-8).toUpperCase()}</span>
                    </div>
                    <span className={`status-badge ${statusBadge}`}>
                      {ev.status.replace(/_/g, ' ')}
                    </span>
                  </div>

                  <div className="emg-hist-grid">
                    <div className="emg-hist-field">
                      <span className="emg-hist-label">Vehicle</span>
                      <span className="emg-hist-value mono">{ev.vehicle_plate || dash?.vehicle?.plate_number || '—'}</span>
                    </div>

                    <div className="emg-hist-field">
                      <span className="emg-hist-label">Trip</span>
                      <span className="emg-hist-value mono">Trip #{ev.trip_id ? ev.trip_id.slice(-8).toUpperCase() : 'ACTIVE'}</span>
                    </div>

                    <div className="emg-hist-field">
                      <span className="emg-hist-label">Microsleep Events</span>
                      <span className="emg-hist-value txt-red" style={{ fontWeight: 700 }}>
                        {ev.microsleep_count != null ? ev.microsleep_count : '—'}
                      </span>
                    </div>

                    <div className="emg-hist-field">
                      <span className="emg-hist-label">Location</span>
                      <span className="emg-hist-value">{locationStr}</span>
                    </div>

                    <div className="emg-hist-field">
                      <span className="emg-hist-label">Coordinates</span>
                      <span className="emg-hist-value mono">
                        {ev.latitude ? `${ev.latitude.toFixed(6)}, ${ev.longitude?.toFixed(6)}` : '—'}
                      </span>
                    </div>

                    <div className="emg-hist-field">
                      <span className="emg-hist-label">Nearest Assistance</span>
                      <span className="emg-hist-value">{ev.assistance_name || '—'}</span>
                    </div>

                    <div className="emg-hist-field">
                      <span className="emg-hist-label">Distance</span>
                      <span className="emg-hist-value txt-blue">
                        {ev.assistance_distance_km != null ? `${ev.assistance_distance_km.toFixed(1)} km` : '—'}
                      </span>
                    </div>

                    <div className="emg-hist-field">
                      <span className="emg-hist-label">Emergency Time</span>
                      <span className="emg-hist-value mono">{displayTime ? fmtTime(displayTime) : '—'}</span>
                    </div>

                    <div className="emg-hist-field">
                      <span className="emg-hist-label">SMS Status</span>
                      <span className={`emg-hist-value ${
                        ev.sms_status === 'SMS_FAILED' ? 'txt-red' :
                        ev.sms_status === 'SMS_SIMULATED' ? 'txt-orange' :
                        ev.sms_status === 'SMS_DELIVERED' ? 'txt-green' : 'txt-blue'
                      }`} style={{ fontWeight: 600 }}>
                        {ev.sms_status ? (ev.sms_status === 'SMS_SIMULATED' ? 'SIMULATED (TEST)' : ev.sms_status.replace('SMS_', '')) : 'SENT'}
                      </span>
                    </div>

                    <div className="emg-hist-field">
                      <span className="emg-hist-label">Response</span>
                      <span className={`emg-hist-value ${
                        ev.assistance_response_status === 'ACCEPTED' ? 'txt-green' :
                        ev.assistance_response_status === 'REJECTED' ? 'txt-red' : 'txt-amber'
                      }`} style={{ fontWeight: 600 }}>
                        {ev.assistance_response_status || (ev.status === 'ASSISTANCE_RESPONDED' ? 'ACCEPTED' : 'PENDING')}
                      </span>
                    </div>

                    <div className="emg-hist-field">
                      <span className="emg-hist-label">Response Source</span>
                      <span className="emg-hist-value" style={{ fontWeight: 600 }}>
                        {ev.response_source || (ev.assistance_phone_number ? 'SMS' : ev.status === 'ASSISTANCE_RESPONDED' ? 'MANUAL' : '—')}
                      </span>
                    </div>

                    {ev.responded_at && (
                      <div className="emg-hist-field">
                        <span className="emg-hist-label">Response Time</span>
                        <span className="emg-hist-value mono">{fmtTime(ev.responded_at)}</span>
                      </div>
                    )}

                    {ev.assistance_phone_number && (
                      <div className="emg-hist-field">
                        <span className="emg-hist-label">Assistance Phone</span>
                        <span className="emg-hist-value mono">{ev.assistance_phone_number}</span>
                      </div>
                    )}
                  </div>

                  {ev.response_message && (
                    <div className="emg-hist-response-box">
                      <div className="emg-hist-response-header">
                        <span className="emg-hist-label">Toll Response:</span>
                        {ev.responded_at && (
                          <span className="emg-hist-sub mono" style={{ fontSize: '11px', color: '#7d8590' }}>
                            Responded: {fmtTime(ev.responded_at)}
                          </span>
                        )}
                      </div>
                      <p className="emg-hist-response-msg">"{ev.response_message}"</p>
                    </div>
                  )}
                </div>
              );
            })}
          </div>
        )}
      </div>

      {/* ── Highway Toll Plaza Contacts & SMS Gateway ── */}
      <div className="history-table-card" style={{ marginTop: '2rem' }}>
        <div className="card-header" style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', flexWrap: 'wrap', gap: '10px' }}>
          <div>
            <span className="card-title">HIGHWAY TOLL PLAZA CONTACTS & SMS GATEWAY</span>
            <span className="muted small" style={{ display: 'block', marginTop: '2px' }}>
              Registered highway checkpoints alerted via SMS during driver fatigue emergencies
            </span>
          </div>
          <div style={{ display: 'flex', gap: '8px', alignItems: 'center', flexWrap: 'wrap' }}>
            <button
              id="btn-seed-toll-contacts"
              className="btn-toll-action"
              onClick={handleSeedDemoContacts}
              disabled={tollActionLoading}
              title="Seed 5 standard NHAI highway checkpoint demo contacts (test data)"
            >
              <Sprout size={13} strokeWidth={2} /> Seed Demo Contacts
            </button>
            <button
              id="btn-toggle-add-contact"
              className="btn-toll-action primary"
              onClick={() => setShowAddForm(!showAddForm)}
            >
              {showAddForm ? (
                <><X size={13} strokeWidth={2} /> Close Form</>
              ) : (
                <><UserPlus size={13} strokeWidth={2} /> Add Toll Contact</>
              )}
            </button>
            <button
              id="btn-refresh-toll-contacts"
              className="btn-toll-action"
              onClick={loadTollContacts}
              disabled={tollLoading}
              title="Refresh toll contact list"
            >
              <RefreshCw size={13} strokeWidth={2} /> Refresh
            </button>
          </div>
        </div>

        {/* Location & Radius Control Bar */}
        <div className="toll-filter-bar" style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', flexWrap: 'wrap', gap: '12px', padding: '12px 18px', background: '#F8F9FB', borderBottom: '1px solid #ECEEF2' }}>
          <div className="toll-mode-toggles" style={{ display: 'flex', gap: '6px' }}>
            <button
              type="button"
              className={`filter-btn ${filterMode === 'NEARBY' ? 'active' : ''}`}
              style={{ display: 'inline-flex', alignItems: 'center', gap: '5px' }}
              onClick={() => setFilterMode('NEARBY')}
            >
              <MapPin size={12} strokeWidth={2} /> Nearby Checkpoints ({hasGps ? `${displayedContacts.length} within ${nearbyRadiusKm}km` : 'GPS Off'})
            </button>
            <button
              type="button"
              className={`filter-btn ${filterMode === 'ALL' ? 'active' : ''}`}
              style={{ display: 'inline-flex', alignItems: 'center', gap: '5px' }}
              onClick={() => setFilterMode('ALL')}
            >
              <ClipboardList size={12} strokeWidth={2} /> All Registered ({tollContacts.length})
            </button>
          </div>

          {filterMode === 'NEARBY' && (
            <div className="toll-radius-selector" style={{ display: 'flex', gap: '6px', alignItems: 'center', flexWrap: 'wrap' }}>
              <span className="muted" style={{ fontSize: '12px', fontWeight: 600 }}>RADIUS:</span>
              {[15, 30, 50, 100].map((r) => (
                <button
                  key={r}
                  type="button"
                  className={`btn-radius-chip ${nearbyRadiusKm === r ? 'active' : ''}`}
                  onClick={() => setNearbyRadiusKm(r)}
                >
                  {r} km {r === 30 ? '(Default)' : ''}
                </button>
              ))}
              <div style={{ display: 'flex', alignItems: 'center', gap: '4px' }}>
                <input
                  type="number"
                  min="5"
                  max="500"
                  style={{
                    width: '60px',
                    padding: '4px 6px',
                    background: '#FFFFFF',
                    border: '1px solid #D9DCE1',
                    borderRadius: '6px',
                    color: '#25282D',
                    fontSize: '11px',
                  }}
                  value={nearbyRadiusKm}
                  onChange={(e) => {
                    const val = parseFloat(e.target.value);
                    if (!isNaN(val) && val > 0) setNearbyRadiusKm(val);
                  }}
                  title="Custom search radius in km"
                />
                <span className="muted" style={{ fontSize: '11px' }}>km</span>
              </div>
            </div>
          )}
        </div>

        {/* GPS Status Indicator for Toll Discovery */}
        <div style={{ padding: '9px 18px', background: '#FFFFFF', borderBottom: '1px solid #ECEEF2', fontSize: '12px', display: 'flex', alignItems: 'center', justifyContent: 'space-between', flexWrap: 'wrap', gap: '8px' }}>
          {hasGps ? (
            <div style={{ display: 'flex', alignItems: 'center', gap: '8px' }}>
              <span style={{ width: 8, height: 8, borderRadius: '50%', background: '#16A34A', display: 'inline-block' }} />
              <span style={{ color: '#374151' }}>
                Live GPS Position: <strong className="mono txt-blue">{activeLat!.toFixed(4)}, {activeLon!.toFixed(4)}</strong>
              </span>
              {gpsState.accuracy && (
                <span className="muted" style={{ fontSize: '11px' }}>(±{Math.round(gpsState.accuracy)}m accuracy)</span>
              )}
            </div>
          ) : (
            <div className="txt-amber" style={{ display: 'flex', alignItems: 'center', gap: '6px' }}>
              <AlertTriangle size={14} strokeWidth={2} />
              <span>Vehicle GPS coordinates currently unavailable. Location-based nearby matching requires GPS access. Switch to "All Registered" or grant browser location permission.</span>
            </div>
          )}
          <span className="muted" style={{ fontSize: '11px' }}>
            {filterMode === 'NEARBY' ? `Showing contacts within ${nearbyRadiusKm} km sorted nearest first` : `Showing all ${tollContacts.length} registered contacts`}
          </span>
        </div>

        {/* Info banner */}
        <div className="toll-info-banner" style={{ margin: '14px 18px' }}>
          <div className="toll-banner-icon"><Info size={18} strokeWidth={2} /></div>
          <div className="toll-banner-text">
            <strong>Emergency Dispatch Priority:</strong> When an emergency occurs, the system matches the nearest registered checkpoint by Haversine distance.
            All demo checkpoints are visibly marked as test data. In <em>Simulation Mode</em> (<code>EMERGENCY_SMS_TEST_MODE=true</code>), simulated SMS alerts with full message previews are generated without incurring Twilio carrier costs.
          </div>
        </div>

        {tollMessage && (
          <div className={`toll-alert-box ${tollMessage.type}`} style={{ margin: '0 18px 14px' }}>
            {tollMessage.text}
          </div>
        )}

        {/* Test SMS Feedback Modal / Overlay Card */}
        {testSmsModal && (
          <div className="toll-test-sms-card" style={{ margin: '0 18px 16px' }}>
            <div className="toll-test-header">
              <span className="toll-test-title">
                <FlaskConical size={15} strokeWidth={2} /> SIMULATED SMS DISPATCH PREVIEW
              </span>
              <button
                className="toll-close-btn"
                onClick={() => setTestSmsModal(null)}
                title="Close test preview"
              >
                <X size={15} strokeWidth={2} />
              </button>
            </div>
            <div className="toll-test-body">
              <div className="toll-test-meta">
                <div><strong>Recipient:</strong> {testSmsModal.contactName}</div>
                <div><strong>Phone Number:</strong> <span className="mono">{testSmsModal.phoneNumber}</span></div>
                <div><strong>Delivery Status:</strong> <span className="status-badge badge-amber">{testSmsModal.status}</span></div>
                <div><strong>Timestamp:</strong> <span className="mono">{fmtTime(testSmsModal.dispatchedAt)}</span></div>
              </div>
              <div className="toll-sms-preview-bubble">
                <div className="toll-bubble-header">SMS Preview (as displayed on recipient handset):</div>
                <pre className="toll-bubble-content">{testSmsModal.messagePreview}</pre>
              </div>
              <p className="toll-test-note"><Info size={13} strokeWidth={2} /> {testSmsModal.note}</p>
            </div>
          </div>
        )}

        {/* Add Contact Collapsible Form */}
        {showAddForm && (
          <form className="toll-add-form" style={{ margin: '0 18px 16px' }} onSubmit={handleCreateContact}>
            <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', marginBottom: '14px' }}>
              <h4 className="toll-form-title" style={{ margin: 0 }}>Register Highway Toll Plaza / Emergency Contact</h4>
              {hasGps && (
                <button
                  type="button"
                  className="btn-gps-fill"
                  onClick={() => {
                    setFormLat(activeLat!.toFixed(4));
                    setFormLon(activeLon!.toFixed(4));
                    if (!formLocation) setFormLocation(`GPS (${activeLat!.toFixed(4)}, ${activeLon!.toFixed(4)})`);
                  }}
                  title="Autofill current device coordinates"
                >
                  <MapPin size={12} strokeWidth={2} /> Autofill Vehicle GPS
                </button>
              )}
            </div>
            <div className="toll-form-grid">
              <div className="form-group">
                <label>Plaza / Operator Name *</label>
                <input
                  type="text"
                  required
                  placeholder="e.g. Hejamadi Toll Plaza"
                  value={formName}
                  onChange={(e) => setFormName(e.target.value)}
                />
              </div>
              <div className="form-group">
                <label>Highway (NH Code)</label>
                <input
                  type="text"
                  placeholder="e.g. NH-66 / NH-73"
                  value={formHighway}
                  onChange={(e) => setFormHighway(e.target.value)}
                />
              </div>
              <div className="form-group">
                <label>Phone Number (E.164 Format) *</label>
                <input
                  type="text"
                  required
                  placeholder="+919876543210"
                  value={formPhone}
                  onChange={(e) => setFormPhone(e.target.value)}
                />
              </div>
              <div className="form-group">
                <label>KM Marker (optional)</label>
                <input
                  type="number"
                  step="0.1"
                  placeholder="e.g. 27.0"
                  value={formKmMarker}
                  onChange={(e) => setFormKmMarker(e.target.value)}
                />
              </div>
              <div className="form-group">
                <label>Latitude (GPS)</label>
                <input
                  type="number"
                  step="0.0001"
                  placeholder="e.g. 13.0847"
                  value={formLat}
                  onChange={(e) => setFormLat(e.target.value)}
                />
              </div>
              <div className="form-group">
                <label>Longitude (GPS)</label>
                <input
                  type="number"
                  step="0.0001"
                  placeholder="e.g. 74.7876"
                  value={formLon}
                  onChange={(e) => setFormLon(e.target.value)}
                />
              </div>
              <div className="form-group full-width">
                <label>Location Description</label>
                <input
                  type="text"
                  placeholder="e.g. NH-66, Hejamadi, Coastal Karnataka"
                  value={formLocation}
                  onChange={(e) => setFormLocation(e.target.value)}
                />
              </div>
              <div className="form-group full-width">
                <label>Notes / Instructions</label>
                <input
                  type="text"
                  placeholder="e.g. Contact Toll Control Room for vehicle breakdown or ambulance"
                  value={formNotes}
                  onChange={(e) => setFormNotes(e.target.value)}
                />
              </div>
            </div>

            <div className="toll-form-checkboxes">
              <label className="checkbox-label">
                <input
                  type="checkbox"
                  checked={formIsTest}
                  onChange={(e) => setFormIsTest(e.target.checked)}
                />
                <span>Test / Demo Contact (Prevents accidental real SMS when testing)</span>
              </label>
              <label className="checkbox-label">
                <input
                  type="checkbox"
                  checked={formIsDefault}
                  onChange={(e) => setFormIsDefault(e.target.checked)}
                />
                <span>Default Fallback Contact (Used if vehicle GPS is unavailable)</span>
              </label>
            </div>

            <div className="toll-form-actions">
              <button
                type="submit"
                className="btn-toll-submit"
                disabled={tollActionLoading}
              >
                <CheckCircle2 size={14} strokeWidth={2} />
                {tollActionLoading ? 'Saving…' : 'Save Toll Contact'}
              </button>
              <button
                type="button"
                className="btn-toll-cancel"
                onClick={() => setShowAddForm(false)}
              >
                Cancel
              </button>
            </div>
          </form>
        )}

        {/* Contacts Grid */}
        {tollLoading ? (
          <div className="empty-state">
            <span className="empty-desc">Loading registered toll contacts…</span>
          </div>
        ) : filterMode === 'NEARBY' && !hasGps ? (
          <div className="empty-state">
            <span className="empty-icon"><MapPin size={34} strokeWidth={1.5} /></span>
            <span className="empty-title">Vehicle GPS Required For Nearby Discovery</span>
            <span className="empty-desc">
              Nearby toll contacts are ranked by actual distance from your vehicle. Allow browser location access or switch to <strong>"All Registered"</strong> above.
            </span>
          </div>
        ) : filterMode === 'NEARBY' && displayedContacts.length === 0 ? (
          <div className="empty-state">
            <span className="empty-icon"><Search size={34} strokeWidth={1.5} /></span>
            <span className="empty-title">No Registered Toll Contacts Found Nearby</span>
            <span className="empty-desc">
              No registered highway checkpoints with valid coordinates were found within <strong>{nearbyRadiusKm} km</strong> of your vehicle position ({activeLat!.toFixed(4)}, {activeLon!.toFixed(4)}).<br /><br />
              • Increase the search radius to 50 km or 100 km using the buttons above.<br />
              • Switch to <strong>"All Registered"</strong> to view all contacts.<br />
              • Click <strong>"Add Toll Contact"</strong> to register a new checkpoint for this route.
            </span>
          </div>
        ) : displayedContacts.length === 0 ? (
          <div className="empty-state">
            <span className="empty-icon"><Navigation size={34} strokeWidth={1.5} /></span>
            <span className="empty-title">No toll contacts registered in database.</span>
            <span className="empty-desc">
              Click <strong>"Seed Demo Contacts"</strong> above to populate standard NHAI highway checkpoint demo contacts.
            </span>
          </div>
        ) : (
          <div className="toll-contacts-grid" style={{ padding: '0 18px 18px' }}>
            {displayedContacts.map((c) => (
              <div key={c.id} className={`toll-contact-card ${!c.is_active ? 'inactive' : ''}`}>
                <div className="tc-header">
                  <div className="tc-title-block">
                    <span className="tc-icon"><Navigation size={16} strokeWidth={2} /></span>
                    <div>
                      <h4 className="tc-name">{c.name}</h4>
                      <span className="tc-sub">
                        {c.highway || 'Highway N/A'}
                        {c.km_marker !== null && c.km_marker !== undefined ? ` · km ${c.km_marker}` : ''}
                      </span>
                    </div>
                  </div>
                  <div className="tc-badges">
                    {c.distance_km !== null && (
                      <span className="status-badge badge-blue" style={{ fontWeight: 700 }}>
                        <MapPin size={10} strokeWidth={2.5} /> {c.distance_km.toFixed(1)} km
                      </span>
                    )}
                    {c.is_default && <span className="status-badge badge-blue">DEFAULT</span>}
                    {c.is_test_contact && (
                      <span
                        className="status-badge badge-amber"
                        style={{ fontWeight: 700, letterSpacing: '0.3px' }}
                        title="DEMO / TEST CONTACT — placeholder test number for development"
                      >
                        <AlertTriangle size={10} strokeWidth={2.5} /> TEST / DEMO
                      </span>
                    )}
                    <span className={`status-badge ${c.is_active ? 'badge-green' : 'badge-neutral'}`}>
                      {c.is_active ? 'ACTIVE' : 'INACTIVE'}
                    </span>
                  </div>
                </div>

                <div className="tc-body">
                  {c.distance_km !== null && (
                    <div className="tc-field" style={{ background: '#EAF1FC', padding: '6px 8px', borderRadius: '6px', marginBottom: '6px' }}>
                      <span className="tc-label txt-blue" style={{ fontWeight: 600 }}>Distance</span>
                      <span className="tc-value txt-blue" style={{ fontWeight: 700 }}>
                        {c.distance_km.toFixed(1)} km from current vehicle position
                      </span>
                    </div>
                  )}
                  <div className="tc-field">
                    <span className="tc-label">Phone Number</span>
                    <span className="tc-value mono">{c.phone_number}</span>
                  </div>
                  {c.location_description && (
                    <div className="tc-field">
                      <span className="tc-label">Location</span>
                      <span className="tc-value">{c.location_description}</span>
                    </div>
                  )}
                  {c.latitude !== null && c.longitude !== null && (
                    <div className="tc-field">
                      <span className="tc-label">GPS Coords</span>
                      <span className="tc-value mono">{c.latitude?.toFixed(4)}, {c.longitude?.toFixed(4)}</span>
                    </div>
                  )}
                  {c.notes && (
                    <div className="tc-notes">
                      <em>{c.notes}</em>
                    </div>
                  )}
                </div>

                <div className="tc-footer">
                  <button
                    className="btn-tc-test-sms"
                    onClick={() => handleTestSms(c)}
                    disabled={tollActionLoading || !c.is_active}
                    title="Send a simulated test SMS to preview the alert message"
                  >
                    <FlaskConical size={12} strokeWidth={2} /> Test Simulated SMS
                  </button>
                  <button
                    className="btn-tc-toggle"
                    onClick={() => handleToggleActive(c)}
                    title={c.is_active ? 'Deactivate contact' : 'Activate contact'}
                  >
                    {c.is_active ? 'Deactivate' : 'Activate'}
                  </button>
                  <button
                    className="btn-tc-delete"
                    onClick={() => handleDeleteContact(c.id, c.name)}
                    title="Delete contact"
                  >
                    <Trash2 size={13} strokeWidth={2} />
                  </button>
                </div>
              </div>
            ))}
          </div>
        )}
      </div>
    </div>
  );
}

// ─────────────────────────────────────────────────────────────
// Main Application Component
// ─────────────────────────────────────────────────────────────
function DashboardApp({ user, onLogout }: { user: AuthUser; onLogout: () => void }) {
  const [currentTab, setCurrentTab] = useState<PageTab>('dashboard');
  const [dash, setDash] = useState<DashboardState | null>(null);
  const [drowsiness, setDrowsiness] = useState<DrowsinessData>({
    state: 'NORMAL',
    perclos: 0,
    yawning: false,
    alert_message: null,
    alertness_score: 100,
    head_state: 'NORMAL',
    direction: 'FORWARD',
    yaw: 0,
    pitch: 0,
    roll: 0,
    distraction: false,
    deviation_duration: 0,
    alert_label: 'NORMAL',
  });
  const [cameraFrame, setCameraFrame] = useState<string>('');
  const [cameraConnected, setCameraConnected] = useState(false);
  const [aiConnected, setAiConnected] = useState(false);
  const [mobileMenuOpen, setMobileMenuOpen] = useState(false);

  // ── Emergency state ──
  const [activeEmergency, setActiveEmergency] = useState<ActiveEmergency | null>(null);
  const [microsleepCount, setMicrosleepCount] = useState(0);

  // Owner's registered vehicles and currently selected vehicle ID
  const [ownerVehicles, setOwnerVehicles] = useState<VehicleInfo[]>([]);
  const [selectedVehicleId, setSelectedVehicleId] = useState<string | null>(null);

  useEffect(() => {
    if (!user.owner_id) return;
    fetch(`${apiBase()}/api/v1/vehicles/${encodeURIComponent(user.owner_id)}`)
      .then((r) => (r.ok ? r.json() : []))
      .then((vehs: VehicleInfo[]) => {
        if (Array.isArray(vehs) && vehs.length > 0) {
          setOwnerVehicles(vehs);
          setSelectedVehicleId((prev) => (prev && vehs.some((v) => v.id === prev) ? prev : vehs[0].id));
        }
      })
      .catch(() => {});
  }, [user.owner_id]);

  const pollRef = useRef<ReturnType<typeof setInterval> | null>(null);

  // Poll aggregated state every 5s scoped to owner and selected vehicle
  const pollDashboard = useCallback(async () => {
    try {
      const params = new URLSearchParams();
      if (user.owner_id) params.set('owner_id', user.owner_id);
      if (selectedVehicleId) params.set('vehicle_id', selectedVehicleId);
      const qs = params.toString() ? `?${params.toString()}` : '';
      const res = await fetch(`${apiBase()}/api/v1/dashboard/state${qs}`);
      if (res.ok) {
        const data: DashboardState = await res.json();
        setDash(data);
      }
    } catch {
      // ignore network errors silently
    }
  }, [user.owner_id, selectedVehicleId]);

  // ── GPS Tracking State ──
  const [gpsState, setGpsState] = useState<LiveGPSState>({
    status: 'REQUESTING',
    latitude: null,
    longitude: null,
    accuracy: null,
    speed_kmh: null,
  });
  const [tripActionLoading, setTripActionLoading] = useState(false);
  const lastSentPosRef = useRef<{ lat: number; lon: number; time: number } | null>(null);

  // Live browser geolocation watcher
  useEffect(() => {
    if (!('geolocation' in navigator)) {
      setGpsState((prev) => ({ ...prev, status: 'UNAVAILABLE' }));
      return;
    }

    setGpsState((prev) => ({ ...prev, status: 'REQUESTING' }));

    const watchId = navigator.geolocation.watchPosition(
      (pos) => {
        const lat = pos.coords.latitude;
        const lon = pos.coords.longitude;
        const acc = pos.coords.accuracy;
        const speed = pos.coords.speed !== null && pos.coords.speed >= 0 ? pos.coords.speed * 3.6 : null;

        setGpsState({
          status: 'ACTIVE',
          latitude: lat,
          longitude: lon,
          accuracy: acc,
          speed_kmh: speed,
        });

        // Throttle updates: send at most once every 3.5 seconds or moved > 5 meters
        const now = Date.now();
        const last = lastSentPosRef.current;
        let shouldSend = false;

        if (!last || now - last.time > 3500) {
          shouldSend = true;
        } else {
          const movedMeters = haversineMeters(last.lat, last.lon, lat, lon);
          if (movedMeters >= 5) {
            shouldSend = true;
          }
        }

        if (shouldSend && dash?.vehicle?.id) {
          lastSentPosRef.current = { lat, lon, time: now };
          fetch(`${apiBase()}/api/v1/locations/`, {
            method: 'POST',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify({
              vehicle_id: dash.vehicle.id,
              trip_id: dash.trip?.status === 'ACTIVE' ? dash.trip.id : null,
              latitude: lat,
              longitude: lon,
              speed_kmh: speed ?? 0,
              accuracy: acc,
            }),
          }).catch(() => {});
        }
      },
      (err) => {
        if (err.code === 1) {
          setGpsState((prev) => ({ ...prev, status: 'DENIED' }));
        } else if (err.code === 2) {
          setGpsState((prev) => ({ ...prev, status: 'UNAVAILABLE' }));
        } else if (err.code === 3) {
          setGpsState((prev) => ({ ...prev, status: 'TIMEOUT' }));
        } else {
          setGpsState((prev) => ({ ...prev, status: 'WAITING' }));
        }
      },
      {
        enableHighAccuracy: true,
        timeout: 15000,
        maximumAge: 3000,
      }
    );

    return () => {
      navigator.geolocation.clearWatch(watchId);
    };
  }, [dash?.vehicle?.id, dash?.trip?.id, dash?.trip?.status]);

  const handleStartTrip = useCallback(async (tripConfig?: { trip_name?: string; source?: string; destination?: string; intermediate_stops?: string }) => {
    let activeVehId = selectedVehicleId || dash?.vehicle?.id;
    if (!activeVehId && user?.owner_id) {
      try {
        const vRes = await fetch(`${apiBase()}/api/v1/vehicles/${encodeURIComponent(user.owner_id)}`);
        if (vRes.ok) {
          const vData = await vRes.json();
          if (Array.isArray(vData) && vData.length > 0) {
            activeVehId = vData[0].id;
            setSelectedVehicleId(vData[0].id);
          }
        }
      } catch { /* ignore */ }
    }
    if (!activeVehId) {
      alert('No vehicle available to start a trip. Please check your registered vehicle.');
      return;
    }
    // Prevent duplicate start (idempotency guard)
    if (tripActionLoading) return;
    setTripActionLoading(true);
    try {
      const finalSource = tripConfig?.source?.trim() || 'Moodbidri Town Center';
      const finalDest = tripConfig?.destination?.trim() || 'Highway Route';
      const finalName = tripConfig?.trip_name?.trim() || `${finalSource} to ${finalDest}`;

      const res = await fetch(`${apiBase()}/api/v1/trips/`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({
          vehicle_id: activeVehId,
          trip_name: finalName,
          source: finalSource,
          destination: finalDest,
          intermediate_stops: tripConfig?.intermediate_stops?.trim() || undefined,
          start_latitude: gpsState.latitude ?? dash?.location?.latitude ?? null,
          start_longitude: gpsState.longitude ?? dash?.location?.longitude ?? null,
        }),
      });
      if (!res.ok) {
        const err = await res.json();
        throw new Error(err.detail || 'Failed to start trip');
      }
      // Immediately update trip state from the returned trip record
      const newTrip = await res.json();
      setDash((prev) => prev ? {
        ...prev,
        trip: {
          id: newTrip.id,
          trip_name: newTrip.trip_name,
          source: newTrip.source,
          destination: newTrip.destination,
          intermediate_stops: newTrip.intermediate_stops ?? null,
          status: 'ACTIVE',
          start_time: newTrip.start_time,
          end_time: null,
          duration_seconds: 0, // brand new trip starts at zero
          distance_km: 0.0,
          start_latitude: newTrip.start_latitude ?? null,
          start_longitude: newTrip.start_longitude ?? null,
        },
      } : prev);
      window.dispatchEvent(new Event('trips_updated'));
      // Also poll to sync drowsiness/location state
      pollDashboard();
    } catch (err: unknown) {
      alert(err instanceof Error ? err.message : 'Error starting trip');
    } finally {
      setTripActionLoading(false);
    }
  }, [selectedVehicleId, dash?.vehicle?.id, dash?.location?.latitude, dash?.location?.longitude, gpsState.latitude, gpsState.longitude, pollDashboard, tripActionLoading, user?.owner_id]);

  const handleEndTrip = useCallback(async (tripIdToClose?: string) => {
    const targetId = tripIdToClose || dash?.trip?.id;
    setTripActionLoading(true);
    try {
      let tripData: Record<string, unknown> | null = null;
      let res: Response;
      if (targetId) {
        res = await fetch(`${apiBase()}/api/v1/trips/${targetId}/end`, {
          method: 'PUT',
          headers: { 'Content-Type': 'application/json' },
          body: JSON.stringify({
            end_latitude: gpsState.latitude ?? dash?.location?.latitude ?? null,
            end_longitude: gpsState.longitude ?? dash?.location?.longitude ?? null,
          }),
        });
        if (res.ok) {
          tripData = await res.json();
        }
      } else {
        const activeVehId = selectedVehicleId || dash?.vehicle?.id;
        const qp = activeVehId ? `?vehicle_id=${encodeURIComponent(activeVehId)}` : '';
        res = await fetch(`${apiBase()}/api/v1/trips/end-active${qp}`, {
          method: 'POST',
          headers: { 'Content-Type': 'application/json' },
          body: JSON.stringify({
            end_latitude: gpsState.latitude ?? dash?.location?.latitude ?? null,
            end_longitude: gpsState.longitude ?? dash?.location?.longitude ?? null,
          }),
        });
      }

      if (!res.ok) {
        // Fallback to end-active endpoint
        const fallbackRes = await fetch(`${apiBase()}/api/v1/trips/end-active`, {
          method: 'POST',
          headers: { 'Content-Type': 'application/json' },
          body: JSON.stringify({
            end_latitude: gpsState.latitude ?? dash?.location?.latitude ?? null,
            end_longitude: gpsState.longitude ?? dash?.location?.longitude ?? null,
          }),
        });
        if (!fallbackRes.ok) {
          const err = await res.json().catch(() => ({ detail: 'Failed to end trip' }));
          throw new Error(err.detail || 'Failed to end trip');
        }
      }

      // Immediately update UI state — mark trip as completed
      if (tripData) {
        setDash((prev) => prev ? {
          ...prev,
          trip: {
            ...prev.trip,
            id: (tripData as Record<string, unknown>).id as string ?? prev.trip.id,
            status: 'COMPLETED',
            end_time: (tripData as Record<string, unknown>).end_time as string ?? null,
            duration_seconds: (tripData as Record<string, unknown>).duration_seconds as number ?? prev.trip.duration_seconds,
            distance_km: (tripData as Record<string, unknown>).distance_km as number ?? prev.trip.distance_km,
          },
        } : prev);
      } else {
        // No response body — update status manually
        setDash((prev) => prev ? {
          ...prev,
          trip: { ...prev.trip, status: 'COMPLETED', end_time: new Date().toISOString() },
        } : prev);
      }
      window.dispatchEvent(new Event('trips_updated'));
      // Sync full state from backend
      pollDashboard();
    } catch (err: unknown) {
      alert(err instanceof Error ? err.message : 'Error ending trip');
    } finally {
      setTripActionLoading(false);
    }
  }, [dash?.trip?.id, dash?.location?.latitude, dash?.location?.longitude, gpsState.latitude, gpsState.longitude, pollDashboard]);

  useEffect(() => {
    pollDashboard();
    pollRef.current = setInterval(pollDashboard, 5000);
    return () => {
      if (pollRef.current) clearInterval(pollRef.current);
    };
  }, [pollDashboard]);

  // ── Owner WebSocket — receives real-time emergency events ──
  useEffect(() => {
    if (!user.owner_id) return;
    let ownerWs: WebSocket;
    let ownerReconnect: ReturnType<typeof setTimeout>;

    function connectOwner() {
      ownerWs = new WebSocket(`${wsBase()}/ws/owner/${user.owner_id}`);

      ownerWs.onmessage = (evt) => {
        try {
          const msg = JSON.parse(evt.data);
          const t = msg.type || msg.event_type || '';

          if (t === 'EMERGENCY_TRIGGERED') {
            setActiveEmergency({
              emergency_id: msg.emergency_id,
              status: msg.status || 'ACTIVE',
              vehicle_id: msg.vehicle_id || '',
              trip_id: msg.trip_id || '',
              microsleep_count: msg.microsleep_count ?? 0,
              drowsiness_percentage: msg.drowsiness_percentage ?? 0,
              latitude: msg.latitude ?? null,
              longitude: msg.longitude ?? null,
              place_name: msg.place_name ?? null,
              gps_source: msg.gps_source || 'UNKNOWN',
              assistance_name: msg.assistance_name ?? null,
              assistance_distance_km: msg.assistance_distance_km ?? null,
              triggered_at: msg.triggered_at ?? null,
              response_message: null,
              responded_at: null,
              cancelled_at: null,
              cancelled_reason: null,
              sms_status: msg.sms_status || 'NOT_DISPATCHED',
              sms_message_sid: msg.sms_message_sid || null,
              sms_error_message: msg.sms_error_message || null,
              sms_to_number: msg.sms_to_number || msg.toll_contact_phone || null,
              toll_contact_phone: msg.toll_contact_phone || null,
            });
            setMicrosleepCount(msg.microsleep_count ?? 0);
            window.dispatchEvent(new Event('emergency_updated'));
          } else if (t === 'DRIVER_RECOVERED') {
            setActiveEmergency((prev) =>
              prev ? {
                ...prev,
                status: 'DRIVER_RECOVERED',
                drowsiness_percentage: msg.drowsiness_percentage ?? prev.drowsiness_percentage,
              } : prev
            );
          } else if (t === 'ASSISTANCE_RESPONSE') {
            setActiveEmergency((prev) =>
              prev ? {
                ...prev,
                status: 'ASSISTANCE_RESPONDED',
                assistance_response_status: (msg.response_status || (msg.status === 'REJECTED' ? 'REJECTED' : 'ACCEPTED')) as EmergencyStatus,
                response_source: msg.response_source || 'SMS',
                response_message: msg.response_message || msg.raw_response || msg.message || 'Highway assistance team has responded.',
                raw_response: msg.raw_response || msg.response_message,
                responded_at: msg.responded_at || new Date().toISOString(),
                sms_status: msg.sms_status !== undefined ? msg.sms_status : prev.sms_status,
                sms_message_sid: msg.sms_message_sid || prev.sms_message_sid,
                sms_error_message: msg.sms_error || prev.sms_error_message,
                sms_to_number: msg.to_number || prev.sms_to_number,
              } : prev
            );
            window.dispatchEvent(new Event('emergency_updated'));
          } else if (t === 'SMS_STATUS_UPDATE') {
            setActiveEmergency((prev) =>
              prev && (prev.emergency_id === msg.emergency_id || !msg.emergency_id) ? {
                ...prev,
                sms_status: msg.sms_status,
                sms_message_sid: msg.message_sid || prev.sms_message_sid,
                sms_error_message: msg.error || (msg.sms_status !== 'SMS_FAILED' ? null : prev.sms_error_message),
                sms_to_number: msg.to_number || prev.sms_to_number,
              } : prev
            );
          } else if (t === 'EMERGENCY_CANCELLED') {
            setActiveEmergency((prev) =>
              prev ? {
                ...prev,
                status: 'CANCELLED',
                _dismissed: true,
                cancelled_at: msg.cancelled_at ?? null,
                cancelled_reason: msg.reason ?? null,
              } : prev
            );
            window.dispatchEvent(new Event('emergency_updated'));
            // Dismiss alert after 3 seconds
            setTimeout(() => setActiveEmergency(null), 3000);
          } else if (t === 'EMERGENCY_RESOLVED') {
            setActiveEmergency((prev) =>
              prev ? { ...prev, status: 'RESOLVED', _dismissed: true } : prev
            );
            window.dispatchEvent(new Event('emergency_updated'));
            setTimeout(() => setActiveEmergency(null), 5000);
          } else if (t === 'EMERGENCY_UPDATED') {
            setActiveEmergency((prev) =>
              prev ? { ...prev, status: (msg.status as EmergencyStatus) ?? prev.status } : prev
            );
            window.dispatchEvent(new Event('emergency_updated'));
          } else if (t === 'SAFETY_EVENT' || t === 'DROWSY_WARNING' || t === 'MICROSLEEP_ALERT' || t === 'AWAKE_RECOVERY') {
            window.dispatchEvent(new Event('safety_event_persisted'));
            pollDashboard();
          } else if (t === 'TRIP_STARTED' || t === 'TRIP_ENDED') {
            window.dispatchEvent(new Event('trips_updated'));
            pollDashboard();
          }
        } catch {
          // ignore parsing errors
        }
      };

      ownerWs.onclose = () => {
        ownerReconnect = setTimeout(connectOwner, 4000);
      };
      ownerWs.onerror = () => ownerWs.close();
    }

    connectOwner();
    return () => {
      clearTimeout(ownerReconnect);
      ownerWs?.close();
    };
  }, [user.owner_id]);

  // WebSocket for AI updates and camera frames
  useEffect(() => {
    let ws: WebSocket;
    let reconnectTimer: ReturnType<typeof setTimeout>;
    let cameraTimeout: ReturnType<typeof setTimeout>;

    function connect() {
      ws = new WebSocket(`${wsBase()}/ws/drowsiness`);

      ws.onopen = () => {
        setAiConnected(false);
      };

      ws.onmessage = (evt) => {
        try {
          const data = JSON.parse(evt.data);
          if (data.type === 'EMERGENCY_TRIGGERED') {
            setActiveEmergency({
              emergency_id: data.emergency_id,
              status: data.status || 'ACTIVE',
              vehicle_id: data.vehicle_id || '',
              trip_id: data.trip_id || '',
              microsleep_count: data.microsleep_count ?? 0,
              drowsiness_percentage: data.drowsiness_percentage ?? 0,
              latitude: data.latitude ?? null,
              longitude: data.longitude ?? null,
              place_name: data.place_name ?? null,
              gps_source: data.gps_source || 'UNKNOWN',
              assistance_name: data.assistance_name ?? null,
              assistance_distance_km: data.assistance_distance_km ?? null,
              triggered_at: data.triggered_at ?? null,
              response_message: null,
              responded_at: null,
              cancelled_at: null,
              cancelled_reason: null,
              sms_status: data.sms_status || 'NOT_DISPATCHED',
              sms_message_sid: data.sms_message_sid || null,
              sms_error_message: data.sms_error_message || null,
              sms_to_number: data.sms_to_number || data.toll_contact_phone || null,
              toll_contact_phone: data.toll_contact_phone || null,
            });
            setMicrosleepCount(data.microsleep_count ?? 0);
            window.dispatchEvent(new Event('emergency_updated'));
          } else if (data.type === 'ASSISTANCE_RESPONSE') {
            setActiveEmergency((prev) =>
              prev ? {
                ...prev,
                status: 'ASSISTANCE_RESPONDED',
                assistance_response_status: (data.response_status || (data.status === 'REJECTED' ? 'REJECTED' : 'ACCEPTED')) as EmergencyStatus,
                response_source: data.response_source || 'SMS',
                response_message: data.response_message || data.raw_response || data.message || 'Highway assistance team has responded.',
                raw_response: data.raw_response || data.response_message,
                responded_at: data.responded_at || new Date().toISOString(),
                sms_status: data.sms_status !== undefined ? data.sms_status : prev.sms_status,
                sms_message_sid: data.sms_message_sid || prev.sms_message_sid,
                sms_error_message: data.sms_error || prev.sms_error_message,
                sms_to_number: data.to_number || prev.sms_to_number,
              } : prev
            );
            window.dispatchEvent(new Event('emergency_updated'));
          } else if (data.type === 'SMS_STATUS_UPDATE') {
            setActiveEmergency((prev) =>
              prev && (prev.emergency_id === data.emergency_id || !data.emergency_id) ? {
                ...prev,
                sms_status: data.sms_status,
                sms_message_sid: data.message_sid || prev.sms_message_sid,
                sms_error_message: data.error || (data.sms_status !== 'SMS_FAILED' ? null : prev.sms_error_message),
                sms_to_number: data.to_number || prev.sms_to_number,
              } : prev
            );
          } else if (data.type === 'DRIVER_RECOVERED') {
            setActiveEmergency((prev) =>
              prev ? { ...prev, status: 'DRIVER_RECOVERED', drowsiness_percentage: data.drowsiness_percentage ?? prev.drowsiness_percentage } : prev
            );
          } else if (data.type === 'EMERGENCY_RESOLVED' || data.type === 'EMERGENCY_CANCELLED') {
            setActiveEmergency(null);
            window.dispatchEvent(new Event('emergency_updated'));
          } else if (data.type === 'SAFETY_EVENT' || data.type === 'DROWSY_WARNING' || data.type === 'MICROSLEEP_ALERT' || data.type === 'AWAKE_RECOVERY') {
            window.dispatchEvent(new Event('safety_event_persisted'));
            pollDashboard();
          } else if (data.type === 'TRIP_STARTED' || data.type === 'TRIP_ENDED') {
            window.dispatchEvent(new Event('trips_updated'));
            pollDashboard();
          }

          if (data.state) {
            console.log('[FRONTEND RECEIVED]', data);
            setDrowsiness({
              state: data.state,
              perclos: data.perclos ?? 0,
              yawning: data.yawning ?? false,
              alert_message: data.alert_message ?? null,
              alertness_score: data.alertness_score ?? 100,
              head_state: data.head_state ?? 'NORMAL',
              direction: data.direction ?? 'FORWARD',
              yaw: data.yaw ?? 0,
              pitch: data.pitch ?? 0,
              roll: data.roll ?? 0,
              distraction: data.distraction ?? false,
              deviation_duration: data.deviation_duration ?? 0,
              alert_label: data.alert_label ?? 'NORMAL',
              timestamp: data.timestamp,
            });
            setAiConnected(true);
          }
          if (data.frame_b64) {
            setCameraFrame(data.frame_b64);
            setCameraConnected(true);
            clearTimeout(cameraTimeout);
            cameraTimeout = setTimeout(() => setCameraConnected(false), 5000);
          }
        } catch {
          // ignore parsing errors
        }
      };

      ws.onclose = () => {
        setAiConnected(false);
        setCameraConnected(false);
        reconnectTimer = setTimeout(connect, 3000);
      };

      ws.onerror = () => ws.close();
    }

    connect();

    return () => {
      clearTimeout(reconnectTimer);
      clearTimeout(cameraTimeout);
      ws?.close();
    };
  }, []);

  const state = drowsiness.state;
  const vehicle = dash?.vehicle;
  const safetyEvents = dash?.safety_events ?? [];

  return (
    <div className="app-shell">
      {/* ── Top Unified Floating Pill Header ── */}
      <header className="top-header">
        <div className="nav-pill-wrapper">
          <div className="header-brand" onClick={() => setCurrentTab('dashboard')}>
            <div className="brand-shield">
              <Shield size={19} color="#3478D4" strokeWidth={2.2} />
            </div>
            <div className="brand-text">
              <span className="brand-name">SmartDrive Guardian</span>
              <span className="brand-tagline">Driver Alertness Monitoring System</span>
            </div>
          </div>

          {/* Desktop Navigation */}
          <nav className="desktop-nav">
            <button
              className={`nav-btn ${currentTab === 'dashboard' ? 'active' : ''}`}
              onClick={() => setCurrentTab('dashboard')}
            >
              <span className="nav-icon"><LayoutDashboard size={15} strokeWidth={2} /></span>
              <span>Dashboard</span>
            </button>
            <button
              className={`nav-btn ${currentTab === 'trip' ? 'active' : ''}`}
              onClick={() => setCurrentTab('trip')}
            >
              <span className="nav-icon"><MapIcon size={15} strokeWidth={2} /></span>
              <span>Trip Summary</span>
            </button>
            <button
              className={`nav-btn ${currentTab === 'history' ? 'active' : ''}`}
              onClick={() => setCurrentTab('history')}
            >
              <span className="nav-icon"><ClipboardList size={15} strokeWidth={2} /></span>
              <span>Drowsiness History</span>
            </button>
            <button
              className={`nav-btn nav-emergency ${currentTab === 'emergency' ? 'active' : ''}`}
              onClick={() => setCurrentTab('emergency')}
            >
              <span className="nav-icon"><Siren size={15} strokeWidth={2} /></span>
              <span>Emergency</span>
            </button>
          </nav>

          {/* User Info & Actions */}
          <div className="header-user-section">
            <div className="user-details">
              <span className="user-name">{user.name}</span>
              {ownerVehicles.length > 1 ? (
                <select
                  className="header-vehicle-select"
                  value={selectedVehicleId || ''}
                  onChange={(e) => {
                    setSelectedVehicleId(e.target.value);
                    window.dispatchEvent(new Event('trips_updated'));
                    window.dispatchEvent(new Event('safety_event_persisted'));
                    window.dispatchEvent(new Event('emergency_updated'));
                  }}
                  title="Switch authorized vehicle"
                >
                  {ownerVehicles.map((v) => (
                    <option key={v.id} value={v.id || ''}>
                      {v.plate_number} ({v.make} {v.model})
                    </option>
                  ))}
                </select>
              ) : vehicle?.plate_number && vehicle.plate_number !== 'N/A' ? (
                <span className="user-plate">{vehicle.plate_number}</span>
              ) : null}
            </div>
            <button className="btn-logout" onClick={onLogout} title="Sign Out">
              <LogOut size={13} strokeWidth={2} />
              <span>Logout</span>
            </button>
            <button
              className="mobile-hamburger"
              onClick={() => setMobileMenuOpen(!mobileMenuOpen)}
              aria-label="Toggle Navigation"
            >
              <Menu size={18} strokeWidth={2} />
            </button>
          </div>
        </div>
      </header>

      {/* Mobile Navigation Dropdown */}
      {mobileMenuOpen && (
        <nav className="mobile-nav-menu">
          <button
            className={`mobile-nav-btn ${currentTab === 'dashboard' ? 'active' : ''}`}
            onClick={() => {
              setCurrentTab('dashboard');
              setMobileMenuOpen(false);
            }}
          >
            <LayoutDashboard size={16} strokeWidth={2} /> Dashboard
          </button>
          <button
            className={`mobile-nav-btn ${currentTab === 'trip' ? 'active' : ''}`}
            onClick={() => {
              setCurrentTab('trip');
              setMobileMenuOpen(false);
            }}
          >
            <MapIcon size={16} strokeWidth={2} /> Trip Summary
          </button>
          <button
            className={`mobile-nav-btn ${currentTab === 'history' ? 'active' : ''}`}
            onClick={() => {
              setCurrentTab('history');
              setMobileMenuOpen(false);
            }}
          >
            <ClipboardList size={16} strokeWidth={2} /> Drowsiness History
          </button>
          <button
            className={`mobile-nav-btn mobile-emergency ${currentTab === 'emergency' ? 'active' : ''}`}
            onClick={() => {
              setCurrentTab('emergency');
              setMobileMenuOpen(false);
            }}
          >
            <Siren size={16} strokeWidth={2} /> Emergency
          </button>
        </nav>
      )}

      {/* Alert Banner for Severe Fatigue */}
      {drowsiness.alert_message && state !== 'NORMAL' && (
        <div className={`alert-banner-top ${state === 'MICROSLEEP' ? 'banner-microsleep' : 'banner-drowsy'}`}>
          <span className="banner-icon">
            {state === 'MICROSLEEP' ? <AlertCircle size={16} strokeWidth={2.2} /> : <AlertTriangle size={16} strokeWidth={2.2} />}
          </span>
          <span>{drowsiness.alert_message}</span>
          {microsleepCount > 0 && (
            <span className="banner-microsleep-count">
              Microsleep Events: {microsleepCount}
            </span>
          )}
        </div>
      )}

      {/* ── Active Emergency Alert Card ── */}
      {activeEmergency && !activeEmergency._dismissed && (
        <div className="emergency-card-wrapper">
          <EmergencyAlertCard
            emergency={activeEmergency}
            onCancel={() => setActiveEmergency((prev) => prev ? { ...prev, _dismissed: true } : null)}
          />
        </div>
      )}

      {/* ── Main Views ── */}
      <main className="main-content-area">
        {currentTab === 'dashboard' && (
          <DashboardPage
            dash={dash}
            drowsiness={drowsiness}
            cameraFrame={cameraFrame}
            cameraConnected={cameraConnected}
            aiConnected={aiConnected}
            gpsState={gpsState}
            onNavigate={(tab) => setCurrentTab(tab)}
            onEndTrip={handleEndTrip}
            tripActionLoading={tripActionLoading}
          />
        )}
        {currentTab === 'trip' && (
          <TripSummaryPage
            dash={dash}
            gpsState={gpsState}
            onStartTrip={handleStartTrip}
            onEndTrip={handleEndTrip}
            tripActionLoading={tripActionLoading}
          />
        )}
        {currentTab === 'history' && <DrowsinessHistoryPage dash={dash} events={safetyEvents} />}
        {currentTab === 'emergency' && (
          <EmergencyAssistancePage dash={dash} drowsiness={drowsiness} gpsState={gpsState} />
        )}
      </main>
    </div>
  );
}

// ─────────────────────────────────────────────────────────────
// Root App with Authentication State
// ─────────────────────────────────────────────────────────────
export default function App() {
  const [user, setUser] = useState<AuthUser | null>(() => {
    try {
      const raw = localStorage.getItem('smartdrive_user');
      return raw ? JSON.parse(raw) : null;
    } catch {
      return null;
    }
  });

  function handleLogin(u: AuthUser) {
    localStorage.setItem('smartdrive_user', JSON.stringify(u));
    setUser(u);
  }

  function handleLogout() {
    localStorage.removeItem('smartdrive_user');
    setUser(null);
  }

  if (!user) return <AuthPage onLogin={handleLogin} />;
  return <DashboardApp user={user} onLogout={handleLogout} />;
}
