import {useEffect, useRef, useState, type ReactNode} from 'react';
import type {UpdateControls} from '../useUpdates';
import whatsNew from '../whats-new.json';
import jindo from '../../src-tauri/icons/128x128.png';
import './UpdateDialogs.css';

function Modal({title, moving, locked, onClose, children}: {
  title: string; moving?: boolean; locked?: boolean; onClose: () => void; children: ReactNode;
}) {
  const dialog = useRef<HTMLDialogElement>(null);
  useEffect(() => {
    const box = dialog.current!;
    if (!box.open) box.showModal();
    box.querySelector<HTMLElement>('.solid')?.focus();
  }, []);
  return <dialog className="prompt" ref={dialog} aria-labelledby="prompt-title" onClose={onClose}
    onCancel={e => {if (locked) e.preventDefault();}}>
    <img className="prompt-icon" data-moving={moving} src={jindo} width="56" height="56" alt="" draggable={false}/>
    <h2 id="prompt-title">{title}</h2>
    {children}
  </dialog>;
}

export function UpdatePrompt({updater, version}: {updater: UpdateControls; version: string}) {
  const {state, accepted, failure, accept, later, close, check} = updater;
  const installing = state.phase === 'installing' || (accepted && state.phase === 'ready');
  const failed = failure || (state.phase === 'error' ? state.error : '');
  const percent = state.total ? Math.floor(state.received * 100 / state.total) : 0;

  if (failed) return <Modal key="failed" title="업데이트하지 못했어요" onClose={close}>
    <p role="alert">{failed}</p>
    <div className="prompt-actions">
      <button className="outline" onClick={close}>지금 버전으로 계속 쓰기</button>
      <button className="solid" onClick={failure ? accept : check}>다시 시도</button>
    </div>
  </Modal>;

  if (accepted) return <Modal key="working" title="업데이트하고 있어요" moving locked={installing} onClose={later}>
    <p className="prompt-live" role="status">{installing
      ? '설치하는 중 · 끝나면 자동으로 다시 열려요'
      : '새 버전을 받는 중 · ' + percent + '%'}</p>
    {!installing && <div className="prompt-actions">
      <button className="outline" onClick={later}>나중에</button>
    </div>}
  </Modal>;

  return <Modal key="ask" title="새 버전이 나왔어요" onClose={later}>
    <p>{version} → {state.version}</p>
    {state.summary && <p className="prompt-summary">{state.summary}</p>}
    <p>나중에를 선택하면 진도 창을 닫을 때 설치해요.</p>
    <div className="prompt-actions">
      <button className="outline" onClick={later}>나중에</button>
      <button className="solid" onClick={accept}>지금 업데이트</button>
    </div>
  </Modal>;
}

function newer(a: string, b: string) {
  const [x, y] = [a, b].map(v => v.split('.').map(Number));
  const i = x.findIndex((n, at) => n !== y[at]);
  return i >= 0 && x[i] > y[i];
}

/** 마지막으로 쓴 버전 다음부터 지금 버전까지. 건너뛴 버전의 소식도 함께 고른다. */
export function notesSince(from: string, version: string) {
  if (!from) return [];
  return whatsNew.filter(entry => newer(entry.version, from) && !newer(entry.version, version));
}

export function WhatsNew({from, version, onClose}: {from: string; version: string; onClose: () => void}) {
  const entries = notesSince(from, version);
  const [selected, select] = useState(entries[0].version);
  return <Modal title="진도가 새로워졌어요" onClose={onClose}>
    {entries.length > 1 && <label className="prompt-version">버전별 변경 내역
      <select value={selected} onChange={e => select(e.target.value)}>
        {entries.map(entry => <option key={entry.version}>{entry.version}</option>)}
      </select>
    </label>}
    <ul className="prompt-news" aria-live="polite">
      {entries.find(entry => entry.version === selected)!.items.map(item =>
        <li key={item.title}><b>{item.title}</b><span>{item.text}</span></li>)}
    </ul>
    <div className="prompt-actions"><button className="solid" onClick={onClose}>확인</button></div>
  </Modal>;
}
