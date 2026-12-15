'use client';
import { useState } from 'react';
import { api } from '@/lib/client';
import dynamic from 'next/dynamic';
import { Box, Sparkles, Hand, Brain, Smile } from 'lucide-react';
import { Button } from './ui/button';
import {
  NovaInteractionProvider,
  useNovaInteractions,
} from './robot/NovaInteractionProvider';

const InteractiveNovaCanvas = dynamic(() => import('./robot/NovaCanvas'), {
  ssr: false,
  loading: () => (
    <div className="nova-3d-loading" role="status">
      Đang khởi tạo mô hình NOVA 3D…
    </div>
  ),
});

type ViewerProps = { devices?: {id:string; name:string}[] };
function NovaCompanionStage({devices}: ViewerProps) {
  const [selected,setSelected]=useState('');
  const [sending,setSending]=useState(false);
  const [status,setStatus]=useState('');
  const target=devices?.length===1 ? devices[0] : devices?.find(d=>d.id===selected);
  const nova = useNovaInteractions();
  const [pose, setPose] = useState<'idle' | 'wave' | 'thinking' | 'success'>('idle');

  async function triggerPose(next: 'idle' | 'wave' | 'thinking' | 'success') {
    if (sending) return;
    setPose(next);
    nova.send({ type: 'preview', mode: next === 'wave' ? 'greeting' : next });
    setStatus('');
    if (!target || next==='idle') return;
    setSending(true);
    const feedback:Record<string,string>={
      completed:'Thiết bị xác nhận đã phát xong.',
      busy:'Robot đang bận. Vui lòng thử lại sau.',
      offline:'Robot chưa kết nối với AI Server.',
      unavailable:'Phát giọng nói chưa sẵn sàng.',
      interrupted:'Đã ngắt phát âm thanh.',
      failed:'Robot không phát được âm thanh.',
    };
    try {
      const result=await api<{status:string}>('novaPreview',{body:{device_id:target.id,pose:next}});
      setStatus(feedback[result.status] ?? 'Chưa nhận được xác nhận phát âm thanh.');
    } catch {
      setStatus('Không xác minh được kết quả. Kiểm tra kết nối và quyền điều khiển.');
    } finally { setSending(false); }
  }

  return (
    <div className="nova-companion-stage">
      <div className="nova-companion-canvas">
        <InteractiveNovaCanvas enableBeastMode={false} compact />
      </div>
      {devices && devices.length>1 && <select aria-label="Robot phát giọng nói" disabled={sending}
        value={target?.id ?? ''} onChange={e=>{setSelected(e.target.value);setStatus('');}}>
        <option value="">Chọn robot phát giọng nói</option>
        {devices.map(d=><option key={d.id} value={d.id}>{d.name} · #{d.id}</option>)}
      </select>}
      <div className="nova-pose-toolbar" role="group" aria-label="Biểu cảm NOVA">
        <button
          type="button"
          className={pose === 'idle' ? 'active' : ''}
          onClick={() => triggerPose('idle')}
          disabled={sending}
        >
          <Sparkles size={13} />
          <span>Bình thường</span>
        </button>
        <button
          type="button"
          className={pose === 'wave' ? 'active' : ''}
          onClick={() => triggerPose('wave')}
          disabled={sending}
        >
          <Hand size={13} />
          <span>Chào hỏi</span>
        </button>
        <button
          type="button"
          className={pose === 'thinking' ? 'active' : ''}
          onClick={() => triggerPose('thinking')}
          disabled={sending}
        >
          <Brain size={13} />
          <span>Suy nghĩ</span>
        </button>
        <button
          type="button"
          className={pose === 'success' ? 'active' : ''}
          onClick={() => triggerPose('success')}
          disabled={sending}
        >
          <Smile size={13} />
          <span>Hào hứng</span>
        </button>
      </div>
      {devices && <p className="fine" role="status">{sending ? 'Đang chờ robot phát âm thanh…' :
        status || (target ? `Chào hỏi, Suy nghĩ và Hào hứng sẽ phát giọng nói trên ${target.name}.` :
          'Chỉ xem biểu cảm 3D khi chưa chọn robot.')}</p>}
    </div>
  );
}

export function RobotViewer({devices}:ViewerProps) {
  const [show, setShow] = useState(false);
  return (
    <div className="robot-viewer">
      {show ? (
        <NovaInteractionProvider>
          <NovaCompanionStage devices={devices} />
        </NovaInteractionProvider>
      ) : (
        <div className="robot-poster">
          <div className="nova-emblem" aria-hidden="true">
            <span className="nova-emblem-halo" />
            <div className="nova-head">
              <span className="nova-antenna" />
              <span className="nova-ear left" />
              <span className="nova-ear right" />
              <div className="nova-visor">
                <i className="nova-eye" />
                <i className="nova-eye" />
                <span className="nova-smile" />
              </div>
            </div>
            <div className="nova-torso">
              <span className="nova-core" />
            </div>
          </div>
          <div className="nova-poster-meta">
            <span className="nova-badge">NOVA · AI COMPANION</span>
          </div>
          <Button variant="outline" onClick={() => setShow(true)}>
            <Box size={16} />
            Khám phá NOVA 3D
          </Button>
        </div>
      )}
      <p className="fine">
        Mô hình NOVA minh họa · Trạng thái kết nối thiết bị lấy trực tiếp từ Backend
      </p>
      {show && (
        <Button variant="ghost" onClick={() => setShow(false)}>
          Đóng mô hình 3D / tiết kiệm tài nguyên
        </Button>
      )}
    </div>
  );
}
