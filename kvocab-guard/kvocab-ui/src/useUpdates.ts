import {useCallback, useEffect, useRef, useState} from 'react';
import {isTauri} from '@tauri-apps/api/core';
import {getCurrentWindow} from '@tauri-apps/api/window';
import {api, message, updates, type UpdateState} from './bridge';

const initial: UpdateState = {
  mode: import.meta.env.DEV ? 'dev' : 'installed',
  phase:'idle', version:'', summary:'', received:0, total:0, error:'',
};

const laterKey = 'kvocab.update.later';
function postponed() {
  try { return localStorage.getItem(laterKey); }
  catch { return null; }
}

/**
 * working: 지문이 있거나 검사하는 중인지. 켤 때 발견한 새 버전도 이때는 창으로 알리지 않는다.
 * draft: 설치하고 다시 열 때 되살릴 지문.
 */
export function useUpdates({working, draft}: {working: () => boolean; draft: () => string}) {
  const [state, setState] = useState(initial);
  const [prompt, setPrompt] = useState(false);
  const [accepted, setAccepted] = useState(false);
  const [failure, setFailure] = useState('');
  const running = useRef<Promise<void>>(undefined);
  const starting = useRef(true);
  const interacted = useRef(false);
  const installing = useRef(false);

  const request = useCallback(async (action: keyof typeof updates) => {
    // A poll can be skipped. Anything the user asked for waits for its turn.
    if (running.current && action === 'status') return;
    while (running.current) await running.current;
    let phase: UpdateState['phase'] | undefined;
    running.current = (async () => {
      try {
        const value = await updates[action]();
        phase = value.phase;
        setState(value);
      } catch (e) {
        phase = 'error';
        setState(s => ({...s, phase:'error', error:message(e)}));
      }
    })();
    await running.current;
    running.current = undefined;
    return phase;
  }, []);

  useEffect(() => {
    if (import.meta.env.DEV || !isTauri()) return;
    void request('check');
    const timer = window.setInterval(() => void request('check'), 60 * 60 * 1000);
    return () => clearInterval(timer);
  }, [request]);

  useEffect(() => {
    if (state.phase === 'available' && state.mode !== 'dev') {
      void request('download');
    } else if (state.phase === 'checking' || state.phase === 'downloading') {
      const timer = window.setInterval(() => void request('status'), 600);
      return () => clearInterval(timer);
    }
  }, [request, state.mode, state.phase]);

  useEffect(() => {
    const mark = () => { interacted.current = true; };
    const events = ['pointerdown', 'keydown'] as const;
    events.forEach(type => window.addEventListener(type, mark, {capture: true, once: true}));
    return () => events.forEach(type => window.removeEventListener(type, mark, {capture: true}));
  }, []);

  // Only the first check may open the window by itself. Later ones show a small button.
  useEffect(() => {
    if (!starting.current || state.phase === 'idle' || state.phase === 'checking') return;
    starting.current = false;
    if (state.mode !== 'dev' && ['available', 'downloading', 'ready'].includes(state.phase)
      && !interacted.current && !working() && postponed() !== state.version) setPrompt(true);
  }, [state.mode, state.phase, state.version, working]);

  useEffect(() => {
    if (!accepted || failure || state.phase !== 'ready' || installing.current) return;
    installing.current = true;
    void (async () => {
      try {
        // Stop here when the text can't be kept. Nothing has been installed yet.
        await api.saveDraft(draft());
        if (await request('install') !== 'installing') await api.saveDraft('').catch(() => {});
      } catch (e) {
        setFailure('쓰던 지문을 저장할 수 없어 멈췄어요. ' + message(e));
      } finally { installing.current = false; }
    })();
  }, [accepted, draft, failure, request, state.phase]);

  useEffect(() => {
    if (state.phase !== 'ready' || state.mode === 'dev' || !isTauri()) return;
    const listener = getCurrentWindow().onCloseRequested(event => {
      // Only intercept a normal close once the verified package is available.
      // After a failed handoff the user can close the window normally.
      event.preventDefault();
      void request('onExit');
    });
    return () => { void listener.then(unlisten => unlisten()); };
  }, [request, state.phase, state.mode]);

  const close = useCallback(() => { setPrompt(false); setAccepted(false); setFailure(''); }, []);
  return {
    state, prompt, accepted, failure,
    open: useCallback(() => setPrompt(true), []),
    accept: useCallback(() => { setFailure(''); setAccepted(true); }, []),
    close,
    // 같은 버전은 켤 때마다 다시 묻지 않는다. 닫을 때 설치되고 메뉴의 버튼은 남는다.
    later: useCallback(() => {
      try { localStorage.setItem(laterKey, state.version); }
      catch { /* 저장할 수 없으면 다음에 켤 때 다시 묻는다. */ }
      close();
    }, [close, state.version]),
    check: useCallback(() => void request('check'), [request]),
  };
}

export type UpdateControls = ReturnType<typeof useUpdates>;
