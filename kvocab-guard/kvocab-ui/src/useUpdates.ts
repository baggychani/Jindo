import {useCallback, useEffect, useRef, useState} from 'react';
import {isTauri} from '@tauri-apps/api/core';
import {getCurrentWindow} from '@tauri-apps/api/window';
import {message, updates, type UpdateState} from './bridge';

const initial: UpdateState = {
  mode: import.meta.env.DEV ? 'dev' : 'installed',
  phase:'idle', version:'', received:0, total:0, error:'',
};

export function useUpdates() {
  const [state, setState] = useState(initial);
  const running = useRef(false);
  const request = useCallback(async (action: keyof typeof updates) => {
    if (running.current) return;
    running.current = true;
    try {
      const value = await updates[action]();
      setState(value);
    } catch (e) {
      setState(s => ({...s, phase:'error', error:message(e)}));
    } finally {
      running.current = false;
    }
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
    if (state.phase !== 'ready' || state.mode === 'dev' || !isTauri()) return;
    const listener = getCurrentWindow().onCloseRequested(event => {
      // Only intercept a normal close once the verified package is available.
      // After a failed handoff the user can close the window normally.
      event.preventDefault();
      void request('onExit');
    });
    return () => { void listener.then(unlisten => unlisten()); };
  }, [request, state.phase, state.mode]);

  return {state, check: () => request('check'), install: () => request('install')};
}

export type UpdateControls = ReturnType<typeof useUpdates>;
