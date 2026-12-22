import { useCallback, useEffect, useRef, useState } from 'react';
import { Camera, Check, RefreshCw, SwitchCamera, X } from 'lucide-react';

interface CameraDeviceOption {
  deviceId: string;
  label: string;
}

function mapCameraError(err: unknown): string {
  const name = err instanceof DOMException || err instanceof Error ? err.name : '';
  const msg = err instanceof Error ? err.message : '';

  switch (name) {
    case 'NotAllowedError':
    case 'PermissionDeniedError':
      return 'Camera permission was denied. Please allow camera access in your browser address bar settings and try again, or use "Upload from Device".';
    case 'NotFoundError':
    case 'DevicesNotFoundError':
      return 'No camera device was detected on this device. Connect a webcam or use "Upload from Device".';
    case 'NotReadableError':
    case 'TrackStartError':
      return 'Your camera is currently in use by another application (e.g., Zoom, Teams, or Camera app). Close it and try again.';
    case 'OverconstrainedError':
    case 'ConstraintNotSatisfiedError':
      return 'The selected camera does not support the requested resolution or lens mode. Try switching cameras or uploading from device.';
    case 'SecurityError':
      return 'Camera access requires a secure context (HTTPS or localhost). Open MedGuard via http://localhost:5173 or HTTPS.';
    default:
      if (/denied|permission/i.test(msg)) {
        return 'Camera permission was denied. Please allow camera access and try again.';
      }
      return msg
        ? `Unable to start camera: ${msg}`
        : 'Unable to start the camera. Please use "Upload from Device" instead.';
  }
}

export function LiveCameraCapture({
  onCaptureConfirmed,
  onClose,
}: {
  onCaptureConfirmed: (file: File) => void;
  onClose: () => void;
}) {
  const videoRef = useRef<HTMLVideoElement | null>(null);
  const canvasRef = useRef<HTMLCanvasElement | null>(null);
  const streamRef = useRef<MediaStream | null>(null);
  const mountedRef = useRef(true);

  const [status, setStatus] = useState<'starting' | 'live' | 'preview' | 'error'>('starting');
  const [videoReady, setVideoReady] = useState(false);
  const [errorMsg, setErrorMsg] = useState<string | null>(null);
  const [devices, setDevices] = useState<CameraDeviceOption[]>([]);
  const [selectedDeviceId, setSelectedDeviceId] = useState<string>('');
  const [capturedUrl, setCapturedUrl] = useState<string | null>(null);
  const [capturedBlob, setCapturedBlob] = useState<Blob | null>(null);

  const stopStream = useCallback(() => {
    if (streamRef.current) {
      streamRef.current.getTracks().forEach((track) => {
        try {
          track.stop();
        } catch {
          // ignore track stop errors
        }
      });
      streamRef.current = null;
    }
    if (videoRef.current) {
      videoRef.current.srcObject = null;
    }
    setVideoReady(false);
  }, []);

  const refreshDeviceList = useCallback(async () => {
    if (!navigator.mediaDevices?.enumerateDevices) return;
    try {
      const all = await navigator.mediaDevices.enumerateDevices();
      const cams = all
        .filter((d) => d.kind === 'videoinput')
        .map((d, idx) => ({
          deviceId: d.deviceId,
          label: d.label || `Camera ${idx + 1}`,
        }));
      if (mountedRef.current) {
        setDevices(cams);
      }
    } catch {
      // ignore enumeration errors
    }
  }, []);

  const startCamera = useCallback(
    async (preferredDeviceId?: string) => {
      stopStream();
      setErrorMsg(null);
      setStatus('starting');

      if (typeof navigator === 'undefined' || !navigator.mediaDevices?.getUserMedia) {
        setStatus('error');
        setErrorMsg(
          'Live camera capture (MediaDevices.getUserMedia) is unavailable in this browser. Open via http://localhost:5173 or HTTPS, or use "Upload from Device".',
        );
        return;
      }

      const constraints: MediaStreamConstraints = preferredDeviceId
        ? {
            video: { deviceId: { exact: preferredDeviceId } },
            audio: false,
          }
        : {
            video: { facingMode: { ideal: 'environment' } },
            audio: false,
          };

      let stream: MediaStream;
      try {
        stream = await navigator.mediaDevices.getUserMedia(constraints);
      } catch (firstErr) {
        // Fallback for desktop webcams that reject facingMode or exact constraints
        const errName = firstErr instanceof Error ? firstErr.name : '';
        if (errName === 'OverconstrainedError' || errName === 'ConstraintNotSatisfiedError') {
          try {
            stream = await navigator.mediaDevices.getUserMedia({ video: true, audio: false });
          } catch (fallbackErr) {
            if (mountedRef.current) {
              setStatus('error');
              setErrorMsg(mapCameraError(fallbackErr));
            }
            return;
          }
        } else {
          if (mountedRef.current) {
            setStatus('error');
            setErrorMsg(mapCameraError(firstErr));
          }
          return;
        }
      }

      if (!mountedRef.current) {
        stream.getTracks().forEach((t) => t.stop());
        return;
      }

      streamRef.current = stream;
      const activeTrack = stream.getVideoTracks()[0];
      const activeSettings = activeTrack?.getSettings?.();
      if (activeSettings?.deviceId && !preferredDeviceId) {
        setSelectedDeviceId(activeSettings.deviceId);
      }

      // Refresh device labels after permission is granted
      void refreshDeviceList();

      const video = videoRef.current;
      if (video) {
        video.srcObject = stream;
        video.muted = true;
        video.playsInline = true;
        try {
          await video.play();
        } catch {
          // Some browsers need loadedmetadata before play completes
        }
        if (video.readyState >= 2 && video.videoWidth > 0) {
          setVideoReady(true);
        }
      }
      setStatus('live');
    },
    [refreshDeviceList, stopStream],
  );

  useEffect(() => {
    mountedRef.current = true;
    void startCamera();
    return () => {
      mountedRef.current = false;
      stopStream();
    };
  }, [startCamera, stopStream]);

  useEffect(() => {
    return () => {
      if (capturedUrl) URL.revokeObjectURL(capturedUrl);
    };
  }, [capturedUrl]);

  const handleVideoReady = () => {
    const video = videoRef.current;
    if (video && video.videoWidth > 0 && video.videoHeight > 0) {
      setVideoReady(true);
    }
  };

  const handleSwitchCamera = () => {
    if (devices.length < 2) return;
    const currIdx = devices.findIndex((d) => d.deviceId === selectedDeviceId);
    const nextCam = devices[(currIdx + 1) % devices.length];
    setSelectedDeviceId(nextCam.deviceId);
    void startCamera(nextCam.deviceId);
  };

  const handleCapture = () => {
    const video = videoRef.current;
    const canvas = canvasRef.current;
    if (!video || !canvas || video.videoWidth === 0 || video.videoHeight === 0) {
      setErrorMsg('Camera video frame is not ready yet. Please wait a moment and try again.');
      return;
    }
    canvas.width = video.videoWidth;
    canvas.height = video.videoHeight;
    const ctx = canvas.getContext('2d');
    if (!ctx) return;
    ctx.drawImage(video, 0, 0, canvas.width, canvas.height);
    canvas.toBlob(
      (blob) => {
        if (!blob || blob.size === 0) {
          setErrorMsg('Failed to capture image from camera stream. Please retake.');
          return;
        }
        stopStream();
        if (capturedUrl) URL.revokeObjectURL(capturedUrl);
        setCapturedBlob(blob);
        setCapturedUrl(URL.createObjectURL(blob));
        setStatus('preview');
      },
      'image/jpeg',
      0.92,
    );
  };

  const handleRetake = () => {
    if (capturedUrl) URL.revokeObjectURL(capturedUrl);
    setCapturedUrl(null);
    setCapturedBlob(null);
    void startCamera(selectedDeviceId || undefined);
  };

  const handleConfirm = () => {
    if (!capturedBlob) return;
    const file = new File([capturedBlob], `medguard_camera_${Date.now()}.jpg`, {
      type: 'image/jpeg',
    });
    stopStream();
    onCaptureConfirmed(file);
  };

  const handleCancel = () => {
    stopStream();
    onClose();
  };

  return (
    <div
      style={{
        borderRadius: 16,
        border: '1px solid rgba(23, 107, 88, 0.3)',
        background: '#102C35',
        color: '#F4F1E8',
        padding: 16,
        display: 'grid',
        gap: 12,
      }}
    >
      <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', gap: 8, flexWrap: 'wrap' }}>
        <div style={{ display: 'flex', alignItems: 'center', gap: 8, fontWeight: 700, fontSize: '0.94rem' }}>
          <Camera size={18} color="#6EE7B7" /> Capture Medical Report Photo
        </div>
        <div style={{ display: 'flex', gap: 6, alignItems: 'center' }}>
          {status === 'live' && devices.length > 1 && (
            <button
              type="button"
              className="mg-btn mg-btn-ghost mg-btn-sm"
              style={{ color: '#DCEFE8' }}
              onClick={handleSwitchCamera}
            >
              <SwitchCamera size={15} /> Switch Camera
            </button>
          )}
          <button
            type="button"
            className="mg-btn mg-btn-ghost mg-btn-sm"
            style={{ color: '#DCEFE8' }}
            onClick={handleCancel}
          >
            <X size={16} /> Close
          </button>
        </div>
      </div>

      <canvas ref={canvasRef} style={{ display: 'none' }} />

      {errorMsg && (
        <div
          role="alert"
          style={{
            padding: 12,
            borderRadius: 12,
            background: 'rgba(190, 18, 60, 0.24)',
            color: '#FECDD3',
            fontSize: '0.84rem',
          }}
        >
          {errorMsg}
        </div>
      )}

      {status === 'starting' && (
        <div style={{ padding: '18px 16px', textAlign: 'center', color: '#A9C8BC', fontSize: '0.88rem' }}>
          Requesting camera permission...
        </div>
      )}

      {/* Keep video rendered in the DOM while starting/live so browsers assign srcObject & fire loadedmetadata cleanly */}
      <video
        ref={videoRef}
        playsInline
        muted
        autoPlay
        onLoadedMetadata={handleVideoReady}
        onCanPlay={handleVideoReady}
        style={{
          width: '100%',
          maxHeight: 340,
          objectFit: 'contain',
          borderRadius: 12,
          background: '#091B21',
          opacity: status === 'live' ? 1 : 0,
          height: status === 'live' || status === 'starting' ? 'auto' : 0,
          display: status === 'preview' || status === 'error' ? 'none' : 'block',
        }}
      />

      {status === 'preview' && capturedUrl && (
        <img
          src={capturedUrl}
          alt="Captured medical report preview"
          style={{
            width: '100%',
            maxHeight: 340,
            objectFit: 'contain',
            borderRadius: 12,
            background: '#091B21',
          }}
        />
      )}

      <div style={{ display: 'flex', gap: 10, justifyContent: 'flex-end', flexWrap: 'wrap' }}>
        {status === 'error' && (
          <button
            type="button"
            className="mg-btn mg-btn-secondary mg-btn-sm"
            onClick={() => void startCamera(selectedDeviceId || undefined)}
          >
            <RefreshCw size={14} /> Retry Camera
          </button>
        )}
        {status === 'live' && (
          <button
            type="button"
            disabled={!videoReady}
            className="mg-btn"
            style={{ background: '#DCEFE8', color: '#102C35', fontWeight: 700 }}
            onClick={handleCapture}
          >
            <Camera size={16} /> {videoReady ? 'Capture Photo' : 'Preparing Camera...'}
          </button>
        )}
        {status === 'preview' && (
          <>
            <button
              type="button"
              className="mg-btn mg-btn-secondary mg-btn-sm"
              onClick={handleRetake}
            >
              <RefreshCw size={14} /> Retake
            </button>
            <button
              type="button"
              className="mg-btn"
              style={{ background: '#176B58', color: '#F4F1E8', fontWeight: 700 }}
              onClick={handleConfirm}
            >
              <Check size={15} /> Use Photo for OCR
            </button>
          </>
        )}
      </div>
    </div>
  );
}
